"""Independent exact cross-check and a bounded-memory implementation of the same web rank."""
from collections import defaultdict
from datetime import date,datetime,timedelta
from time import perf_counter_ns
from pathlib import Path
import hashlib
import json
import socket
import sys

DAY = timedelta(days=1)


def require(test,why):
    if not test:
        raise ValueError(why)


def derive(rows,start):
    """Sum all observed web records by day before matching weekdays."""
    visits = defaultdict(dict)
    observed = defaultdict(dict)
    for i,d,channel,value in rows:
        k = (d-start).days
        require(0<=k<14 and value>=0,"Unexpected view row")
        visits[i][k] = visits[i].get(k,0)+value
        obs = observed[i,channel]
        obs[k] = obs.get(k,0)+value
    ranks = []
    for i,series in visits.items():
        if len(series)!=14:
            continue
        a = sum(series[j] for j in range(7))
        b = sum(series[j] for j in range(7,14))
        up = sum(series[j+7]>series[j] for j in range(7))
        if up>=5 and b>a:
            ranks.append([i,a,b,b-a,up])
    ranks.sort(key=lambda r:(-r[3],r[0]))
    ranks = ranks[:20]
    clients = []
    for pos,(i,*_) in enumerate(ranks,1):
        for client in ("desktop","mobile-web"):
            m = observed[i,client]
            old = [v for j,v in m.items() if j<7]
            new = [v for j,v in m.items() if j>=7]
            clients.append([pos,i,client,len(m),sum(old) if old else None,sum(new) if new else None,
                            sum(new)-sum(old) if len(m)==14 else None])
    return ranks,clients


def certify(ranks,unseen):
    # Older-week traffic is nonnegative. An unseen page cannot gain more
    # than all of its recent visits. A tie may still beat the last ID.
    return unseen is None or (len(ranks)==20 and ranks[-1][3]>unseen)


def revisions(events,ids,start):
    old,new,days = defaultdict(set),defaultdict(set),defaultdict(set)
    last = {}
    for i,r,t in events:
        if t.date()<start+7*DAY:
            old[i].add(r)
        else:
            new[i].add(r)
            days[i].add(t.date())
            last[i] = max(t,last.get(i,t))
    return [[j,i,len(old[i]),len(new[i]),len(days[i]),last[i].isoformat()+"Z" if i in last else None]
            for j,i in enumerate(ids,1)]


def exact(c,files,start):
    """Use only later-week totals to generate candidates. Include every tie if necessary."""
    begin = perf_counter_ns()
    attempts = []
    for k in (2048,8192,32768):
        candidates = c.execute("""SELECT page_id,sum(visits) AS total FROM read_parquet(?)
            WHERE page_id>0 AND client IN ('desktop','mobile-web')
            GROUP BY page_id ORDER BY total DESC,page_id LIMIT ?""",[files[7:],k+1]).fetchall()
        ids = [p for p,_ in candidates[:k]]
        unseen = candidates[k][1] if len(candidates)>k else None
        rows = c.execute("""SELECT page_id,day_utc,client,visits FROM read_parquet(?)
            SEMI JOIN (SELECT unnest(?::BIGINT[]) page_id) s USING(page_id)
            WHERE client IN ('desktop','mobile-web')""",[files,ids]).fetchall()
        rank,channels = derive(rows,start)
        attempts.append(dict(candidate_limit=k,count=len(ids),max_unseen=unseen,
                             last_increase=rank[-1][3] if rank else None))
        if certify(rank,unseen):
            return rank,channels,attempts,perf_counter_ns()-begin
    raise ValueError("No proof of membership; retain the direct full scan")


def run(payload):
    import duckdb
    require(socket.gethostname()=="gpu04" and str(Path.cwd())==payload["root"],"Host")
    config = dict(threads=3,memory_limit="16GB",temp_directory="",preserve_insertion_order=False)
    c = duckdb.connect(config=config)
    checked = set()
    for span in payload["spans"]:
        start = date.fromisoformat(span["start"])
        stop = date.fromisoformat(span["stop"])
        at = date.fromisoformat(span["asof"])
        require(start.weekday()==0 and stop-start==14*DAY and stop+DAY<=at<stop+8*DAY,"Window")
        days = [start+i*DAY for i in range(14)]
        files = [f"partitions/views/{d:%Y%m%d}.parquet" for d in days]
        events = sorted({f"partitions/events/{d:%Y-%m}.parquet" for d in days})
        for name in files+events:
            if name in checked:
                continue
            p = Path(name)
            pin = payload["views"][p.stem]["sha256"] if name in files else payload["events"][p.stem]
            with p.open("rb") as f:
                require(hashlib.file_digest(f,"sha256").hexdigest()==pin,"Changed source")
            if name in files:
                d = datetime.strptime(p.stem,"%Y%m%d").date()
                n, = c.execute("""SELECT count(*) FROM read_parquet(?) WHERE day_utc IS DISTINCT FROM ? OR
                    ready IS DISTINCT FROM ? OR visits IS NULL OR visits<0""",
                    [name,d,datetime.combine(d+2*DAY,datetime.min.time())]).fetchone()
                require(not n,"Invalid day")
            checked.add(name)
        rank,channels,attempts,elapsed = exact(c,files,start)
        ids = [r[0] for r in rank]
        raw = c.execute("""SELECT page_id,rev,ts FROM read_parquet(?) WHERE entity='revision' AND ns=0
             AND rev>0 AND page_id IN (SELECT unnest(?::BIGINT[])) AND ts>=? AND ts<?""",
             [events,ids,start,stop]).fetchall()
        edits = revisions(raw,ids,start)
        print(json.dumps(dict(span=span,rows=dict(web_sustained=rank,web_clients=channels,web_edits=edits),
                              attempts=attempts,rank_with_channel_ns=elapsed,config=config,
                              duckdb=duckdb.__version__)),flush=True)
    c.close()


if __name__=="__main__":
    sys.path.insert(0,"runtime/python313")
    run(PAYLOAD)
