"""Check input rules on signed added filing blocks. These are not merged-stream repetition statistics."""
from collections import Counter,defaultdict
from itertools import groupby
from pathlib import Path
import argparse
import gzip
import json

from filing_equiv30 import D,FilingKeys,PARENTS,MODES,digest,fp,need
from filing_equiv30_audit import GROW,write
from filing_equiv30_boundaries import args


ROOT = D/"private/linked30"
FOLDER = ROOT/"filings"
METRICS = ("scheduled","denied","empty_parent","no_detail","executed","steps","large_integer_steps")


def read(path):
    return json.loads(path.read_bytes())


def signed_rows(summary):
    plan = read(ROOT/"plan.json")
    evidence = read(FOLDER/"inputs.json")
    need(plan["old"]==GROW and evidence==summary["source"] and not evidence["cache"]
         and evidence["plan"]==digest(ROOT/"plan.json")
         and all(digest(D/k)==v for k,v in evidence["code"].items()),"unverified inputs")
    source = ROOT/"scheduled.jsonl.gz"
    need(plan["hashes"][source.name]==digest(source),"new requests changed")
    last,count = ("",""),0
    with gzip.open(source,"rb") as f:
        tasks = (r for r in map(json.loads,f) if r["scope"]=="filings")
        for block in summary["blocks"]:
            offset = block["offset"]
            path = FOLDER/"blocks"/f"{offset:05}.jsonl.gz"
            need(offset==count and block==read(FOLDER/"blocks"/f"{offset:05}.json")
                 and block["sha256"]==digest(path),"changed block")
            with gzip.open(path,"rb") as g:
                for t in map(json.loads,g):
                    r = next(tasks)
                    pos = r["at"],r["id"]
                    need(pos>last and pos==(t["at"],t["id"]) and r["action"]=="linked_review"
                         and r["source_request"]==t["derived"]["source_request"],"alignment")
                    last = pos
                    yield r,t
                    count+=1
            need(count==offset+block["count"],"block size")
        need(count==summary["requests"]==plan["by_domain"]["filings"] and next(tasks,None) is None,"coverage")


def analyze(summary):
    index = FilingKeys()
    history = {m:{} for m in MODES}
    totals = Counter()
    by_goal = defaultdict(Counter)
    tools = Counter()
    for _,batch in groupby(signed_rows(summary),key=lambda x:x[0]["at"]):
        pending = []
        for r,t in batch:
            child = r["intent"]
            parent = PARENTS[child]
            need(r["steps"]==[parent,child],"plan")
            c = Counter(scheduled=1)
            group = r["object"]
            parent_binding = dict(clock=r["at"],tenant=r["tenant"],**r["params"])
            pre = index.prepare(r,parent,parent_binding)
            steps = t["steps"]
            if pre is None:
                need(t["status"]=="denied" and len(steps)==1 and not steps[0]["sql_calls"]
                     and not steps[0]["rows"] and steps[0]["verified"],"access check")
                c["denied"]+=1
            else:
                for pos in (0,1):
                    if pos==0:
                        tool,binding = parent,parent_binding
                    else:
                        # Only the verified parent of the current transaction is available now.
                        if not steps[0]["rows"]:
                            need(len(steps)==1,"empty parent was extended")
                            c["empty_parent"]+=1
                            break
                        tool = child
                        binding = dict(clock=r["at"],tenant=r["tenant"],**args(child,steps[0]))
                        pre = index.prepare(r,child,binding)
                        if pre is None:
                            need(len(steps)==1 and not next(iter(args(child,steps[0]).values())),"unexpected skip")
                            c["no_detail"]+=1
                            break
                        need(len(steps)==2,"missing follow-up")
                        c["executed"]+=1
                    prior = {m:history[m].get(k) for m,k in pre.keys.items()}
                    s = steps[pos]
                    need(s["tool"]==tool and s["sql_calls"]==1 and s["verified"] and s["bindings"]==binding
                         and s["status"]==("ok" if s["rows"] else "empty")
                         and s["scope_bindings"]==({} if group=="all" else {"members":index.rosters[group]})
                         and s["portfolio_sha256"]==pre.state.roster and s["portfolio"]==group
                         and s["snapshot"]==f'filings-v2/{r["at"][:10]}/{pre.state.original_stamp}'
                         and s["sql_sha256"]==index.hashes[tool][0]
                         and s["scoped_sql_sha256"]==index.hashes[tool][int(group!="all")],"changed contract")
                    if pos:
                        need(s["source_tool"]==parent and s["source_rows_sha256"]==steps[0]["reference_sha256"]
                             and s["rows"] and s["snapshot"]==steps[0]["snapshot"],"wrong parent")
                    cells = [x for row in s["rows"] for x in row]
                    need(all(type(x) in (int,str,bool,type(None)) for x in cells),"numeric conversion")
                    c["large_integer_steps"]+=int(any(type(x) is int and abs(x)>2**53-1 for x in cells))
                    out = fp([s["status"],s["columns"],s["rows"]])
                    for m,value in prior.items():
                        if value is not None:
                            c[m+"_prior_steps"]+=1
                            c[m+"_conflicting_steps"]+=int(out!=value)
                    pending.append((pre.keys,out))
                    c["steps"]+=1
                    tools[tool]+=1
            need(c[t["derived"]["follow_up"]]==1 and t["status"]==steps[0]["status"],"branch")
            totals.update(c)
            by_goal[child].update(c)
        for keys,out in pending:
            for m,key in keys.items():
                history[m].setdefault(key,out)
    need(tools==summary["tools"] and totals["steps"]==summary["sql_calls"] and
         all(totals[k]==v for k,v in summary["chain"].items()),"execution totals")
    need(not any(totals[m+"_conflicting_steps"] for m in MODES),"different answers under an input key")
    fields = [*METRICS]+[m+suffix for m in MODES for suffix in ("_prior_steps","_conflicting_steps")]
    def expand(c):
        return {k:c[k] for k in fields}
    return dict(inputs={p.name:digest(p) for p in [FOLDER/"summary.json",Path(__file__),D/"filing_equiv30.py",
                D/"filing_equiv30_boundaries.py",D/"filing_equiv30_audit.py"]},
                totals=expand(totals),goals={k:expand(c) for k,c in by_goal.items()},tools=tools,
                scope="New finance execution blocks only. Earlier calls within these blocks test key consistency. These are not rates or gains for the unified workload.",
                large_integer_steps="At least one result cell outside the exact safe JSON/IEEE-754 binary64 integer interval. All values compared as native integers.")


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--save",action="store_true")
    result = analyze(read(FOLDER/"summary.json"))
    print(result["totals"])
    write(result,"filing_equiv30_linked.json",parser.parse_args().save)
