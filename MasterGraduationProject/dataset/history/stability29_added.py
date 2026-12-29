"""Check which earlier users can supply matching steps to which targets.
Runs on one unchanged release. Unknown source groups and same-time arrivals never count.
"""
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path
from hashlib import sha256
import argparse
import json

from stability29 import (D,R,PINS,MARKERS,MODES,REVIEW,DAY,cohorts,stream,item,read,digest,need)
from stability29_steps import signatures,matches,GROWTH

VERSION = "grow29"
METRICS = ("cross_user","cross_intent","cross_intent_non_growth","cross_intent_neither_rank",
           "independent_both_cross_intent")
SETS = ("original_only","added_only","both","either","original","added")
BASELINE = "original"
NEW = "added"


def bucket(x):
    return BASELINE if x.wave == 12 else NEW


def classify(flags):
    counts = Counter(requests=1)
    for k in METRICS:
        old = k in flags[BASELINE]
        new = k in flags[NEW]
        if old:
            counts[k+"/original"] += 1
        if new:
            counts[k+"/added"] += 1
        if old or new:
            counts[k+"/either"] += 1
            tag = "both" if old and new else "original_only" if old else "added_only"
            counts[k+"/"+tag] += 1
    return counts


def analyze():
    directory = R/VERSION
    summary = read(directory/"summary.json")
    proof = read(MARKERS[VERSION])
    need(proof["summary_sha256"] == digest(directory/"summary.json") and proof["full_trigger_replay"]
         and digest(directory/"users.json") == summary["files"]["users.json"]
         and all(digest(D/n)==h for n,h in PINS.items()),"fresh verified release required")
    members = cohorts(read(directory/"users.json"),summary["waves"])
    need(max(members.values()) == 23, "incomplete user set")
    rules = [(a,b,datetime.fromisoformat(lo),datetime.fromisoformat(hi))
             for a,b,lo,hi in read(R/"filing_business_v1.json")["report"]["rules"]]
    history = {m:defaultdict(list) for m in MODES}
    results = {m:defaultdict(Counter) for m in MODES}
    origins = {}
    day = ""
    for r,t in stream(directory,summary,members):
        x = item(r,t,members[r["user"]],rules,origins)
        when = datetime.fromisoformat(x.at[:-1])
        if day != x.at[:10]:
            day = x.at[:10]
            cutoff = str((when-DAY).date())
            for m,h in history.items():
                history[m] = defaultdict(list,{k:v for k,v in h.items() if v[-1][0].at[:10] >= cutoff})
        grants = [(lo.isoformat(),hi.isoformat()) for a,b,lo,hi in rules
                  if a==x.tenant and b==x.domain and lo<=when<hi]
        steps = signatures(x,t["steps"],grants)
        for mode,h in history.items():
            flags = {BASELINE:set(),NEW:set()}
            for i,s in enumerate(steps):
                for prior in h.get(s[1][mode],()):
                    onset,_ = matches(x,i,s,[prior])
                    flags[bucket(prior[0])].update(onset)
            counts = classify(flags)
            counts[x.status] += 1
            names = ["all","week/"+str((when.day-1)//7+1),
                     "regular" if x.action!=REVIEW else "review"]
            if x.action!=REVIEW and x.first!=GROWTH:
                names.append("regular_without_growth")
            for name in names:
                for domain in ("all",x.domain):
                    results[mode][bucket(x)+"/"+name+"/"+domain].update(counts)
            if x.status == "ok" and x.action != REVIEW:
                for i,s in enumerate(steps):
                    if s[-1]:
                        h[s[1][mode]].append((x,i,s[2]))
    fields = ["requests","ok","empty","denied"]+[k+"/"+tag for k in METRICS for tag in SETS]
    return dict(release=VERSION,summary_sha256=proof["summary_sha256"],receipt_sha256=digest(MARKERS[VERSION]),
                scripts={n:digest(D/n) for n in ("stability29.py","stability29_steps.py","stability29_added.py")},
                groups={m:{k:{f:v[f] for f in fields} for k,v in g.items()} for m,g in results.items()},
                definitions={
                    "targets":"Original = original 900 target users. Added = 660 new target users. Tally all requests including denied and empty. All modes use the same arrival order, grants, execution and step comparisons as stability29_steps.py.",
                    "sources":"Original and added count qualifying earlier source groups for the named indicator separately, both may qualify. Either counts their union. Original_only, added_only and both partition that union. A target is counted at most once per metric. For original targets, added_only gives the change caused by earlier arrivals from added users.",
                    "non_growth":"An eligible match on a tool other than growth_top, including cases also matching growth_top. Regular_without_growth filters out planned reviews and requests starting with growth_top, hence has a different denominator. No cache hits or savings estimated.",
                })


def check(result,full):
    need(result["summary_sha256"] == full["release_summary"] and
         result["scripts"]["stability29_steps.py"] == full["script"], "different inputs")
    for m,counts in result["groups"].items():
        groups = full["results"][m]["groups"]
        for domain in ("all","filings","wiki"):
            old,new = (counts[label+"/all/"+domain] for label in (BASELINE,NEW))
            for k in METRICS:
                need(old[k+"/original"] == groups["cumulative/12/"+domain][k] and
                     new[k+"/original"] == sum(groups[f"base_sources/{i}/"+domain][k] for i in range(13,24))
                     and new[k+"/either"] == groups["added/"+domain][k]
                     and old[k+"/either"]+new[k+"/either"] == groups["all/"+domain][k], "source split "+k)
                for row in (old,new):
                    need(row[k+"/either"] == sum(row[k+"/"+s] for s in SETS[:3]),"partition")
            need(old["requests"]+new["requests"] == groups["all/"+domain]["requests"],"total")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--save",action="store_true")
    args = parser.parse_args()
    result = analyze()
    source = R/"stability29_steps_grow29.json"
    check(result,read(source))
    result["step_report_sha256"] = digest(source)
    data = (json.dumps(result,sort_keys=True,separators=(",",":"))+"\n").encode()
    target = R/"stability29_added_grow29.json"
    if args.save and not target.exists():
        with target.open("xb") as f:
            f.write(data)
    if target.exists():
        need(data == target.read_bytes(),"report changed")
    print(sha256(data).hexdigest())


if __name__=="__main__":
    main()
