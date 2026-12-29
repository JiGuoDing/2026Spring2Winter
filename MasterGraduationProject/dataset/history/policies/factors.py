"""Offline ordered substitutions for the frozen two-object, 1 MiB pools.

Run from dataset/history with python -B -X utf8 -m policies.factors.
The only outputs persisted are the deterministic decisions, counts and
historical weights in factors.json. This code never launches a SQL worker.
"""
from collections import Counter, defaultdict
from pathlib import Path
from unittest.mock import patch

from cachebench.core import LIMIT, check
from cachebench.dispatch import SOURCE, data, digest
from cachebench.shadow import Recorded, by_day, decisions, expected, version_events
from policies import run
from policies.calibrate import CAL, OUT
from policies.dispatch import evidence
from policies.pool import Priority
from policies.shadow import SHADOW
from unified.generate import save


class ToolMeans(Priority):
    """Change only the tool price; preserve the basic cold-answer price."""
    def cost(self, path):
        if isinstance(path, str):
            return self.cal["by_tool"].get(path, self.cal)["mean"]
        return super().cost(path)


class ColdMeans(ToolMeans):
    """Also replace medians in answers, without testing residency yet."""
    def cost(self, path):
        if isinstance(path, str):
            return super().cost(path)
        return sum(self.cal["by_tool"].get(name, self.cal)["mean"] for name, _ in path)


VARIANTS = {"gdsf": Priority, "tool_means": ToolMeans, "cold_means": ColdMeans, "avoided": Priority}
PAIRS = [*zip(list(VARIANTS), list(VARIANTS)[1:]), ("gdsf", "avoided")]
HOSTS = ("gpu04", "gpu05")


def replay(stage, rows, backend, cal):
    # Local, scoped substitution of the price function. Keep the signed runner,
    # publication order, keys, byte accounting, victim choice and aging intact.
    policy = "avoided" if stage == "avoided" else "gdsf"
    with patch.object(run, "Priority", VARIANTS[stage]):
        return run.measure(rows, backend, "offline_" + policy + "_joint", cal, LIMIT)


def count(c, step, mode):
    c["steps"] += 1
    c["tool_hits"] += int(mode == "tool")
    c["steps_skipped_by_answer"] += int(mode == "answer")
    if mode == "call":
        c["calls"] += 1
        if step["sql_ms"] is None:
            c["untimed"] += 1
        else:
            # The unmodified trace stores perf_counter_ns differences in ms.
            ns = round(step["sql_ms"] * 1e6)
            check(abs(step["sql_ms"] - ns / 1e6) < 1e-8 and ns >= 0, "timing precision")
            c["fixed_sql_ns"] += ns


def compare(c, step, previous, current):
    if previous == current:
        return
    c[previous + "_to_" + current] += 1
    if "call" in (previous, current):
        prefix = "added" if current == "call" else "saved"
        c[prefix + "_calls"] += 1
        if step["sql_ms"] is None:
            c[prefix + "_untimed"] += 1
        else:
            c[prefix + "_ns"] += round(step["sql_ms"] * 1e6)


def summary(c):
    check(c["steps"] == c["calls"] + c["tool_hits"] + c["steps_skipped_by_answer"], "step balance")
    return dict(steps=c["steps"], calls=c["calls"], timed=c["calls"] - c["untimed"],
                untimed=c["untimed"], fixed_sql_ms=c["fixed_sql_ns"] / 1e6,
                tool_hits=c["tool_hits"], steps_skipped_by_answer=c["steps_skipped_by_answer"])


def change(old, new, flips):
    # Counter subtraction discards negative entries. Use explicit signed
    # differences for every field that can move in either direction.
    diff = {k: new[k] - old[k] for k in
            ("calls", "untimed", "fixed_sql_ns", "tool_hits", "steps_skipped_by_answer")}
    for key, unit in (("calls", "calls"), ("untimed", "untimed"), ("fixed_sql_ns", "ns")):
        check(diff[key] == flips["added_" + unit] - flips["saved_" + unit], "paired " + key)
    check(new["steps"] == old["steps"], "different opportunities")
    check(diff["calls"] + diff["tool_hits"] + diff["steps_skipped_by_answer"] == 0, "net step change")
    return dict(calls=diff["calls"], untimed=diff["untimed"], fixed_sql_ms=diff["fixed_sql_ns"] / 1e6,
                tool_hits=diff["tool_hits"], steps_skipped_by_answer=diff["steps_skipped_by_answer"],
                added_calls=flips["added_calls"], saved_calls=flips["saved_calls"],
                added_untimed=flips["added_untimed"], saved_untimed=flips["saved_untimed"],
                added_fixed_sql_ms=flips["added_ns"] / 1e6, saved_fixed_sql_ms=flips["saved_ns"] / 1e6,
                transitions={k: flips[k] for k in sorted(flips) if "_to_" in k})


def tabulate(rows, ref, records, totals, tools, flips):
    for r, events in zip(rows, zip(*(v["events"] for v in records.values()), strict=True), strict=True):
        target = ref[r["id"]]
        sha = expected(target)
        denied = target["status"] == "denied"
        steps = [] if denied else target["steps"]
        modes = {}
        for stage, e in zip(VARIANTS, events, strict=True):
            check(e["id"] == r["id"] and e["sha"] == sha, "delivery")
            hit = e["final"] is not None
            check(not (hit and (denied or e["tools"])), "invalid early exit")
            modes[stage] = (["answer"] * len(steps) if hit else
                            ["call" if source is None else "tool" for source in e["tools"]])
            check(len(modes[stage]) == len(steps), "step coverage")
            c = totals[stage]
            c["requests"] += 1
            c["denied"] += int(denied)
            c["answer_hits"] += int(hit)
        for i, step in enumerate(steps):
            name = step["tool"]
            check(name == r["steps"][i] and step["sql_calls"] == 1, "reference step")
            for stage in VARIANTS:
                count(totals[stage], step, modes[stage][i])
                count(tools[name][stage], step, modes[stage][i])
            for pair in PAIRS:
                left, right = pair
                compare(flips[name][pair], step, modes[left][i], modes[right][i])


def report(totals, tools, flips):
    result = {}
    for stage in VARIANTS:
        c = totals[stage]
        check(sum(v[stage]["calls"] for v in tools.values()) == c["calls"], "per-tool counts")
        check(sum(v[stage]["fixed_sql_ns"] for v in tools.values()) == c["fixed_sql_ns"], "per-tool cost")
        result[stage] = dict(requests=c["requests"], denied=c["denied"], answer_hits=c["answer_hits"],
                             **summary(c), by_tool={k:summary(v[stage]) for k,v in sorted(tools.items())})
    comparisons = {}
    for pair in PAIRS:
        a, b = pair
        transitions = sum((v[pair] for v in flips.values()), Counter())
        comparisons[a + "_to_" + b] = dict(
            answer_hits=totals[b]["answer_hits"] - totals[a]["answer_hits"],
            **change(totals[a], totals[b], transitions),
            by_tool={k:change(v[a], v[b], flips[k][pair]) for k,v in sorted(tools.items())})
    return dict(stages=result, changes=comparisons)


def build():
    shadow = data(SHADOW)
    check(shadow["build"] == evidence() and LIMIT == 1 << 20, "policy deployment drift")
    cal = data(CAL)["daily"]
    versions = version_events()
    totals = defaultdict(lambda: defaultdict(Counter))
    tools = defaultdict(lambda: defaultdict(lambda: defaultdict(Counter)))
    flips = defaultdict(lambda: defaultdict(lambda: defaultdict(Counter)))
    receipts = {}
    for host, day, rows, ref in by_day():
        stamp = host + "_" + day
        backend = Recorded(ref, versions)
        records = {s:replay(s, rows, backend, cal[stamp]) for s in VARIANTS}
        for stage, block in records.items():
            check(block["limit"] == LIMIT and len(block["pools"]) == 1 and
                  block["pools"][0]["peak"] <= LIMIT, "budget")
            receipt = dict(decisions=decisions(block), pools=block["pools"])
            key = stamp + "_" + stage + "_joint"
            if stage in ("gdsf", "avoided"):
                check(receipt == shadow["checks"][key], "endpoint " + key)
            receipts[key] = receipt
        tabulate(rows, ref, records, totals[host], tools[host], flips[host])
        if host == "gpu05":
            print(day, flush=True)
    check(len(receipts) == 224 and set(totals) == set(HOSTS), "coverage")
    for host in HOSTS:
        for stage in ("gdsf", "avoided"):
            ref = shadow["totals"][host + "_" + stage + "_joint"]
            c = totals[host][stage]
            check(all(c[k] == ref.get(k, 0) for k in ("requests", "answer_hits", "tool_hits", "calls", "untimed"))
                  and abs(c["fixed_sql_ns"] / 1e6 - ref["fixed_sql_ms"]) < 1e-5, "endpoint totals")
            edits = tools[host].get("rolling/edit_neighbors", {})
            check(edits.get(stage, {}).get("calls", 0) == ref.get("edit_neighbors", 0), "edit neighbors")
        for stage, c in totals[host].items():
            totals["both"][stage].update(c)
        for k,v in tools[host].items():
            for stage, c in v.items():
                tools["both"][k][stage].update(c)
            for pair,c in flips[host][k].items():
                flips["both"][k][pair].update(c)
    check(all(c["requests"] == 50101 and c["steps"] == 57477 for c in totals["both"].values())
          and len(tools["both"]) == 74, "incomplete stream")
    return dict(
        method="Offline ordered substitutions on signed v5 results. No new SQL runs or elapsed-time observations.",
        order=list(VARIANTS), limit_bytes_per_host=LIMIT,
        definitions={
            "gdsf":"Tool domain median, answer sum of tool-group medians.",
            "tool_means":"Tool group means, answer sum of tool-group medians.",
            "cold_means":"Tool group means, answer sum of all required tool-group means.",
            "avoided":"Tool group means, answer sum of only nonresident required tool-group means.",
            "prices":"Frozen earlier-day logger service estimates including verification, with domain fallback.",
            "fixed_sql_ms":"Sum of independent no-cache SQL times for these exact request steps. Untimed calls are counted separately and excluded from the sum.",
            "changes":"Later minus earlier. Added and saved calls pair the same request ID and step position. Sequential effects can depend on substitution order.",
            "transitions":"Each baseline SQL step can be called, skipped by an answer, or satisfied by a tool hit. Denials are retained as requests only.",
        },
        code=digest(Path(__file__)), shadow=digest(SHADOW), calibration=digest(CAL),
        trace=data(SOURCE/"dual/summary.json")["trace_sha256"], build=shadow["build"],
        results={k: report(totals[k], tools[k], flips[k]) for k in (*HOSTS, "both")},
        checks=receipts)


if __name__ == "__main__":
    save(OUT/"factors.json", build())
