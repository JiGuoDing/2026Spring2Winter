"""Same workload. Compare a single latest nonempty observation for each table."""
from collections import Counter,defaultdict
import json
from pathlib import Path
from live.generate import OUT,save,canon,params_for,language,digest
from live.replay import audit,require
from live.quality import answer_hash,step_identity

def run():
    rows,trace,d=audit("dual")
    prev=defaultdict(list)
    pairs=[]
    for r,a in zip(rows,trace,strict=True):
        if r["action"]!="independent" or r["scope"]!="wiki": continue
        for s in a["steps"]:
            if not s["rows"]: continue
            tool=s["tool"]
            key=r["tenant"],r["object"],tool,canon(params_for(r,tool))
            if r["intent"] in language.BRIEFS:
                prior=next(((p,t) for p,t in reversed(prev[key]) if p["user"]!=r["user"]
                       and p["intent"]!=r["intent"] and p["at"]<r["at"]),None)
                if prior:
                    p,t=prior
                    same=step_identity(p,t)==step_identity(r,s)
                    equal=answer_hash(t)==answer_hash(s)
                    require(not same or equal,"inconsistent trace")
                    events=None
                    if r["intent"]=="topics_brief":
                        events=s["group_revision_count"]-t["group_revision_count"]
                        require(events>=0,"revision counter regressed")
                    pairs.append(dict(intent=r["intent"],tool=tool,previous=p["id"],current=r["id"],
                         same_clock_and_window=same,equal_rows=equal,revision_delta_in_group=events))
            prev[key].append((r,s))
    q=json.loads((OUT/"overlap.json").read_bytes())
    require(q["trace"]==d["trace_sha256"],"trace")
    counts={}
    for k in language.BRIEFS:
        subset=[p for p in pairs if p["intent"]==k]
        diff=[p for p in subset if not p["same_clock_and_window"]]
        require(len(set(p["current"] for p in subset))==q["requests"][k]["slots"],"count drift")
        counts[k]=dict(latest_pairs=len(subset),different_state=len(diff),
            equal_rows_despite_state_change=sum(p["equal_rows"] for p in diff),
            actual_group_revisions=sum(bool(p["revision_delta_in_group"]) for p in diff))
    save(OUT/"transitions.json",dict(trace=d["trace_sha256"],source=digest(Path(__file__)),
                                    counts=counts,pairs=pairs))
    print(counts)
if __name__=="__main__":
    run()
