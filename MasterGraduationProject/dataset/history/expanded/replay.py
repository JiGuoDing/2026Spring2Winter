"""Run every permitted SQL call. Input batching never deduplicates results."""
from datetime import date,datetime,timedelta
from collections import Counter
from hashlib import sha256
import json
import re
import time
from pathlib import Path

from business.catalog.contract import bind, check_rows
from unified.replay import assemble, stamp, require, RULES
from expanded.generate import OUT, HISTORY, CAT, FIN, HERE, canon, digest, save, lines, load_lines, frozen

def expected(r, name):
    now=datetime.fromisoformat(r["at"][:-1])
    mode=r["mode"]
    entry=CAT[name]
    when={"daily":datetime.combine(now.date(),datetime.min.time()),"opening":datetime(2025,2,1)}.get(mode,now)
    args=dict(r["params"])
    if "width_days" in args:
        d=timedelta(days=args.pop("width_days"))
        end=when.date()-timedelta(days=1)
        args.update(start=end-d-d,stop=end)
        if "split" in entry["inputs"]: args["split"]=end-d
    try:
        bound=bind(dict(entry,time_profile="revision" if mode=="arrival" else mode),args,
                   tenant=r["tenant"],arrival=now,as_of=when,rules=RULES)
    except PermissionError:
        return None, None
    return stamp(when), {k:stamp(v) for k,v in bound.items()}

def scopes(out=OUT):
    rosters=json.loads((out/"objects.json").read_bytes())
    return {(domain,k):(len(ids),sha256(canon(ids).encode()).hexdigest())
            for domain in ("wiki","filings") for k,ids in rosters[domain].items()}

def verify(r,name,s,objects,dual):
    when,bound=expected(r,name)
    remote="gpu04" if r["scope"]=="wiki" else "gpu05"
    require(s["host"]==(remote if dual else "local") and s["tool"]==name,"wrong host or statement")
    require(s["verified"],"reference disagreement "+r["id"]+" "+name)
    if bound is None:
        require((s["status"],s["columns"],s["rows"],s["sql_calls"])==("denied",[],[],0),"authorization error")
        return
    f=CAT[name]
    require(s["sql_sha256"]==f["sql_sha256"] and s["bindings"]==bound and s["sql_calls"]==1,"query mismatch "+name)
    key=r["object"]
    size,h=objects[r["scope"],key]
    if r["scope"]=="wiki":
        require((s["scope"],s["scope_size"],s["scope_sha256"],s["as_of"])==(key,size,h,when),"page membership or date")
    else:
        extra={} if key=="all" else {"members":FIN["groups"][key]}
        sql=FIN["sql" if key=="all" else "scoped_sql"][name]
        require(s["scope_bindings"]==extra and s["scoped_sql_sha256"]==sql and
                (s["portfolio"],s["portfolio_size"])==(key,size),"company membership or SQL")
    require(s["snapshot"] and s["status"]==("ok" if s["rows"] else "empty"),"status")
    schema=f["outputs"]
    require(s["columns"]==[col["name"] for col in schema],"output columns "+name)
    def typed(t,v):
        if v is not None and t=="DATE": return date.fromisoformat(v)
        if v is not None and t=="TIMESTAMP":
            require(v.endswith("Z"), "timestamp zone")
            return datetime.fromisoformat(v[:-1])
        return v
    decoded=[[typed(c["type"],v) for c,v in zip(schema,row,strict=True)] for row in s["rows"]]
    check_rows(f,[(c["sql_name"],c["type"]) for c in schema],decoded)
    require(sum(v is None for row in decoded for v in row)==s["null_cells"],"null count")

class Local:
    def __enter__(self):
        from expanded import wiki, sec
        self.w=wiki.Backend()
        self.f=sec.Backend()
        self.manifest={k:dict(duckdb=wiki.duckdb.__version__,source_hashes=b.source_hashes,sql_hashes=b.sql_hashes)
                       for k,b in (("wiki",self.w),("filings",self.f))}
        return self

    def batch(self,calls):
        return [dict(self.f.execute(t,dict(p,portfolio=g),at,u) if t.startswith("filings/")
                     else self.w.execute(t,p,at,u,g),host="local") for t,p,at,u,g in calls]

    def __exit__(self,*exc):
        self.w.close()
        self.f.close()

def batches(rows,pair,dual):
    objects=scopes()
    for lo in range(0,len(rows),64):
        subset=rows[lo:lo+64]
        plans=[]
        for r in subset:
            plan=[r["steps"][0]] if expected(r,r["steps"][0])[1] is None else r["steps"]
            plans.append([(t,r["params"],r["at"],r["tenant"],r["object"]) for t in plan])
        sub=pair.batch([call for plan in plans for call in plan])
        require(len(sub)==sum(map(len,plans)),"lost call")
        results=iter(sub)
        for r,plan in zip(subset,plans,strict=True):
            steps=[]
            for call in plan:
                s=dict(next(results),tool=call[0])
                verify(r,call[0],s,objects,dual)
                steps.append(s)
            status,derived=assemble(r,steps)
            yield dict(id=r["id"],at=r["at"],status=status,steps=steps,derived=derived)

def summarize(rows,trace,dual):
    objects=scopes()
    statuses,tools,hosts,empty,nonempty,profiles=map(lambda _:Counter(),range(6))
    h=sha256()
    multi=missing=0
    for r,t in zip(rows,trace,strict=True):
        require((r["at"],r["id"])==(t["at"],t["id"]),"request order")
        require(assemble(r,t["steps"])==(t["status"],t["derived"]),"assembled answer")
        statuses[t["status"]]+=1
        multi+=len(t["steps"])>1
        missing+=any(s.get("null_cells",0)>0 for s in t["steps"])
        for i,s in enumerate(t["steps"]):
            verify(r,r["steps"][i],s,objects,dual)
            if s["sql_calls"]:
                tools[s["tool"]]+=1
                hosts[s["host"]]+=1
                profiles[r["mode"]]+=1
                (nonempty if s["rows"] else empty)[s["tool"]]+=1
        comparable=dict(t,steps=[{k:v for k,v in s.items() if k not in {"host","sql_ms"}} for s in t["steps"]])
        h.update((canon(comparable)+"\n").encode())
    return dict(requests=len(rows),status=statuses,sql_calls=sum(tools.values()),calls_by_script=tools,
                calls_by_host=hosts,profiles=profiles,empty=empty,nonempty=nonempty,
                multi_step_executed=multi,requests_with_null_cells=missing,verified=len(trace),
                no_application_cache=True,ordered_result_sha256=h.hexdigest())

def files(dual):
    src=[Path(__file__),HISTORY/"unified/replay.py",HISTORY/"unified/wiki.py",HISTORY/"unified/sec.py",
         HERE/"wiki.py",HERE/"sec.py",HERE/"reference.py",HISTORY/"business/catalog/contract.py",
         *sorted((HISTORY/"business").rglob("reference.py"))]
    if dual: src.extend([HERE/"remote_worker.py",HERE/"remote.py"])
    return {p.relative_to(HISTORY).as_posix():digest(p) for p in src}

def run(label,dual=False):
    require(re.fullmatch("[a-z][a-z0-9_]*",label),"label")
    target=OUT/label
    if target.exists(): raise FileExistsError(target)
    saved=files(dual)
    rows=frozen()
    manifest=digest(OUT/"manifest.json")
    executor=Local
    if dual:
        from expanded.remote import Pair
        executor=Pair
    start=time.monotonic()
    trace=[]
    with executor() as pair:
        for t in batches(rows,pair,dual):
            trace.append(t)
            if len(trace)%512==0: print(len(trace),round(time.monotonic()-start,1),flush=True)
    summary=summarize(rows,trace,dual)
    require(saved==files(dual) and manifest==digest(OUT/"manifest.json"),"source drift")
    target.mkdir()
    lines(target/"trace.jsonl.gz",trace)
    save(target/"environment.json",pair.manifest)
    summary.update(code=saved,manifest_sha256=manifest,distributed=dual,
                   environment_sha256=digest(target/"environment.json"),trace_sha256=digest(target/"trace.jsonl.gz"),
                   elapsed_with_checks_s=round(time.monotonic()-start,2))
    save(target/"summary.json",summary)
    print(label,summary["ordered_result_sha256"],summary["status"],summary["calls_by_host"],flush=True)

def audit(label):
    target=OUT/label
    info=json.loads((target/"summary.json").read_bytes())
    dual=info["distributed"]
    require(files(dual)==info["code"] and digest(OUT/"manifest.json")==info["manifest_sha256"]
            and digest(target/"environment.json")==info["environment_sha256"]
            and digest(target/"trace.jsonl.gz")==info["trace_sha256"],"artifact drift")
    rows,trace=frozen(),load_lines(target/"trace.jsonl.gz")
    require(all(v==info[k] for k,v in summarize(rows,trace,dual).items()),"audit mismatch")
    return rows,trace,info

if __name__=="__main__":
    import argparse
    p=argparse.ArgumentParser()
    p.add_argument("label")
    p.add_argument("--dual",action="store_true")
    p.add_argument("--audit",action="store_true")
    opts=p.parse_args()
    if opts.audit: print(audit(opts.label)[2]["ordered_result_sha256"])
    else: run(opts.label,opts.dual)
