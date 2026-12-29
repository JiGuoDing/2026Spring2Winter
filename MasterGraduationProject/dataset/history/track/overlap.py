"""Read the signed February workload once. Count earlier equal first steps, not cache hits.

Run in dataset/history with python -B -m track.overlap. Separate all recorded version
tags from the versions the SQL actually reads. Filing clock differences are allowed
only in a third count, always within one snapshot and the same access interval.
"""
from collections import Counter, defaultdict
from contextlib import ExitStack
from datetime import datetime, timedelta
from hashlib import sha256
from pathlib import Path
import gzip
import json
import sys

RESULTS = Path(__file__).resolve().parents[1] / "results"
ROOT = RESULTS / "track29_w12"
SUMMARY = "dba56fbd0ad730d14fbb618e1243bf91e4914aba938c2b14df3a16391a708c52"
RULES = "eb655c1c9934c17f076b960885fbe0b5e4cc04190bb86449b63627a39bfc1f89"
TOOLS = {"growth_top": "wiki", "filings/working_capital": "filings"}
DAY = timedelta(days=1)
PINS = {
    "business/growth_top.sql": "129ed7723756dcdacf4c5e82858be37dc3c2c145b65c5f15eab04bd6eebe1653",
    "expanded/wiki.py": "d776d10b2c1342df6c7cf6469ff8a79f53e3e78e7e2e0674749072fa0bb8eea0",
    "continuation/wiki/__init__.py": "121441ddd6732f219b1bb307bdc34f0fa63fe6d8dc0e679916ef511ca36f41b0",
    "business/filings/working_capital.sql": "eadb6b808dba8ba80cde61068f457e5bd45cccef876d80bb7df529a1ee351df9",
    "expanded/sec.py": "d81492711207769f09836be56cace0541c33ac1ac7b42c28b122cd7a92418127",
}


def check(condition, why):
    if not condition:
        raise ValueError(why)


def read(path, expected):
    raw = path.read_bytes()
    check(sha256(raw).hexdigest() == expected, path.name)
    return json.loads(raw)


class Compressed:
    def __init__(self, stream):
        self.stream = stream
        self.digest = sha256()

    def read(self, n=-1):
        data = self.stream.read(n)
        self.digest.update(data)
        return data


def stream(summary):
    names = ["requests.jsonl.gz", "bindings.jsonl.gz", "trace.jsonl.gz"]
    with ExitStack() as stack:
        compressed = [Compressed(stack.enter_context((ROOT / n).open("rb"))) for n in names]
        data = [stack.enter_context(gzip.GzipFile(fileobj=f, mode="rb")) for f in compressed]
        previous = None
        seen = set()
        for public, binding, trace in zip(*data, strict=True):
            r, b, t = map(json.loads, (public, binding, trace))
            pos = r["at"], r["id"]
            check(r.keys() & b.keys() == {"id"} and r["id"] == b["id"] == t["id"] and
                  r["at"] == t["at"] and r["id"] not in seen and
                  (previous is None or previous < pos), "unaligned or unordered request")
            seen.add(r["id"])
            previous = pos
            yield r | b, t
        for n, f in zip(names, compressed):
            check(f.digest.hexdigest() == summary["files"][n], "file changed: " + n)
        check(len(seen) == summary["counts"]["combined"]["requests"], "incomplete input")


def grant(r, at, rules):
    active = tuple((low, high) for tenant, scope, low, high in rules
                   if (tenant, scope) == (r["tenant"], r["scope"]) and
                   datetime.fromisoformat(low) <= at < datetime.fromisoformat(high))
    check(active, "no valid permission")
    return active


def fingerprint(value):
    return sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def describe(r, s, rules):
    """Keep the grant and the exact object set separate from the ranking's own time."""
    at = datetime.fromisoformat(r["at"][:-1])
    tenant, scope, obj = r["tenant"], r["scope"], r["object"]
    check(s["tool"] == r["steps"][0] and TOOLS[s["tool"]] == scope, "domain mismatch")
    check(s["verified"] and s["sql_calls"] == 1 and s["rows"] and
          fingerprint(s["rows"]) == s["reference_sha256"], "unverified board")
    window = s["bindings"].copy()
    access = grant(r, at, rules)
    snapshot = [s["snapshot"]]
    if scope == "wiki":
        day = at.date() - (DAY if "case_source" in r else timedelta())
        midnight = str(day) + "T00:00:00Z"
        stop = day - DAY
        width = r["params"]["width_days"] * DAY
        check(s["sql_sha256"] == PINS["business/growth_top.sql"] and
              s["as_of"] == midnight and s["snapshot"] == f"daily/{obj}/{day}" and
              s["origin_tenant"] == tenant and s["scope"] == obj and
              window == dict(start=str(stop-2*width), split=str(stop-width), stop=str(stop),
                             k=r["params"]["k"]), "wrong page interval")
        check(grant(r, datetime.fromisoformat(midnight[:-1]), rules) == access, "page time grant")
        boundary = [s["scope_sha256"], s["scope_size"]]
        # growth_top references only live.traffic joined to the fixed page set.
        # input_snapshot also counts page revisions up to the arrival instant.
        snapshot.append(s["as_of"])
        clock = s["as_of"]
    else:
        clock = window.pop("clock")
        check(s["sql_sha256"] == PINS["business/filings/working_capital.sql"] and
              clock == r["at"] and s["portfolio"] == obj and
              window == dict(tenant=tenant, **r["params"]) and
              s["snapshot"].startswith("filings-v2/" + clock[:10] + "/"), "wrong filing interval")
        boundary = [s["portfolio_sha256"], s["scope_bindings"], s["scoped_sql_sha256"]]
        snapshot.extend([s["visible_reports"], s["pending_corrections"], s["portfolio_size"]])
    keys = dict(scope=fingerprint([tenant, scope, access, obj, boundary, s["tool"], s["sql_sha256"]]),
                window=fingerprint([r["params"], window]), snapshot=fingerprint(snapshot),
                global_snapshot=fingerprint([snapshot, s["input_snapshot"] if scope == "wiki" else None]),
                clock=clock, output=fingerprint([s["columns"], s["rows"]]))
    return dict(id=r["id"], at=r["at"], owner=r["user"], intent=r["intent"],
                review="case_source" in r, **keys)


def match_key(item, mode):
    tag = "global_snapshot" if mode == "literal" else "snapshot"
    return (item["scope"], item["window"], item[tag], None if mode == "same_snapshot" else item["clock"])


def classify(item, source, candidates, mode):
    """Count each review once per indicator. Other demand excludes the source request."""
    key = match_key(item, mode)
    prior = [p for p in candidates if p["at"] < item["at"] and p["id"] != source["id"]]
    check(all(match_key(p, mode) == key for p in prior), "wrong index")
    same = [p for p in prior if p["output"] == item["output"]]
    origin = match_key(source, mode) == key and source["output"] == item["output"]
    regular = [p for p in same if not p["review"]]
    return dict(source=int(origin), other=int(bool(same)), either=int(origin or bool(same)),
                both=int(origin and bool(same)), neither=int(not origin and not same),
                other_nonreview=int(bool(regular)), other_review=int(any(p["review"] for p in same)),
                other_user_nonreview=int(any(p["owner"] != item["owner"] for p in regular)),
                other_intent_nonreview=int(any(p["intent"] != source["intent"] for p in regular)),
                other_input_with_different_result=int(len(prior) > len(same)))


def count(pairs, rules):
    previous = {}
    groups = {mode: defaultdict(list) for mode in ("literal", "tool_snapshot", "same_snapshot")}
    output = {domain: {"origin_components": Counter(), "reviews": 0,
                       **{mode: Counter() for mode in groups}} for domain in TOOLS.values()}
    for r, t in pairs:
        s = t["steps"][0]
        review = "case_source" in r
        check(review == (r["action"] == "scheduled_review"), "missing lineage")
        if s["tool"] not in TOOLS or s["status"] != "ok":
            check(not review, "missed review")
            continue
        item = describe(r, s, rules)
        if review:
            origin = previous[r["case_source"]]
            check(not origin["review"] and origin["owner"] == item["owner"] and
                  origin["at"] < r["at"] and t["derived"]["case_source"] == origin["id"],
                  "bad parent")
            record = output[r["scope"]]
            record["reviews"] += 1
            record["origin_components"].update(
                {k: int(item[k] == origin[k]) for k in
                 ("scope", "window", "snapshot", "global_snapshot", "clock", "output")})
        for mode, index in groups.items():
            bucket = index[match_key(item, mode)]
            if review:
                record[mode].update(classify(item, origin, bucket, mode))
            bucket.append(item)
        previous[r["id"]] = item
    return output


def main():
    for name, expected in PINS.items():
        check(sha256((RESULTS.parent / name).read_bytes()).hexdigest() == expected, name)
    summary = read(ROOT / "summary.json", SUMMARY)
    rules = read(RESULTS / "filing_business_v1.json", RULES)["report"]["rules"]
    report = count(stream(summary), rules)
    check({d: v["reviews"] for d, v in report.items()} == summary["counts"]["tracking"]["by_domain"],
          "unexpected review count")
    out = dict(version=ROOT.name, summary_sha256=SUMMARY, policy_sha256=RULES, inputs=PINS,
               audit_sha256=sha256(Path(__file__).read_bytes()).hexdigest(), counts=report,
               unit="Reviews with at least one match among strictly earlier arrivals. Indicators overlap.",
               source="The specific case_source request. Other excludes that request, includes earlier reviews.",
               origin_components="Independent comparisons. Scope includes tenant, active grant, object roster and applied SQL.",
               literal="Equal tenant/grant, scope, SQL, parameters, all bindings, all snapshot tags and ordered columns/rows.",
               tool_snapshot="As literal but growth_top uses the daily traffic snapshot. It does not read page revisions.",
               same_snapshot="As tool_snapshot. Filing clock can vary only within the identical dated visibility snapshot and grant.",
               limitation="Constructed follow-ups. No delivery times, residency, cache hits, saved time or gain inferred.")
    blob = (json.dumps(out, sort_keys=True, indent=2) + "\n").encode()
    if sys.argv[1:] == ["--stdout"]:
        sys.stdout.buffer.write(blob)
        return
    path = RESULTS / "track29_overlap.json"
    if path.exists():
        check(path.read_bytes() == blob, "existing audit differs")
    else:
        with path.open("xb") as stream_out:
            stream_out.write(blob)
    print(json.dumps(report))


if __name__ == "__main__":
    main()
