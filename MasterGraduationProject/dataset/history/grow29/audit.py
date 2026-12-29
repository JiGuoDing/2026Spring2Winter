"""Read-only, coordinator-side verification of the first whole-month crossing.

No SSH, writes, or SQL workload reruns. Stream the three ordered files, retaining
only IDs, per-wave fingerprints and the first rankings needed for review.
"""
from collections import Counter, defaultdict
from contextlib import ExitStack
from hashlib import file_digest, sha256
from pathlib import Path
import gzip
import json

from grow29.cohorts import BASE, PIN, TARGET
from live.replay import scopes
from scale import generate as g
from scale.replay import validate
from track import build, policy, release
from unified.replay import require

NAMES = ("requests.jsonl.gz", "bindings.jsonl.gz", "trace.jsonl.gz")
FILES = {*NAMES, "cases.jsonl.gz", "users.json", "policy.json", "waves.json"}
STEP_CLOCKS = {"elapsed_with_reference_ms", "sql_ms"}


def _digest(p):
    with p.open("rb") as f:
        return file_digest(f, "sha256").hexdigest()


def _pins(root, entries):
    root = root.resolve()
    for name, expected in entries.items():
        p = root / name
        require(p.resolve() == p and root in p.parents and p.is_file(), "Bad evidence location " + name)
        require(_digest(p) == expected, "File digest mismatch " + name)


def _manifest(root):
    require(_digest(BASE / "summary.json") == PIN, "Unrecognized previous version")
    parent = build.read(BASE / "summary.json")
    header = root / "summary.json"
    stamp = _digest(header)
    doc = build.read(header)
    require(doc["waves"] == list(range(11, 11 + len(doc["waves"]))) and len(doc["waves"]) > 2,
            "Cohorts must be consecutive")
    require(FILES <= parent["files"].keys() and FILES | {"levels.json"} <= doc["files"].keys(), "Missing file")
    _pins(BASE, parent["files"])
    _pins(root, doc["files"])
    for collection in ("inputs", "code"):
        _pins(g.HISTORY, parent[collection])
        _pins(g.HISTORY, doc[collection])
    require(build.read(root / "policy.json") == policy.SETTINGS, "Trigger policy changed")
    require(not any(doc[k] for k in ("sampled", "cache_measured", "model_execution")), "Unsupported execution claims")
    return parent, doc, stamp


def _rosters(root, numbers):
    users = build.read(root / "users.json")
    prior_users = build.read(BASE / "users.json")
    proofs = build.read(root / "waves.json")
    require(users["inherited"] == prior_users["inherited"] and users["additional"][:2] == prior_users["additional"]
            and proofs[:2] == build.read(BASE / "waves.json"), "Previous cohorts changed")
    owners, expected = {}, {}
    for n, group, proof in zip(numbers, users["additional"], proofs, strict=True):
        require(n == proof["wave"] and proof["users"] == len(group["users"]) == 60, "Cohort metadata")
        names = {u["user"] for u in group["users"]}
        require(len(names) == 60 and not names.intersection(owners), "Duplicate cohort")
        owners.update(dict.fromkeys(names, n))
        if n <= 12:
            continue
        original, rows = g.plan_wave(n)
        rows.sort(key=lambda r: (r["at"], r["id"]))
        g.validate(rows, [])
        require(original == group and len(rows) == proof["count"] and names == {r["user"] for r in rows},
                "Unexpected cohort or missing users")
        h = sha256()
        for r in rows:
            h.update(build.encode(r))
        expected[n] = h.hexdigest()
    return owners, expected


def _triples(stack, root):
    return zip(*(stack.enter_context(gzip.open(root / n, "rb")) for n in NAMES), strict=True)


def _decode(raw):
    require(all(b.endswith(b"\n") for b in raw), "Incomplete line")
    a, b, t = map(json.loads, raw)
    require(a.keys() == set(build.PUBLIC) and a.keys() & b.keys() == {"id"}
            and a["id"] == b["id"] == t["id"] and a["at"] == t["at"], "Request, binding and trace disagree")
    return a | b, t


def _check_levels(levels, numbers, regular, reviews):
    users, total = 900, 58630
    require(levels[0] == dict(wave=12, users=users, requests=total), "Wrong starting size")
    for n, level in zip(numbers, levels[1:], strict=True):
        require(total < TARGET, "Extra cohort after crossing")
        users += 60
        total += regular[n] + reviews[n]
        require(level["wave"] == n and level["requests"] == total and level["users"] == users
                and level["regular"] == regular[n] and level["reviews"] == reviews[n], "Incomplete growth level")
    require(total >= TARGET, "Insufficient demand")
    return total, users


def _check_cases(root, cases):
    counts = defaultdict(Counter)
    with gzip.open(root / "cases.jsonl.gz", "rb") as source:
        for case, raw in zip(cases, source, strict=True):
            require(build.encode(case) == raw, "Trigger state, cutoff, or source differs")
            counts[case["scope"]][case["state"]] += 1
    return counts


def _review(r, t, prior):
    key = r["case_source"]
    require(key in prior and r["parent"] is None and r["action"] == "scheduled_review", "Unexpected review")
    original = prior.pop(key)
    require(build.checked(r, original, t["steps"]) == t, "Mismatched review trace")


def audit(root):
    """Validate a completed release, fail on the first mismatch and return portable counts."""
    root = Path(root)
    parent, doc, stamp = _manifest(root)
    owners, expected = _rosters(root, doc["waves"])
    objects = scopes(build.FROZEN)
    last, observed, seen = None, set(), set()
    users = defaultdict(set)
    totals = defaultdict(release.audit_stats)
    endpoints, dates, outcomes = Counter(), Counter(), defaultdict(Counter)
    reviews, regular = Counter(), Counter()
    data_hash = {n: sha256() for n in expected}
    base_hash = {k: sha256() for k in NAMES}
    lineage, business, plans = sha256(), sha256(), sha256()
    prior = {}

    def sources():
        nonlocal last
        with ExitStack() as handles:
            old = _triples(handles, BASE)
            for raw in _triples(handles, root):
                r, t = _decode(raw)
                owner, rid = r["user"], r["id"]
                pos = r["at"], rid
                require((last is None or last < pos) and rid not in seen and r["at"].startswith("2025-02-")
                        and r["at"].endswith("Z"), "Duplicate, order or horizon")
                if r["parent"] is not None:
                    require(r["parent"] in seen, "Orphaned request")
                seen.add(rid)
                last = pos
                n = owners.get(owner, 0)
                if n <= 12:
                    require(next(old, None) == raw, "Changed or inserted prior observation")
                    observed.add(owner)
                review = "case_source" in r
                origin = "tracking" if review else ("new_users" if n else "inherited")
                for name in ("combined", origin):
                    users[name].add(owner)
                    release.count(totals[name], r, t)
                if origin == "inherited":
                    for k, b in zip(NAMES, raw, strict=True):
                        base_hash[k].update(b)
                lineage.update(raw[0])
                lineage.update(raw[1])
                stripped = dict(t, steps=[{k: v for k, v in s.items() if k not in STEP_CLOCKS} for s in t["steps"]])
                business.update(build.encode(stripped))
                if review:
                    _review(r, t, prior)
                    plans.update(build.encode(r))
                    reviews[n] += 1
                    endpoints[r["scope"] + "/" + r["tenant"]] += 1
                    dates[r["at"][:10]] += 1
                    outcomes[r["scope"]].update(x[-1] for x in t["steps"][1]["rows"])
                    continue
                if n > 12:
                    data_hash[n].update(build.encode(r))
                    regular[n] += 1
                    validate(r, t, objects)
                if r["intent"] in policy.PAGES + policy.COMPANIES and r["action"] != "resend":
                    first = t["steps"][0]
                    if first["status"] == "ok":
                        prior[rid] = {k: first[k] for k in ("rows", "reference_sha256", "snapshot")}
                # The causal planner never sees generated follow-ups.
                if r["steps"][0] in ("growth_top", "filings/working_capital"):
                    yield r, t
            require(next(old, None) is None and len(observed) == 900, "Incomplete original stream")

    generated, cases, _ = policy.plan(sources(), *build.events())
    generated_hash = sha256()
    for request in generated:
        generated_hash.update(build.encode(request))
    require(generated_hash.digest() == plans.digest() and len(generated) == sum(reviews.values()),
            "Wrong follow-up, extra request or missing trigger")
    states = _check_cases(root, cases)
    require(states == doc["cases"] and dates == doc["reviews_by_day"] and endpoints == doc["reviews_by_endpoint"]
            and outcomes == doc["review_outcomes"], "Tracking totals")
    require({n: h.hexdigest() for n, h in data_hash.items()} == expected, "Planned demand differs")
    require({k: h.hexdigest() for k, h in base_hash.items()} == parent["old_uncompressed_sha256"]
            == doc["old_uncompressed_sha256"], "Underlying 50,101 requests differ")
    require(lineage.hexdigest() == doc["lineage_sha256"] and business.hexdigest() == doc["business_sha256"],
            "Semantic fingerprint")
    for origin, counts in totals.items():
        counts.update(users=len(users[origin]), distinct_sql=len(counts["by_tool"]))
    require(build.encode(totals) == build.encode(doc["counts"]), "Execution counts or host attribution")
    requests, population = _check_levels(build.read(root / "levels.json"), doc["waves"][2:], regular, reviews)
    require(requests == len(seen) and population == len(users["combined"]), "Whole cohort totals")
    base = parent["counts"]["combined"]["requests"]
    require(base == 58630 and requests == base + sum(regular.values()) + sum(reviews[n] for n in expected),
            "Coverage of previous and added requests")
    require(_digest(root / "summary.json") == stamp, "Summary changed during verification")
    return dict(summary_sha256=stamp, parent_sha256=PIN, through=doc["waves"][-1], original=base,
                added_regular=sum(regular.values()), added_tracking=sum(reviews[n] for n in expected),
                tracking=len(generated), cases=len(cases), requests=requests, users=population,
                sql_calls=totals["combined"]["sql_calls"], lineage_sha256=lineage.hexdigest(),
                business_sha256=business.hexdigest(), ordered_prior_bytes=True, full_trigger_replay=True)


if __name__ == "__main__":
    from grow29.cohorts import ROOT
    print(json.dumps(audit(ROOT), indent=2))
