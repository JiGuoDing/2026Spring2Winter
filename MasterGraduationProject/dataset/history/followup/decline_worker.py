"""Read the original calendar and never impute missing channel-days."""
from collections import defaultdict
from datetime import date,datetime,time,timedelta
from pathlib import Path
from time import perf_counter_ns
import hashlib
import json
import socket
import sys

CHANNEL = "decline_channel_change"
FORTNIGHT = "decline_fortnight"
WEB = ("desktop","mobile-web")
DAY = timedelta(days=1)
DAYS = {CHANNEL:42,FORTNIGHT:49}
COLUMNS = {
    CHANNEL:"pos page_id channel history_days first_days next_days twice_base original following change twice_remaining".split(),
    FORTNIGHT:("pos page_id twice_base original week1_days week2_days week1 week2 twice_gap1 twice_gap2 "
               "twice_gap_21d at_base_days ending_run daily twice_daily_base").split()}
CONFIG = dict(threads=3,memory_limit="12GB",temp_directory="",max_temp_directory_size="0B",
              preserve_insertion_order=False)


def check(ok,msg):
    if not ok:
        raise ValueError(msg)


def whole(v):
    return None if None in v else sum(v)


def gap(b,v):
    return None if b is None or v is None else b-2*v


def reference(goal,rank,raw,start):
    channels = defaultdict(int)
    total = defaultdict(int)
    for page,day,k,n in raw:
        if k not in WEB:
            continue
        d = (day-start).days
        check(0<=d<DAYS[goal] and n>=0,"Calendar or count")
        channels[page,d,k]+=n
        total[page,d]+=n
    rows = []
    for pos,(page,b,a,loss,down) in enumerate(rank,1):
        check(all((page,i) in total for i in range(35)),"Insufficient original observations")
        pairs = [sorted(range(j,28,7),key=lambda i:(total[page,i],i))[1:3] for j in range(7)]
        bases = [sum(total[page,i] for i in p) for p in pairs]
        original = [total[page,i] for i in range(28,35)]
        check((sum(bases),sum(original),sum(x>2*y for x,y in zip(bases,original)))==(b,a,down)
              and b-2*a==loss,"Original baseline changed")
        if goal==CHANNEL:
            for k in WEB:
                hist = [channels.get((page,i,k)) for p in pairs for i in p]
                first = [channels.get((page,i,k)) for i in range(28,35)]
                second = [channels.get((page,i,k)) for i in range(35,42)]
                base,old,new = map(whole,(hist,first,second))
                change = None if old is None or new is None else new-old
                rows.append([pos,page,k,14-hist.count(None),7-first.count(None),7-second.count(None),
                             base,old,new,change,gap(base,new)])
        else:
            obs = [total.get((page,i)) for i in range(35,49)]
            first,second = obs[:7],obs[7:]
            u,v = whole(first),whole(second)
            cum = count = tail = None
            if None not in obs:
                cum = 3*b-2*(a+u+v)
                passed = [2*x>=y for x,y in zip(obs,bases*2)]
                count,tail = sum(passed),0
                for yes in reversed(passed):
                    if not yes:
                        break
                    tail+=1
            rows.append([pos,page,b,a,7-first.count(None),7-second.count(None),u,v,gap(b,u),gap(b,v),
                         cum,count,tail,obs,bases])
    return rows


def calculate(c,w,goal,rank,query,audit):
    start = date.fromisoformat(w["start"])
    at = date.fromisoformat(w["due"])
    ids = [r[0] for r in rank]
    check(start.weekday()==0 and at==start+(DAYS[goal]+1)*DAY and ids and len(ids)==len(set(ids))
          and min(ids)>0,"Date or IDs")
    args = dict(start=start,asof=datetime.combine(at,time()),ids=ids)
    tic = perf_counter_ns()
    cur = c.execute(query,args)
    rows = cur.fetchall()
    ns = perf_counter_ns()-tic
    check([x[0] for x in cur.description]==COLUMNS[goal] and len(rows)==len(ids)*(2 if goal==CHANNEL else 1),
          "Columns or rows")
    result = dict(rows=[list(r) for r in rows],ns=ns)
    if audit:
        raw = c.execute("""SELECT page_id,day_utc,client,visits FROM web
                           WHERE page_id=ANY(?) AND day_utc>=? AND day_utc<? AND ready<=?""",
                        [ids,start,start+DAYS[goal]*DAY,args["asof"]]).fetchall()
        ref = reference(goal,rank,raw,start)
        check(result["rows"]==ref,"Independent verification")
        result["reference"] = ref
    return result


def execute(p):
    import duckdb
    check(socket.gethostname()=="gpu04" and Path.cwd()==Path(p["root"]),"Host")
    c = duckdb.connect(config=CONFIG)
    seen = set()
    for w,goal,rank in p["jobs"]:
        start = date.fromisoformat(w["start"])
        paths = []
        for i in range(DAYS[goal]):
            f = Path(f"partitions/views/{start+i*DAY:%Y%m%d}.parquet")
            check(f.resolve()==Path.cwd()/f,"File path")
            if f not in seen:
                with f.open("rb") as stream:
                    check(hashlib.file_digest(stream,"sha256").hexdigest()==p["views"][f.stem],"Partition")
                seen.add(f)
            paths.append(str(f))
        c.execute(f"CREATE OR REPLACE VIEW web AS FROM read_parquet({paths!r})")
        result = calculate(c,w,goal,rank,p["sql"][goal],p["audit"])
        print(json.dumps(dict(span=w,tools={goal:result},days=[Path(f).stem for f in paths],
                              duckdb=duckdb.__version__,config=CONFIG)),flush=True)
    c.close()


if __name__=="__main__":
    sys.path.insert(0,"runtime/python313")
    execute(PAYLOAD)
