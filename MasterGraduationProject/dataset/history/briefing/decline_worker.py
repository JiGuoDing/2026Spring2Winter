"""Verified, read-only DuckDB service for 35-day traffic comparisons."""
from collections import defaultdict
from datetime import date,datetime,time,timedelta
from pathlib import Path
from time import perf_counter_ns
import hashlib
import json
import socket
import sys

RANK = "web_decline"
DETAIL = "web_loss_channels"
DAY = timedelta(days=1)
WEB = ("desktop","mobile-web")


def check(ok,msg):
    if not ok:
        raise ValueError(msg)


def eligible(distinct):
    return len(distinct)==35


def summaries(raw,start):
    """No SQL ranks or order statistics. Work on individual archived rows."""
    by_page = defaultdict(dict)
    for page,d,kind,n in raw:
        if kind not in WEB or not page or page<1:
            continue
        offset = (d-start).days
        check(0<=offset<35 and n>=0,"Invalid day or visits")
        parts = by_page[page].setdefault(offset,{})
        parts[kind] = parts.get(kind,0)+n
    ranks = []
    chosen = {}
    for page,history in by_page.items():
        if not eligible(history):
            continue
        total = [sum(history[t].values()) for t in range(35)]
        pairs = []
        days_below = 0
        for i in range(7):
            a,b = sorted(range(i,28,7),key=lambda t:(total[t],t))[1:3]
            pairs.extend((a,b))
            days_below+=total[a]+total[b]>2*total[i+28]
        base = sum(total[t] for t in pairs)
        last = sum(total[28:])
        if base>2*last and days_below>=5:
            chosen[page] = pairs
            ranks.append([page,base,last,base-2*last,days_below])
    ranks = sorted(ranks,key=lambda r:(-r[3],r[0]))[:20]
    detail = []
    for index,(page,*_) in enumerate(ranks,1):
        h = by_page[page]
        for k in WEB:
            old = [h[t][k] for t in chosen[page] if k in h[t]]
            new = [h[t][k] for t in range(28,35) if k in h[t]]
            base = sum(old) if len(old)==14 else None
            recent = sum(new) if len(new)==7 else None
            loss = None if base is None or recent is None else base-2*recent
            detail.append([index,page,k,len(old),len(new),base,recent,loss])
    return ranks,detail


def certify(rows,upper):
    # For ordered a<=b<=c<=d, 2(a+b+c+d) >= 3(b+c).
    # Hence any omitted page has twice_loss <= 2*upper/3.
    return upper is None or (len(rows)==20 and 3*rows[-1][3]>2*upper)


def run_sql(c,sql,args,detail):
    tic = perf_counter_ns()
    limits = []
    check(sql[RANK].count("LIMIT 2049")==1,"Unknown cap")
    for limit in (2049,8193,32769):
        limits.append(limit)
        rows = c.execute(sql[RANK].replace("LIMIT 2049",f"LIMIT {limit}"),args).fetchall()
        if not rows:
            continue
        upper = rows[0][-1] if rows[0][-2]==limit else None
        if certify(rows,upper):
            break
    else:
        raise ValueError("Rank unknown, refuse an unproven result")
    rank = [list(r[:-2]) for r in rows]
    tools = {RANK:dict(ns=perf_counter_ns()-tic,rows=rank)}
    if detail:
        slots = dict(args,ids=[r[0] for r in rank])
        tic = perf_counter_ns()
        channels = [list(r) for r in c.execute(sql[DETAIL],slots).fetchall()]
        tools[DETAIL] = dict(ns=perf_counter_ns()-tic,rows=channels)
    return tools,dict(limits=limits,tested=rows[0][-2],upper=upper)


def envelope(bounds):
    # Every omitted page is below each individual day's cutoff. The
    # median is monotone in its arguments; this uses no four-week total.
    check(len(bounds)==28,"Need four weeks")
    if None in bounds:
        return None
    return sum(sum(sorted(bounds[j::7])[1:3]) for j in range(7))


def reference(c,files,args,lookup):
    ids = set()
    bounds = []
    for path in files[:28]:
        if path not in lookup:
            top = c.execute("""SELECT page_id,sum(visits) AS n FROM read_parquet(?)
              WHERE (client='desktop' OR client='mobile-web') AND page_id>=1 AND ready<=?
              GROUP BY page_id ORDER BY n DESC,page_id LIMIT 2049""",[path,args["asof"]]).fetchall()
            lookup[path] = ([p for p,n in top],top[-1][1] if len(top)==2049 else None)
        pages,high = lookup[path]
        ids.update(pages)
        bounds.append(high)
    upper = envelope(bounds)
    raw = c.execute("""SELECT page_id,day_utc,client,visits FROM web
      WHERE ready<=? AND page_id IN (SELECT unnest(?))""",[args["asof"],sorted(ids)]).fetchall()
    rank,detail = summaries(raw,args["start"])
    check(upper is None or (len(rank)==20 and rank[-1][3]>upper),"Daily bound failed")
    return dict(bounds=bounds,tested=len(ids),upper_twice=upper,rank=rank,detail=detail)


def execute(p):
    import duckdb
    check(socket.gethostname()=="gpu04" and str(Path.cwd())==p["root"],"Archive host")
    config = dict(threads=4,memory_limit="22GB",temp_directory="",max_temp_directory_size="0B",
                  preserve_insertion_order=False)
    c = duckdb.connect(config=config)
    seen,lookup = set(),{}
    for w in p["spans"]:
        lo,stop,at = [date.fromisoformat(w[k]) for k in ("start","stop","asof")]
        check(lo.weekday()==0 and stop-lo==35*DAY and 1<=(at-stop).days<=7,"Week boundaries")
        files = []
        for i in range(35):
            day = lo+i*DAY
            f = Path(f"partitions/views/{day:%Y%m%d}.parquet")
            check(f.resolve()==Path.cwd()/f,"Partition")
            if f not in seen:
                with f.open("rb") as fp:
                    check(hashlib.file_digest(fp,"sha256").hexdigest()==p["views"][f.stem]["sha256"],"Archive hash")
                seen.add(f)
            files.append(str(f))
        c.execute(f"create or replace view web as from read_parquet({files!r})")
        args = dict(start=lo,asof=datetime.combine(at,time()))
        if p["mode"]=="verify":
            ref = reference(c,files,args,lookup)
            msg = dict(reference=ref)
        else:
            tools,proof = run_sql(c,p["sql"],args,p["mode"]=="both")
            msg = dict(tools=tools,proof=proof)
        print(json.dumps(dict(span=w,**msg,duckdb=duckdb.__version__,config=config)),flush=True)
    c.close()


if __name__=="__main__":
    sys.path.insert(0,"runtime/python313")
    execute(PAYLOAD)
