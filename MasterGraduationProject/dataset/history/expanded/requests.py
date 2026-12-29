"""Count separate users asking independently, once per current request."""
from collections import Counter,defaultdict
from pathlib import Path
from hashlib import sha256
import json

from expanded.generate import OUT,save,canon,digest,lines
from expanded.quality import days
from expanded.replay import audit,require

def compare(rows,trace):
    history=defaultdict(list)
    complete=defaultdict(list)
    calls=Counter()
    users=Counter()
    pairs=[]
    for r,a in zip(rows,trace,strict=True):
        require(r["id"]==a["id"],"order")
        if r["action"]!="independent" or a["status"]=="denied": continue
        users["authorized_independent"]+=1
        keys=[]
        evidence=[]
        labels=[r["mode"],"all"]+(["updating"] if r["mode"]!="opening" else [])
        def add(field):
            for label in labels: calls[label,field]+=1
        add("requests")
        for s in a["steps"]:
            require(s["sql_calls"]==1 and s["verified"],"execution")
            cutoff={"opening":"2025-02-01","daily":r["at"][:10],"arrival":s["snapshot"],
                    "filings":s["snapshot"]}[r["mode"]]
            bindings={k:v for k,v in s["bindings"].items() if k not in ("tenant","clock")}
            key=(r["tenant"],s["tool"],r["object"],canon(r["params"]),cutoff,canon(bindings))
            keys.append(key)
            if not s["rows"]: continue
            h=sha256(canon([s["columns"],s["rows"]]).encode()).hexdigest()
            prior=[(p,b) for p,b in history[key] if p["user"]!=r["user"]]
            if prior:
                require(all(b==h for p,b in prior),"different earlier result")
                add("calls_with_precedent")
                earlier=prior[-1][0]
                other_wording=next((p["id"] for p,b in reversed(prior) if p["text"]!=r["text"]),None)
                evidence.append(dict(tool=s["tool"],prior=earlier["id"],other_wording=other_wording))
            history[key].append((r,h))
        if not evidence and not any(s["rows"] for s in a["steps"]): continue
        add("at_least_one_nonempty")
        full_key=(r["intent"],tuple(keys))
        other=[p for p in complete[full_key] if p["user"]!=r["user"]]
        full=None
        alternative=None
        if other:
            require(evidence,"no qualifying step")
            add("whole")
            full=other[-1]["id"]
            alternative=next((p["id"] for p in reversed(other) if p["text"]!=r["text"]),None)
            if alternative: add("whole_different_wording")
            if all(s["rows"] for s in a["steps"]): add("whole_all_tables_nonempty")
        complete[full_key].append(r)
        if evidence:
            add("any_call")
            if not other: add("only_at_call_level")
            pairs.append(dict(id=r["id"],mode=r["mode"],matches=evidence,whole=full,alternate=alternative))
    panels=defaultdict(dict)
    for (k,m),v in calls.items(): panels[k][m]=v
    require(users["authorized_independent"]==panels["all"]["requests"],"lost request")
    return dict(panels),pairs

def run():
    rows,trace,info=audit("dual")
    days()
    panels,pairs=compare(rows,trace)
    q=json.loads((OUT/"quality.json").read_bytes())
    for k,d in panels.items():
        require(d["calls_with_precedent"]==q["after"]["counts"][k]["cross_user_independent"],"step counts")
    target=OUT/"precedents.jsonl.gz"
    lines(target,pairs)
    save(OUT/"requests_audit.json",dict(counts=panels,pairs_sha256=digest(target),code=digest(Path(__file__)),
                                      ordered_result_sha256=info["ordered_result_sha256"]))
    return panels

if __name__=="__main__":
    print(run())
