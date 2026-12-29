"""Only read preceding dates requested by a verified, ordered peak table."""
from datetime import datetime,date,timedelta,time
from pathlib import Path
from time import perf_counter_ns
import hashlib
import json
import socket
import sys

TOOL = "peak_weekdays"


def check(ok,why):
    if not ok:
        raise ValueError(why)


def days(rank):
    return sorted({date.fromisoformat(r[1])-timedelta(days=k*7) for r in rank for k in range(1,5)})


def reference(rank,raw):
    counts = {}
    for page,d,n,device in raw:
        if device not in ("desktop","mobile-web"):
            continue
        counts[page,d] = counts.get((page,d),0)+n
    output = []
    for i,(page,peak,total,*_) in enumerate(rank,1):
        values = [counts.get((page,date.fromisoformat(peak)-timedelta(days=j))) for j in (7,14,21,28)]
        n = 4-values.count(None)
        mid = sum(sorted(values)[1:3]) if n==4 else None
        output.append([i,page,*values,n,mid,None if mid is None else 2*total-mid])
    return output


def calculate(c,sql,rank,asof,audit):
    args = dict(ids=[r[0] for r in rank],dates=[date.fromisoformat(r[1]) for r in rank],
                totals=[r[2] for r in rank],asof=asof)
    tic = perf_counter_ns()
    obs = [list(r) for r in c.execute(sql,args).fetchall()]
    report = dict(ns=perf_counter_ns()-tic,rows=obs)
    if audit:
        raw = c.execute("""SELECT page_id,day_utc,visits,client FROM web
                       WHERE page_id=ANY(?) AND ready<=?""",[args["ids"],asof]).fetchall()
        report["reference"] = reference(rank,raw)
        check(report["reference"]==obs,"Wrong day or quantity")
    return report


def execute(payload):
    import duckdb
    check(socket.gethostname()=="gpu04" and str(Path.cwd())==payload["root"],"Archive host")
    cfg = dict(threads=3,memory_limit="16GB",temp_directory="",preserve_insertion_order=False)
    c = duckdb.connect(config=cfg)
    checked = set()
    for w,rank in payload["windows"]:
        start = date.fromisoformat(w["start"])
        check(len(rank)==len({r[0] for r in rank})==20 and all(r[0]>0 and w["start"]<=r[1]<w["stop"]
              for r in rank),"Invalid antecedent")
        files = []
        for day in days(rank):
            check(day<start,"Not a preceding day")
            f = Path(f"partitions/views/{day:%Y%m%d}.parquet")
            check(f.resolve()==Path.cwd()/f,"Wrong file")
            if f not in checked:
                with f.open("rb") as stream:
                    check(hashlib.file_digest(stream,"sha256").hexdigest()==payload["views"][f.stem],"Wrong digest")
                checked.add(f)
            files.append(str(f))
        c.execute(f"create or replace view web as from read_parquet({files!r})")
        asof = datetime.combine(date.fromisoformat(w["asof"]),time())
        result = calculate(c,payload["sql"],rank,asof,payload["audit"])
        print(json.dumps(dict(span=w,tools={TOOL:result},days=[Path(f).stem for f in files],
                              config=cfg,duckdb=duckdb.__version__)),flush=True)
    c.close()


if __name__=="__main__":
    sys.path.insert(0,"runtime/python313")
    execute(PAYLOAD)
