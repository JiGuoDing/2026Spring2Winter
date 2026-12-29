"""Real SQL execution, a common unmeasured warm-up, then opposite orders."""
import gzip,time
from hashlib import sha256
from concurrent.futures import ThreadPoolExecutor,as_completed
from pathlib import Path
from unified.generate import pin
from unified.remote import _send,_receive,_close
from cachebench.dispatch import (HERE as ORIGINAL, SOURCE, LIMIT, check, pack, digest, data,
                                 launch, name, plans, evidence as upstream)
from policies.calibrate import HISTORY, HERE, PRIOR, estimates
from policies.dispatch import order, program as baseline
from policies.plan_check import TARGET, EDIT
from unified.generate import save
from collections import defaultdict

OUT=HISTORY/"results/policy_revised_v5"
CAL=OUT/"calibration.json"


def build():
    # Same logger and same miss sample as the original calibration. Replace the
    # SQL component only, using the verified equivalent execution for that ID.
    cases={e["id"]:e["sql_ns"] for e in data(TARGET)["cases"]}
    files={Path(k).name:(PRIOR/k,sha) for k,sha in data(PRIOR/"summary.json")["blocks"].items()}
    from cachebench.dispatch import read
    samples=defaultdict(lambda:defaultdict(list))
    daily={}
    replaced=set()
    for (host,day),rows in sorted(plans().items()):
        values=samples[host]
        daily[host+"_"+day]=dict(**estimates([x for v in values.values() for x in v]),
                                 by_tool={t:estimates(v) for t,v in values.items()})
        p,h=files[name(host,day,"final")]
        check(digest(p)==h,"logger drift")
        for r,e in zip(rows,read(p)["events"],strict=True):
            check(r["id"]==e["id"] and all(t>0 for t in e["ns"]),"logger")
            for i,ns in enumerate(e["ns"]):
                t=r["steps"][i]
                if t==EDIT:
                    ns-=round(e["sql"][i]*1e6)
                    check(ns>=0,"SQL outside backend")
                    ns+=cases[r["id"]]
                    replaced.add(r["id"])
                values[t].append(ns/1e6)
    check(len(replaced)==265 and len(cases)==319,"changed sample")
    return dict(code=digest(Path(__file__)),source=digest(PRIOR/"summary.json"),join_sha256=digest(TARGET),
                definition="Earlier days' final-only LRU service minus old SQL plus measured equivalent SQL, ms",
                logger_replacements=len(replaced),daily=daily)


def program():
    program=baseline()
    needle=b"        provider=Provider(backend,wiki)"
    b=data(TARGET)
    check(needle in program and b["build"]["code"]==digest(HERE/"plan_check.py"),"join check")
    check(b["revised"]==b["original"].replace("AND d-1 >=", "AND a.day_utc >=").replace(
          "AND d+1 <", "AND b.day_utc <"),"unverified replacement")
    change=f'''
        if wiki:
            tool={EDIT!r}
            updated={b["revised"]!r}
            updated_hash=sha256(updated.encode()).hexdigest()
            for engine in (backend.base,backend.extra,backend.universe,backend.cohort):
                require(engine.queries[tool]=={b["original"]!r},"original drift")
                engine.queries[tool]=updated
                engine.sql_hashes[tool]=updated_hash
            backend.sql_hashes[tool]=updated_hash
        provider=Provider(backend,wiki)'''
    program=program.replace(needle,change.encode())
    mark=b'                            elapsed.append(perf_counter_ns()-clock)'
    check(program.count(mark)==2,"dispatch shape")
    audit=(f'\n                            if name=={EDIT!r}: check(result["sql_sha256"]=='
           f'{sha256(b["revised"].encode()).hexdigest()!r},"wrong SQL")').encode()
    program=program.replace(mark,mark+audit)
    import ast
    driver=next(n for n in ast.parse(program).body if isinstance(n,ast.FunctionDef) and n.name=="main")
    check(sum(isinstance(n,ast.Name) and n.id=="h" and isinstance(n.ctx,ast.Store)
              for n in ast.walk(driver))==1,"host identity reassigned")

    compile(program,"verified join variant","exec")
    return program


def evidence():
    return dict(upstream=upstream(),program=sha256(program()).hexdigest(),client=digest(Path(__file__)),
                join=digest(TARGET),calibration=digest(CAL),limit=LIMIT)


def folder():
    return OUT/sha256(pack(evidence())).hexdigest()[:20]


def run():
    clock=time.monotonic()
    OUT.mkdir(exist_ok=True)
    save(CAL,build())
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
