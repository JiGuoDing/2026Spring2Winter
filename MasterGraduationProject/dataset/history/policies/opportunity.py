"""Unlimited February replay. Run python -B -m policies.opportunity [--seal]."""
import argparse
from collections import Counter, defaultdict
import gzip
from hashlib import sha256
from itertools import groupby
import json
from pathlib import Path

from cachebench.core import check, pack, payload, table, tool_args
from policies.lru_diagnosis import Inputs, ROOT, digest, pin

OUTPUT = ROOT / "results/policy_feb_v5/opportunity.json"
STAGES = ("baseline", "answer", "after_answer", "tool_hits", "executed",
          "independent_after_answer", "independent_target_tool_hits",
          "different_intent", "both_independent", "both_independent_different_intent",
          "both_independent_different_user_intent", "any_prior_different_intent",
          "any_prior_independent_pair", "any_prior_independent_pair_different_intent",
          "any_prior_independent_pair_different_user_intent")


def records(source):
    last = ("", "")
    with gzip.open(source.requests) as a, gzip.open(source.bindings) as b, gzip.open(source.trace) as trace:
        for raw in zip(a, b, trace, strict=True):
            r, plan, t = map(json.loads, raw)
            check(r["id"] == plan["id"] == t["id"] and r["at"] == t["at"]
                  and last < (r["at"], r["id"]), "unaligned or unordered")
            last = r["at"], r["id"]
            r.update(plan)
            r["chain"] = r["intent"] in source.branches
            r["args"] = []
            for tool in r["steps"][:1] if r["chain"] else r["steps"]:
                fields = source.catalog[tool]["inputs"]
                slots = fields.keys() - {"clock", "tenant", "start", "stop", "split"}
                if "start" in fields:
                    slots.add("width_days")
                r["args"].append({k: r["params"][k] for k in slots})
            yield r, t


def attribution(current, actual, history):
    """Separate the retained entry's producer from all compatible earlier requests."""
    intent, user, independent = current
    other, who, prior_independent = actual
    yield "tool_hits"
    if independent:
        yield "independent_target_tool_hits"
    if other != intent:
        yield "different_intent"
    if independent and prior_independent:
        yield "both_independent"
        if other != intent:
            yield "both_independent_different_intent"
            if who != user:
                yield "both_independent_different_user_intent"
    if any(name != intent for name, _, _ in history):
        yield "any_prior_different_intent"
    earlier = [(name, person) for name, person, ind in history if ind and independent]
    if earlier:
        yield "any_prior_independent_pair"
    if any(name != intent for name, _ in earlier):
        yield "any_prior_independent_pair_different_intent"
    if any(name != intent and person != user for name, person in earlier):
        yield "any_prior_independent_pair_different_user_intent"


def summarize(c):
    check(c["baseline"] == c["answer"] + c["after_answer"] and
          c["after_answer"] == c["tool_hits"] + c["executed"], "accounting")
    check(c["both_independent_different_user_intent"] <= c["any_prior_independent_pair_different_user_intent"]
          <= c["any_prior_independent_pair_different_intent"] <= c["any_prior_independent_pair"]
          <= c["independent_target_tool_hits"] <= min(c["tool_hits"], c["independent_after_answer"]),
          "opportunity bounds")
    costs = {}
    for stage in STAGES:
        timed = c[stage + "_timed"]
        costs[stage] = dict(timed=timed, missing=c[stage]-timed,
                            reference_sql_ns=c[stage + "_ns"] if timed else None)
    return dict(calls={k: c[k] for k in STAGES}, costs=costs)


def audit():
    source = Inputs()
    requests = defaultdict(Counter)
    counters = defaultdict(Counter)
    days = 0
    for day, rows in groupby(records(source), key=lambda pair: pair[0]["at"][:10]):
        # Version is part of the key. Old versions are unreachable and discarded at midnight.
        answers, tools, history = {}, {}, defaultdict(set)
        days += 1
        for _, bucket in groupby(rows, key=lambda pair: pair[0]["at"]):
            pending = []
            for r, t in bucket:
                domain = r["scope"]
                q = requests[domain]
                q["requests"] += 1
                steps = [s for s in t["steps"] if s["sql_calls"]]
                if t["status"] == "denied":
                    check(not steps, "denial with execution")
                    q["denied"] += 1
                    continue
                check(steps and t["status"] in ("ok", "empty"), "missing reference")
                version = day
                if r["mode"] == "arrival":
                    version = (day, int(steps[0]["snapshot"].rsplit("/", 1)[1]))
                context = [r["tenant"], domain, r["object"], r["mode"], version]
                key = pack(["answer", context, r["intent"], r["params"], r["steps"]])
                answer = sha256(pack(payload(t["status"], t["derived"], steps))).digest()
                whole = key in answers
                if whole:
                    check(answers[key] == answer, "whole result changed")
                    q["whole_hits"] += 1
                current = (r["intent"], r["user"], r["action"] == "independent")
                hits = 0
                for i, step in enumerate(steps):
                    name = step["tool"]
                    check(name == r["steps"][i] and step["verified"], "tool mismatch")
                    skey = pack(["tool", context, name, tool_args(r, i, steps)])
                    value = sha256(pack(table(step))).digest()
                    position = (("rank_parent" if i == 0 else "rank_detail") if r["chain"]
                                else "single" if len(r["steps"]) == 1 else "composed")
                    stages = ["baseline", "answer" if whole else "after_answer"]
                    if not whole and current[2]:
                        stages.append("independent_after_answer")
                    if skey in tools:
                        prior, old = tools[skey]
                        check(old == value, "tool result changed")
                        if not whole:
                            stages.extend(attribution(current, prior, history[skey]))
                            hits += 1
                    else:
                        check(not whole, "whole answer without predecessor")
                        stages.append("executed")
                        pending.append((tools, skey, (current, value)))
                    pending.append((history, skey, current))
                    ns = None if step["sql_ms"] is None else round(step["sql_ms"] * 1e6)
                    for label in ("all", domain, name, (name, position)):
                        c = counters[label]
                        for stage in stages:
                            c[stage] += 1
                            if ns is not None:
                                c[stage + "_timed"] += 1
                                c[stage + "_ns"] += ns
                if not whole:
                    pending.append((answers, key, answer))
                if hits:
                    q["requests_with_tool_hits"] += 1
                    q["all_steps_from_tools"] += int(hits == len(steps))
            for store, k, record in pending:
                if store is history:
                    history[k].add(record)
                else:
                    # Same-second duplicate misses publish in request order, as in the measured pool.
                    store[k] = record
    check(days == 28 and sum(c["requests"] for c in requests.values()) == 50101 and
          sum(c["denied"] for c in requests.values()) == 1259 and counters["all"]["baseline"] == 57477,
          "incomplete signed replay")
    groups = {k: summarize(counters[k]) for k in ("all", "wiki", "filings")}
    by_tool = {k: summarize(c) for k, c in counters.items() if isinstance(k, str) and k not in groups}
    for k, c in counters.items():
        if isinstance(k, tuple):
            name, position = k
            by_tool[name].setdefault("positions", {})[position] = summarize(c)
    check(len(by_tool) == 74, "tool coverage")
    source.hashes["policies/lru_diagnosis.py"] = digest(ROOT / "policies/lru_diagnosis.py")
    return dict(code=digest(Path(__file__)), inputs=source.hashes, requests=dict(requests),
                groups=groups, by_tool=by_tool, method=[
        "Offline opportunity counts only. All signed February requests in order, including authorized empty results. Denied requests never access or publish cache entries.",
        "Unlimited admission and retention within the original tenant, object and clock version. Publish only after all equal-time lookups. Look up the full answer first, then tools on an answer miss.",
        "Counts are no-cache request steps, not pairs. answer counts steps covered by whole hits. tool_hits are incremental after whole lookup. Independent means action=independent on the named endpoint(s).",
        "Unprefixed attribution uses the retained tool entry's actual producer. any_prior uses any compatible earlier signed request, even if served by cache. Both apply only after a whole miss.",
        "The latter estimates candidate coverage for this full-answer-first history. It is not a bound on net savings under finite pools, which may lose whole answers or see a different lookup stream.",
        "Reference SQL weights are per request and step from the signed no-cache trace. Only observed timers are summed. Missing times remain unpriced. No backend or latency gain was measured.",
    ])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seal", action="store_true")
    args = parser.parse_args()
    report = audit()
    pin(OUTPUT, json.dumps(report, indent=2, sort_keys=True).encode() + b"\n", args.seal)
    print(report["groups"]["wiki"]["calls"])
