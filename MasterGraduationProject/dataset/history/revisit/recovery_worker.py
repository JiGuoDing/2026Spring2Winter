"""Compare a signed weekly cohort with hourly totals and the following week."""
from collections import defaultdict
from datetime import date,datetime,timedelta,time
from pathlib import Path
from time import perf_counter_ns
import hashlib
import json
import re
import socket
import sys

HOURS = "decline_hours"
NEXT = "decline_recovery"
DAY = timedelta(days=1)


def check(ok,why):
    if not ok:
        raise ValueError(why)


def reference(start,rank,raw,goals):
    series = defaultdict(lambda:[0]*24)
    totals = defaultdict(int)
    for page,d,channel,n,code in raw:
        if channel not in ("mobile-web","desktop"):
            continue
        i = (d-start).days
        check(0<=i<42 and n>=0,"Observation")
        totals[page,i]+=n
        matches = re.findall(r"([A-X])([0-9]+)",code)
        check(re.fullmatch(r"([A-X][0-9]+)+",code) and len(matches)==len(dict(matches))
              and sum(int(v) for _,v in matches)==n,"Invalid hourly counts")
        for k,v in matches:
            series[page,i][ord(k)-65]+=int(v)
    result = {k:[] for k in goals}
    for pos,(page,base,actual,gap,days) in enumerate(rank,1):
        check(all((page,i) in totals for i in range(35)),"Incomplete parent")
        prior,observed,following = [],[],[]
        changes = []
        blocks = []
        for j in range(7):
            left,right = sorted(range(j,28,7),key=lambda i:(totals[page,i],i))[1:3]
            prior.append(totals[page,left]+totals[page,right])
            observed.append(totals[page,j+28])
            following.append(totals.get((page,j+35)))
            diff = [a+b-2*c for a,b,c in zip(series[page,left],series[page,right],series[page,j+28])]
            check(sum(diff)==prior[-1]-2*observed[-1],"Daily sum")
            changes.extend(diff)
            blocks.extend((sum(diff[t:t+3]),(start+(j+28)*DAY).isoformat(),t) for t in range(22))
        check((sum(prior),sum(observed),sum(changes),sum(x>2*y for x,y in zip(prior,observed)))==
              (base,actual,gap,days),"Changed baseline or parent")
        if HOURS in goals:
            gross = sum(x for x in changes if x>0)
            gain = -sum(x for x in changes if x<0)
            lost,dt,hr = min(blocks,key=lambda x:(-x[0],x[1],x[2]))
            result[HOURS].append([pos,page,gross,gain,gross-gain,sum(x>0 for x in changes),dt,hr,lost])
        if NEXT in goals:
            count = 7-following.count(None)
            values = [None]*5
            if count==7:
                total = sum(following)
                values = [total,total-actual,base-2*total,sum(x>y for x,y in zip(following,observed)),
                          sum(2*x>=y for x,y in zip(following,prior))]
            result[NEXT].append([pos,page,count,base,actual,*values,following])
    return result


def calculate(c,w,rank,sql,audit):
    check(rank and len({r[0] for r in rank})==len(rank) and set(sql) and set(sql)<={NEXT,HOURS},"Inputs")
    start = date.fromisoformat(w["start"])
    tools = {}
    for goal,query in sql.items():
        horizon = 42 if goal==NEXT else 35
        at = date.fromisoformat(w["detail_asof" if goal==NEXT else "asof"])
        check(start.weekday()==0 and at>=start+(horizon+1)*DAY,"Future input")
        args = dict(ids=[r[0] for r in rank],start=start,asof=datetime.combine(at,time()))
        tic = perf_counter_ns()
        rows = c.execute(query,args).fetchall()
        ns = perf_counter_ns()-tic
        wire = [[x.isoformat() if isinstance(x,date) else x for x in row] for row in rows]
        check(len(wire)==len(rank),"Parent mismatch")
        tools[goal] = dict(rows=wire,ns=ns)
    if audit:
        end = start+(42 if NEXT in sql else 35)*DAY
        at = w["detail_asof" if NEXT in sql else "asof"]
        raw = c.execute("""SELECT page_id,day_utc,client,visits,hour_code
                        FROM web WHERE page_id=ANY(?) AND day_utc>=? AND day_utc<? AND ready<=?""",
                        [[r[0] for r in rank],start,end,datetime.fromisoformat(at)]).fetchall()
        refs = reference(start,rank,raw,sql)
        for k,rows in refs.items():
            check(tools[k]["rows"]==rows,"Different independent result "+k)
            tools[k]["reference"] = rows
    return tools


def execute(p):
    import duckdb
    check(socket.gethostname()=="gpu04" and str(Path.cwd())==p["root"],"Host mismatch")
    cfg = dict(threads=3,memory_limit="12GB",temp_directory="",max_temp_directory_size="0B",
               preserve_insertion_order=False)
    c = duckdb.connect(config=cfg)
    seen = set()
    for w,rank,goals in p["windows"]:
        start = date.fromisoformat(w["start"])
        files = []
        for i in range(42 if NEXT in goals else 35):
            f = Path(f"partitions/views/{start+i*DAY:%Y%m%d}.parquet")
            check(f.resolve()==Path.cwd()/f,"Archive path")
            if f not in seen:
                with f.open("rb") as h:
                    check(hashlib.file_digest(h,"sha256").hexdigest()==p["views"][f.stem],"File drift")
                seen.add(f)
            files.append(str(f))
        c.execute(f"create or replace view web as from read_parquet({files!r})")
        tools = calculate(c,w,rank,{g:p["sql"][g] for g in goals},p["audit"])
        print(json.dumps(dict(span=w,tools=tools,days=[Path(f).stem for f in files],
                              duckdb=duckdb.__version__,config=cfg)),flush=True)
    c.close()


if __name__=="__main__":
    sys.path.insert(0,"runtime/python313")
    execute(PAYLOAD)
