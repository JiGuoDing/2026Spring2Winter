"""Chronological, uncached, deterministic execution with typed and independent checks."""
import argparse
from collections import Counter
from datetime import datetime, date, timedelta
from hashlib import sha256
import json
from pathlib import Path
import re
import time
from unified.generate import CATALOG, RESULTS, HERE, HISTORY, OUT, canon, digest, lines, frozen, save, load_lines
from business.catalog.contract import bind, check_rows

CAT = json.loads(CATALOG.read_bytes())["entries"]
RULES = json.loads((RESULTS/"filing_business_v1.json").read_bytes())["report"]["rules"]


def require(value, message):
    if not value:
        raise ValueError(message)


def stamp(value):
    if type(value) is datetime:
        return value.isoformat()+"Z"
    if type(value) is date:
        return value.isoformat()
    return value


def contract(request, tool):
    clock=datetime.fromisoformat(request["at"].removesuffix("Z"))
    data=request["params"].copy()
    if "width_days" in data:
        width=timedelta(days=data.pop("width_days"))
        last=clock.date()-timedelta(days=1)
        data.update(stop=last,split=last-width,start=last-width-width)
    try:
        args=bind(CAT[tool],data,tenant=request["tenant"],arrival=clock,as_of=clock,rules=RULES)
    except PermissionError:
        return None
    return {k:stamp(v) for k,v in args.items()}


def verify_step(request, tool, result):
    fields=CAT[tool]
    args=contract(request,tool)
    require(result["verified"],"independent calculation disagrees: "+tool)
    if args is None:
        require((result["status"], result["rows"], result["columns"], result["sql_calls"])==
                ("denied", [], [], 0), "unauthorized result")
        return
    require(result["bindings"]==args and result["sql_calls"]==1,"unexpected SQL parameters")
    require(result["sql_sha256"]==fields["sql_sha256"],"unexpected SQL script")
    require(bool(result["snapshot"]) and result["status"]==("ok" if result["rows"] else "empty"),"bad status")
    schema=fields["outputs"]
    require(result["columns"]==[f["name"] for f in schema],"changed column order")
    def decode(k,v):
        if v is not None and k=="DATE":
            return date.fromisoformat(v)
        if v is not None and k=="TIMESTAMP":
            require(v.endswith("Z"),"non-UTC timestamp")
            return datetime.fromisoformat(v[:-1])
        return v
    rows=[[decode(col["type"],v) for col,v in zip(schema,row,strict=True)] for row in result["rows"]]
    check_rows(fields,[(col["sql_name"],col["type"]) for col in schema],rows)
    require(sum(v is None for row in rows for v in row)==result["null_cells"],"null count mismatch")


def assemble(request,steps):
    if steps[0]["status"]=="denied":
        require(len(steps)==1,"should stop before next call")
        return "denied",{}
    require(len({s["snapshot"] for s in steps})==1 and len(steps)==len(request["steps"]),"mixed snapshots")
    if request["intent"]=="screen_comparison":
        primary,filtered=(v["rows"] for v in steps)
        first_ids={row[0] for row in primary}
        entrants=[row[0] for row in filtered if row[0] not in first_ids]
        matches=[row[:3] for row in primary if row[-1]=="match"]
        require([row for row in filtered if row[0] in first_ids]==matches,"screening inconsistency")
        return "ok" if primary or filtered else "empty",dict(new_page_ids=entrants)
    if request["intent"]=="filings/asset_brief":
        current,changes=(v["rows"] for v in steps)
        require([(x[0],x[2],x[5]) for x in current]==[(x[0],x[1],x[3]) for x in changes],"period mismatch")
        return "ok" if current else "empty",{}
    require(len(steps)==1,"extra step")
    return steps[0]["status"],{}


class Local:
    def __enter__(self):
        from unified import wiki, sec
        self.wiki=wiki.Backend()
        self.sec=sec.Backend()
        self.manifest={k:dict(duckdb=wiki.duckdb.__version__,sql_hashes=v.sql_hashes,
                              source_hashes=v.source_hashes) for k,v in [("wiki",self.wiki),("filings",self.sec)]}
        return self

    def execute(self,tool,params,at,tenant):
        db=self.sec if tool.startswith("filings/") else self.wiki
        return dict(db.execute(tool,params,at,tenant),host="local")

    def __exit__(self,*exc):
        self.wiki.close()
        self.sec.close()


def run_one(pair,r):
    steps=[]
    for name in r["steps"]:
        args=contract(r,name)
        s=pair.execute(name,r["params"],r["at"],r["tenant"])
        steps.append(dict(s,tool=name))
        verify_step(r,name,s)
        if args is None:
            break
    status,extra=assemble(r,steps)
    return dict(id=r["id"], at=r["at"], status=status, steps=steps, derived=extra)


def summarize(rows,results):
    status=Counter()
    tools=Counter()
    scopes=Counter()
    per_tenant=Counter()
    hosts=Counter()
    multi=nulls=empty_steps=0
    h=sha256()
    for r,rec in zip(rows,results,strict=True):
        require(rec["id"]==r["id"] and r["at"]==rec["at"],"out-of-order trace")
        status[rec["status"]]+=1
        scopes[r["scope"]]+=1
        per_tenant[r["tenant"]]+=1
        if "error" in rec:
            continue
        for name,s in zip(r["steps"],rec["steps"]):
            require(name==s["tool"],"wrong SQL")
            verify_step(r,name,s)
            if s["sql_calls"]:
                tools[name]+=1
                hosts[s["host"]]+=1
        require(assemble(r,rec["steps"])==(rec["status"],rec["derived"]),"bad workflow output")
        multi+=len(rec["steps"])>1
        nulls+=any(s.get("null_cells",0)>0 for s in rec["steps"])
        empty_steps+=sum(s["status"]=="empty" for s in rec["steps"])
        view=dict(rec,steps=[{k:v for k,v in s.items() if k not in ("host","sql_ms")} for s in rec["steps"]])
        h.update((canon(view)+"\n").encode())
    return dict(requests=len(rows),scope=scopes,tenants=per_tenant,status=status,sql_calls=sum(tools.values()),
                calls_by_script=tools,calls_by_host=hosts,multi_step_executed=multi,empty_sql_results=empty_steps,
                requests_with_null_cells=nulls,ordered_result_sha256=h.hexdigest(),
                verified=len(rows)-status["error"],no_application_cache=True)


def run(label,month,remote):
    require(re.fullmatch("[a-z][a-z0-9_]*",label),"invalid output label")
    out=OUT/label
    if out.exists():
        raise FileExistsError(out)
    rows=frozen(month=month)
    pins=[Path(__file__),HISTORY/"business/catalog/contract.py",HERE/"wiki.py",HERE/"sec.py",
          HISTORY/"business/filings/reference.py"]
    executor=Local
    if remote:
        from unified.remote import Pair
        executor=Pair
        pins.extend([HERE/"remote.py",HERE/"remote_worker.py"])
    sources={f.relative_to(HISTORY).as_posix():digest(f) for f in pins}
    for name,e in CAT.items():
        require(digest(HISTORY/"business"/e["sql_file"])==e["sql_sha256"],name)
    started=time.monotonic()
    results=[]
    with executor() as pair:
        for idx,r in enumerate(rows):
            try:
                result=run_one(pair,r)
            except (ValueError, AssertionError) as exc:
                result=dict(id=r["id"],at=r["at"],status="error",error=str(exc))
                if idx<10 or sum("error" in x for x in results)<4:
                    print(result,flush=True)
            results.append(result)
            if (idx+1)%500==0:
                print("checked",idx+1,round(time.monotonic()-started,1),flush=True)
    elapsed=time.monotonic()-started
    report=summarize(rows,results)
    require(all(digest(HISTORY/n)==h for n,h in sources.items()),"code changed during replay")
    out.mkdir()
    lines(out/"trace.jsonl.gz",results)
    save(out/"environment.json",pair.manifest)
    report.update(manifest_sha256=digest(OUT/"manifest.json"), trace_sha256=digest(out/"trace.jsonl.gz"),
                  environment_sha256=digest(out/"environment.json"), code=sources, month=month,
                  elapsed_including_checks_s=round(elapsed,3), run="distributed" if remote else "local")
    save(out/"summary.json",report)
    print(json.dumps(report,indent=2),flush=True)
    require(report["verified"]==len(rows),"failed requests retained")


def audit(label):
    out=OUT/label
    report=json.loads((out/"summary.json").read_bytes())
    require(report["manifest_sha256"]==digest(OUT/"manifest.json") and
            report["trace_sha256"]==digest(out/"trace.jsonl.gz") and
            report["environment_sha256"]==digest(out/"environment.json"),"drift")
    require(all(digest(HISTORY/n)==h for n,h in report["code"].items()),"code drift")
    rows=frozen(month=report["month"])
    results=load_lines(out/"trace.jsonl.gz")
    calculated=summarize(rows,results)
    require(all(report[k]==v for k,v in calculated.items()) and len(results)==report["verified"],"bad receipt")
    return rows,results


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("label")
    p.add_argument("--month",action="store_true")
    p.add_argument("--remote",action="store_true")
    p.add_argument("--audit",action="store_true")
    opts=p.parse_args()
    if opts.audit:
        print("verified",len(audit(opts.label)[0]))
    else:
        run(opts.label,opts.month,opts.remote)
