"""Audit the same v5 ranked keys against preceding originals. No cache runs or writes to v5."""
from collections import Counter, defaultdict
from datetime import datetime
import gzip
from hashlib import sha256
import json

from continuity.finance_sources import (
    ARCHIVE, BASE, HERE, HISTORY, OUT, PINS, TOOL, digest, encoded, load_sources, missing_targets, pin,
    predecessor, publish, require, trace_path,
)
from continuity.finance_facts import TAGS, extract, strict
from live.finance import FIN, SHA
from unified.sec import RECEIPT, RESULTS, duckdb, reference

SQL = HERE / "sql/finance_history.sql"
RULES = json.loads(pin(RESULTS / "filing_business_v1.json", RECEIPT).read_bytes())["report"]["rules"]


def requests():
    lock = json.loads(pin(BASE / "dual/summary.json").read_bytes())
    manifest = json.loads(pin(BASE / "manifest.json", lock["manifest_sha256"]).read_bytes())
    def stream(name):
        path = pin(BASE / name, manifest["files"][name])
        with gzip.open(path) as f:
            yield from f
    targets = {}
    for i, (binding, public) in enumerate(zip(stream("bindings.jsonl.gz"), stream("requests.jsonl.gz"),
                                                strict=True), 1):
        if b"filings/capital_change" not in binding:
            continue
        b, p = json.loads(binding), json.loads(public)
        require(b["id"] == p["id"] and b["id"] not in targets and b["intent"] == "filings/capital_change",
                "Request join")
        targets[p["id"]] = dict(b, at=p["at"], tenant=p["tenant"], sequence=i)
    require(i == manifest["count"] == 50101 and len(targets) == 253, "Frozen request count")
    with gzip.open(trace_path()) as f:
        for i, line in enumerate(f, 1):
            if b"filings/working_capital" not in line:
                continue
            trace = json.loads(line)
            r = targets.get(trace["id"])
            if r is not None:
                require(i == r["sequence"] and trace["at"] == r["at"], "Trace order")
                r["trace"] = trace
    require(i == 50101 and all("trace" in r for r in targets.values()), "Missing trace")
    return list(targets.values())


def amounts(evidence, key, period, held):
    if held:
        return (None, None)
    obj = evidence[key]["columns"][period]
    return tuple(obj[tag]["usd"] for tag in TAGS)


def delta(current, prior):
    ca, cl = [None if a is None or b is None else a-b for a, b in zip(current, prior, strict=True)]
    return [ca, cl, ca-cl if ca is not None and cl is not None else None]


def ranking(r, evidence, held, include_added):
    rows = []
    for acc, doc in evidence.items():
        cik, period = doc["cik"], doc["period"]
        if ((not include_added and doc["added"]) or period != r["params"]["report_day"] or
                doc["ready"] > r["at"] or cik not in FIN["groups"][r["object"]]):
            continue
        ca, cl = amounts(evidence, acc, period, (cik, period) in held)
        if ca is not None and cl is not None:
            rows.append([cik, acc, ca, cl, ca-cl])
    return sorted(rows, key=lambda row: (-row[-1], row[0]))[:r["params"]["k"]]


def install(db, annual, amendments, evidence):
    reference.install_policy(db, RULES)
    db.execute("""CREATE TABLE annual(cik VARCHAR,acc VARCHAR,period DATE,ready TIMESTAMP);
                  CREATE TABLE changes(cik VARCHAR,period DATE,ready TIMESTAMP);
                  CREATE TABLE balances(acc VARCHAR,period DATE,ca HUGEINT,cl HUGEINT)""")
    db.executemany("INSERT INTO annual VALUES (?,?,?,?)",
                   [(m["cik"], a, m["period"], m["ready"][:-1]) for a, m in annual.items()])
    db.executemany("INSERT INTO changes VALUES (?,?,?)",
                   [(c, p, m["ready"][:-1]) for (c, p), batch in amendments.items() for m in batch])
    db.executemany("INSERT INTO balances VALUES (?,?,?,?)",
                   [(a, p, *amounts(evidence, a, p, False)) for a, doc in evidence.items() for p in doc["columns"]])


def audit_request(r, annual, amendments, evidence, db, sql):
    trace, at = r["trace"], r["at"]
    clock = datetime.fromisoformat(at[:-1])
    allowed = any(t == r["tenant"] and s == "filings" and datetime.fromisoformat(lo) <= clock
                  < datetime.fromisoformat(hi) for t, s, lo, hi in RULES)
    record = {k:r[k] for k in ("id", "action", "at", "tenant", "object", "sequence", "params")}
    record["status"] = trace["status"]
    steps = trace["steps"]
    require(bool(steps) and all(s["verified"] for s in steps), "Invalid v5 step")
    if not allowed:
        require(trace["status"] == "denied" and len(steps) == 1 and not steps[0]["rows"], "Policy mismatch")
        return record, []
    held = {k for k, v in amendments.items() if any(m["ready"] <= at for m in v)}
    fixed = ranking(r, evidence, held, False)
    require(fixed == steps[0]["rows"] and steps[0]["portfolio"] == r["object"] and
            steps[0]["bindings"] == dict(r["params"], tenant=r["tenant"], clock=at), "Rank mismatch")
    record["rank_would_change_if_expanded"] = ranking(r, evidence, held, True) != fixed
    if not fixed:
        require(trace["status"] == "empty" and len(steps) == 1, "Empty rank mismatch")
        return record, []
    keys = [row[:2] for row in fixed]
    args = dict(tenant=r["tenant"], clock=at, reports=keys)
    require(len(steps) == 2 and trace["status"] == "ok" and steps[1]["tool"] == TOOL
            and steps[1]["portfolio"] == r["object"] and steps[1]["bindings"] == args
            and steps[0]["snapshot"] == steps[1]["snapshot"], "Downstream inputs")
    args.update(members=FIN["groups"][r["object"]], clock=clock)
    computed = db.execute(sql, args).fetchall()
    rows = []
    for i, (key, old, query) in enumerate(zip(keys, steps[1]["rows"], computed, strict=True), 1):
        cik, acc = key
        cur = annual[acc]
        prior = predecessor(annual, cur, at)
        a, p = prior["accession"], prior["period"]
        held_prior = (cik, p) in held
        current = amounts(evidence, acc, cur["period"], (cik, cur["period"]) in held)
        original = amounts(evidence, a, p, held_prior)
        comparative = amounts(evidence, acc, p, held_prior)
        primary, secondary = delta(current, original), delta(current, comparative)
        expected = [cik, acc, a, p, *primary, *secondary]
        require([*query[:3], str(query[3]), *query[4:]] == expected, "SQL/Python discrepancy")
        added = evidence[a]["added"]
        require(old == ([cik, acc] + [None]*5 if added else expected[:7]), "Unexpected v5 amount or prior")
        reason = ("pending_amendment" if held_prior else "missing_or_ambiguous_fact"
                  if None in primary else "complete")
        rows.append(dict(id=r["id"], position=i, cik=cik, accession=acc, period=cur["period"], prior_accession=a,
                         prior_period=p, prior_ready=prior["ready"], old_changes=old[4:], current=current,
                         prior_original=original, prior_comparative=comparative, changes=primary,
                         comparative_changes=secondary, difference=original != comparative,
                         previous_gap="prior_original_absent" if added else None, coverage=reason))
    record.update(rank_rows=len(rows), preceding_document_rows_added=sum(x["previous_gap"] is not None for x in rows),
                  original_rows_with_amounts=sum(any(v is not None for v in x["old_changes"]) for x in rows),
                  new_rows_with_amounts=sum(any(v is not None for v in x["changes"]) for x in rows),
                  complete_rows=sum(x["coverage"] == "complete" for x in rows),
                  differing_comparatives=sum(x["difference"] for x in rows),
                  old_rows_sha256=steps[1]["reference_sha256"])
    return record, rows


def accounting_note():
    acc = "0000064803-24-000007"
    # The same signed file has already been checked by extract().
    doc = strict.etree.fromstring((ARCHIVE / (acc + ".html")).read_bytes(),
                                 strict.etree.XMLParser(no_network=True, resolve_entities=False))
    tables = [" ".join(" ".join(t.itertext()).split()) for t in doc.xpath("//*[local-name()='table']")]
    matched = [t for t in tables if "Total current assets 65,682 ( 49 ) 65,633" in t
               and "Total current liabilities 69,736 ( 315 ) 69,421" in t]
    require(len(matched) == 1 and "Impact of Change in Accounting Policy" in matched[0], "CVS bridge")
    return dict(accession=acc, note="Impact of Change in Accounting Policy", period="2022-12-31",
                current_assets_adjustment_usd=-49_000_000, current_liabilities_adjustment_usd=-315_000_000,
                working_capital_adjustment_usd=266_000_000)


def build():
    reqs = requests()
    filings, annual, amendments = load_sources()
    needed = missing_targets()
    compare = defaultdict(set)
    for r in reqs:
        if len(r["trace"]["steps"]) == 2:
            for _, acc, *_ in r["trace"]["steps"][1]["rows"]:
                compare[acc].add(predecessor(annual, annual[acc], r["at"])["period"])
    evidence = extract(filings, needed, annual, compare)
    sql = SQL.read_text(encoding="utf8")
    records, lines = [], []
    with duckdb.connect(":memory:", config={"threads":1, "memory_limit":"128MB", "max_temp_directory_size":"0B"}) as db:
        install(db, annual, amendments, evidence)
        for r in reqs:
            note, details = audit_request(r, annual, amendments, evidence, db, sql)
            records.append(note)
            lines.extend(details)
    executed = [x for x in records if x["status"] == "ok"]
    missing = [x for x in executed if not x["original_rows_with_amounts"]]
    require((len(executed), len(missing), len(lines)) == (234,144,1501), "Baseline drift")
    fields = ["current_assets", "current_liabilities", "working_capital"]
    differences = {x["accession"] for x in lines if x["difference"]}
    report = dict(original_candidate_pool="40 v5 reports only. New originals supply prior amounts only.",
                  primary="Newest strictly earlier annual period available by request arrival, as originally filed",
                  comparative="The earlier period as shown inside the ranked filing, never used as a replacement",
                  availability="The first UTC midnight after acceptance. Pending amendments suppress amounts.",
                  units="USD", amount_order=fields, documents=evidence,
                  correction_metadata=[x for group in amendments.values() for x in group if x["ready"]<"2025-03-01"],
                  discrepancy_details=[accounting_note()] if "0000064803-24-000007" in differences else [])
    files = {"reports.json":encoded(report),
             "requests.jsonl.gz":gzip.compress(b"".join(map(encoded,records)), mtime=0),
             "rows.jsonl.gz":gzip.compress(b"".join(map(encoded,lines)), mtime=0)}
    for name, data in files.items():
        publish(OUT/name, data)
    outputs = list(files) + [f"originals/{a}.{ext}" for a in sorted(needed) for ext in ("html.gz","json")]
    summary = dict(original_stream_requests=50101, target_requests=len(records),
                   statuses=dict(Counter(x["status"] for x in records)), verified_sql_per_request=len(executed),
                   added_originals=len(needed), base_originals=len(filings), ranked_report_pairs=len(compare),
                   old_without_any_amount=len(missing), recovered=sum(bool(x["new_rows_with_amounts"]) for x in missing),
                   still_without_any_amount=sum(not x["new_rows_with_amounts"] for x in executed),
                   all_rows_complete_requests=sum(x["rank_rows"] == x["complete_rows"] for x in executed),
                   recovered_independent=sum(x["action"]=="independent" and bool(x["new_rows_with_amounts"]) for x in missing),
                   rows=len(lines), previously_missing_rows=sum(bool(x["previous_gap"]) for x in lines),
                   row_coverage=dict(Counter(x["coverage"] for x in lines)),
                   comparison_disagreements=sum(x["difference"] for x in lines),
                   comparison_disagreement_accessions=sorted(differences),
                   hypothetical_changed_rank_count=sum(x.get("rank_would_change_if_expanded", False) for x in records),
                   hypothetical_changed_rank_of_executed=sum(x["rank_would_change_if_expanded"] for x in executed),
                   candidate_check="Only a count for the same permitted requests. No changed ranks enter the evidence.",
                   input_sha256={p.relative_to(HISTORY.parent).as_posix():v for p,v in PINS.items()},
                   portfolio_sha256=SHA, policy_receipt_sha256=RECEIPT, trace_sha256=digest(trace_path()),
                   code={p.relative_to(HISTORY).as_posix():digest(p)
                         for p in [HERE/"finance.py", HERE/"finance_facts.py", HERE/"finance_sources.py",SQL]},
                   files={name:digest(OUT/name) for name in outputs})
    publish(OUT/"summary.json", encoded(summary))
    print(json.dumps({k:v for k,v in summary.items() if k not in ("code","files","input_sha256")}, indent=2))


if __name__ == "__main__":
    build()
