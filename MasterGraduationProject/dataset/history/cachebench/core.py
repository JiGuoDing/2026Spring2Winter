"""Per-domain cache. The complete ordered inputs arrive one UTC day at a time."""
import json
from hashlib import sha256
from itertools import groupby
from collections import OrderedDict,Counter
from datetime import datetime,date
from time import perf_counter_ns

LIMIT=1<<20
def check(test,what):
    if not test: raise ValueError(what)

def wire(v):
    if isinstance(v,datetime): return v.isoformat()+"Z"
    if isinstance(v,date): return v.isoformat()
    raise TypeError(type(v))

def pack(x):
    return json.dumps(x,ensure_ascii=False,sort_keys=True,separators=(",",":"),allow_nan=False,default=wire).encode()

def table(s):
    return {k:s[k] for k in ("tool","columns","rows","status","snapshot")}

def payload(status,derived,steps):
    return dict(status=status,derived=derived,tables=[table(s) for s in steps])

def view(s):
    obj=table(s)
    if s["tool"]=="growth_top":
        # Proof needed by the ordered child. Retain and charge every field.
        obj.update({k:s[k] for k in ("verified","origin_tenant","scope","scope_sha256","scope_size",
             "bindings","input_snapshot","sql_sha256","as_of","reference_sha256")})
    return obj

def assemble(r,steps):
    first=steps[0]
    if r["chain"]:
        status=first["status"]
        check(len(steps)==1+int(status=="ok"),"branch")
        return payload(status,{"follow_up":"executed" if status=="ok" else "empty_rank"},steps)
    check(len(steps)==len(r["steps"]),"incomplete")
    derived={}
    if r["intent"]=="screen_comparison":
        ids={v[0] for v in first["rows"]}
        derived["new_page_ids"]=[v[0] for v in steps[1]["rows"] if v[0] not in ids]
    if r["intent"]=="traffic_brief":
        k=r["params"]["k"]
        new={p for p,b,a in steps[1]["rows"] if b>k>=a}
        derived["newly_popular_growth_leaders"]=[row[0] for row in first["rows"] if row[0] in new]
    return payload("ok" if any(s["rows"] for s in steps) else "empty",derived,steps)

class Pool:
    def __init__(self,limit):
        self.data=OrderedDict()
        self.arrival=set()
        self.limit=limit
        self.size=self.peak=0
        self.stats=Counter()
        self.clock=None

    def drop(self,k,cause):
        blob,src=self.data.pop(k)
        self.size-=len(k)+len(blob)
        self.stats[cause]+=1
        self.arrival.discard(k)

    def advance(self,epoch):
        if epoch!=self.clock:
            for k in tuple(self.arrival): self.drop(k,"expired")
            self.clock=epoch

    def get(self,k):
        if k not in self.data: return None,None
        self.data.move_to_end(k)
        blob,src=self.data[k]
        return json.loads(blob),src

    def put(self,k,blob,src,arrival):
        n=len(k)+len(blob)
        if n>self.limit:
            self.stats["oversize"]+=1
            return
        if k in self.data:
            check(blob==self.data[k][0],"same key with different outputs")
            self.drop(k,"replaced")
        while self.size+n>self.limit:
            self.drop(next(iter(self.data)),"evicted")
        self.data[k]=(blob,src)
        if arrival: self.arrival.add(k)
        self.size+=n
        self.peak=max(self.peak,self.size)
        self.stats["written_bytes"]+=n
        self.stats["written"]+=1

def tool_args(r,i,steps):
    if not (i and r["chain"]): return r["args"][i]
    root=steps[0]
    check(root["rows"],"empty child")
    if r["scope"]=="wiki":
        return dict(page_ids=[v[0] for v in root["rows"]],
                    **{k:root["bindings"][k] for k in ("start","split","stop")})
    return {"reports":[v[:2] for v in root["rows"]]}

def run_day(rows,backend,arm,limit=LIMIT):
    """Publication is deferred until all requests with this timestamp have looked up."""
    check(arm in ("final","joint","separate"),"arm")
    answers=Pool(limit)
    tools=Pool(limit) if arm=="separate" else answers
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
                    if answers is not tools: tools.advance(version)
                context=[r["tenant"],r["scope"],r["object"],r["mode"],version]
                key=pack(["answer",context,r["intent"],r["params"],r["steps"]])
                answer,early=answers.get(key)
                if answer is None:
                    steps=[]
                    for i,name in enumerate(r["steps"]):
                        if i and r["chain"] and not steps[0]["rows"]: break
                        args=tool_args(r,i,steps)
                        skey=pack(["tool",context,name,args]) if arm!="final" else None
                        obj,source=tools.get(skey) if skey else (None,None)
                        if obj is None:
                            clock=perf_counter_ns()
                            result=backend.call(r,i,args,steps)
                            elapsed.append(perf_counter_ns()-clock)
                            check(result["verified"] and result["sql_calls"]==1 and result["status"] in ("ok","empty"),"uncertified")
                            raw_ms.append(result["sql_ms"])
                            obj=view(dict(result,tool=name))
                            if skey:
                                pending.append((tools,skey,pack(obj),r["id"],arrival))
                        else:
                            elapsed.append(0)
                            raw_ms.append(None)
                        check(obj["tool"]==name and (not steps or steps[0]["snapshot"]==obj["snapshot"]),"mixed result")
                        hits.append(source)
                        steps.append(obj)
                    answer=assemble(r,steps)
                    encoded=pack(answer)
                    pending.append((answers,key,encoded,r["id"],arrival))
                else:
                    encoded=pack(answer)
            evidence.append(dict(id=r["id"],sha=sha256(encoded).hexdigest(),final=early,tools=hits,
                                 ns=elapsed,sql=raw_ms,total_ns=perf_counter_ns()-begin))
        for pool,k,blob,source,arrival in pending:
            pool.put(k,blob,source,arrival)
    return dict(arm=arm,limit=limit,elapsed_ns=perf_counter_ns()-start,events=evidence,
                pools=[dict(peak=p.peak,end=p.size,**p.stats) for p in
                       ([answers] if answers is tools else [answers,tools])])
