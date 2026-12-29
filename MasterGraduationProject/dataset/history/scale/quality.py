"""Nested, full-month views of one release. No replay or result-based sampling per level."""
from collections import Counter,defaultdict
from datetime import datetime
from chain.quality import identity
from live.quality import answer_hash
from scale import independent,language,replay
from scale.generate import OUT,HISTORY,BRANCHES,plan,objects,lines,data,digest,save,canon
from unified.replay import require

def compact(rows,trace,membership):
    # Keep hashes rather than 11 copies of full ordered outputs. Require
    # identical input, visibility snapshot and result before registering a match.
    outputs={}
    for r,t in zip(rows,trace,strict=True):
        require((r["id"],r["at"])==(t["id"],t["at"]),"trace order")
        request={k:r[k] for k in ("id","user","tenant","scope","intent","object","action","at")}
        request["wave"]=membership.get(r["user"],0)
        steps=[]
        for s in t["steps"]:
            eligible=t["status"]=="ok" and r["action"]=="independent"
            key=(*identity(r,s),s["snapshot"]) if eligible else None
            result=answer_hash(s) if eligible else None
            if eligible:
                require(outputs.setdefault(key,result)==result,"inconsistent step output")
            steps.append(dict(n=len(s["rows"]),tool=s["tool"],sql_calls=s["sql_calls"],key=key,result=result))
        item=dict(id=t["id"],at=t["at"],status=t["status"],steps=steps)
        if t["status"]=="ok" and r["intent"] in BRANCHES:
            request["params"]=r["params"]
            if r["intent"] in ("filings/capital_change","filings/capital_ratios"):
                start=4 if r["intent"]=="filings/capital_change" else 2
                counts=[sum(v is not None for v in line[start:]) for line in t["steps"][1]["rows"]]
                item.update(uninformative=not any(counts),no_amount=counts.count(0))
        yield request,item

def measure(view,details=False):
    panels=defaultdict(Counter)
    previous=defaultdict(list)
    questions=defaultdict(list)
    paths=Counter()
    examples=[]
    for r,t in view:
        require((r["id"],r["at"])==(t["id"],t["at"]),"order")
        ch=r["intent"] in BRANCHES
        keys=["all",r["scope"]]
        if ch: keys+=["chain",r["scope"]+"_chain",r["intent"]]
        if r["object"]=="cohort": keys.append("new_pages")
        if ch:
            age="new_intents" if r["intent"] in language.BRANCHES else "old_intents"
            keys.extend([age, "retained_targets" if not r["wave"] else "added_targets"])
        if details:
            week=str((int(r["at"][8:10])-1)//7+1)
            for name in ("week/"+week,"tenant/"+r["tenant"],"domain_week/"+r["scope"]+"/"+week):
                keys.append(name)
                if ch: keys.append("chain/"+name)
        def add(name,n=1):
            for k in keys: panels[k][name]+=n
        add("requests")
        add(r["action"])
        add(t["status"])
        add("sql_calls",sum(s["sql_calls"] for s in t["steps"]))
        if len(t["steps"])>1: add("two_calls")
        if ch and t["status"]=="ok":
            n=t["steps"][0]["n"]
            add("objects_passed",n)
            add("detail_rows",t["steps"][1]["n"])
            if "no_amount" in t:
                add("rows_without_amount",t["no_amount"])
                add("requests_without_amount",int(t["uninformative"]))
            if n<r["params"]["k"]: add("short_rank")
        if not (t["status"]=="ok" and r["action"]=="independent"): continue
        add("nonempty_independent")
        if len(t["steps"])>1: add("multi_nonempty_independent")
        if t.get("uninformative"): add("independent_without_amount")
        steps=[]
        matches=[]
        for idx,s in enumerate(t["steps"]):
            key=s["key"]
            steps.append(key)
            if not s["n"]: continue
            value=s["result"]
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
            if not full:
                add("cross_without_whole")
                if len(steps)>1: add("multi_cross_without_whole")
        if ch:
            rank=next((m for m in matches if m["index"]==0 and m["different_intent"]),None)
            if rank:
                add("other_intent_rank")
                if not full:
                    add("other_intent_rank_no_whole")
                    if not t.get("uninformative"): add("rank_excluding_new_finance_all_amounts_unknown")
                    if details:
                        seconds=rank["age_seconds"]
                        add("age_" + ("lt1m" if seconds<60 else "lt1h" if seconds<3600 else "lt6h" if seconds<21600 else "ge6h"))
                    add("from_another_chain" if rank["prior_intent"] in BRANCHES else "from_standard_task")
        if details: examples.append(dict(id=r["id"],intent=r["intent"],steps=matches,whole=full[-1]["id"] if full else None))
    for group in panels.values():
        require(group["any_precedent"]==group["same_whole"]+group["only_steps"],"duplicate count")
        require(group["other_intent_rank_no_whole"]<=group["other_intent_rank"]<=group["nonempty_independent"],"rank count")
    return dict(panels=dict(panels),paths=[dict(earlier=a,later=b,tool=c,calls=n)
                  for (a,b,c),n in paths.most_common()]),examples

def check_independent(panels,n):
    second=independent.audit(OUT)
    require(second["requests"]==n,"independent count")
    pairs=[("chain",second["overall"])]
    for key,template in [("by_domain","{}_chain"),("by_intent","{}"),("by_week","chain/week/{}"),
                         ("by_domain_week","chain/domain_week/{}"),("by_tenant","chain/tenant/{}")]:
        pairs.extend((template.format(label),v) for label,v in second[key].items())
    for label,event in pairs:
        for a,b in [("eligible","nonempty_independent"),("same_whole","same_whole"),("cross","other_intent_rank"),
                    ("cross_no_whole","other_intent_rank_no_whole"),("from_standard_task","from_standard_task"),
                    ("from_another_chain","from_another_chain")]:
            require(event[a]==panels[label][b],"independent disagreement "+label+" "+a)
    return second

def inputs(rows):
    members,added,levels=plan()
    require(members==data(OUT/"users.json")["additional"] and objects()==data(OUT/"objects.json"),"membership")
    require(levels==data(OUT/"levels.json"),"nested counts")
    membership={u["user"]:i for i,group in enumerate(members,1) for u in group["users"]}
    require([r for r in rows if r["user"] in membership]==added,"generated questions")
    return membership,levels

def verify():
    rows,trace,s=replay.audit()
    membership,levels=inputs(rows)
    catalog=dict(users=len({r["user"] for r in rows}),intents=len({r["intent"] for r in rows}),
                 distinct_texts=len({r["text"] for r in rows}),
                 terms=len({canon([r["object"],r["intent"],r["params"]]) for r in rows}))
    records=list(compact(rows,trace,membership))
    del rows
    snapshots=[]
    for level in levels:
        v=[(r,t) for r,t in records if r["wave"]<=level["wave"]]
        require(len(v)==level["count"],"membership count")
        metrics,examples=measure(v,details=level==levels[-1])
        p=metrics["panels"]
        if level["wave"]==0:
            old=data(replay.PREV/"quality.json")["panels"]
            for key in ("all","wiki","filings","chain","wiki_chain","filings_chain"):
                require(all(p[key][k]==n for k,n in old[key].items()),"old panel drift "+key)
        snapshots.append(dict(**level,users=len({r["user"] for r,t in v}),panels={k:p[k] for k in (
            "all","wiki","filings","chain","wiki_chain","filings_chain","old_intents","new_intents",
            "retained_targets","added_targets") if k in p}))
    require(p["all"]["requests"]==len(records) and p["all"]["sql_calls"]==s["sql_calls"],"count")
    require(p["chain"]["two_calls"]==s["dependent"]["executed"],"dependent count")
    independent_result=check_independent(p,len(records))
    lines(OUT/"precedents.jsonl.gz",examples)
    sources=["scale/quality.py","scale/independent.py","chain/quality.py","live/quality.py","scale/MEASURES.md"]
    result=dict(**metrics,**catalog,levels=snapshots,independent=independent_result,
                trace_sha256=s["trace_sha256"],code={k:digest(HISTORY/k) for k in sources},
                precedents_sha256=digest(OUT/"precedents.jsonl.gz"))
    save(OUT/"quality.json",result)
    return result

if __name__=="__main__": print(verify()["panels"]["chain"])
