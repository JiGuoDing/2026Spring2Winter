"""Verify all eligible v5 first-step contexts locally. Never append generated requests."""
from collections import Counter
from contextlib import closing
import gzip
from hashlib import sha256
import json
from pathlib import Path
from statistics import median

from continuity.reports import FROZEN, MANIFEST_SHA256, SUMMARY_SHA256
from continuation.finance import (TOOL, PARENT, PATH, ORIGINAL, NEXT, COLUMNS, TYPES, SQL_HASHES, SCOPED_HASHES,
                                  Backend, text)
from unified.sec import RESULTS, _checked, _check, reference

OUTPUT = RESULTS / "continuation_finance"


def encode(x):
    return (json.dumps(x, sort_keys=True, separators=(",", ":"), ensure_ascii=False) + "\n").encode()


def read_lines(name, expected):
    path = FROZEN / name
    h = sha256()
    with path.open("rb") as source:
        while block := source.read(1 << 20):
            h.update(block)
    _check(h.hexdigest() == expected, "v5 hash " + name)
    with gzip.open(path) as src:
        yield from src


def audit(engine):
    manifest = json.loads(_checked(FROZEN / "manifest.json", MANIFEST_SHA256))
    summary = json.loads(_checked(FROZEN / "dual/summary.json", SUMMARY_SHA256))
    _check(summary["manifest_sha256"] == MANIFEST_SHA256, "frozen release")
    sources = [read_lines(name, manifest["files"][name]) for name in ("requests.jsonl.gz", "bindings.jsonl.gz")]
    sources.append(read_lines("dual/trace.jsonl.gz", summary["trace_sha256"]))
    checks, elapsed, states, outcomes = [], [], Counter(), Counter()
    actions, intents, skipped_dates = Counter(), Counter(), Counter()
    groups, days, tenants, distinct = set(), set(), set(), set()
    total = 0
    for n, (rq, binding, trace) in enumerate(zip(*sources, strict=True), 1):
        if PARENT.encode() not in binding:
            continue
        context = json.loads(binding)
        if context["steps"][0] != PARENT:
            continue
        total += 1
        if context["params"]["report_day"] != str(ORIGINAL):
            skipped_dates[context["params"]["report_day"]] += 1
            continue
        req, saved = json.loads(rq), json.loads(trace)
        _check(req["id"] == context["id"] == saved["id"] and req["at"] == saved["at"], "v5 alignment")
        parent = saved["steps"][0]
        _check(parent["tool"] == PARENT and parent["host"] == "gpu05", "v5 source")
        args = dict(context["params"], portfolio=context["object"])
        at, tenant = req["at"], req["tenant"]
        first = engine.execute(PARENT, args, at, tenant)
        _check(first["verified"] and all(parent[k] == v for k, v in first.items() if k != "sql_ms"),
               "first step changed " + req["id"])
        second = engine.execute(TOOL, args, at, tenant, prior=parent)
        expected = {"ok":"ok", "empty":"skipped", "denied":"denied"}[first["status"]]
        _check(second["verified"] and second["status"] == expected and first["snapshot"] == second["snapshot"]
               and second["sql_calls"] == int(expected == "ok"), "detail contract " + req["id"])
        _check([r[1:3] for r in second["rows"]] == [r[:2] for r in first["rows"]], "lost or reordered ranks")
        checks.append(dict(v5_row=n, id=req["id"], tenant=tenant, at=at, params=args, source=context["intent"],
                           parent_status=first["status"], parent_rows_sha256=first.get("reference_sha256"),
                           snapshot=second["snapshot"], result=second["status"], rows=second["rows"],
                           reference_sha256=second.get("reference_sha256")))
        if expected == "ok":
            elapsed.append(second["sql_ms"])
            outcomes.update(r[-1] for r in second["rows"])
            distinct.add(second["reference_sha256"])
        states[first["status"]] += 1
        actions[context["action"]] += 1
        intents[context["intent"]] += 1
        groups.add(context["object"])
        days.add(at[:10])
        tenants.add(tenant)
    _check(n == manifest["count"] == 50101 and len(checks) == 1137, "first-step coverage")
    payload = gzip.compress(b"".join(map(encode, checks)), mtime=0)
    first = checks[0]
    sample = first["params"].copy()
    portfolio = sample.pop("portfolio")
    report = dict(tool=TOOL, parent=PARENT, source_requests=n, candidate_parents=total,
                  not_applicable_by_period=dict(skipped_dates), covered=len(checks),
                  parent_status=dict(states), verified_continuations=len(elapsed),
                  outcomes=dict(outcomes), returned_rows=sum(outcomes.values()),
                  lists_without_kth=sum(bool(x["rows"]) and x["rows"][0][7] is None for x in checks),
                  distinct_nonempty_results=len(distinct), scopes=sorted(groups), days=sorted(days),
                  tenants=sorted(tenants), source_intent=dict(intents), source_action=dict(actions),
                  columns=COLUMNS[TOOL], types=TYPES[TOOL], report_day=str(ORIGINAL), next_day=str(NEXT),
                  example=dict(v5_row=first["v5_row"], **text(TOOL, portfolio, sample, first["at"])),
                  source_manifest_sha256=MANIFEST_SHA256, trace_sha256=summary["trace_sha256"],
                  input_hashes=engine.source_hashes, sql_sha256=SQL_HASHES[TOOL],
                  scoped_sql_sha256=SCOPED_HASHES[TOOL],
                  output_sha256=reference.signature([json.loads(encode(x)) for x in checks]),
                  files={"checks.jsonl.gz": sha256(payload).hexdigest()},
                  code={f.name:sha256(f.read_bytes()).hexdigest() for f in
                        (PATH, PATH.with_name("__init__.py"), Path(__file__))},
                  note="Candidate tool on the original frozen first-step contexts. No request insertion or cache.")
    return report, payload, elapsed


def main():
    with closing(Backend()) as engine:
        _check(engine.db.execute("SELECT current_setting('threads')").fetchone() == (1,), "thread limit")
        report, payload, elapsed = audit(engine)
    OUTPUT.mkdir(exist_ok=True, parents=True)
    for name, blob in (("checks.jsonl.gz", payload), ("summary.json", encode(report))):
        path = OUTPUT / name
        if path.exists():
            _check(path.read_bytes() == blob, "Refuse to replace existing receipt")
        else:
            with path.open("xb") as f:
                f.write(blob)
    print(json.dumps({k: v for k, v in report.items() if k not in ("example", "code", "input_hashes")}, indent=2))
    print("SQL+fetch ms", dict(median=median(elapsed), p95=sorted(elapsed)[(95*len(elapsed)-1)//100]))


if __name__ == "__main__":
    main()
