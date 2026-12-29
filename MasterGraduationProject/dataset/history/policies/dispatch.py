"""Real SQL execution, a common unmeasured warm-up, then opposite orders."""
import gzip,time
from hashlib import sha256
from concurrent.futures import ThreadPoolExecutor,as_completed
from pathlib import Path
from unified.generate import pin
from unified.remote import _send,_receive,_close
from cachebench.dispatch import (HERE as ORIGINAL, SOURCE, LIMIT, check, pack, digest, data,
                                 launch, name, plans, evidence as upstream)
from policies.calibrate import OUT, HERE, CAL

def program():
    code=b"\n".join(p.read_bytes().replace(b"\r\n",b"\n") for p in
        [ORIGINAL/"core.py", HERE/"pool.py", HERE/"run.py", ORIGINAL/"node.py"])
    loop=b'            for arm in batch["arms"]:\n                evidence=run_day(batch["rows"],provider,arm)'
    check(code.count(loop)==1,"node interface")
    return code.replace(loop,b'''            # Warm backend only. Every measured arm starts with a new, empty pool.
            warm=run_day(batch["rows"],provider,"final")["elapsed_ns"]
            for slot,arm in enumerate(batch["arms"]):
                evidence=measure(batch["rows"],provider,arm,batch["cal"])
                evidence.update(slot=slot,warm_ns=warm)''')

def evidence():
    return dict(upstream=upstream(),program=sha256(program()).hexdigest(),client=digest(Path(__file__)),
                calibration=digest(CAL),limit=LIMIT)

def folder():
    return OUT/sha256(pack(evidence())).hexdigest()[:20]

def order(day):
    arms=["lru_final","gdsf_joint","avoided_final","lru_joint","gdsf_final","avoided_joint"]
    pivot=(int(day[-2:])-1)%len(arms)
    arms=arms[pivot:]+arms[:pivot]
    return ["r0_"+a for a in arms]+["r1_"+a for a in reversed(arms)]

def run():
    clock=time.monotonic()
    stamp=evidence()
    dest=folder()
    dest.mkdir(parents=True,exist_ok=True)
    code=program()
    env=data(SOURCE/"dual/environment.json")
    batches=plans()
    cal=data(CAL)["daily"]
    def worker(host,tasks):
        stream,hello=launch(host,env[host],code)
        try:
            print("ready",host,hello["pid"],round(time.monotonic()-clock,1),flush=True)
            for day,arms in tasks:
                rows=batches[host,day]
                _send(stream,dict(rows=rows,day=day,arms=arms,cal=cal[host+"_"+day]))
                for arm in arms:
                    obj=_receive(stream,host)
                    check((obj["host"],obj["day"],obj["arm"],obj["limit"])==(host,day,arm,LIMIT),"run")
                    check([e["id"] for e in obj["events"]]==[r["id"] for r in rows],"order")
                    obj.update(input_sha256=sha256(pack(rows)).hexdigest(),build=stamp,hello=hello)
                    pin(dest/name(host,day,arm),gzip.compress(pack(obj),compresslevel=4,mtime=0))
                    print(host,day,arm,len(rows),round(obj["elapsed_ns"]/1e9,2),round(time.monotonic()-clock,2),flush=True)
        finally: _close(stream)
    jobs=[]
    for host,count in [("gpu04",28),("gpu05",7)]:
        todo=[]
        for h,day in sorted(batches):
            if h!=host: continue
            arms=order(day)
            present=sum((dest/name(host,day,arm)).is_file() for arm in arms)
            check(present in (0,12),"partial day: preserve and rerun under a new build")
            if not present: todo.append((day,arms))
        for j in range(min(count,len(todo))): jobs.append((host,todo[j::count]))
    jobs.sort(key=lambda pair: pair[1][0][0])
    print("build",dest,"workers",len(jobs),flush=True)
    with ThreadPoolExecutor(max_workers=max(len(jobs),1)) as pool:
        tasks=[]
        for h,dates in jobs:
            tasks.append(pool.submit(worker,h,dates))
            time.sleep(.65)
            for t in tasks:
                if t.done(): t.result()
        for t in as_completed(tasks): t.result()
    check(stamp==evidence(),"changed")
    print("complete",round(time.monotonic()-clock,1),flush=True)

if __name__=="__main__": run()
