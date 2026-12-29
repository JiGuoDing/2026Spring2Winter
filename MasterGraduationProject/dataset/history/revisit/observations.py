"""Offline comparison of recorded returns. From dataset/history run
python -B -m revisit.observations --check (default). --create writes once.
"""
from collections import Counter, defaultdict
from datetime import date, timedelta
import gzip
from hashlib import sha256
import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "results/scale_feb_v5"
OUTPUT = ROOT / "results/revisit_observations.json"
MANIFEST = "f375b8ac2b22398860651a0ef5b01370efb63a99c273095e3bc43ad37b467f72"
SUMMARY = "ee80c75e623a2082d3152a4c96149b462dbfbd9df8d5a04293b5bea14fdf5451"
REQ, BIND, TRACE = "requests.jsonl.gz", "bindings.jsonl.gz", "dual/trace.jsonl.gz"
EXAMPLES = {"2025-02-13_gamma-074_01-1": "ranking_across_midnight",
            "2025-02-08_beta-006_03-1": "wiki_across_midnight",
            "2025-02-08_alpha-125_00-0": "unp", "2025-02-13_alpha-335_00-0": "cvs"}
RANK_FIELDS = {"wiki": ["page_id", "delta"], "filings": ["cik", "accession", "working_capital"]}
DEFINITIONS = {
    "source": "Historical tool returns to constructed requests. No generation, SQL execution, cache replay or inference about demand.",
    "pairing": "Follow by parent ID only for follow_current. Periodic by user on consecutive UTC days. Use at, never the date embedded in the ID. Resends excluded.",
    "visible": "Both receipts authorized, including empty tables. A prior recorded result does not establish delivery or that the next request consumed it.",
    "both_ok": "Each request has at least one row in its return. This does not require all cells to be known.",
    "snapshot": "Compare literal first-step snapshot values only on visible pairs. Daily and arrival labels differ even on the same UTC date.",
    "same_first_table": "Both visible, same first tool, step status, column list and all ordered rows. Snapshot equality is counted separately.",
    "rank": "Compare the ordered common columns of first tables only for both_ok. No equality claim for other fields or tools.",
    "rank_fields": RANK_FIELDS,
    "periodic_identity": "One tenant, user, scope, object, intent, step path, parameter set and clock mode per series. Fixed first-step membership hash across authorized days. Rolling windows may move.",
    "content": "Compare request status, derived, and the ordered list of (tool, status, columns, rows). Retain every business cell including UTC dates, ready times, filing identifiers, flags, nulls, row order. Exclude all other fields, including receipt at, as_of, snapshot, input_snapshot, bindings, provenance hashes, host and timing. Never score a pair containing a denial.",
    "filing_updates": "On authorized adjacent periodic filings/asset_brief pairs align rows by CIK. Count changed accessions per pair and separately distinct (CIK, old accession, new accession). Newly computable means change_usd went from null to known. Annual changes are not daily changes.",
    "examples": "Named illustrations only. Rankings show the common projection. Annual examples show only companies with changed accessions. No examples enter pair selection.",
}


def require(test, why):
    if not test:
        raise ValueError(why)


def digest(path):
    h = sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def provenance():
    pins = {"manifest.json": MANIFEST, "dual/summary.json": SUMMARY}
    for k, v in pins.items():
        require(digest(SOURCE / k) == v, k)
    m = json.loads((SOURCE / "manifest.json").read_bytes())
    s = json.loads((SOURCE / "dual/summary.json").read_bytes())
    require(s["manifest_sha256"] == MANIFEST and m["count"] == s["verified"] == 50101, "wrong receipt set")
    for name in (REQ, BIND, TRACE):
        pins[name] = s["trace_sha256"] if name == TRACE else m["files"][name]
        require(digest(SOURCE / name) == pins[name], name)
    return {"inputs_sha256": {"results/scale_feb_v5/" + k: v for k, v in pins.items()},
            "code_sha256": {"revisit/" + k: digest(ROOT / "revisit" / k)
                            for k in ("observations.py", "test_observations.py")}}


def stream(name):
    with gzip.open(SOURCE / name, "rb") as f:
        yield from map(json.loads, f)


def returns():
    for r, b, t in zip(stream(REQ), stream(BIND), stream(TRACE), strict=True):
        require(r["id"] == b["id"] == t["id"] and r["at"] == t["at"] and r["at"].endswith("Z"), "misaligned")
        require(all(s["verified"] for s in t["steps"]), "unverified")
        if t["status"] == "denied":
            require(all(not s["sql_calls"] and not s["rows"] for s in t["steps"]), "denied with output")
        else:
            require(t["status"] == ("ok" if any(s["rows"] for s in t["steps"]) else "empty"), "row status")
            require(t["steps"][0]["snapshot"], "missing snapshot")
        yield {**r, **b}, t


def table(s):
    return {k: s[k] for k in ("tool", "status", "columns", "rows")}


def content(t):
    return {"status": t["status"], "derived": t["derived"], "tables": [table(s) for s in t["steps"]]}


def projection(scope, step):
    indexes = [step["columns"].index(k) for k in RANK_FIELDS[scope]]
    return [[row[i] for i in indexes] for row in step["rows"]]


def annual(t):
    first, second = t["steps"]
    def keyed(s):
        records = [dict(zip(s["columns"], row, strict=True)) for row in s["rows"]]
        by_id = {row["cik"]: row for row in records}
        require(len(records) == len(by_id), "duplicate company")
        return by_id
    facts, amounts = keyed(first), keyed(second)
    require(facts.keys() == amounts.keys(), "unmatched company")
    for cik, row in facts.items():
        a = amounts[cik]
        require(row["period"] == a["latest_period"] and row["held"] == a["latest_held"], "period or hold mismatch")
        if a["change_usd"] is not None:
            require(a["change_usd"] == a["latest_assets"] - a["prior_assets"], "annual difference")
        row.update(a)
    return facts


def describe(r, t):
    return {**{k: r[k] for k in ("id", "at", "intent", "object", "params", "text")},
            "snapshot": t["steps"][0]["snapshot"], "status": t["status"]}


def compare(before, after, counts, examples, distinct):
    p, h = before
    r, t = after
    d, follow = r["scope"], r["action"] == "follow_current"
    require(all(p[k] == r[k] for k in ("user", "scope", "object", "tenant", "language")) and p["at"] < r["at"], "identity")
    if follow:
        require(p["id"] == r["parent"] and p["session"] == r["session"] and
                p["params"].items() <= r["params"].items(), "follow inputs")
    else:
        require(p["action"] == r["action"] == "periodic" and
                date.fromisoformat(r["at"][:10]) - date.fromisoformat(p["at"][:10]) == timedelta(days=1), "period")
        require(all(p[k] == r[k] for k in ("intent", "steps", "params", "mode")), "subscription change")
    label = EXAMPLES.get(r["id"])
    if label:
        examples[label] = {"before": describe(p, h), "after": describe(r, t)}
    fields = ["pairs", h["status"] + "_to_" + t["status"]]
    if "denied" in (h["status"], t["status"]):
        fields.append("contains_denial")
    else:
        a, b = h["steps"][0], t["steps"][0]
        same_day = p["at"][:10] == r["at"][:10]
        ss = a["snapshot"] == b["snapshot"]
        both = h["status"] == t["status"] == "ok"
        fields += ["visible", "same_utc_day" if same_day else "cross_utc_day",
                   "same_snapshot" if ss else "different_snapshot"]
        if follow:
            if same_day and p["mode"] == "daily" and r["mode"] == "arrival" and not ss:
                fields.append("same_day_daily_to_arrival_different_snapshot")
            if a["tool"] == b["tool"]:
                fields.append("same_first_tool")
                if table(a) == table(b):
                    fields += ["same_first_table", "same_first_table_ok" if both else "same_first_table_empty"]
                    if ss:
                        fields.append("same_first_table_and_snapshot")
            if both:
                x, y = projection(d, a), projection(d, b)
                fields.append(("same_day_" if same_day else "cross_day_") + ("same_rank" if x == y else "changed_rank"))
                if label:
                    examples[label].update(before_rank=x, after_rank=y)
        else:
            changed = content(h) != content(t)
            fields.append("changed" if changed else "unchanged")
            if changed:
                fields.append("changed_both_ok" if both else "changed_empty_transition")
                distinct["users_with_change"].add(r["user"])
                if both:
                    distinct["users_with_change_both_ok"].add(r["user"])
            if r["intent"] == "filings/asset_brief":
                fields.append("asset_brief_pairs")
                if changed:
                    fields.append("asset_brief_changed")
                old, new = annual(h), annual(t)
                require(old.keys() == new.keys(), "changed company roster")
                changes = []
                for cik, x in old.items():
                    y = new[cik]
                    if x["accession"] != y["accession"]:
                        key = (cik, x["accession"], y["accession"])
                        distinct["accession_updates"].add(key)
                        fields.append("updated_company_rows")
                        if x["change_usd"] is None and y["change_usd"] is not None:
                            fields.append("newly_computable_rows")
                            distinct["newly_computable_updates"].add(key)
                        changes.append({"before": x, "after": y})
                if label:
                    examples[label]["changes"] = changes
    counts["all"].update(fields)
    counts[d].update(fields)


def build():
    proof = provenance()
    wanted = {r["parent"] for r, b in zip(stream(REQ), stream(BIND), strict=True) if b["action"] == "follow_current"}
    waiting, last, examples = {}, {}, {}
    membership, texts, distinct = defaultdict(set), defaultdict(set), defaultdict(set)
    follow, periodic = defaultdict(Counter), defaultdict(Counter)
    actions, daily = Counter(), Counter()
    for r, t in returns():
        a, uid = r["action"], r["user"]
        actions[a] += 1
        if r["id"] in wanted:
            waiting[r["id"]] = (r, t)
        if a == "follow_current":
            compare(waiting.pop(r["parent"]), (r, t), follow, examples, distinct)
        if a == "periodic":
            daily[uid] += 1
            texts[uid].add(r["text"])
            if t["status"] != "denied":
                name = "scope_sha256" if r["scope"] == "wiki" else "portfolio_sha256"
                membership[uid].add(t["steps"][0][name])
            if uid in last:
                compare(last[uid], (r, t), periodic, examples, distinct)
            last[uid] = (r, t)
    require(sum(actions.values()) == 50101 and not waiting and len(wanted) == actions["follow_current"], "coverage")
    require(set(daily.values()) == {28} and all(len(membership[u]) == 1 for u in daily), "unstable roster")
    require(set(examples) == set(EXAMPLES.values()), "missing illustration")
    return {**proof, "definitions": DEFINITIONS, "requests": sum(actions.values()), "actions": dict(actions),
            "follow_current": {k: dict(v) for k, v in follow.items()},
            "periodic": {k: dict(v) for k, v in periodic.items()},
            "series": {"users": len(daily), "days_per_user": 28, "stable_membership": len(membership),
                       "two_wordings": sum(len(v) == 2 for v in texts.values()),
                       **{k: len(v) for k, v in distinct.items()}}, "examples": examples}


def read():
    return json.loads(OUTPUT.read_bytes())


def check():
    calculated = build()
    require(calculated == read(), "observations mismatch")
    return calculated


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser()
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--create", action="store_true", help="create the JSON once, fail if it exists")
    mode.add_argument("--check", action="store_true", help="read-only comparison, the default")
    if parser.parse_args().create:
        result = build()
        data = json.dumps(result, ensure_ascii=False, allow_nan=False, sort_keys=True, indent=2) + "\n"
        with OUTPUT.open("xb") as f:
            f.write(data.encode())
    else:
        result = check()
    print({k: result[k]["all"] for k in ("follow_current", "periodic")})
