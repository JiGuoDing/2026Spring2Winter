"""Streaming audit of real grow29 filing calls. No answer is consulted to admit an input candidate."""
from collections import Counter,defaultdict
from itertools import groupby
from hashlib import sha256
from pathlib import Path
import argparse
import gzip
import json

from filing_equiv30 import D,RESULTS,MODES,PARENTS,ROLLING,FilingKeys,need,digest,fp,utc,checked
from stability29 import REVIEW

GROW = "b401b2c00887bbf8743fa441327e69f411135f42d3ddf1659bc746138b67a623"
OLD = "1f41f75abb34c307d66eb8af5c93c635a0d259a94b66b3d4d4c88a060559c4f8"
R = RESULTS/"grow29"
WEAK = ("omit_expiry","omit_visibility")
FIELDS = ("observations","empty","nonempty","prior","cross_user","cross_intent",
          "nonempty_prior","nonempty_cross_user","nonempty_cross_intent","any_conflict",
          "missed_equal","missed_equal_cross_user","missed_equal_cross_intent",
          "missed_nonempty_cross_intent")


class Prior:
    """Two witnesses per intent suffice for exact existence with one excluded user."""
    __slots__ = ("users","first","example","conflict")
    def __init__(self):
        self.users = {}
        self.first = self.example = None
        self.conflict = False

    def add(self,r,out):
        owners = self.users.setdefault(r["intent"],[])
        if len(owners)<2 and r["user"] not in owners:
            owners.append(r["user"])
        if self.first is None:
            self.first,self.example = out,r["id"]
        elif out!=self.first:
            self.conflict = True

    def flags(self,r):
        result = {"prior"}
        for intent,users in self.users.items():
            if len(users)>1 or users[0]!=r["user"]:
                result.add("cross_user")
                if intent!=r["intent"]:
                    result.add("cross_intent")
                    break
        return result


def sources(summary):
    names = ["requests.jsonl.gz","bindings.jsonl.gz","trace.jsonl.gz"]
    for name in names:
        need(digest(R/name)==summary["files"][name],"changed "+name)
    n,prev = 0,("","")
    with gzip.open(R/names[0],"rb") as a,gzip.open(R/names[1],"rb") as b,gzip.open(R/names[2],"rb") as c:
        for line,detail,trace in zip(a,b,c,strict=True):
            n+=1
            args = json.loads(detail)
            if args["scope"]!="filings":
                continue
            req = json.loads(line)
            pos = req["at"],req["id"]
            need(req["id"]==args["id"] and pos>prev,"order")
            prev = pos
            yield req|args,json.loads(trace)
    need(n==summary["counts"]["combined"]["requests"],"incomplete stream")


def validate(pre,r,t,s,pos,index):
    tool = s["tool"]
    need(tool==r["steps"][pos] and t["id"]==r["id"] and t["at"]==r["at"] and s["verified"]
         and "error" not in s,"execution identity")
    if pre is None:
        need(not index.active(r["tenant"],utc(r["at"])) and s["status"]=="denied"
             and not s["rows"] and s["sql_calls"]==0 and len(t["steps"])==1,"unexpected denied record")
        return
    group = r["object"]
    v = pre.state
    extra = {} if group=="all" else {"members":index.rosters[group]}
    need(s["sql_calls"]==1 and s["portfolio"]==group and s["portfolio_sha256"]==v.roster
         and s["scope_bindings"]==extra and s["portfolio_size"]==len({c for c,_ in v.owners})
         and s["snapshot"]==f'filings-v2/{r["at"][:10]}/{v.original_stamp}'
         and s["visible_reports"]==len(v.visible) and s["pending_corrections"]==sum(bool(h) for a,ts,h in v.visible)
         and s["sql_sha256"]==index.hashes[tool][0] and s["scoped_sql_sha256"]==index.hashes[tool][int(group!="all")]
         and len(s["reference_sha256"])==64 and s["status"]==("ok" if s["rows"] else "empty"),"receipt contract")
    if tool in PARENTS:
        prev = t["steps"][0]
        need(pos==1 and prev["tool"]==PARENTS[tool] and prev["snapshot"]==s["snapshot"]
             and prev["rows"] and [a[:2] for a in prev["rows"]]==s["bindings"]["reports"],"lineage")
        if "source_tool" in s:
            need(s["source_tool"]==prev["tool"] and s["source_rows_sha256"]==prev["reference_sha256"],"source")
    for row in s["rows"]:
        need(len(row)==len(s["columns"]) and all(type(x) in (str,int,bool,type(None)) for x in row),
             "unexpected numeric conversion")


def metrics(flags,nonempty,oracle,conflict):
    found = set(flags)
    if nonempty:
        found.update("nonempty_"+k for k in flags)
    if conflict:
        found.add("any_conflict")
    if "prior" in oracle and "prior" not in flags:
        found.add("missed_equal")
    for key in ("cross_user","cross_intent"):
        if key in oracle and key not in flags:
            found.add("missed_equal_"+key)
            if key=="cross_intent" and nonempty:
                found.add("missed_nonempty_cross_intent")
    return found


def analyze():
    summary = checked("grow29/summary.json",GROW)
    proof = json.loads((D/"private/grow29/verified.json").read_bytes())
    need(proof["summary_sha256"]==GROW and proof["full_trigger_replay"] and proof["ordered_prior_bytes"],
         "unverified stream")
    old = checked("stability29_steps_grow29.json",OLD)["results"]
    index = FilingKeys()
    counters = defaultdict(Counter)
    history = {mode:defaultdict(Prior) for mode in (*MODES,*WEAK)}
    oracle = defaultdict(Prior)
    examples = {}
    totals = Counter()
    positions = Counter()
    clock_ties = 0
    for _,group in groupby(sources(summary),key=lambda row:row[0]["at"]):
        pending = []
        requests = list(group)
        clock_ties += int(len(requests)>1)
        for r,t in requests:
            totals["requests"]+=1
            totals[t["status"]]+=1
            per_request = defaultdict(set)
            per_oracle = set()
            nonempty_cross_intent_oracle = False
            for pos,s in enumerate(t["steps"]):
                # Only the business context and already-bound arguments are made available.
                # The old code recorded a denied stub instead of executing SQL.
                tool = s["tool"]
                bound = s.get("bindings",{})
                pre = index.prepare(r,tool,bound)
                if pre is None:
                    validate(pre,r,t,s,pos,index)
                    continue
                broad = fp([r["tenant"],index.active(r["tenant"],utc(r["at"])),r["object"],tool,
                            {k:v for k,v in bound.items() if k!="clock"}])
                keys = dict(pre.keys,omit_expiry=pre.diagnostic_no_expiry,omit_visibility=broad)
                priors = {m:history[m].get(k) for m,k in keys.items()}
                # All decisions precede output, status and receipt comparison.
                signals = {m:previous.flags(r) if previous else set() for m,previous in priors.items()}
                validate(pre,r,t,s,pos,index)
                out = fp([s["status"],s["columns"],s["rows"]])
                nonempty = bool(s["rows"])
                totals["steps"]+=1
                totals["empty_steps"]+=not nonempty
                positions[tool]+=1
                prior_equal = oracle.get((broad,out))
                posthoc = prior_equal.flags(r) if prior_equal else set()
                per_oracle.update(posthoc)
                nonempty_cross_intent_oracle |= nonempty and "cross_intent" in posthoc
                for m,prev in priors.items():
                    conflict = prev and (prev.conflict or prev.first!=out)
                    if conflict and m not in examples and prev.first!=out:
                        examples[m]=dict(source=prev.example,target=r["id"],tool=tool,
                                         at=r["at"],source_output=prev.first.hex(),target_output=out.hex())
                    facts = metrics(signals[m],nonempty,posthoc,conflict)
                    per_request[m].update(facts)
                    facts.update(("observations","nonempty" if nonempty else "empty"))
                    for label in ("all_steps",tool,"position_"+str(pos+1)):
                        counters[m,label].update(facts)
                if r["action"]!=REVIEW:
                    pending.append((r,keys,broad,out))
            for m in history:
                facts = per_request[m]
                # A request may have an equivalent match on a different step.
                # For request-level misses evaluate the union before taking differences.
                facts.difference_update(k for k in FIELDS if k.startswith("missed"))
                for k in ("prior","cross_user","cross_intent"):
                    if k in per_oracle and k not in facts:
                        facts.add("missed_equal" if k=="prior" else "missed_equal_"+k)
                if nonempty_cross_intent_oracle and "nonempty_cross_intent" not in facts:
                    facts.add("missed_nonempty_cross_intent")
                facts.add("observations")
                if t["status"]!="denied":
                    facts.add("nonempty" if t["status"]=="ok" else "empty")
                for label in ("all_requests",r["tenant"],"week_"+str((int(r["at"][8:10])-1)//7+1),
                              "review" if r["action"]==REVIEW else "regular"):
                    counters[m,label].update(facts)
        # Arrival groups are atomic. No same-time source, including another step in this request.
        # An exact clock binds this group, so older literal keys can be discarded.
        history["literal"].clear()
        for r,keys,broad,out in pending:
            for m,key in keys.items():
                history[m][key].add(r,out)
            oracle[broad,out].add(r,out)
    expected = summary["counts"]["combined"]
    need(totals["requests"]==expected["by_domain"]["filings"] and
         positions=={k:v for k,v in expected["by_tool"].items() if k.startswith("filings/")},"omitted step")
    for m in MODES:
        need(not counters[m,"all_steps"]["any_conflict"],"different results for "+m)
    for m in ("literal","same_snapshot","verified"):
        reg = old["same_snapshot" if m=="verified" else m]["groups"]["all/filings"]
        for k in ("cross_user","cross_intent"):
            need(counters[m,"all_steps"]["nonempty_"+k]==reg[k+"_steps"]
                 and counters[m,"all_requests"]["nonempty_"+k]==reg[k],"old metrics "+k)
    groups = {m:{label:{k:c[k] for k in FIELDS} for (mode,label),c in counters.items() if mode==m}
              for m in history}
    for m in groups:
        for name in index.sql:
            groups[m].setdefault(name,dict.fromkeys(FIELDS,0))
    return dict(summary_sha256=GROW,old_sha256=OLD,inputs={name:digest(D/name)
                for name in ("filing_equiv30.py","filing_equiv30_audit.py","private/grow29/verified.json")},
                totals=totals,same_time_groups=clock_ties,groups=groups,unsafe_examples=examples,
                definitions={
                    "population":"All grow29 filing requests, including denied and empty. Steps include authorized empty results. A prior is a strictly earlier non-review call in the same active grant, tenant and roster. Arrival is not completion.",
                    "metrics":"Count later steps or requests once, never pairs. cross_user excludes the target user. cross_intent additionally requires a different business intent on the same earlier observation. Nonempty variants filter after evaluation for comparability with the previous report.",
                    "conflicts":"Any earlier regular source with different status, ordered columns or typed rows on the selected candidate key. No output decides candidate membership. Earlier empty results are not hidden. Unsafe modes are counterexamples only.",
                    "missed":"Post-hoc equal outputs with the same tool, tenant, authorization, portfolio and ordered non-clock bindings, but no candidate on this key. These can be coincidences, not demonstrated safe reuse. Request misses compare existence on any step.",
                    "rules":"Literal binds clock. Same_snapshot binds visible information and UTC date. Verified adds the rolling notice lower bound. Event permits date changes only if visible events and window membership are unchanged. Omit_expiry is event without the rolling bound. Omit_visibility drops all temporal information except active grant.",
                    "scope":"Immutable release. Per-call prerequisites and parent validation remain mandatory. No performance or final answer claims."
                })


def write(result,name,save):
    data = (json.dumps(result,sort_keys=True,ensure_ascii=False,separators=(",",":"))+"\n").encode()
    target = RESULTS/name
    if save and not target.exists():
        with target.open("xb") as f:
            f.write(data)
    if target.exists():
        need(target.read_bytes()==data,"report drift "+name)
    print(sha256(data).hexdigest())


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--save",action="store_true")
    args = parser.parse_args()
    result = analyze()
    print(result["totals"])
    for mode,table in result["groups"].items():
        print(mode,table["all_requests"],table["all_steps"])
    write(result,"filing_equiv30_grow29.json",args.save)
