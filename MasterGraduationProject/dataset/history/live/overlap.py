"""Diagnose where two-table tasks stop sharing calculations in one frozen trace."""
from collections import Counter, defaultdict
from pathlib import Path
import json
from live.generate import OUT,save,canon,params_for,language,digest
from live.replay import audit,require
from live.quality import step_identity,answer_hash

def collect(rows,trace):
    earlier=defaultdict(list)
    counts={k:Counter() for k in language.BRIEFS}
    table=defaultdict(Counter)
    cases=[]
    for r,a in zip(rows,trace,strict=True):
        require((r["id"],r["at"])==(a["id"],a["at"]),"alignment")
        if r["scope"]!="wiki" or r["action"]!="independent" or a["status"]=="denied": continue
        intent=r["intent"]
        flags=set()
        for s in a["steps"]:
            tool=s["tool"]
            key=(r["tenant"],tool)
            slots=canon(params_for(r,tool))
            identity=step_identity(r,s)
            if intent in counts:
                stages={"considered"}
                if s["rows"]:
                    stages.add("nonempty")
                    candidates=[p for p in earlier[key] if p[0]["user"]!=r["user"]
                                and p[0]["intent"]!=intent and p[0]["at"]<r["at"]]
                    if candidates: stages.add("tool")
                    candidates=[p for p in candidates if p[0]["object"]==r["object"]]
                    if candidates: stages.add("object")
                    candidates=[p for p in candidates if p[1]==slots]
                    if candidates:
                        stages.add("slots")
                        prev,_,old_id,old_hash=candidates[-1]
                        if identity!=old_id:
                            stages.add("latest_different_clock_or_window")
                            if answer_hash(s)!=old_hash: stages.add("different_rows_on_latest_other_clock")
                    same=[p for p in candidates if p[2]==identity]
                    if same:
                        require(all(p[3]==answer_hash(s) for p in same),"same inputs with different answers")
                        stages.add("exact")
                        p=same[-1][0]
                        cases.append(dict(earlier=p["id"],later=r["id"],tool=tool,prior=p["intent"],
                            intent=intent,rows=len(s["rows"]),sha256=answer_hash(s)))
                flags.update(stages)
                table[intent+"/"+tool].update(sorted(stages))
            if s["rows"]:
                earlier[key].append((r,slots,identity,answer_hash(s)))
        if intent in counts:
            counts[intent].update(sorted(flags))
    return dict(requests=counts,steps=dict(table),cases=cases)

def run():
    rows,trace,d=audit("dual")
    findings=collect(rows,trace)
    q=json.loads((OUT/"quality.json").read_bytes())
    require(q["trace_sha256"]==d["trace_sha256"],"other trace")
    for k,values in findings["requests"].items():
        ref=q["live"]["panels"][k]
        require(ref["independent"]==values["considered"] and ref.get("cross_intent_requests",0)==values["exact"],"cross check")
    findings.update(script=digest(Path(__file__)),quality=digest(OUT/"quality.json"),trace=d["trace_sha256"])
    save(OUT/"overlap.json",findings)
    print(findings["requests"])

if __name__=="__main__":
    run()
