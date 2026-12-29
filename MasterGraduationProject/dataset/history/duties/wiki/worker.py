"""Single, low-priority CPU job on approved read-only gpu04 partitions."""
from bisect import bisect_left,bisect_right
from collections import Counter
from datetime import date,datetime,time,timedelta
from fractions import Fraction
import hashlib
from heapq import nsmallest
import json
import os
from pathlib import Path
import socket
import sys
from time import perf_counter_ns

DAY = timedelta(days=1)
TOOL = "peak_peer_context"
COLUMNS = ("position page_id peak_day match_views before_views second_views selected complete "
           "peer_up peer_flat peer_down comparable ahead tied behind peer_ids peer_match peer_before peer_second").split()
CONFIG = dict(threads=3,memory_limit="16GB",temp_directory="",max_temp_directory_size="0B",
              preserve_insertion_order=False)


def check(ok,why):
    if not ok:
        raise ValueError(why)


def selection_days(start):
    return [start-i*DAY for i in range(7,0,-1)]


def days(start,rank):
    return sorted(set(selection_days(start)) |
                  {date.fromisoformat(r[1])+i*DAY for r in rank for i in (*range(-7,0),*range(8,15))})


def nearest(ordered,p,volume):
    """Search all same-distance ties, independent of SQL's volume buckets."""
    if volume is None or len(ordered)<2:
        return []
    k = bisect_left(ordered,(volume,p))
    check(ordered[k]==(volume,p),"Unmatched source volume")
    key = lambda item:(abs(item[0]-volume),item[1])
    # Any 20 distinct other IDs give an upper bound on the 20th distance.
    sample = ordered[max(0,k-20):k]+ordered[k+1:k+21]
    radius = key(nsmallest(20,sample,key=key)[-1])[0]
    lo = bisect_left(ordered,(volume-radius,))
    hi = bisect_right(ordered,(volume+radius,float("inf")))
    return nsmallest(20,(ordered[j] for j in range(lo,hi) if j!=k),key=key)


def signed_counts(values):
    if not values:
        return [None]*3
    return [sum(v>0 for v in values),sum(v==0 for v in values),sum(v<0 for v in values)]


def week(totals,p,start):
    observations = [totals.get((p,start+i*DAY)) for i in range(7)]
    return None if None in observations else sum(observations)


def compare(rank,start,chosen,totals):
    rows = []
    for pos,(p,peak,*_) in enumerate(rank,1):
        d = date.fromisoformat(peak)
        pre = lambda page:week(totals,page,d-7*DAY)
        post = lambda page:week(totals,page,d+8*DAY)
        match = lambda page:week(totals,page,start-7*DAY)
        a,b = pre(p),post(p)
        peers = [member for _,member in chosen[p]]
        prev,later = list(map(pre,peers)),list(map(post,peers))
        volumes = list(map(match,peers))
        check(volumes==[n for n,_ in chosen[p]],"Changed cohort inputs")
        signs,rates = [],[]
        for u,v in zip(prev,later,strict=True):
            if u is not None and v is not None:
                signs.append(v-u)
                if a and b is not None and u>0:
                    rates.append(Fraction(b,a)-Fraction(v,u))
        rows.append([pos,p,peak,match(p),a,b,len(peers),len(signs),*signed_counts(signs),
                     len(rates),*signed_counts(rates),peers,volumes,prev,later])
    return rows


def reference(db,rank,start,asof):
    # Require each individual weekday independently of the SQL observation mask.
    # Every eligible logged ID participates in the sorted search.
    ordered = db.execute("""SELECT sum(visits)::BIGINT AS n,page_id FROM prior_web
        WHERE page_id>=1 AND (client='desktop' OR client='mobile-web')
          AND day_utc>=?::DATE-7 AND day_utc<?::DATE AND ready<=?
        GROUP BY page_id
        HAVING bool_or(dayofweek(day_utc)=0) AND bool_or(dayofweek(day_utc)=1)
           AND bool_or(dayofweek(day_utc)=2) AND bool_or(dayofweek(day_utc)=3)
           AND bool_or(dayofweek(day_utc)=4) AND bool_or(dayofweek(day_utc)=5)
           AND bool_or(dayofweek(day_utc)=6)
        ORDER BY n,page_id""",[start,start,asof]).fetchall()
    size = len(ordered)
    ids = {r[0] for r in rank}
    anchors = {p:n for n,p in ordered if p in ids}
    chosen = {p:nearest(ordered,p,anchors.get(p)) for p in ids}
    del ordered
    keys = ids|{member for cohort in chosen.values() for _,member in cohort}
    raw = db.execute("SELECT page_id,day_utc,visits,client,ready FROM web WHERE page_id=ANY(?)",
                     [sorted(keys)]).fetchall()
    totals = Counter()
    for p,d,n,client,ready in raw:
        if ready>asof or client not in ("desktop","mobile-web"):
            continue
        check(n>=0 and ready==datetime.combine(d+2*DAY,time()),"Invalid source observation")
        totals[p,d] += n
    rows = compare(rank,start,chosen,totals)
    check(all(r[3]==anchors.get(r[1]) for r in rows),"Changed anchor volumes")
    return rows,size


def calculate(db,sql,rank,start,asof,audit):
    if not rank:
        return dict(rows=[],ns=None,status="empty_parent_skipped",sql_calls=0)
    args = dict(ids=[r[0] for r in rank],dates=[date.fromisoformat(r[1]) for r in rank],start=start,asof=asof)
    tic = perf_counter_ns()
    q = db.execute(sql,args)
    native = q.fetchall()
    ns = perf_counter_ns()-tic
    check([c[0] for c in q.description]==COLUMNS,"Schema drift")
    rows = [[pos,page,d.isoformat(),*rest] for pos,page,d,*rest in native]
    check(len(rows)==len(rank) and all(r[:3]==[i,*h[:2]] for i,(r,h) in enumerate(zip(rows,rank),1)),
          "Lost or reordered targets")
    result = dict(rows=rows,ns=ns,status="verified",sql_calls=1)
    if audit:
        result["reference"],result["eligible_ids"] = reference(db,rank,start,asof)
        check(result["reference"]==rows,"Independent cohort or comparison mismatch")
    return result


def run(payload):
    import duckdb
    check(socket.gethostname()=="gpu04" and str(Path.cwd())==payload["root"],"Not the signed archive")
    check(os.environ.get("CUDA_VISIBLE_DEVICES")=="" and os.getpriority(os.PRIO_PROCESS,0)>=18,"Resource policy")
    w,rank = payload["span"],payload["rank"]
    start,stop,asof = [date.fromisoformat(w[k]) for k in ("start","stop","detail_asof")]
    check(start.weekday()==0 and stop==start+7*DAY and asof==stop+15*DAY,"Incomplete second week")
    check(len(rank)==len({r[0] for r in rank})==20 and
          all(r[0]>0 and w["start"]<=r[1]<w["stop"] for r in rank),"Incomplete peak ranking")
    files = {}
    for d in days(start,rank):
        p = Path(f"partitions/views/{d:%Y%m%d}.parquet")
        check(p.resolve()==Path.cwd()/p and d+2*DAY<=asof,"Future data or unexpected path")
        with p.open("rb") as stream:
            check(hashlib.file_digest(stream,"sha256").hexdigest()==payload["views"][p.stem],"Changed partition")
        files[d] = str(p)
    db = duckdb.connect(":memory:",config=CONFIG)
    try:
        # Physical restriction prevents using post-selection data for cohort membership.
        before = [files[d] for d in selection_days(start)]
        db.execute(f"CREATE VIEW prior_web AS FROM read_parquet({before!r})")
        db.execute(f"CREATE VIEW web AS FROM read_parquet({list(files.values())!r})")
        result = calculate(db,payload["sql"],rank,start,datetime.combine(asof,time()),payload["audit"])
        check(not db.execute("SELECT * FROM duckdb_temporary_files()").fetchall(),"Unexpected spill")
        print(json.dumps(dict(span=w,tools={TOOL:result},days=[d.strftime("%Y%m%d") for d in files],
                              config=CONFIG,duckdb=duckdb.__version__)),flush=True)
    finally:
        db.close()


if __name__=="__main__":
    sys.path.insert(0,"runtime/python313")
    run(PAYLOAD)
