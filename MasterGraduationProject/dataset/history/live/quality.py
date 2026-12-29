"""Compare prior independent questions without treating similar wording as a hit."""
from collections import Counter,defaultdict
from hashlib import sha256
from datetime import datetime
import json
from pathlib import Path
from live.generate import OUT,HERE,SOURCE,plan,canon,frozen,lines,digest,save,params_for,previous,language,CAT
from live.replay import audit,require
from expanded.quality import days
from unified.generate import load_lines

def answer_hash(s):
    return sha256(canon([s["columns"],s["rows"]]).encode()).hexdigest()

def step_identity(r,s):
    tool=s["tool"]
    # The report's other parameters must not fragment this calculation.
    slots=params_for(r,tool)
    actual={k:v for k,v in s["bindings"].items() if k not in ("clock","tenant")}
    clock={"opening":"2025-02-01","daily":r["at"][:10],"arrival":s["snapshot"],
           "filings":s["snapshot"]}[r["mode"]]
    return (r["tenant"],tool,r["object"],canon(slots),canon(actual),clock)

def measure(rows,trace):
    seen=defaultdict(list)
    complete=defaultdict(list)
    outcomes=defaultdict(Counter)
    by_path=Counter()
    examples=[]
    for r,a in zip(rows,trace,strict=True):
        require(r["id"]==a["id"] and r["at"]==a["at"],"misaligned")
        criteria=["all",r["scope"],"clock_"+r["mode"]]
        if r["intent"] in language.BRIEFS: criteria.extend(["new_briefs",r["intent"]])
        if r["object"]=="extension": criteria.append("new_pages")
        def add(key,n=1):
            for bucket in criteria: outcomes[bucket][key]+=n
        add("requests")
        add(a["status"])
        if r["intent"]=="traffic_brief" and a["derived"]["newly_popular_growth_leaders"]:
            add("has_growth_entrants")
        if a["status"]=="denied":
            require(not any(s["sql_calls"] for s in a["steps"]),"denied access")
            continue
        add("sql_calls",len(a["steps"]))
        if r["action"]!="independent": continue
        add("independent")
        if len(a["steps"])>1: add("independent_multi")
        steps=[]
        overlap=[]
        for s in a["steps"]:
            key=step_identity(r,s)
            steps.append(key)
            h=answer_hash(s)
            if seen[key]:
                require(seen[key][-1][1]==h,"different answer in identical input state")
            if s["rows"]:
                earlier=[p for p,_ in seen[key] if p["user"]!=r["user"] and p["at"]<r["at"]]
                if earlier:
                    add("repeated_calls")
                    distinct=[p for p in earlier if p["intent"]!=r["intent"]]
                    source=(distinct or earlier)[-1]
                    if distinct:
                        add("cross_intent_calls")
                        by_path[(source["intent"],r["intent"],s["tool"])]+=1
                    overlap.append(dict(earlier=source["id"],nearest=earlier[-1]["id"],prior_intent=source["intent"],
                        age_seconds=int((datetime.fromisoformat(r["at"])-datetime.fromisoformat(source["at"])).total_seconds()),
                        different_intent=bool(distinct),tool=s["tool"],rows=len(s["rows"]),result_sha256=h))
            seen[key].append((r,h))
        if not any(s["rows"] for s in a["steps"]): continue
        add("nonempty_independent")
        label=(r["intent"],tuple(steps))
        full=[p for p in complete[label] if p["user"]!=r["user"] and p["at"]<r["at"]]
        complete[label].append(r)
        if not overlap:
            require(not full,"missing complete precedent")
            continue
        add("any_at_request_level")
        if full:
            add("same_complete_intent")
            if any(r["text"]!=p["text"] for p in full): add("different_wording")
        else:
            add("only_at_call_level")
            if len(steps)==1: add("single_from_larger")
            elif len(overlap)==len(steps): add("multi_all_separately")
            else:
                add("multi_partial")
                if len(overlap)==sum(bool(s["rows"]) for s in a["steps"]): add("remaining_empty")
        cross=[p for p in overlap if p["different_intent"]]
        if cross:
            add("cross_intent_requests")
            if len(steps)>1: add("cross_into_multi")
            if not full:
                add("cross_no_whole")
                if len(steps)>1: add("cross_into_multi_no_whole")
        examples.append(dict(later=r["id"],intent=r["intent"],domain=r["scope"],whole=full[-1]["id"] if full else None,
                             steps=overlap))
    for p in outcomes.values():
        require(p["any_at_request_level"]==p["same_complete_intent"]+p["only_at_call_level"],"double counted")
        require(p["only_at_call_level"]==sum(p[k] for k in ("single_from_larger","multi_all_separately","multi_partial")),"overlap split")
    return dict(panels=dict(outcomes),paths=[dict(earlier=t[0],later=t[1],tool=t[2],calls=n)
        for t,n in by_path.most_common()]),examples

def history(rows,trace):
    """Track actual clock coverage separately from observed changes in output."""
    from live.backend import graph,OTHER,profile
    tools=graph.TOOLS | OTHER
    require(len(tools)==22,"remaining scripts")
    buckets={k:defaultdict(dict) for k in tools}
    counts=Counter()
    for r,t in zip(rows,trace,strict=True):
        for s in t["steps"]:
            name=s["tool"]
            if name not in tools or not s["sql_calls"]: continue
            require(profile(name)==r["mode"] and r["mode"] in ("arrival","daily"),"fixed input")
            key=(r["tenant"],r["object"],canon(params_for(r,name)))
            prior=buckets[name][key]
            h=answer_hash(s)
            require(prior.setdefault(s["snapshot"],h)==h,"snapshot disagreement")
            counts[name]+=1
    evidence={}
    for name,values in sorted(buckets.items()):
        evidence[name]=dict(clock=profile(name),calls=counts[name],
            snapshots=len({k for v in values.values() for k in v}),
            comparable_groups=sum(len(v)>1 for v in values.values()),
            changed_groups=sum(len(set(v.values()))>1 for v in values.values()))
        require(counts[name]>0 and evidence[name]["snapshots"]>1,"no temporal comparison "+name)
    return evidence

def verify():
    rows,trace,info=audit("dual")
    prior=previous.frozen()
    members,regenerated=plan(prior)
    require(rows==regenerated and members==json.loads((OUT/"users.json").read_bytes()),"generation drift")
    before=json.loads((previous.OUT/"dual/summary.json").read_bytes())
    base_path=previous.OUT/"dual/trace.jsonl.gz"
    require(digest(base_path)==before["trace_sha256"],"prior trace drift")
    ledger=days()
    require(before["manifest_sha256"]==digest(previous.OUT/"manifest.json"),"prior manifest drift")
    old_trace=load_lines(base_path)
    require(all((a["status"]=="denied")== (b["status"]=="denied") for a,b in zip(old_trace,trace,strict=True)),"denial changed")
    baseline,prior_pairs=measure(prior,old_trace)
    require(baseline["panels"]["all"]["only_at_call_level"]==213,"baseline discrepancy")
    current,pairs=measure(rows,trace)
    require(set(info["calls_by_script"])==CAT.keys(),"script coverage")
    require(len(rows)==info["verified"] and info["status"].get("error",0)==0,"incomplete")
    require(current["panels"]["all"]["sql_calls"]==info["sql_calls"],"count drift")
    require(current["panels"]["all"]["denied"]==baseline["panels"]["all"]["denied"],"authorization drift")
    def dimensions(rr):
        return dict(intents=len({r["intent"] for r in rr}),texts=len({r["text"] for r in rr}),
              objects=Counter(r["scope"]+"/"+r["object"] for r in rr),
              terms=len({canon([r["intent"],r["params"],r["object"]]) for r in rr}))
    changed=[(r,p) for r,p in zip(rows,prior,strict=True) if r["intent"]!=p["intent"]]
    lines(OUT/"precedents.jsonl.gz",pairs)
    report=dict(previous=baseline,live=current,previous_inputs=dimensions(prior),inputs=dimensions(rows),
                newly_dynamic=history(rows,trace),
                rewritten_intents=len(changed),rewritten_without_parent_tool=sum(not set(r["steps"])&set(p["steps"]) for r,p in changed),
                code=digest(Path(__file__)),midnight_ledger=ledger,trace_sha256=info["trace_sha256"],
                previous_trace_sha256=before["trace_sha256"],precedents_sha256=digest(OUT/"precedents.jsonl.gz"))
    save(OUT/"quality.json",report)
    return report

if __name__=="__main__":
    print(verify()["live"]["panels"]["wiki"])
