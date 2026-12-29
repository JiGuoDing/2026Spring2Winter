"""Read-only page-view comparison on signed gpu04 partitions."""
from datetime import date,datetime,timedelta,time
import hashlib
import json
import os
from pathlib import Path
import socket
import sys
from time import perf_counter_ns

DAY = timedelta(days=1)
TOOL = "peak_after"
COLUMNS = ("position page_id peak_day before_days after_days paired_days before_views after_views "
           "change up_days final_three_change").split()
CONFIG = dict(threads=3,memory_limit="16GB",temp_directory="",max_temp_directory_size="0B",
              preserve_insertion_order=False)


def check(ok,why):
    if not ok:
        raise ValueError(why)


def days(rank):
    return sorted({date.fromisoformat(r[1])+offset*DAY for r in rank for offset in range(-7,8) if offset})


def reference(rank,raw,asof):
    """Match by weekday independently of the SQL date offsets."""
    totals = {}
    for page,d,n,client,ready in raw:
        if client not in ("desktop","mobile-web") or ready>asof:
            continue
        check(n>=0 and ready==datetime.combine(d+2*DAY,time()),"Bad release time or count")
        totals[page,d] = totals.get((page,d),0)+n
    output = []
    for pos,(page,peak,*_) in enumerate(rank,1):
        start = date.fromisoformat(peak)
        def observed(dates):
            return {d.weekday():totals[page,d] for d in dates if (page,d) in totals}
        earlier = observed(start-j*DAY for j in range(1,8))
        later = observed(start+j*DAY for j in range(1,8))
        diff = {d:later[d]-earlier[d] for d in earlier.keys()&later.keys()}
        ending = {(start+j*DAY).weekday() for j in (5,6,7)}
        output.append([pos,page,peak,len(earlier),len(later),len(diff),
                       sum(earlier.values()) if len(earlier)==7 else None,
                       sum(later.values()) if len(later)==7 else None,
                       sum(diff.values()) if len(diff)==7 else None,
                       sum(n>0 for n in diff.values()) if len(diff)==7 else None,
                       sum(diff[d] for d in ending) if ending<=diff.keys() else None])
    return output


def calculate(db,sql,rank,asof,audit):
    args = dict(ids=[r[0] for r in rank],dates=[date.fromisoformat(r[1]) for r in rank],asof=asof)
    tic = perf_counter_ns()
    q = db.execute(sql,args)
    native = q.fetchall()
    ns = perf_counter_ns()-tic
    check([d[0] for d in q.description]==COLUMNS,"Changed output schema")
    rows = [[a,p,d.isoformat(),*rest] for a,p,d,*rest in native]
    check(len(rows)==len(rank) and all(row[:3]==[i,first[0],first[1]] for i,(row,first) in
          enumerate(zip(rows,rank),1)),"Missing or reordered peak")
    result = dict(ns=ns,rows=rows)
    if audit:
        raw = db.execute("SELECT page_id,day_utc,visits,client,ready FROM web WHERE page_id=ANY(?)",
                         [args["ids"]]).fetchall()
        result["reference"] = reference(rank,raw,asof)
        check(result["reference"]==rows,"Unexpected weekday pair, date or total")
    return result


def run(payload):
    import duckdb
    check(socket.gethostname()=="gpu04" and str(Path.cwd())==payload["root"],"Wrong archive")
    check(os.getpriority(os.PRIO_PROCESS,0)>=18 and os.environ["CUDA_VISIBLE_DEVICES"]=="","Invalid resources")
    db = duckdb.connect(":memory:",config=CONFIG)
    verified = set()
    try:
        for w,rank in payload["windows"]:
            first,stop,asof = [date.fromisoformat(w[k]) for k in ("start","stop","detail_asof")]
            check(first.weekday()==0 and first+7*DAY==stop and stop+8*DAY==asof,"Incomplete following week")
            check(len(rank)==len({r[0] for r in rank})==20 and
                  all(r[0]>0 and w["start"]<=r[1]<w["stop"] for r in rank),"Unverified upstream scope")
            files = []
            for d in days(rank):
                check(d+2*DAY<=asof,"Future observation")
                f = Path(f"partitions/views/{d:%Y%m%d}.parquet")
                check(f.resolve()==Path.cwd()/f,"Wrong archive partition")
                if f not in verified:
                    with f.open("rb") as stream:
                        check(hashlib.file_digest(stream,"sha256").hexdigest()==payload["views"][f.stem],
                              "Changed pageview file")
                    verified.add(f)
                files.append(str(f))
            db.execute(f"CREATE OR REPLACE VIEW web AS FROM read_parquet({files!r})")
            result = calculate(db,payload["sql"],rank,datetime.combine(asof,time()),payload["audit"])
            check(not db.execute("SELECT * FROM duckdb_temporary_files()").fetchall(),"Unexpected spill")
            print(json.dumps(dict(span=w,tools={TOOL:result},days=[Path(f).stem for f in files],
                                  config=CONFIG,duckdb=duckdb.__version__)),flush=True)
    finally:
        db.close()


if __name__=="__main__":
    sys.path.insert(0,"runtime/python313")
    run(PAYLOAD)
