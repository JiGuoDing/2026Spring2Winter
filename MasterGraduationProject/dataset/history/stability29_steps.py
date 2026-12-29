"""All actually executed SQL steps on the unmodified February stream.

Run after stability29.py with identical arguments. Counts are descriptive, not cache hits.
No database, process management or third-party library is required.
"""
from collections import Counter, defaultdict
from datetime import datetime
from hashlib import sha256
from pathlib import Path
import argparse
import json

from stability29 import (
    D, R, BASE, MARKERS, PINS, MODES, STRICT, STANDARD, STATE, REVIEW, DOMAINS, DAY,
    cohorts, stream, item, fp, digest, read, need, concentration,
)

GROWTH = "growth_top"
CAPITAL = "filings/working_capital"
DIAGNOSTICS = {"host", "sql_ms", "elapsed_with_reference_ms", "reference_sha256",
               "verification", "verified", "null_cells", "sql_calls", "rows", "columns"}
STEP = ("executed", "nonempty", "empty_step", "input_output_conflict", "cross_user",
        "cross_intent", "cross_intent_from_first", "cross_intent_from_second",
        "independent_both_cross_intent")
REQUEST = ("requests", "ok", "empty", "denied", "two_steps", "executed_steps",
           "nonempty_steps", "cross_user_steps", "cross_intent_steps", "cross_user",
           "cross_intent", "independent_both_cross_intent", "first_first_cross_user",
           "first_first_cross_intent", "additional_cross_intent", "cross_intent_non_growth",
           "cross_intent_neither_rank", "cross_intent_two_steps", "cross_intent_new_whole_two_steps",
           "independent_both_new_whole_two_steps", "earlier_whole", "input_output_conflict")


def signatures(x, steps, grants):
    """Keep all receipt inputs, including source-row bindings for dependent tools."""
    need(len(steps) in (1, 2), "step count")
    if x.status == "denied":
        need(len(steps) == 1 and not grants, "denied follow-up")
        return []
    need(grants, "missing grant")
    out = []
    for i, s in enumerate(steps):
        tool = s["tool"]
        need(s["status"] in ("ok","empty") and s["verified"] and s["sql_calls"] == 1
             and (s["status"] == "ok") == bool(s["rows"]) and len(s["sql_sha256"]) == 64
             and len(s["reference_sha256"]) == 64, "step evidence")
        if "source_tool" in s:
            need(i == 1 and s["source_tool"] == steps[0]["tool"] and s["source_rows_sha256"]
                 and s.get("source_snapshot", steps[0]["snapshot"]) == steps[0]["snapshot"], "lineage")
        data = {k:v for k,v in s.items() if k not in DIAGNOSTICS}
        data["bindings"] = s["bindings"].copy()
        extra = clock = None
        if x.domain == "wiki":
            when = datetime.fromisoformat(x.at[:-1])
            if i == 0 and x.action == REVIEW:
                when -= DAY
            need(s.get("origin_tenant", x.tenant) == x.tenant and s["scope"] == steps[0]["scope"]
                 and s["scope_sha256"] and s["scope_size"] == steps[0]["scope_size"]
                 and str(when.date()) in s["snapshot"] and s["as_of"][:10] == str(when.date()),
                 "wiki scope or date")
            if tool == GROWTH:
                need(i == 0 and s["sql_sha256"] == PINS["business/growth_top.sql"], "growth SQL")
                extra = fp(data.pop("input_snapshot"))
        else:
            clock = data["bindings"].pop("clock")
            need(clock == x.at and s["portfolio"] == steps[0]["portfolio"]
                 and s["portfolio_sha256"] == steps[0]["portfolio_sha256"]
                 and s["bindings"]["tenant"] == x.tenant and s["snapshot"] == steps[0]["snapshot"]
                 and s["snapshot"].startswith("filings-v2/"+x.at[:10]+"/"), "filings scope or clock")
        key = fp([x.tenant, x.domain, grants, data])
        keys = {STRICT:(key, extra, clock), STANDARD:(key, None, clock), STATE:(key, None, None)}
        out.append((tool, keys, fp([s["columns"], s["rows"]]), bool(s["rows"])))
    return out


def matches(x, i, step, history):
    """Return first source wave per indicator and indicators restricted to own wave."""
    tool, _, result, ok = step
    onset, within = {}, set()
    if not ok:
        return onset, within
    def mark(k):
        if k not in onset or y.wave < onset[k]:
            onset[k] = y.wave
        if y.wave == x.wave:
            within.add(k)
    for y, j, value in history:
        if y.at >= x.at or y.action == REVIEW or y.status != "ok":
            continue
        if value != result:
            mark("input_output_conflict")
            continue
        if y.user == x.user:
            continue
        mark("cross_user")
        if i == j == 0:
            mark("first_first_cross_user")
        if y.intent == x.intent:
            continue
        mark("cross_intent")
        if i == j == 0:
            mark("first_first_cross_intent")
        mark("cross_intent_from_first" if j == 0 else "cross_intent_from_second")
        if tool != GROWTH:
            mark("cross_intent_non_growth")
            if tool != CAPITAL:
                mark("cross_intent_neither_rank")
        if x.action == y.action == "independent":
            mark("independent_both_cross_intent")
    return onset, within


def summarize(x, steps, found, previous, level):
    raw = set()
    counts = Counter(requests=1, executed_steps=len(steps), two_steps=int(len(steps)==2),
                     nonempty_steps=sum(s[-1] for s in steps))
    counts[x.status] = 1
    for onset, within in found:
        flags = within if level is None else {k for k,w in onset.items() if w <= level}
        raw.update(flags)
        for k in ("cross_user", "cross_intent"):
            if k in flags:
                counts[k+"_steps"] += 1
    if any(at < x.at and (w == x.wave if level is None else w <= level) for w,at in previous.items()):
        raw.add("earlier_whole")
    if "cross_intent" in raw:
        if "first_first_cross_intent" not in raw:
            raw.add("additional_cross_intent")
        if len(steps) == 2:
            raw.add("cross_intent_two_steps")
            if "earlier_whole" not in raw:
                raw.add("cross_intent_new_whole_two_steps")
                if "independent_both_cross_intent" in raw:
                    raw.add("independent_both_new_whole_two_steps")
    counts.update(raw.intersection(REQUEST))
    return counts


class Audit:
    def __init__(self, last, mode):
        self.last, self.mode, self.day = last, mode, ""
        self.hist, self.whole = defaultdict(list), defaultdict(dict)
        self.groups, self.tools, self.users = defaultdict(Counter), defaultdict(Counter), defaultdict(Counter)
        for kind, labels in [("tenant", ("alpha", "beta", "gamma")), ("week",range(1,5)),
                             ("action", ("independent", "follow_current", "periodic", "resend", REVIEW)),
                             ("target", ("review", "regular")), ("cumulative", range(12,last+1)),
                             ("cohort", range(13,last+1)), ("base_sources",range(13,last+1)),
                             ("cohort_regular",range(13,last+1)), ("within", range(13,last+1))]:
            for k in labels:
                for domain in ("all",*DOMAINS):
                    self.groups[f"{kind}/{k}/{domain}"]
        for domain in ("all",*DOMAINS):
            for kind in ("all","added","regular_without_growth","regular_without_ranks"):
                self.groups[f"{kind}/{domain}"]

    def add(self,x,steps,contract):
        day = x.at[:10]
        if self.day != day:
            # All regular queries have date-bound snapshots. Only the next-day
            # review of growth_top can search the previous day's regular steps.
            yesterday = str((datetime.fromisoformat(day) - DAY).date())
            self.hist = defaultdict(list, {k:v for k,v in self.hist.items()
                if v[-1][0].at[:10] == yesterday and v[-1][0].first == GROWTH and v[-1][1] == 0})
            self.whole.clear()
            self.day = day
        mode = self.mode
        found = []
        for i,step in enumerate(steps):
            tool, keys, result, ok = step
            onset,within = matches(x,i,step,self.hist.get(keys[mode],()))
            found.append((onset,within))
            flags = set(onset).intersection(STEP) | {"executed","nonempty" if ok else "empty_step"}
            for name in ("all",str(i+1)):
                self.tools[f"{name}/{tool}"].update(flags)
        whole = (contract,tuple((keys[mode],result) for _,keys,result,_ in steps))
        earlier = self.whole.get(whole,{})
        def level(n):
            return summarize(x,steps,found,earlier,n)
        full = level(self.last)
        def emit(name,counts):
            self.groups[name+"/all"].update(counts)
            self.groups[name+"/"+x.domain].update(counts)
        regular = x.action != REVIEW
        for group in ("all","week/"+str((int(day[-2:])-1)//7+1),"tenant/"+x.tenant,
                      "action/"+x.action,"target/"+("regular" if regular else "review")):
            emit(group,full)
        if regular and x.first != GROWTH:
            emit("regular_without_growth",full)
            if x.first != CAPITAL:
                emit("regular_without_ranks",full)
        for domain in ("all",x.domain):
            for k in ("cross_user","cross_intent","cross_intent_neither_rank","cross_intent_new_whole_two_steps"):
                if full[k]:
                    self.users[domain+"/"+k][x.user] += 1
        if x.wave > 12:
            emit("added", full)
            emit("base_sources/"+str(x.wave),level(12))
            emit("within/"+str(x.wave),level(None))
            joined = level(x.wave)
            emit("cohort/"+str(x.wave),joined)
            if regular:
                emit("cohort_regular/"+str(x.wave),joined)
        varying = any(onset for onset,_ in found) or earlier
        for n in range(x.wave,self.last+1):
            emit("cumulative/"+str(n),level(n) if varying and n < self.last else full)
        if regular and x.status == "ok":
            for i,(_,keys,result,ok) in enumerate(steps):
                if ok:
                    self.hist[keys[mode]].append((x,i,result))
            self.whole[whole].setdefault(x.wave,x.at)

    def result(self, first, totals):
        for domain in ("all",*DOMAINS):
            total = self.groups["all/"+domain]
            for dim in ("week","tenant","action","target"):
                parts = [g for k,g in self.groups.items() if k.startswith(dim+"/") and k.endswith("/"+domain)]
                need(sum(parts,Counter()) == total, "breakdown "+dim)
            need(total == self.groups[f"cumulative/{self.last}/{domain}"], "last cumulative")
        for k,c in self.groups.items():
            if k in first:
                for indicator in ("requests","denied","empty","ok","cross_user","cross_intent"):
                    here = "first_first_"+indicator if indicator.startswith("cross") else indicator
                    need(c[here] == first[k][indicator], f"first step drift {k} {indicator} {c[here]}")
            need(c["first_first_cross_intent"]+c["additional_cross_intent"] == c["cross_intent"]
                 <= c["cross_user"] <= c["ok"], "request units")
        total = self.groups["all/all"]
        steps = sum((g for k,g in self.tools.items() if k.startswith("all/")), Counter())
        need(total["executed_steps"] == totals["sql_calls"] == steps["executed"]
             and total["two_steps"] == totals["two_steps"] and total["nonempty_steps"] == steps["nonempty"]
             and total["cross_intent_steps"] == steps["cross_intent"]
             and total["cross_user_steps"] == steps["cross_user"], "SQL units")
        def expand(data,fields):
            return {k:{f:c[f] for f in fields} for k,c in data.items()}
        tools = {}
        for tool in totals["by_tool"]:
            for pos in ("all","1","2"):
                key = pos+"/"+tool
                tools[key] = self.tools[key]
        need(self.tools.keys() == tools.keys(), "SQL roster")
        return dict(groups=expand(self.groups,REQUEST), by_position_and_tool=expand(tools,STEP),
                    target_users={domain+"/"+k:concentration(self.users[domain+"/"+k])
                        for domain in ("all",*DOMAINS) for k in ("cross_user","cross_intent",
                            "cross_intent_neither_rank","cross_intent_new_whole_two_steps")})


def analyze(version):
    directory = R/version
    first_file = R/("stability29_"+version+".json")
    first = read(first_file)
    summary = read(directory/"summary.json")
    need(first["script"] == digest(D/"stability29.py") and first["receipt"] == digest(MARKERS[version])
         and first["release_summary"] == digest(directory/"summary.json")
         and first["inputs"] == PINS and all(digest(D/n) == h for n,h in PINS.items())
         and all(digest(directory/n) == summary["files"][n] for n in ("users.json","policy.json")),
         "source changed")
    rules = [(a,b,datetime.fromisoformat(lo),datetime.fromisoformat(hi))
             for a,b,lo,hi in read(R/"filing_business_v1.json")["report"]["rules"]]
    members = cohorts(read(directory/"users.json"),summary["waves"])
    audit = {mode:Audit(max(members.values()),mode) for mode in MODES}
    origins = {}
    for r,t in stream(directory,summary,members):
        x = item(r,t,members[r["user"]],rules,origins)
        at = datetime.fromisoformat(x.at[:-1])
        grants = [(lo.isoformat(),hi.isoformat()) for a,b,lo,hi in rules
                  if a == x.tenant and b == x.domain and lo <= at < hi]
        steps = signatures(x,t["steps"],grants)
        contract = fp([x.intent, r["mode"], r["object"], r["params"], r["deliverable"], r["steps"]])
        for a in audit.values():
            a.add(x,steps,contract)
    result = {m:a.result(first["groups"][m],summary["counts"]["combined"]) for m,a in audit.items()}
    for domain in ("all",*DOMAINS):
        for k in ("cross_user","cross_intent","cross_user_steps","cross_intent_steps"):
            a,b,c = [result[m]["groups"]["all/"+domain][k] for m in (STRICT,STANDARD,STATE)]
            need(a<=b<=c, "non-monotone "+k)
    if version != BASE:
        base = read(R/("stability29_steps_"+BASE+".json"))
        need(base["script"] == digest(Path(__file__)), "base script")
        for m in MODES:
            for domain in ("all",*DOMAINS):
                need(result[m]["groups"]["cumulative/12/"+domain] == base["results"][m]["groups"]["all/"+domain],
                     "changed base steps")
    return dict(release=version,release_summary=first["release_summary"],receipt=first["receipt"],
                first_report_sha256=digest(first_file),script=digest(Path(__file__)),
                results=result,cache_measured=False,definitions={
        "population":"All February requests. Denied and empty cases stay in request denominators. Executed steps include empty returns, never denied calls. Only verified nonempty steps can match.",
        "time":"Sources must be strictly earlier arrivals in non-review requests, including routine resends. A scheduled review can be a target. These are recurrences, not completed prior work, cache hits or savings.",
        "literal":"Main comparison. Same tenant and active grant interval, tool, business scope and roster, snapshot tags, SQL including variant, all actual bindings including clocks and source dependencies, ordered columns and rows. Excludes execution diagnostics and host. Any executed position may match any position.",
        "tool_snapshot":"Identical except growth_top ignores page revision input_snapshot while retaining the daily traffic snapshot, grant, cohort, bindings and result.",
        "same_snapshot":"Sensitivity only. Also ignores filings clock within an otherwise identical dated visibility snapshot and grant. No relaxation for arrival-mode Wiki.",
        "units":"cross_user counts target requests once when another user supplies at least one matching step. cross_intent additionally requires the SAME source to have a different business intent. *_steps counts matched target steps once, regardless of source count. *_from_first/second overlap. Independent_both requires independent actions on both sides.",
        "additional_cross_intent":"Cross-user cross-intent targets missed by comparing first steps to first steps only. Cross_intent_non_growth requires a match on a tool other than growth_top. Neither_rank additionally excludes filings/working_capital. Regular_without_* filters the target first tool and excludes scheduled reviews.",
        "whole":"Earlier_whole requires an earlier regular query by any user with identical intent, object, mode, parameters, deliverable, planned tools, signed steps in order and outputs, irrespective of language. New_whole_two_steps requires cross-user cross-intent recurrence on at least one step and no such whole match. No claim about final answers.",
        "cohorts":"As in first-step report. Cumulative uses all users through N. Cohort uses only new target users at N against all users through N. Within requires both ends in N. Base_sources fixes prior users to original 900. Cohorts share one month of events and objects. Weeks start February 1 UTC.",
        "filings":"Literal and tool_snapshot require exact arrival clock, so no strictly earlier filings match is possible. Counts in same_snapshot are conditional diagnostics, not proven reuse opportunities.",
    })


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("version", choices=MARKERS)
    parser.add_argument("--save", action="store_true")
    args = parser.parse_args()
    report = analyze(args.version)
    payload = (json.dumps(report,sort_keys=True,separators=(",",":"))+"\n").encode()
    path = R/("stability29_steps_"+args.version+".json")
    if args.save and not path.exists():
        with path.open("xb") as out:
            out.write(payload)
    if path.exists():
        need(path.read_bytes() == payload, "report drift")
    print(sha256(payload).hexdigest(),flush=True)
    for m in (STRICT, STANDARD, STATE):
        print(m,report["results"][m]["groups"]["all/all"],flush=True)


if __name__ == "__main__":
    main()
