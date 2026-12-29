"""Read only signed page-view days used by the three aligned weeks."""
from collections import Counter
from datetime import date,datetime,time,timedelta
import hashlib
import json
import os
from pathlib import Path
import socket
import sys
from time import perf_counter_ns

DAY = timedelta(days=1)
TOOL = "peak_second_week"
COLUMNS = ("position page_id peak_day before_days first_days second_days before_views first_views second_views "
           "first_minus_before second_minus_before second_minus_first second_up_days "
           "before_by_day first_by_day second_by_day").split()
CONFIG = dict(threads=3,memory_limit="16GB",temp_directory="",max_temp_directory_size="0B",
              preserve_insertion_order=False)


def check(ok,why):
    if not ok:
        raise ValueError(why)


def days(rank):
    return sorted({date.fromisoformat(r[1])+i*DAY for r in rank for i in range(-7,15) if i})


def reference(rank,raw,asof):
    """Index each raw date by its actual weekday. Never impute absent days."""
    totals = Counter()
    for page,d,n,client,ready in raw:
        if ready>asof or client not in ("desktop","mobile-web"):
            continue
        check(ready==datetime.combine(d+2*DAY,time()) and n>=0,"Bad observation")
        totals[page,d] += n
    rows = []
    for pos,(page,peak,*_) in enumerate(rank,1):
        origin = date.fromisoformat(peak)
        weekdays = [(origin+j*DAY).weekday() for j in range(1,8)]
        periods = []
        for start in (-7,1,8):
            by_weekday = {}
            for j in range(7):
                d = origin+(start+j)*DAY
                by_weekday[d.weekday()] = totals.get((page,d))
            periods.append([by_weekday[day] for day in weekdays])
        counts = [7-series.count(None) for series in periods]
        sums = [sum(series) if n==7 else None for series,n in zip(periods,counts)]
        changes = [sums[a]-sums[b] if counts[a]==counts[b]==7 else None for a,b in [(1,0),(2,0),(2,1)]]
        up = sum(a>b for a,b in zip(periods[2],periods[0])) if counts[0]==counts[2]==7 else None
        rows.append([pos,page,peak,*counts,*sums,*changes,up,*periods])
    return rows


def calculate(db,sql,rank,asof,audit):
    if not rank:
        return dict(rows=[],ns=None,sql_calls=0,status="empty_parent_skipped")
    args = dict(ids=[r[0] for r in rank],dates=[date.fromisoformat(r[1]) for r in rank],asof=asof)
    start = perf_counter_ns()
    q = db.execute(sql,args)
    native = q.fetchall()
    elapsed = perf_counter_ns()-start
    check([c[0] for c in q.description]==COLUMNS,"Changed schema")
    rows = [[i,page,d.isoformat(),*values] for i,page,d,*values in native]
    check(len(rows)==len(rank) and all(row[:3]==[i,*head[:2]] for i,(row,head) in
          enumerate(zip(rows,rank,strict=True),1)),"Changed peak order")
    detail = dict(rows=rows,ns=elapsed,sql_calls=1,status="verified")
    if audit:
        raw = db.execute("""SELECT page_id,day_utc,visits,client,ready FROM web
                            WHERE page_id=ANY(?)""",[args["ids"]]).fetchall()
        detail["reference"] = reference(rank,raw,asof)
        check(rows==detail["reference"],"Date, count or missingness mismatch")
    return detail


def run(payload):
    import duckdb
    check(socket.gethostname()=="gpu04" and Path.cwd()==Path(payload["root"]),"Invalid archive")
    check(os.environ.get("CUDA_VISIBLE_DEVICES")=="" and os.getpriority(os.PRIO_PROCESS,0)>=18,"Resource policy")
    db = duckdb.connect(":memory:",config=CONFIG)
    verified = set()
    try:
        for w,rank in payload["windows"]:
            first,stop,asof = [date.fromisoformat(w[k]) for k in ("start","stop","detail_asof")]
            check(first.weekday()==0 and first+7*DAY==stop and stop+15*DAY==asof,"Immature window")
            check(len(rank)==len({r[0] for r in rank})==20 and
                  all(r[0]>0 and w["start"]<=r[1]<w["stop"] for r in rank),"Expected verified rank")
            files = []
            for d in days(rank):
                check(d+2*DAY<=asof,"Unreleased observation")
                path = Path(f"partitions/views/{d:%Y%m%d}.parquet")
                check(path.resolve()==Path.cwd()/path,"Wrong source")
                if path not in verified:
                    with path.open("rb") as stream:
                        check(hashlib.file_digest(stream,"sha256").hexdigest()==payload["views"][path.stem],
                              "Source changed")
                    verified.add(path)
                files.append(str(path))
            db.execute(f"CREATE OR REPLACE VIEW web AS FROM read_parquet({files!r})")
            result = calculate(db,payload["sql"],rank,datetime.combine(asof,time()),payload["audit"])
            check(not db.execute("SELECT * FROM duckdb_temporary_files()").fetchall(),"Unexpected spill")
            print(json.dumps(dict(span=w,days=[Path(f).stem for f in files],tools={TOOL:result},
                                  config=CONFIG,duckdb=duckdb.__version__)),flush=True)
    finally:
        db.close()


if __name__=="__main__":
    sys.path.insert(0,"runtime/python313")
    run(PAYLOAD)
