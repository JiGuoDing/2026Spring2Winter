"""Verify both measured arms against each request's independent no-cache delivery."""
from pathlib import Path
from collections import defaultdict,Counter
from hashlib import sha256
from cachebench.core import check,pack,LIMIT
from cachebench.dispatch import OUT,SOURCE,folder,name,read,evidence,data,digest
from cachebench.shadow import by_day,expected,decisions,stream
from unified.generate import save

def audit():
    stamp=evidence()
    dest=folder()
    shadow=data(OUT/"shadow.json")
    check(shadow["build"]==stamp and shadow["code"]==digest(Path(__file__).with_name("shadow.py")),"model drift")
    people={r["id"]:r["user"] for r in stream(SOURCE/"requests.jsonl.gz")}
    actions={r["id"]:r["action"] for r in stream(SOURCE/"bindings.jsonl.gz")}
    q=defaultdict(Counter)
    tools=defaultdict(Counter)
    sizes=defaultdict(Counter)
    hashes={}
    arms=["final","joint"]
    def verify_source(src,r):
        old=earlier[src]
        check(old["at"]<r["at"] and old["tenant"]==r["tenant"] and old["object"]==r["object"]
              and old["mode"]==r["mode"] and old["scope"]==r["scope"],"invalid previous context")
        return old
    for host,day,rs,group in by_day():
        earlier={}
        outputs={}
        d=rs[0]["scope"]
        week=str((int(day[-2:])-1)//7+1)
        for arm in arms:
            p=dest/name(host,day,arm)
            block=read(p)
            hashes[p.relative_to(OUT).as_posix()]=digest(p)
            check(block["input_sha256"]==sha256(pack(rs)).hexdigest() and block["build"]==stamp,"plan drift")
            check((block["arm"],block["day"],block["host"],block["limit"])==(arm,day,host,LIMIT),"dispatch")
            shadow_check=shadow["checks"][host+"_"+day+"_"+arm]
            check(shadow_check==dict(decisions=decisions(block),pools=block["pools"]),"decisions "+p.name)
            outputs[arm]=block["events"]
            pool,=block["pools"]
            check(pool["peak"]<=LIMIT,"budget")
            for label in ["all",d,"date/"+day,"week/"+week,"first_"+("final" if int(day[-2:])%2 else "joint")]:
                q[label][arm+"_batch_ns"]+=block["elapsed_ns"]
            for k,v in pool.items():
                if k=="peak": sizes[arm][k]=max(v,sizes[arm][k])
                else: sizes[arm][k]+=v
        for r,a,b in zip(rs,outputs["final"],outputs["joint"],strict=True):
            uid=r["id"]
            tr=group[uid]
            check(tr["at"]==r["at"] and a["id"]==b["id"]==uid,"order")
            check(expected(tr)==a["sha"]==b["sha"],"output mismatch "+uid)
            base=[s for s in tr["steps"] if s["sql_calls"]]
            n=len(base)
            status=tr["status"]
            part=Counter(requests=1,baseline_sql=n)
            part[status]+=1
            final_count=joint_count=0
            for arm,e in zip(arms,[a,b],strict=True):
                src=e["final"]
                if src is not None:
                    check(n>0 and expected(group[src])==e["sha"],"answer contents")
                    old=verify_source(src,r)
                    check((old["intent"],old["params"],old["steps"])==(r["intent"],r["params"],r["steps"]),"different answer")
                check(len(e["ns"])==len(e["tools"])==len(e["sql"])==(0 if src else n),"plan length")
                paid=e["tools"].count(None)
                if arm=="final": final_count=paid
                else: joint_count=paid
                part[arm+"_whole"]+=int(bool(src))
                part[arm+"_sql"]+=paid
                part[arm+"_zero_sql"]+=int(n>0 and not paid)
                part[arm+"_backend_ns"]+=sum(e["ns"])
                part[arm+"_sql_ms"]+=sum(v or 0.0 for v in e["sql"])
                for i,s in enumerate(base):
                    tool=s["tool"]
                    counts=tools[tool]
                    if src: continue
                    prev=e["tools"][i]
                    if prev:
                        check(arm=="joint" and e["ns"][i]==0 and e["sql"][i] is None,"hit cost")
                        old=verify_source(prev,r)
                        same=[t for t in group[prev]["steps"] if t["tool"]==tool]
                        check(len(same)==1,"lost source")
                        prior=same[0]
                        def bindings(obj):
                            return {k:v for k,v in obj["bindings"].items() if k not in ("tenant","clock")}
                        check(pack(bindings(prior))==pack(bindings(s)),"input drift")
                        for k in ("snapshot","columns","rows","sql_sha256","status"):
                            check(pack(prior[k])==pack(s[k]),"stale "+k)
                        part["tool_hits"]+=1
                        counts["tool_hits"]+=1
                        if not s["rows"]: part["empty_step_hits"]+=1
                        if old["intent"]!=r["intent"]:
                            part["different_intent_hits"]+=1
                            counts["different_intent_hits"]+=1
                            if people[uid]!=people[prev]:
                                part["other_user_different_intent"]+=1
                                if actions[uid]==actions[prev]=="independent":
                                    part["both_independent"]+=1
                    else:
                        check(e["ns"][i]>0,"missing invocation")
                        counts[arm]+=1
                        counts[arm+"_backend_ns"]+=e["ns"][i]
                        if e["sql"][i] is None: part[arm+"_untimed"]+=1
                        if s["sql_ms"] is not None:
                            part[arm+"_fixed_weight_ms"]+=s["sql_ms"]
                            counts[arm+"_fixed_weight_ms"]+=s["sql_ms"]
            part["net"]=final_count-joint_count
            part["more_work"]+=int(part["net"]<0)
            part["less_work"]+=int(part["net"]>0)
            part["extra_sql"]+=max(0,-part["net"])
            part["saved_sql"]+=max(0,part["net"])
            if a["final"] and not b["final"]:
                part["lost_whole"]+=1
                part["lost_sql"]+=n
            if b["final"] and not a["final"]:
                part["new_whole"]+=1
                part["new_sql"]+=n
            if any(b["tools"]):
                part["tool_requests"]+=1
                if not joint_count: part["zero_from_tools"]+=1
            check(part["net"]==part["tool_hits"]+part["new_sql"]-part["lost_sql"],"double count")
            for key in ["all",d,"date/"+day,"week/"+week,"action/"+actions[uid],"tenant/"+r["tenant"],
                        "first_"+("final" if int(day[-2:])%2 else "joint"),"mode/"+r["mode"],
                        "path/"+("dependent" if r["chain"] else "composed" if len(r["steps"])>1 else "single")]:
                q[key].update(part)
            earlier[uid]=r
    c=q["all"]
    check(c["requests"]==50101 and c["baseline_sql"]==57477 and len(hashes)==112,"lost request")
    for arm in arms: check(c[arm+"_sql"]==shadow["totals"]["1024_"+arm]["sql"],"count")
    check(c["net"]==sum(t["final"]-t["joint"] for t in tools.values()),"tool totals")
    result=dict(build=stamp,review=digest(Path(__file__)),distribution=digest(SOURCE/"distribution.json"),
        shadow_sha256=digest(OUT/"shadow.json"),blocks=hashes,counters=dict(q),by_tool=dict(tools),pools=dict(sizes),
        rules="Two real arms, per-domain shared LRU of 1 MiB; fixed signed inputs, cold at UTC midnight. Logical time. Counters exclude permission denials from hits. Timings include checks in backend_ns and batch_ns. SQL-only measurements omit untimed statements.",
        reference_sha256=data(SOURCE/"dual/summary.json")["trace_sha256"],verified_outputs=2*c["requests"])
    save(OUT/"summary.json",result)
    return result

if __name__=="__main__": print(audit()["counters"]["all"])
