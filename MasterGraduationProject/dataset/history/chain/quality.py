"""Offline cross-user precedents in the one chronological workload."""
from collections import Counter,defaultdict
from datetime import datetime
from pathlib import Path
from chain.generate import OUT,HERE,BRANCHES,plan,objects,live,lines,data,digest,save,canon
from chain.replay import audit
from live.quality import step_identity,answer_hash
from unified.replay import require

def identity(r,s):
    if s["tool"] in live.CAT: return step_identity(r,s)
    # For a dependent call, identify the real ordered input, not parent-only k.
    args={k:v for k,v in s["bindings"].items() if k not in ("clock","tenant")}
    return (r["tenant"],s["tool"],r["object"],canon(args),s["snapshot"])

def measure(rows,trace):
    panels=defaultdict(Counter)
    previous=defaultdict(list)
    questions=defaultdict(list)
    paths=Counter()
    examples=[]
    for r,t in zip(rows,trace,strict=True):
        require((r["id"],r["at"])==(t["id"],t["at"]),"order")
        ch=r["intent"] in BRANCHES
        keys=["all",r["scope"]]
        if ch: keys+=["chain",r["scope"]+"_chain",r["intent"]]
        if r["object"]=="universe": keys.append("new_pages")
        def add(name,n=1):
            for k in keys: panels[k][name]+=n
        add("requests")
        add(r["action"])
        add(t["status"])
        add("sql_calls",sum(s["sql_calls"] for s in t["steps"]))
        if len(t["steps"])>1: add("two_calls")
        if ch and t["status"]=="ok":
            n=len(t["steps"][0]["rows"])
            add("objects_passed",n)
            add("detail_rows",len(t["steps"][1]["rows"]))
            if n<r["params"]["k"]: add("short_rank")
        if not (t["status"]=="ok" and r["action"]=="independent"): continue
        add("nonempty_independent")
        steps=[]
        matches=[]
        for idx,s in enumerate(t["steps"]):
            key=identity(r,s)
            steps.append(key)
            if not s["rows"]: continue
            value=answer_hash(s)
            existing=previous[key]
            if existing: require(existing[-1][1]==value,"same calculation changed")
            candidates=[p for p,h in existing if p["at"]<r["at"] and p["user"]!=r["user"]]
            different=[p for p in candidates if p["intent"]!=r["intent"]]
            if candidates:
                p=(different or candidates)[-1]
                matches.append(dict(index=idx,tool=s["tool"],prior=p["id"],prior_intent=p["intent"],
                       age_seconds=int((datetime.fromisoformat(r["at"])-datetime.fromisoformat(p["at"])).total_seconds()),
                       different_intent=bool(different),result_sha256=value))
                if different:
                    paths[(p["intent"],r["intent"],s["tool"])]+=1
                    add("different_intent_calls")
            previous[key].append((r,value))
        label=(r["intent"],tuple(steps))
        full=[p for p in questions[label] if p["at"]<r["at"] and p["user"]!=r["user"]]
        questions[label].append(r)
        if not matches:
            require(not full,"whole precedents lost")
            continue
        add("any_precedent")
        add("same_whole" if full else "only_steps")
        if not full and len(steps)>1:
            add("all_steps_separately" if len(matches)==len(steps) else "partial")
        if any(m["different_intent"] for m in matches):
            add("cross_intent")
            if not full: add("cross_without_whole")
        if ch:
            rank=next((m for m in matches if m["index"]==0 and m["different_intent"]),None)
            if rank:
                add("other_intent_rank")
                if not full:
                    add("other_intent_rank_no_whole")
                    add("from_another_chain" if rank["prior_intent"] in BRANCHES else "from_standard_task")
        examples.append(dict(id=r["id"],intent=r["intent"],steps=matches,whole=full[-1]["id"] if full else None))
    for group in panels.values():
        require(group["any_precedent"]==group["same_whole"]+group["only_steps"],"duplicate count")
    return dict(panels=dict(panels),paths=[dict(earlier=a,later=b,tool=c,calls=n)
                  for (a,b,c),n in paths.most_common()]),examples

def verify():
    rows,trace,s=audit()
    members,added=plan()
    require(members==data(OUT/"users.json")["additional"] and objects()==data(OUT/"objects.json"),"membership")
    addedids={r["id"] for r in added}
    require([r for r in rows if r["id"] in addedids]==added,"generated questions")
    metrics,examples=measure(rows,trace)
    p=metrics["panels"]
    require(p["all"]["requests"]==len(rows) and p["all"]["sql_calls"]==s["sql_calls"],"count")
    require(p["chain"]["two_calls"]==s["dependent"]["executed"],"dependent count")
    lines(OUT/"precedents.jsonl.gz",examples)
    result=dict(**metrics,users=len({r["user"] for r in rows}),intents=len({r["intent"] for r in rows}),
                distinct_texts=len({r["text"] for r in rows}),
                terms=len({canon([r["object"],r["intent"],r["params"]]) for r in rows}),
                trace_sha256=s["trace_sha256"],code=digest(Path(__file__)),
                precedents_sha256=digest(OUT/"precedents.jsonl.gz"))
    save(OUT/"quality.json",result)
    return result

if __name__=="__main__": print(verify()["panels"]["chain"])
