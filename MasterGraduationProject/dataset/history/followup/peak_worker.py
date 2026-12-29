"""Read only signed page-view days used by the four pre-peak weeks and the second week after each peak."""
from collections import Counter
from datetime import date,datetime,time,timedelta
from fractions import Fraction
from statistics import median
import hashlib
import json
import os
from pathlib import Path
import socket
import sys
from time import perf_counter_ns

DAY = timedelta(days=1)
TOOL = "peak_weekday_context"
COLUMNS = ("position page_id peak_day before_days second_days baseline_days before_views second_views "
           "twice_baseline second_minus_before twice_second_minus_baseline second_up_before second_up_baseline "
           "before_by_day second_by_day twice_baseline_by_day history_by_day").split()
CONFIG = dict(threads=3,memory_limit="16GB",temp_directory="",max_temp_directory_size="0B",
              preserve_insertion_order=False)


def check(ok,why):
    if not ok:
        raise ValueError(why)


def days(rank):
    return sorted({date.fromisoformat(r[1])+i*DAY for r in rank for i in (*range(-28,0),*range(8,15))})


def reference(rank,raw,asof):
    """Read per-weekday histories in reverse date order, without SQL summaries."""
    totals = Counter()
    for page,d,n,client,ready in raw:
        if ready>asof or client not in ("desktop","mobile-web"):
            continue
        check(ready==datetime.combine(d+2*DAY,time()) and n>=0,"Bad observation")
        totals[page,d] += n
    rows = []
    for pos,(page,peak,*_) in enumerate(rank,1):
        origin = date.fromisoformat(peak)
        weekday = [[] for _ in range(7)]
        for offset in range(1,29):
            d = origin-offset*DAY
            weekday[d.weekday()].append(totals.get((page,d)))
        second_dates = [origin+j*DAY for j in range(8,15)]
        history = [weekday[d.weekday()] for d in second_dates]
        prior = [s[0] for s in history]
        second = [totals.get((page,d)) for d in second_dates]
        medians = [int(2*median(list(map(Fraction,s)))) if None not in s else None for s in history]
        counts = [7-series.count(None) for series in (prior,second,medians)]
        sums = [sum(s) if None not in s else None for s in (prior,second,medians)]
        a,b,c = sums
        plain = b-a if a is not None and b is not None else None
        robust = 2*b-c if b is not None and c is not None else None
        up = sum(v>u for v,u in zip(second,prior)) if plain is not None else None
        above = sum(2*v>u for v,u in zip(second,medians)) if robust is not None else None
        rows.append([pos,page,peak,*counts,*sums,plain,robust,up,above,prior,second,medians,history])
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
