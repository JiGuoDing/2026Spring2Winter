"""Build deterministic results, in disjoint blocks, from the frozen request order."""
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import time
import traceback
from pathlib import Path
from queue import Queue,Empty
from scale.generate import OUT,HISTORY,HERE,data,save,lines,digest,canon,frozen,live,BRANCHES
from scale.remote import Pair
from live import replay
from unified.replay import require

BLOCK=128
def files():
    from chain import execute as ancestor
    sources=ancestor.files()
    paths=[HERE/(k+".py") for k in ("execute","remote","worker","wiki","roster","finance","generate","language")]
    paths.extend(sorted((HERE/"sql").glob("*.sql")))
    sources.update({p.relative_to(HISTORY).as_posix():digest(p) for p in paths})
    return sources

def folder():
    key=sha256(canon([files(),digest(OUT/"manifest.json")]).encode()).hexdigest()
    return HISTORY/"private"/"scale_review"/key

def build_steps(r):
    source=r["steps"][0]
    if r["intent"] in BRANCHES:
        return [(source,dict(live.params_for(r,source),_after_ranking=r["steps"][1]))]
    names=[source] if replay.expected(r,source)[1] is None else r["steps"]
    return [(name,live.params_for(r,name)) for name in names]

def run_block(pair,requests,objects):
    plans=[build_steps(r) for r in requests]
    calls=[(t,p,r["at"],r["tenant"],r["object"]) for r,plan in zip(requests,plans,strict=True) for t,p in plan]
    replies=pair.batch(calls)
    require(len(replies)==len(calls),"lost call")
    it=iter(replies)
    for r,plan in zip(requests,plans,strict=True):
        steps=[]
        for tool,_ in plan:
            s=dict(next(it),tool=tool)
            extra=s.pop("detail",None)
            replay.verify(r,tool,s,objects,True)
            steps.append(s)
            if r["intent"] in BRANCHES:
                require((extra is not None)==bool(s["rows"]),"wrong branch "+r["id"])
                if extra is not None:
                    require(extra["verified"] and s["snapshot"]==extra["snapshot"] and extra["sql_calls"]==1,"dependency")
                    steps.append(dict(extra,tool=r["steps"][1],host=s["host"]))
            else:
                require(extra is None,"unexpected branch")
        if r["intent"] in BRANCHES:
            status=steps[0]["status"]
            derived=dict(follow_up={"ok":"executed","denied":"denied","empty":"empty_rank"}[status])
        else:
            status,derived=replay.assemble(r,steps)
        yield dict(id=r["id"],at=r["at"],steps=steps,status=status,derived=derived)

def run(parallel=8):
    start=time.monotonic()
    rows=frozen()
    objects=replay.scopes(OUT)
    directory=folder()
    directory.mkdir(parents=True,exist_ok=True)
    queue=Queue()
    for i in range(0,len(rows),BLOCK):
        path=directory/(str(i)+".jsonl.gz")
        if path.exists():
            require(data(directory/(str(i)+".json"))["sha256"]==digest(path),"unsigned checkpoint")
        else:
            queue.put(i)
    def worker(n):
        with Pair() as pair:
            metadata=dict(environment=pair.manifest,code=files(),manifest=digest(OUT/"manifest.json"))
            require(folder()==directory,"changed deployment")
            name=directory/"metadata.json"
            if n==0: save(name,metadata)
            require(data(name)==metadata,"mismatched workers")
            while True:
                try: i=queue.get_nowait()
                except Empty: return
                try:
                    batch=rows[i:i+BLOCK]
                    result=list(run_block(pair,batch,objects))
                    path=directory/(str(i)+".jsonl.gz")
                    lines(path,result)
                    save(directory/(str(i)+".json"),dict(start=i,count=len(batch),sha256=digest(path)))
                    print(n,i,len(batch),queue.qsize(),round(time.monotonic()-start,2),flush=True)
                except BaseException:
                    print("failed block",i,flush=True)
                    traceback.print_exc()
                    raise
    if queue.empty():
        print("All blocks already available")
        return
    # Load the first deployment before a second worker can request any files.
    with ThreadPoolExecutor(max_workers=parallel) as pool:
        first=pool.submit(worker,0)
        while not (directory/"metadata.json").exists() and not first.done():
            time.sleep(.5)
        if first.done(): first.result()
        work=[first]+[pool.submit(worker,i) for i in range(1,parallel)]
        for f in work: f.result()
    require(folder()==directory,"source drift")
    print("finished",len(rows),round(time.monotonic()-start,2),flush=True)

if __name__=="__main__": run()
