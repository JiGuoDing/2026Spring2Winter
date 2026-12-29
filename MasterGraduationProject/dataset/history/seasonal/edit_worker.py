"""Read only selected, hash-pinned monthly partitions. Emit compact evidence to stdout."""
import calendar
from datetime import date, datetime
import hashlib
from heapq import heappush, heapreplace
import json
from math import lcm
import os
from pathlib import Path
import re
import socket
import sys
from time import perf_counter_ns

RANK,REVIEW = "edit_steadiness","edit_restore"
SCALE = lcm(28,29,30,31)
END = date(2025,2,1)
CONFIG = dict(threads=4,memory_limit="24GB",temp_directory="",max_temp_directory_size="0B",
              preserve_insertion_order=False)


def check(ok,why):
    if not ok:
        raise ValueError(why)


def measure(db,statement,params):
    started = perf_counter_ns()
    q = db.execute(statement,params)
    rows = q.fetchall()
    ns = perf_counter_ns()-started
    return dict(columns=[c[0] for c in q.description],rows=rows,ns=ns)


def rank_reference(records,lo,hi):
    """Reduce an ordered stream of (page, timestamp) with one bit per active date."""
    periods = []
    day = lo
    while day<hi:
        length = calendar.monthrange(day.year,day.month)[1]
        periods.append((((1<<length)-1)<<(day-lo).days,length))
        day = date.fromordinal(day.toordinal()+length)
    heap = []
    total = eligible = pages = 0
    def add(page,days,events):
        nonlocal eligible,pages
        pages += 1
        if events<len(periods):
            return
        floor = SCALE
        for mask,length in periods:
            n = (days&mask).bit_count()
            if n==0:
                return
            floor = min(floor,n*(SCALE//length))
        eligible += 1
        key = (floor,days.bit_count(),events,-page)
        if len(heap)<20:
            heappush(heap,key)
        elif key>heap[0]:
            heapreplace(heap,key)
    current = None
    mask = count = 0
    origin = lo.toordinal()
    for p,t in records:
        if current!=p:
            if current is not None:
                check(p>current,"Out of order")
                add(current,mask,count)
            current,mask,count = p,0,0
        mask |= 1<<(t.toordinal()-origin)
        count += 1
        total += 1
    if current is not None:
        add(current,mask,count)
    return [(-neg,f,SCALE,d,n) for f,d,n,neg in sorted(heap,reverse=True)],dict(
        eligible_ids=eligible,observed_ids=pages,revision_count=total)


def restore_reference(raw,ids):
    """Direct revision-ID lookups, independent of the SQL joins and aggregation."""
    by_page = {i:{} for i in ids}
    for p,r,t,parent,digest in raw:
        check(p in by_page and r not in by_page[p],"Ambiguous version")
        by_page[p][r] = t,parent,digest
    rows = []
    for pos,p in enumerate(ids,1):
        revisions = by_page[p]
        no_chain = unknown = comparable = restored = 0
        last = None
        for child,(t,parent,new) in revisions.items():
            b = revisions.get(parent)
            a = None if b is None else revisions.get(b[1])
            if a is None or not a[0]<=b[0]<=t or len({child,parent,b[1]})!=3:
                no_chain += 1
            elif not all(s and s!="0"*31 and re.fullmatch("[0-9a-z]{31}",s) for s in (a[2],b[2],new)):
                unknown += 1
            else:
                comparable += 1
                if a[2]==new!=b[2]:
                    restored += 1
                    last = max(last,t) if last else t
        rows.append((pos,p,len(revisions),no_chain,unknown,comparable,restored,last))
    return rows


def stream(q):
    while block := q.fetchmany(32768):
        yield from block


def independent(db,files,start,stop):
    # The audit below certifies that each whole partition lies within the window.
    # Read raw timestamps, discarding neither idle days nor short-lived page IDs.
    q = db.execute("""SELECT page_id,ts FROM read_parquet(?) WHERE page_id>=1 AND rev>=1 AND ns=0
                      AND entity='revision' ORDER BY page_id""",[files])
    first,stats = rank_reference(stream(q),start,stop)
    ids = [v[0] for v in first]
    raw = db.execute("""SELECT page_id,rev,ts,parent,content_hash FROM read_parquet(?)
                        WHERE page_id IN (SELECT unnest(?::BIGINT[])) AND rev>=1 AND ns=0
                        AND entity='revision'""",[files,ids]).fetchall()
    return first,restore_reference(raw,ids),stats


def audit(db,files):
    rows = db.execute("""SELECT filename,count(*),min(ts),max(ts),count(*)-count(ts),
                       countif(entity='revision' AND ns=0 AND page_id>0 AND rev>0)
                       FROM read_parquet(?,filename=true) GROUP BY filename""",[files]).fetchall()
    counts = {}
    for path,n,lo,hi,missing,k in rows:
        month = Path(path).stem
        check(missing==0 and lo.strftime("%Y-%m")==month==hi.strftime("%Y-%m"),"Wrong month or missing clock")
        counts[month] = dict(events=n,revisions=k)
    n,distinct = db.execute("""SELECT count(*),count(DISTINCT rev) FROM read_parquet(?)
                               WHERE entity='revision' AND ns=0 AND page_id>0 AND rev>0""",[files]).fetchone()
    check(len(files)==len(counts) and n==distinct==sum(x["revisions"] for x in counts.values()),
          "Repeated revision or missing file")
    return counts


def run(payload):
    import duckdb
    check(socket.gethostname()=="gpu04" and Path.cwd()==Path(payload["root"]),"Incorrect archive")
    check(os.getpriority(os.PRIO_PROCESS,0)>=18 and os.environ["CUDA_VISIBLE_DEVICES"]=="","Resource limits")
    files = []
    for name,expected in payload["sources"].items():
        path = Path(name)
        check(path.is_file() and path.resolve()==Path.cwd()/name,"Unexpected path")
        with path.open("rb") as src:
            check(hashlib.file_digest(src,"sha256").hexdigest()==expected,"Changed partition")
        files.append(name)
    files.sort(key=lambda p:Path(p).stem)
    db = duckdb.connect(":memory:",config=CONFIG)
    try:
        check(db.execute("SELECT current_setting('threads'),current_setting('temp_directory')").fetchone()==(4,""),
              "Invalid resource limits")
        counts = audit(db,files) if payload["audit"] else None
        windows = []
        for months in payload["months"]:
            check(months in (3,6) and months<=len(files),"Invalid horizon")
            start = date(2024,14-months,1)
            paths = files[-months:]
            check([Path(f).stem for f in paths]==[f"2024-{i:02}" for i in range(start.month,13)]+["2025-01"],
                  "Non-contiguous calendar")
            db.execute(f"CREATE OR REPLACE VIEW events AS FROM read_parquet({paths!r})")
            params = dict(start=start,stop=END,asof=datetime(2025,2,1))
            first = measure(db,payload["sql"][RANK],params)
            ids = [r[0] for r in first["rows"]]
            check(len(set(ids))==len(ids)<=20,"Duplicate or excessive results")
            second = None
            if ids and payload["review"]:
                second = measure(db,payload["sql"][REVIEW],dict(params,ids=ids))
            record = dict(months=months,start=str(start),stop=str(END),first=first,second=second)
            if payload["audit"]:
                rank,details,stats = independent(db,paths,start,END)
                check(rank==first["rows"] and details==(second["rows"] if second else []),"Independent mismatch")
                check(stats["revision_count"]==sum(counts[Path(p).stem]["revisions"] for p in paths),
                      "Inconsistent revision coverage")
                record.update(reference=stats,verified=True)
            windows.append(record)
        check(not db.execute("SELECT * FROM duckdb_temporary_files()").fetchall(),"Unexpected spill")
        print(json.dumps(dict(host="gpu04",duckdb=duckdb.__version__,config=CONFIG,months=counts,
                              windows=windows),default=lambda d:d.isoformat()+"Z"))
    finally:
        db.close()


if __name__=="__main__":
    sys.path.insert(0,"runtime/python313")
    run(PAYLOAD)
