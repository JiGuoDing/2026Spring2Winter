"""Offline equivalence audit, never a cache hit or performance measurement."""
from collections import Counter, defaultdict
from contextlib import ExitStack
from dataclasses import asdict, dataclass
import gzip
import json

import wiki_equiv30 as w
from wiki_equiv30 import digest, require, ROOT
from wiki_equiv30_boundaries import Clock, SUM, group_key, probes, sha, signed_inputs
from expanded.wiki import _digest

MODES = ("strict", "dependency", "group", "unsafe")
OUT = ROOT / "results/wiki_equiv30.json"
EXTRA = {
    "wiki_calendar": ["traffic"], "wiki_contribution": ["traffic"], "wiki_edits": ["edits"],
    "wiki_streak": ["traffic"], "wiki_edit_overlap": ["traffic", "edits"],
    "wiki_growth_rollforward": ["traffic"], "pages_leader_review": ["traffic", "edits"],
    "pages_cluster_neighbors": ["traffic"], "pages_edit_followup": ["edits"],
    "pages_gap_evidence": ["cells", "edits"],
}


@dataclass(frozen=True, slots=True)
class Occurrence:
    request: str
    at: str
    intent: str
    user: str
    action: str
    position: int
    as_of: str
    snapshot: str
    input_snapshot: str | None
    group_prefix: int | None
    rows: int
    output: str


def records():
    folder = ROOT/"results/grow29"
    with ExitStack() as stack:
        files = [stack.enter_context(gzip.open(folder / f"{name}.jsonl.gz"))
                 for name in ("requests", "bindings", "trace")]
        previous = ""
        ids = set()
        for a,b,c in zip(*files, strict=True):
            r,x,t = json.loads(a), json.loads(b), json.loads(c)
            require(r["id"] == x["id"] == t["id"] and r["at"] == t["at"] >= previous and r["id"] not in ids,
                    "out of order, conflicting or duplicate request")
            previous = r["at"]
            ids.add(r["id"])
            require((r.keys() & x.keys()) == {"id"}, "ambiguous private binding")
            yield r | x, t


def validate_parent(r, s, i, steps):
    if s["tool"] not in w.FOLLOW:
        return
    p = steps[0]
    args = s["bindings"]
    rows = p["rows"]
    require(i == 1 and s["source_tool"] == p["tool"] and s["source_rows_sha256"] == _digest(rows)
            and s["scope_sha256"] == p["scope_sha256"] and s.get("source_snapshot",p["snapshot"]) == p["snapshot"]
            and args["page_ids"] == [line[0] for line in rows], "parent execution mismatch")
    if s["tool"] == w.ROLL:
        require(args["old_deltas"] == [line[3] for line in rows], "lost earlier gain")
    for name, index in (("first_times",1), ("last_times",2), ("edit_days",1), ("beginnings",1), ("lengths",2)):
        if name in args:
            require(args[name] == [line[index] for line in rows], "lost parent arguments")
    require(p["scope"] == r["object"], "wrong parent object")


def bind_then_check(clock, r, step, pos, steps):
    # All keys are resolved first. No output value is consulted by any decision.
    group = clock.bind(r, step)
    keys = {mode: w.key(r, step, mode) for mode in ("strict", "dependency", "unsafe")}
    keys["group"] = keys["dependency"] if group is None else group_key(r, step, group)
    require(all(keys.values()), "ungranted Wiki execution")
    validate_parent(r, step, pos, steps)
    require(step["status"] in ("ok", "empty") and step["verified"] and step["sql_calls"] == 1
            and (step["status"] == "ok") == bool(step["rows"])
            and step["reference_sha256"] == _digest(step["rows"]), "missing independent ordered verification")
    value = digest([step["columns"],step["rows"]]).hex()
    return keys, Occurrence(r["id"], r["at"], r["intent"], r["user"], r["action"], pos, step["as_of"],
                            step["snapshot"], step.get("input_snapshot"), group, len(step["rows"]), value)


def kind(tool):
    if tool in w.GRAPH:
        return "arrival_graph"
    if tool in w.LIVE:
        return "arrival_sources"
    if tool in w.PAIRS:
        return "daily_pairs"
    if tool in w.FOLLOW:
        return "daily_followup"
    return "daily_main"


def contract(tool):
    deps = sorted(w.ENTRIES[tool]["dependencies"] if tool in w.ENTRIES else EXTRA[tool])
    args = sorted(w.INPUTS[tool])
    return dict(sql_file=w.SQL_PATH[tool], sql_sha256=w.HASH[tool], source_views=deps,
                inputs=args, time=kind(tool), version=("UTC_day_and_visible_revisions" if tool in w.LIVE
                                                       else "UTC_midnight"),
                source_tool=w.FOLLOW.get(tool), window="D-1 exclusive, 2*w days" if "start" in args else None,
                extra_prior_day=(tool == w.ROLL), executed_sql_sha256=(
                    w.ENV["source_hashes"]["executed_size_sql"] if tool == w.SIZE else w.HASH[tool]))


class Audit:
    def __init__(self):
        self.history = {mode:defaultdict(list) for mode in MODES}
        self.by_tool, self.by_kind = defaultdict(Counter), defaultdict(Counter)
        self.examples, self.counts = {}, Counter()

    def add(self, tool, keys, occ):
        counts = Counter(steps=1, nonempty=int(bool(occ.rows)), second=int(occ.position==1))
        def example(name, prev, same):
            if name not in self.examples:
                self.examples[name] = dict(tool=tool, same_result=same, earlier=asdict(prev), later=asdict(occ))
        match = {}
        for mode in MODES:
            history = self.history[mode][keys[mode]]
            earlier = [a for a in history if a.at < occ.at]
            counts[mode+"_new_key"] = int(not history)
            counts[mode+"_different_output_including_same_second"] = int(
                bool(history) and any(a.output != occ.output for a in history))
            counts[mode+"_earlier"] = int(bool(earlier))
            counts[mode+"_earlier_nonempty_current"] = int(bool(earlier) and bool(occ.rows))
            same = [a for a in earlier if a.output == occ.output]
            other = [a for a in earlier if a.output != occ.output]
            cross = [a for a in same if a.user != occ.user and occ.rows]
            cross_intent = [a for a in cross if a.intent != occ.intent]
            counts[mode+"_cross_user_equal_nonempty"] = int(bool(cross))
            counts[mode+"_cross_user_intent_equal_nonempty"] = int(bool(cross_intent))
            counts[mode+"_different_output"] = int(bool(other))
            counts[mode+"_latest_different_output"] = int(bool(earlier) and earlier[-1].output != occ.output)
            if other:
                example(mode+"_different_output", other[-1], False)
                if occ.as_of[:10] == other[-1].as_of[:10]:
                    example(mode+"_same_day_different_output", other[-1], False)
            match[mode] = same
            history.append(occ)
        if not match["strict"] and match["dependency"] and occ.rows:
            name = "arrival_seconds" if tool in w.LIVE else "daily_different_global_versions"
            example(name, match["dependency"][-1], True)
        if not match["dependency"] and match["group"] and occ.rows:
            example("outside_group", match["group"][-1], True)
        if not match["group"] and match["unsafe"] and occ.rows:
            example("same_result_after_visible_changes", match["unsafe"][-1], True)
        self.by_tool[tool].update(counts)
        self.by_kind[kind(tool)].update(counts)
        self.counts.update(counts)

    def verify(self, expected):
        require({k:v["steps"] for k,v in self.by_tool.items()} == expected, "per-tool count changed")
        for mode in MODES:
            count = self.counts
            require(count[mode+"_new_key"] == len(self.history[mode]), "bad cardinality")
            if mode != "unsafe":
                require(not count[mode+"_different_output_including_same_second"], f"unsafe key {mode}")
        for counters in [self.counts] + list(self.by_tool.values()):
            for suffix in ("_earlier","_earlier_nonempty_current","_cross_user_equal_nonempty",
                           "_cross_user_intent_equal_nonempty"):
                x = [counters[m+suffix] for m in MODES]
                require(x == sorted(x), "keys not nested")
        require(self.counts["unsafe_different_output"] > 0, "missing negative control")


def run():
    summary = signed_inputs()
    clock = Clock()
    boundary = probes(clock)
    audit = Audit()
    population = Counter()
    for r,trace in records():
        population["requests"] += 1
        if r["scope"] != "wiki":
            continue
        population["wiki"] += 1
        population[r["action"]] += 1
        steps = trace["steps"]
        require([s["tool"] for s in steps] == r["steps"][:len(steps)] and 1 <= len(steps) <= 2, "tool chain")
        for pos,s in enumerate(steps):
            keys, occ = bind_then_check(clock,r,s,pos,steps)
            audit.add(s["tool"], keys, occ)
    combined = summary["counts"]["combined"]
    require(population["requests"] == combined["requests"] and population["wiki"] == combined["by_domain"]["wiki"],
            "coverage")
    audit.verify({k:combined["by_tool"][k] for k in w.SQL if k not in w.LINKS})
    return dict(scope="Signed grow29. Constructed users, arrivals, intents and follow-ups. Executed SQL on "
                      "historical Wikimedia facts. Boundary clocks constructed separately. No cache or model replay.",
                counts="Individual bound SQL steps. Earlier means strictly earlier arrival in any action, "
                       "including scheduled reviews. Same-second pairs excluded from opportunities. "
                       "Both ordered columns and rows must agree. Empty results count unless marked nonempty. "
                       "Cross-user and intent counts require a previous different user in the same tenant. "
                       "Latest uses file order as a tie break among strictly earlier candidates.",
                interpretation="The keys are valid only for the checked static replay and scope membership. "
                               "Day release is a dataset rule. A late correction to prior facts must advance "
                               "the affected partition generation. Authorization must be checked on every call.",
                summary_sha256=SUM, source_namespace=w.SOURCE,
                scripts={p:sha(ROOT/p) for p in ("wiki_equiv30.py","wiki_equiv30_boundaries.py","wiki_equiv30_audit.py")},
                release_model=clock.report(), population=population, all_steps=audit.counts,
                by_mode=audit.by_kind, by_tool=audit.by_tool, examples=audit.examples,
                tool_contracts={t:contract(t) for t in sorted(audit.by_tool)}, boundary=boundary)


if __name__ == "__main__":
    report = run()
    print(report["population"],report["all_steps"],flush=True)
    encoded = (json.dumps(report, ensure_ascii=False, sort_keys=True, indent=2)+"\n").encode()
    if OUT.exists():
        require(OUT.read_bytes() == encoded, "existing report differs")
    else:
        with OUT.open("xb") as out:
            out.write(encoded)
