"""Validate worker blocks, including the actual ordered inputs of step two."""
from hashlib import sha256
from collections import Counter
from chain.generate import OUT, HERE, HISTORY, CAT, BRANCHES, data, digest, lines, load_lines, save, frozen, canon, live
from chain import execute
from chain.check import verify_detail
from live import replay as base
from unified.replay import require

TARGET=OUT/"dual"
def files():
    src=execute.files()
    for k in ("chain/check.py","chain/replay.py"):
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

def summarize(rows,trace):
    statuses,tools,hosts,dependent=Counter(),Counter(),Counter(),Counter()
    objects=base.scopes(OUT)
    order=sha256()
    multi=nulls=prior=0
    old_path=live.OUT/"dual/trace.jsonl.gz"
    old_meta=data(live.OUT/"dual/summary.json")
    require(digest(old_path)==old_meta["trace_sha256"] and
            digest(live.OUT/"manifest.json")==old_meta["manifest_sha256"],"prior trace")
    previous={t["id"]:t for t in load_lines(old_path)}
    for r,t in zip(rows,trace,strict=True):
        validate(r,t,objects)
        a=comparable(t)
        if r["id"] in previous:
            require(a==comparable(previous[r["id"]]),"prior output changed "+r["id"])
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
    return dict(requests=len(rows),verified=len(trace),status=statuses,sql_calls=sum(tools.values()),
                calls_by_host=hosts,calls_by_script=tools,multi_step_executed=multi,dependent=dependent,
                requests_with_null_cells=nulls,old_results_reproduced=prior,old_trace_sha256=digest(old_path),
                no_application_cache=True,distributed=True,ordered_result_sha256=order.hexdigest())

def consolidate():
    rows=frozen()
    directory=execute.folder()
    m=data(directory/"metadata.json")
    require(m["code"]==execute.files() and m["manifest"]==digest(OUT/"manifest.json"),"executor drift")
    trace=[]
    blocks=[]
    for i in range(0,len(rows),execute.BLOCK):
        report=data(directory/(str(i)+".json"))
        p=directory/(str(i)+".jsonl.gz")
        require(report==dict(start=i,count=min(len(rows)-i,execute.BLOCK),sha256=digest(p)),"block evidence")
        chunk=load_lines(p)
        require(report["count"]==len(chunk),"incomplete block")
        trace.extend(chunk)
        blocks.append(report)
    summary=summarize(rows,trace)
    TARGET.mkdir(exist_ok=True)
    lines(TARGET/"trace.jsonl.gz",trace)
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
    rows,trace=frozen(),load_lines(TARGET/"trace.jsonl.gz")
    require(all(info[k]==v for k,v in summarize(rows,trace).items()),"audit drift")
    return rows,trace,info

if __name__=="__main__":
    import sys
    report=audit()[2] if "--audit" in sys.argv else consolidate()
    print({k:v for k,v in report.items() if k not in ("code","blocks","calls_by_script")})
