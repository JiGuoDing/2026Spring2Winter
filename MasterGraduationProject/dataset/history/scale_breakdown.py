"""Summarize tool concentration from the signed release, without changing it."""
from collections import Counter,defaultdict
from pathlib import Path
from scale.generate import BRANCHES,HISTORY,OUT,data,digest,save
from scale.replay import stream
from unified.replay import require

def collect():
    release=data(OUT/"distribution.json")["index"]
    pins={}
    for name in ("bindings.jsonl.gz","requests.jsonl.gz","precedents.jsonl.gz","quality.json"):
        p=OUT/name
        key=p.relative_to(HISTORY).as_posix()
        pins[name]=digest(p)
        for files in release["files"].values():
            if key in files:
                require(files[key]==[p.stat().st_size,pins[name]],"source drift")
                break
        else: raise ValueError(key)
    q=data(OUT/"quality.json")
    choices=defaultdict(set)
    actual=Counter()
    scopes=defaultdict(Counter)
    labels=Counter()
    pairs=Counter()
    perweek=defaultdict(Counter)
    examples={}
    groups={}
    for r,b in zip(stream(OUT/"requests.jsonl.gz"),stream(OUT/"bindings.jsonl.gz"),strict=True):
        require(r["id"]==b["id"] and r["id"] not in groups,"request join")
        for tool in b["steps"]:
            choices[tool].add(b["intent"])
            actual[tool]+=1
        groups[r["id"]]=(str((int(r["at"][8:10])-1)//7+1),b["scope"],len(b["steps"]))
    n=0
    for e in stream(OUT/"precedents.jsonl.gz"):
        steps=[m for m in e["steps"] if m["different_intent"]]
        if e["whole"] or not steps: continue
        n+=1
        keys=sorted({s["tool"] for s in steps})
        week,domain,depth=groups[e["id"]]
        labels.update(keys)
        pairs[tuple(keys)]+=1
        for k in keys:
            perweek[k][week]+=1
            scopes[k]["multi_step" if depth>1 else "single"]+=1
        if e["intent"] in BRANCHES:
            m=steps[0]
            if m["prior_intent"] in BRANCHES:
                examples.setdefault(domain,dict(source=m["prior"],target=e["id"],tool=m["tool"],
                    seconds=m["age_seconds"],result_sha256=m["result_sha256"]))
    require(n==q["panels"]["all"]["cross_without_whole"],"wrong total")
    top=[k for k,_ in labels.most_common(4)]
    return dict(release= digest(OUT/"distribution.json"),source=pins,script=digest(Path(__file__)),
                tools=len(choices),intents_per_tool=Counter(len(v) for v in choices.values()),
                structurally_shared=sum(len(v)>1 for v in choices.values()),observed=len(labels),
                only_count_one_request=n,top_four=top,
                requests_with_any_top_four=sum(c for keys,c in pairs.items() if set(keys).intersection(top)),
                tools_observed_every_week=sum(len(c)==4 for c in perweek.values()),
                first_chain_examples=examples,
                matched_sets=[dict(tools=keys,requests=c) for keys,c in pairs.most_common()],
                table={k:dict(intents=sorted(choices[k]),planned=actual[k],requests=labels[k],
                              week=perweek[k],depth=scopes[k]) for k in sorted(choices)})

if __name__=="__main__":
    result=collect()
    save(HISTORY/"results/scale_breakdown.json",result)
    print({k:v for k,v in result.items() if k not in ("table","source","matched_sets")})
