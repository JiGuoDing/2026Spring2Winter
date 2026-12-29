"""Use the frozen lookup and execution semantics, with an explicit replacement policy."""
from time import process_time_ns
if __name__ != "__main__":
    from cachebench.core import (LIMIT, Pool, assemble, check, groupby, pack, payload,
                                 perf_counter_ns, sha256, tool_args, view)
    from policies.pool import Priority


def measure(rows,backend,label,cal,limit=LIMIT):
    """Publication is deferred until all requests with this timestamp have looked up."""
    cycle,policy,arm=label.split("_")
    check(arm in ("final","joint") and policy in ("lru","gdsf","avoided"),"arm")
    answers=Pool(limit) if policy=="lru" else Priority(limit,policy,cal)
    tools=answers
    cpu=process_time_ns()
    start=perf_counter_ns()
    evidence=[]
    last=""
    for at,bucket in groupby(rows,key=lambda r:r["at"]):
        check(last<at and (not last or last[:10]==at[:10]),"timestamps")
        last=at
        pending=[]
        for r in bucket:
            begin=perf_counter_ns()
            early=None
            hits=[]
            elapsed=[]
            raw_ms=[]
            arrival=r["mode"]=="arrival"
            allowed,version=backend.state(r)
            if not allowed:
                answer=payload("denied",{"follow_up":"denied"} if r["chain"] else {},[])
                encoded=pack(answer)
            else:
                if arrival:
                    answers.advance(version)
                context=[r["tenant"],r["scope"],r["object"],r["mode"],version]
                key=pack(["answer",context,r["intent"],r["params"],r["steps"]])
                answer,early=answers.get(key)
                if answer is None:
                    steps=[]
                    path=[]
                    for i,name in enumerate(r["steps"]):
                        if i and r["chain"] and not steps[0]["rows"]: break
                        args=tool_args(r,i,steps)
                        skey=pack(["tool",context,name,args]) if arm!="final" else None
                        if policy!='lru': path.append((name,skey))
                        obj,source=tools.get(skey) if skey else (None,None)
                        if obj is None:
                            clock=perf_counter_ns()
                            result=backend.call(r,i,args,steps)
                            elapsed.append(perf_counter_ns()-clock)
                            check(result["verified"] and result["sql_calls"]==1 and result["status"] in ("ok","empty"),"uncertified")
                            raw_ms.append(result["sql_ms"])
                            obj=view(dict(result,tool=name))
                            if skey:
                                pending.append((tools,skey,pack(obj),r["id"],arrival,name))
                        else:
                            elapsed.append(0)
                            raw_ms.append(None)
                        check(obj["tool"]==name and (not steps or steps[0]["snapshot"]==obj["snapshot"]),"mixed result")
                        hits.append(source)
                        steps.append(obj)
                    answer=assemble(r,steps)
                    encoded=pack(answer)
                    pending.append((answers,key,encoded,r["id"],arrival,tuple(path)))
                else:
                    encoded=pack(answer)
            evidence.append(dict(id=r["id"],sha=sha256(encoded).hexdigest(),final=early,tools=hits,
                                 ns=elapsed,sql=raw_ms,total_ns=perf_counter_ns()-begin))
        for pool,k,blob,source,arrival,path in pending:
            if policy=="lru": pool.put(k,blob,source,arrival)
            else: pool.put(k,blob,source,arrival,path)
    return dict(arm=label,cpu_ns=process_time_ns()-cpu,limit=limit,elapsed_ns=perf_counter_ns()-start,events=evidence,
                pools=[dict(peak=answers.peak,end=answers.size,**answers.stats)])
