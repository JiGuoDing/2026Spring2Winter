"""Validate worker blocks, including the actual ordered inputs of step two."""
import gzip
import json
from chain.generate import OUT as PREV
from hashlib import sha256
from collections import Counter
from scale.generate import OUT, HERE, HISTORY, CAT, BRANCHES, data, digest, lines, load_lines, save, frozen, canon, live
from scale import execute
from scale.check import verify_detail
from live import replay as base
from unified.replay import require

TARGET=OUT/"dual"
def files():
    src=execute.files()
    for k in ("chain/check.py","scale/check.py","scale/replay.py"):
        src[k]=digest(HISTORY/k)
    return src

def comparable(t):
    return dict(t,steps=[{k:v for k,v in s.items() if k not in ("origin_tenant","sql_ms","elapsed_with_reference_ms")}
                         for s in t["steps"]])

def validate(r,t,objects):
    require(r["id"]==t["id"] and r["at"]==t["at"],"wrong request")
    steps=t["steps"]
    first=steps[0]
    path=r["steps"]
    branched=r["intent"] in BRANCHES
    if branched:
        require(first["tool"]==path[0],"wrong ranking")
        base.verify(r,path[0],first,objects,True)
        status=first["status"]
        require(len(steps)==1+int(status=="ok"),"must stop on empty or denied")
        if len(steps)==2:
            require(steps[1]["host"]==first["host"] and steps[1]["tool"]==path[1],"wrong consumer")
            verify_detail(r,first,steps[1])
        expected=(status,dict(follow_up={"ok":"executed","empty":"empty_rank","denied":"denied"}[status]))
    else:
        planned=path[:1] if first["status"]=="denied" else path
        for name,s in zip(planned,steps,strict=True):
            base.verify(r,name,s,objects,True)
        expected=base.assemble(r,steps)
    require(expected==(t["status"],t["derived"]),"derived output")

def stream(path):
    with gzip.open(path,"rb") as f:
        for line in f:
            yield json.loads(line)

def fingerprint(a):
    return sha256(canon(a).encode()).digest()

def summarize(rows,trace):
    statuses,tools,hosts,dependent=Counter(),Counter(),Counter(),Counter()
    objects=base.scopes(OUT)
    order=sha256()
    multi=nulls=prior=0
    old_path=PREV/"dual/trace.jsonl.gz"
    old_meta=data(PREV/"dual/summary.json")
    require(digest(old_path)==old_meta["trace_sha256"] and
            digest(PREV/"manifest.json")==old_meta["manifest_sha256"],"prior trace")
    previous={t["id"]:fingerprint(comparable(t)) for t in stream(old_path)}
    require(len(previous)==old_meta["verified"],"incomplete previous trace")
    for r,t in zip(rows,trace,strict=True):
        validate(r,t,objects)
        a=comparable(t)
        if r["id"] in previous:
            require(fingerprint(a)==previous[r["id"]],"prior output changed "+r["id"])
            prior+=1
        order.update((canon(a)+"\n").encode())
        statuses[t["status"]]+=1
        if r["intent"] in BRANCHES:
            dependent[t["derived"]["follow_up"]]+=1
        multi+=len(t["steps"])>1
        nulls+=any(s.get("null_cells",0)>0 for s in t["steps"])
        for s in t["steps"]:
            if s["sql_calls"]:
                tools[s["tool"]]+=1
                hosts[s["host"]]+=1
    require(prior==len(previous),"missing previous observations")
    require(set(tools)==set(CAT)|{path[1] for path in BRANCHES.values()},"tool coverage")
    return dict(requests=len(rows),verified=sum(statuses.values()),status=statuses,sql_calls=sum(tools.values()),
                calls_by_host=hosts,calls_by_script=tools,multi_step_executed=multi,dependent=dependent,
                requests_with_null_cells=nulls,old_results_reproduced=prior,old_trace_sha256=digest(old_path),
                no_application_cache=True,distributed=True,ordered_result_sha256=order.hexdigest())

def consolidate(wait=0):
    import time
    end=time.monotonic()+wait
    rows=frozen()
    directory=execute.folder()
    m=data(directory/"metadata.json")
    require(m["code"]==execute.files() and m["manifest"]==digest(OUT/"manifest.json"),"executor drift")
    blocks=[]
    def chunks():
        for i in range(0,len(rows),execute.BLOCK):
            ticket=directory/(str(i)+".json")
            while not ticket.exists() and time.monotonic()<end:
                time.sleep(1)
            report=data(ticket)
            path=directory/(str(i)+".jsonl.gz")
            require(report==dict(start=i,count=min(len(rows)-i,execute.BLOCK),sha256=digest(path)),"block evidence")
            blocks.append(report)
            chunk=load_lines(path)
            require(report["count"]==len(chunk),"incomplete block")
            yield from chunk
    code=files()
    summary=summarize(rows,chunks())
    TARGET.mkdir(exist_ok=True)
    # Concatenate verified members in arrival order, independently of worker timing.
    parts=[]
    for report in blocks:
        payload=(directory/(str(report["start"])+".jsonl.gz")).read_bytes()
        require(sha256(payload).hexdigest()==report["sha256"],"changed result block")
        parts.append(payload)
    from unified.generate import pin
    require(code==files(),"validation code changed")
    pin(TARGET/"trace.jsonl.gz",b"".join(parts))
    save(TARGET/"environment.json",m["environment"])
    summary.update(code=files(),manifest_sha256=m["manifest"],blocks=blocks,
          environment_sha256=digest(TARGET/"environment.json"),trace_sha256=digest(TARGET/"trace.jsonl.gz"))
    save(TARGET/"summary.json",summary)
    return summary

def audit():
    info=data(TARGET/"summary.json")
    require(info["code"]==files() and info["manifest_sha256"]==digest(OUT/"manifest.json") and
            info["environment_sha256"]==digest(TARGET/"environment.json") and
            info["trace_sha256"]==digest(TARGET/"trace.jsonl.gz"),"drift")
    for host in data(TARGET/"environment.json").values():
        require(all(digest(HISTORY/k)==v for k,v in host["files"].items()),"backend change")
    rows,trace=frozen(),stream(TARGET/"trace.jsonl.gz")
    require(all(info[k]==v for k,v in summarize(rows,trace).items()),"audit drift")
    return rows,stream(TARGET/"trace.jsonl.gz"),info

if __name__=="__main__":
    import sys
    report=audit()[2] if "--audit" in sys.argv else consolidate(1200 if "--follow" in sys.argv else 0)
    print({k:v for k,v in report.items() if k not in ("code","blocks","calls_by_script")})
