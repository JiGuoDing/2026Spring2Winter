"""Repeat the same workload, workers and daily resource budgets, reversing both arms."""
import gzip,time
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor,as_completed
from hashlib import sha256
from unified.generate import pin
from unified.remote import _send,_receive,_close
from cachebench.core import check,pack,LIMIT
from cachebench.dispatch import OUT,SOURCE,HISTORY,digest,data,folder,program,read,launch,name,evidence,plans
from cachebench.shadow import decisions

DIRECTORY=HISTORY/"results/cache_order_feb_v5"

def signature():
    prior=data(OUT/"summary.json")
    check(prior["build"]==evidence(),"changed deployment")
    check(len(prior["blocks"])==112 and all(digest(OUT/k)==v for k,v in prior["blocks"].items()),"prior results")
    return dict(prior=digest(OUT/"summary.json"),build=prior["build"],client=digest(Path(__file__)),
                order="joint first on odd UTC days, final first on even UTC days")
def run():
    clock=time.monotonic()
    stamp=signature()
    dest=DIRECTORY
    dest.mkdir(parents=True,exist_ok=True)
    primary=folder()
    code=program()
    env=data(SOURCE/"dual/environment.json")
    batches=plans()
    def worker(host,tasks):
        stream,hello=launch(host,env[host],code)
        try:
            print("ready",host,hello["pid"],round(time.monotonic()-clock,1),flush=True)
            for day,arms in tasks:
                rows=batches[host,day]
                _send(stream,dict(rows=rows,day=day,arms=arms))
                for arm in arms:
                    obj=_receive(stream,host)
                    check((obj["host"],obj["day"],obj["arm"],obj["limit"])==(host,day,arm,LIMIT),"run")
                    check([e["id"] for e in obj["events"]]==[r["id"] for r in rows],"order")
                    obj.update(input_sha256=sha256(pack(rows)).hexdigest(),build=stamp,hello=hello)
                    original=read(primary/name(host,day,arm))
                    check(decisions(original)==decisions(obj) and original["pools"]==obj["pools"],"changed replay")
                    pin(dest/name(host,day,arm),gzip.compress(pack(obj),compresslevel=4,mtime=0))
                    print(host,day,arm,len(rows),round(obj["elapsed_ns"]/1e9,2),round(time.monotonic()-clock,2),flush=True)
        finally: _close(stream)
    jobs=[]
    for host,count in [("gpu04",14),("gpu05",5)]:
        todo=[]
        for h,day in sorted(batches):
            if h!=host: continue
            order=["joint","final"] if int(day[-2:])%2 else ["final","joint"]
            remaining=[arm for arm in order if not (dest/name(host,day,arm)).exists()]
            if remaining:
                check(remaining==order,"incomplete pair requires new attempt in a fresh directory")
                todo.append((day,remaining))
        for j in range(min(count,len(todo))): jobs.append((host,todo[j::count]))
    jobs.sort(key=lambda pair: pair[1][0][0])
    print("build",dest,"workers",len(jobs),flush=True)
    with ThreadPoolExecutor(max_workers=max(len(jobs),1)) as pool:
        tasks=[]
        for h,dates in jobs:
            tasks.append(pool.submit(worker,h,dates))
            time.sleep(.45)
            for t in tasks:
                if t.done(): t.result()
        for t in as_completed(tasks): t.result()
    check(stamp==signature(),"changed")
    print("complete",round(time.monotonic()-clock,1),flush=True)

if __name__=="__main__": run()
