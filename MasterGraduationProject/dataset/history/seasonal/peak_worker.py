"""Run full-site queries and an independent day-by-day reference on the signed host."""
from collections import defaultdict
from datetime import date,datetime,time,timedelta
from pathlib import Path
from time import perf_counter_ns
import hashlib
import json
import re
import socket
import sys

RANK = "peak_week"
HOURS = "peak_hours"
DAY = timedelta(days=1)


def check(ok,why):
    if not ok:
        raise ValueError(why)


def proves(rank,bound):
    return bound is None or (len(rank)==20 and rank[-1][4]>2*bound)


def rank_sql(c,sql,args):
    # Expand on a tie at the exclusion bound. Never publish a truncated result.
    check(sql.count("LIMIT 2049")==1,"Candidate limiter")
    limits = []
    for limit in (2049,16385,131073):
        limits.append(limit)
        rows = c.execute(sql.replace("LIMIT 2049",f"LIMIT {limit}"),args).fetchall()
        if rows:
            bound = rows[0][-1] if rows[0][-2]==limit else None
            if proves(rows,bound):
                return [list(r[:-2]) for r in rows],dict(limits=limits,upper=bound,tested=rows[0][-2])
    raise ValueError("No certified top 20 or empty ranking")


def day_rank(raw):
    by_id = defaultdict(dict)
    for page,day,n in raw:
        check(n>=0 and page>0,"Daily record")
        series = by_id[page]
        series[day] = series.get(day,0)+n
    ranked = []
    for page,series in by_id.items():
        if len(series)!=7:
            continue
        peak = min(series,key=lambda d:(-series[d],d))
        others = sorted(v for d,v in series.items() if d!=peak)
        middle = others[2]+others[3]
        excess = 2*series[peak]-middle
        if excess>0:
            ranked.append([page,peak,series[peak],middle,excess,sum(series.values())])
    return sorted(ranked,key=lambda r:(-r[4],r[0]))[:20]


def busiest(rank,raw):
    hourly = {tuple(r[:2]):[0]*24 for r in rank}
    for page,day,n,code in raw:
        if (page,day) not in hourly:
            continue
        check(re.fullmatch(r"([A-X][0-9]+)+",code),"Hourly syntax")
        seq = re.findall(r"([A-X])([0-9]+)",code)
        check(len(dict(seq))==len(seq) and sum(int(v) for _,v in seq)==n,"Hourly record")
        for letter,val in seq:
            hourly[page,day][ord(letter)-65]+=int(val)
    detail = []
    for pos,(page,day,total,*_) in enumerate(rank,1):
        values = hourly[page,day]
        check(total==sum(values),"Daily checksum")
        windows = [sum(values[i:i+3]) for i in range(22)]
        detail.append([pos,page,windows.index(max(windows)),max(windows),total])
    return detail


def reference(c,files,asof):
    # Independent envelope: maximum excluded one-day total across daily leaders.
    ids,bounds = set(),[]
    for f in files:
        daily = c.execute("""SELECT page_id,sum(visits) AS hits FROM read_parquet(?)
          WHERE ready<=? AND page_id>=1 AND (client='mobile-web' OR client='desktop')
          GROUP BY page_id ORDER BY hits DESC,page_id LIMIT 2049""",[f,asof]).fetchall()
        ids.update(i for i,n in daily)
        if len(daily)==2049:
            bounds.append(daily[-1][1])
    stream = """ FROM web WHERE ready<=? AND (client='mobile-web' OR client='desktop')
                AND page_id IN (SELECT unnest(?))"""
    raw = c.execute("SELECT page_id,day_utc,visits"+stream,[asof,sorted(ids)]).fetchall()
    ranking = day_rank(raw)
    ceiling = max(bounds,default=None)
    check(proves(ranking,ceiling),"Independent bound failed")
    codes = c.execute("SELECT page_id,day_utc,visits,hour_code"+stream,[asof,[r[0] for r in ranking]]).fetchall()
    return dict(tested=len(ids),upper=ceiling,rank=ranking,hours=busiest(ranking,codes))


def evaluate(c,sql,args,detail):
    tic = perf_counter_ns()
    rank,proof = rank_sql(c,sql[RANK],args)
    tools = {RANK:dict(ns=perf_counter_ns()-tic,rows=rank)}
    if detail:
        slots = dict(ids=[r[0] for r in rank],dates=[r[1] for r in rank],asof=args["asof"])
        tic = perf_counter_ns()
        rows = [list(r) for r in c.execute(sql[HOURS],slots).fetchall()]
        tools[HOURS] = dict(ns=perf_counter_ns()-tic,rows=rows)
        check(len(rows)==len(rank) and all(r[0]==i and r[1]==p[0] and r[4]==p[2]
              for i,(p,r) in enumerate(zip(rank,rows),1)),"Incomplete hourly records")
    return tools,proof


def execute(payload):
    import duckdb
    check(socket.gethostname()=="gpu04" and str(Path.cwd())==payload["root"],"Archive host")
    cfg = dict(threads=3,memory_limit="16GB",temp_directory="",preserve_insertion_order=False)
    c = duckdb.connect(config=cfg)
    for w in payload["spans"]:
        lo,stop,asof = [date.fromisoformat(w[k]) for k in ("start","stop","asof")]
        check(lo.weekday()==0 and stop==lo+7*DAY and 1<=(asof-stop).days<=7,"Weekly clock")
        files = []
        for i in range(7):
            day = lo+i*DAY
            f = Path(f"partitions/views/{day:%Y%m%d}.parquet")
            check(f.resolve()==Path.cwd()/f,"Archive path")
            with f.open("rb") as stream:
                check(hashlib.file_digest(stream,"sha256").hexdigest()==payload["views"][f.stem]["sha256"],"Partition drift")
            files.append(str(f))
        c.execute(f"create or replace view web as from read_parquet({files!r})")
        args = dict(start=lo,stop=stop,asof=datetime.combine(asof,time()))
        tools,proof = evaluate(c,payload["sql"],args,payload["detail"])
        out = dict(span=w,tools=tools,proof=proof,config=cfg,duckdb=duckdb.__version__)
        if payload["reference"]:
            ref = reference(c,files,args["asof"])
            check(ref["rank"]==tools[RANK]["rows"] and ref["hours"]==tools[HOURS]["rows"],"Reference differs")
            out["reference"] = ref
        print(json.dumps(out,default=lambda x:x.isoformat()),flush=True)
    c.close()


if __name__=="__main__":
    sys.path.insert(0,"runtime/python313")
    execute(PAYLOAD)
