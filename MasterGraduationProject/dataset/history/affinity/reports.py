"""Validate two filing follow-ups on the unchanged February V5 release.

Run from dataset/history with python -B -m affinity.reports. No network
access or files outside results/affinity_reports are needed for output.
"""
from collections import Counter
import csv
from datetime import datetime
from fractions import Fraction
from functools import lru_cache
import gzip
from hashlib import sha256
import json
from pathlib import Path
import re
from time import perf_counter_ns

# Resolve the active interpreter's lxml before the historical audit prepends
# its Python 3.12 dependency directory.
try:
    from lxml import etree
except ModuleNotFoundError:
    # The project's Python 3.12 runtime ships lxml in the audit dependencies.
    from business.filings.source_audit import etree

from continuity.reports import Backend as Previous, FROZEN, MANIFEST_SHA256, SUMMARY_SHA256, _bytes
from expanded.sec import OPENING, scoped_sql
from live.finance import PORTFOLIOS, EN_COMPANIES
from unified.sec import RESULTS, SCRIPTS, _bind, _check, _checked, _columns, _json_cell, reference
from business.filings import source_audit as xml

HERE = Path(__file__).resolve().parent
OUTPUT = RESULTS / "affinity_reports"
RANK, SHARE = TOOLS = ("filings/ranked_cover", "filings/share_alignment")
PARENTS = {RANK: "filings/ranked_evidence", SHARE: "filings/current_share"}
PARENT_COLUMNS = {
    RANK: "cik accession working_capital assets liabilities questions_on_report".split(),
    SHARE: "cik latest_period prior_period change_numerator common_denominator".split(),
}
KEYS = {RANK: "reports", SHARE: "pairs"}
COLUMNS = {
    RANK: ("list_position cik accession cash_usd current_liabilities_usd comparable_capital_rank "
           "cash_cover_rank positions_gained").split(),
    SHARE: "list_position cik latest_accession prior_accession change_numerator common_denominator alignment".split(),
}
TYPES = {
    RANK: "BIGINT VARCHAR VARCHAR HUGEINT HUGEINT BIGINT BIGINT BIGINT".split(),
    SHARE: "BIGINT VARCHAR VARCHAR VARCHAR HUGEINT HUGEINT VARCHAR".split(),
}
PATHS = {t: HERE / "sql" / ("reports_" + t.split("/")[1] + ".sql") for t in TOOLS}
SQL = {t: p.read_text(encoding="utf8") for t, p in PATHS.items()}
SCOPED = {t: scoped_sql(q) for t, q in SQL.items()}
SQL_HASHES = {t: sha256(q.encode()).hexdigest() for t, q in SQL.items()}
SCOPED_HASHES = {t: sha256(q.encode()).hexdigest() for t, q in SCOPED.items()}
CASH = "us-gaap:CashAndCashEquivalentsAtCarryingValue"


def _cash(document, row):
    """Only matching issuer, consolidated, period-end, USD facts in the original 10-K."""
    parser = etree.XMLParser(no_network=True, resolve_entities=False, load_dtd=False,
                             recover=False, remove_comments=True)
    root = etree.fromstring(document, parser)
    def identity(field):
        matches = root.xpath("//i:nonNumeric[@name=$tag]", namespaces=xml.NS, tag="dei:"+field)
        values = {(" ".join("".join(f.itertext()).split()), f.get("contextRef")) for f in matches}
        _check(len(values) == 1, "ambiguous filing identity")
        return values.pop()
    cik, _ = identity("EntityCentralIndexKey")
    kind, _ = identity("DocumentType")
    _, ctx = identity("DocumentPeriodEndDate")
    end = root.xpath("//x:context[@id=$key]/x:period/x:endDate/text()", key=ctx, namespaces=xml.NS)
    _check((cik.zfill(10), kind, end) == (row["cik"], "10-K", [row["period"]]), "source filing identity")
    contexts = set()
    for ctx in xml.CONTEXTS(root, period=row["period"]):
        cik = ctx.xpath("normalize-space(x:entity/x:identifier)", namespaces=xml.NS)
        if re.fullmatch("[0-9]+", cik) and int(cik) == int(row["cik"]) and ctx.get("id"):
            contexts.add(ctx.get("id"))
    units = {u.get("id") for u in xml.USD(root) if u.get("id") and
             u[0].nsmap.get("iso4217") == "http://www.xbrl.org/2003/iso4217"}
    values = []
    for fact in root.xpath("//i:nonFraction[@name=$tag]", namespaces=xml.NS, tag=CASH):
        if fact.get("contextRef") in contexts and fact.get("unitRef") in units:
            valid = re.fullmatch("http://fasb.org/us-gaap/[0-9]{4}", fact.nsmap.get("us-gaap", ""))
            amount = xml.amount(fact) if valid else None
            values.append(amount if amount is not None and abs(amount) < 10**17 else None)
    if not values:
        return None, "no_eligible_cash_tag"
    if None in values or len(set(values)) != 1:
        return None, "unparsed_or_inconsistent"
    return values[0], "known"


@lru_cache(maxsize=1)
def cash_evidence():
    """Keep only 40 small receipts, releasing each XML tree before loading the next."""
    receipt = json.loads((RESULTS / "filing_source_audit.json").read_bytes())
    _checked(xml.CSV, receipt["manifest_sha256"])
    _checked(Path(xml.__file__), receipt["script_sha256"])
    with xml.CSV.open(encoding="utf-8-sig", newline="") as source:
        rows = list(csv.DictReader(source))
    _check(len(rows) == receipt["verified_sha256"] == 40, "source manifest length")
    values, metadata, counts = {}, {}, Counter()
    for row in rows:
        acc = row["accession"]
        _check(re.fullmatch(r"[0-9]{10}-[0-9]{2}-[0-9]{6}", acc) and acc not in values, "filing ID")
        doc = _checked(xml.AUDIT / "raw" / (acc + ".html"), row["sha256"])
        _check(len(doc) == int(row["bytes"]), "10-K source size")
        values[acc], state = _cash(doc, row)
        del doc
        metadata[acc] = (row["cik"], row["period"])
        counts[state] += 1
    return values, metadata, dict(files=len(rows), states=dict(counts), tag=CASH,
                                  value_sha256=reference.signature(sorted(values.items())),
                                  source_index_sha256=receipt["manifest_sha256"])


def _sign(x):
    return (x > 0) - (x < 0)


def _keys(t, rows):
    if t == RANK:
        return [r[:2] for r in rows]
    return [[cik, new, old, str(_sign(n))] for cik, new, old, n, _ in rows]


def recompute(tool, keys, docs, amendments, known, cash, clock):
    """Independent integer and rational arithmetic on checked document facts."""
    lookup = {(cik, str(end)): acc for acc, cik, _, end, ready in docs
              if ready <= clock and not any(t <= clock for t in amendments.get(acc, ()))}
    if tool == RANK:
        authorized = {(cik, acc) for (cik, _), acc in lookup.items()}
        items, ratios = [], []
        for pos, (cik, acc) in enumerate(keys, 1):
            _check((cik, acc) in authorized, "unexpected ranked report")
            dollars, due = cash.get(acc), known.get((acc, reference.TAGS[3]))
            items.append((pos, cik, acc, dollars, due))
            if dollars is not None and dollars >= 0 and due is not None and due > 0:
                ratios.append((-Fraction(dollars, due), cik, pos))
        original = {pos: n for n, (_, _, pos) in enumerate(ratios, 1)}
        reranked = {pos: n for n, (_, _, pos) in enumerate(sorted(ratios), 1)}
        return [(*r, original.get(r[0]), reranked.get(r[0]),
                 original[r[0]]-reranked[r[0]] if r[0] in original else None) for r in items]
    result = []
    for pos, (cik, latest, prior, direction) in enumerate(keys, 1):
        a, b = lookup[cik, latest], lookup[cik, prior]
        x, y, u, v = (known.get((acc, tag)) for acc in (a, b) for tag in reference.TAGS[2:])
        num = den = label = None
        if None not in (x, y, u, v) and y > 0 and v > 0:
            num, den = x*v-u*y, y*v
            s, z = int(direction), _sign(Fraction(x, y) - Fraction(u, v))
            label = ("both_flat" if s == z == 0 else "share_flat" if not s else "ratio_flat" if not z
                     else "same_direction" if s == z else "opposite_direction")
        result.append((pos, cik, a, b, num, den, label))
    return result


class Backend(Previous):
    def __init__(self, portable_dir=None):
        # The signed projection avoids loading source_xml BLOBs into DuckDB.
        super().__init__(portable_dir or SCRIPTS / "portable_staging")
        try:
            self.queries.update(SQL)
            self.scoped.update(SCOPED)
            self.sql_hashes.update(SQL_HASHES)
            self.scoped_hashes.update(SCOPED_HASHES)
            self.cash, metadata, self.cash_receipt = cash_evidence()
            _check(metadata == {a: (cik, str(end)) for a, cik, _, end, _ in self.data[0]}, "issuer-period map")
            self.source_hashes["cash_xml"] = self.cash_receipt["value_sha256"]
            self.source_hashes["affinity_scope_sql"] = reference.signature(sorted(SCOPED_HASHES.items()))
        except BaseException:
            self.close()
            raise

    def execute(self, tool, params, at, tenant, prior=None):
        if tool not in TOOLS:
            return super().execute(tool, params, at, tenant, prior)
        _check(type(params) is dict, "follow-up parameters")
        params = params.copy()
        group = params.pop("portfolio", "all")
        _check(type(group) is str and group in self.rosters, "portfolio")
        parent = PARENTS[tool]
        name = parent.split("/")[-1]
        args = _bind(name, params, at, tenant)
        clock = args["clock"]
        allowed = any(t == tenant and scope == "filings" and datetime.fromisoformat(lo) <= clock
                      < datetime.fromisoformat(hi) for t, scope, lo, hi in self.rules)
        active = self.db.execute("""SELECT count(*) FROM policy WHERE tenant=? AND scope='filings'
                                    AND valid_from<=? AND ?<valid_until""", [tenant, clock, clock]).fetchone()[0] > 0
        if not active or not allowed:
            return dict(status="denied", verified=allowed == active, columns=[], rows=[], sql_ms=0.0,
                        snapshot="", sql_calls=0, verification="tenant_policy",
                        reason="no_active_filing_scope" if allowed == active else "policy_mismatch")
        _check(clock >= OPENING, "before roster freeze")
        members = list(self.rosters[group])
        extra = {} if group == "all" else {"members": members}
        docs, amendments, questions, known = self.data
        selected = [r for r in docs if (group == "all" or r[1] in members) and r[4] <= clock]
        visible = sorted((a, ready, sorted(t for t in amendments[a] if t <= clock))
                         for a, _, _, _, ready in selected)
        digest = reference.signature([OPENING, group, members])
        stamp = reference.signature([self.source_sha256, digest, visible])
        snapshot = f"filings-v2/{clock.date()}/{stamp}"
        expected_bindings = dict(tenant=tenant, clock=at)
        if tool == RANK:
            expected_bindings.update(k=args["k"], report_day=str(args["report_day"]))
        parent_rows = reference.answers((selected, amendments, questions, known), args)[name]
        wire_rows = [[_json_cell(x) for x in row] for row in parent_rows]
        applied = self.sql_hashes if group == "all" else self.scoped_hashes
        _check(type(prior) is dict and prior.get("verified") is True and
               prior.get("status") == ("ok" if parent_rows else "empty") and
               prior.get("tool", parent) == parent and prior.get("columns") == PARENT_COLUMNS[tool] and
               prior.get("sql_sha256") == self.sql_hashes[parent] and prior.get("scoped_sql_sha256") == applied[parent]
               and prior.get("bindings") == expected_bindings and prior.get("portfolio") == group
               and prior.get("portfolio_sha256") == digest and prior.get("scope_bindings") == extra
               and prior.get("snapshot") == snapshot and prior.get("reference_sha256") == reference.signature(parent_rows)
               and prior.get("rows") == wire_rows and reference.signature(prior["rows"]) == reference.signature(wire_rows),
               "incorrect or stale parent receipt")
        keys = _keys(tool, prior["rows"])
        bindings = {"clock": clock, "tenant": tenant, KEYS[tool]: keys}
        sql = self.queries[tool] if group == "all" else self.scoped[tool]
        _check(sha256(sql.encode()).hexdigest() == applied[tool], "SQL drift")
        common = dict(portfolio=group, portfolio_sha256=digest, portfolio_size=len({r[1] for r in selected}),
                      scope_bindings=extra, snapshot=snapshot, visible_reports=len(visible),
                      pending_corrections=sum(bool(row[2]) for row in visible),
                      bindings=dict(bindings, clock=at), sql_sha256=self.sql_hashes[tool],
                      scoped_sql_sha256=applied[tool], source_tool=parent,
                      source_rows_sha256=prior["reference_sha256"])
        if not keys:
            return dict(**common, status="skipped", verified=True, reason="no_selected_keys",
                        sql_calls=0, sql_ms=0.0, rows=[], columns=[], null_cells=0, verification="empty_input")
        start = perf_counter_ns()
        cursor = self.db.execute(sql, dict(bindings, **extra))
        rows = cursor.fetchall()
        elapsed = (perf_counter_ns()-start)/1e6
        columns = _columns(cursor.description)
        expected = recompute(tool, keys, selected, amendments, known, self.cash, clock)
        valid = (columns == COLUMNS[tool] and [str(c[1]) for c in cursor.description] == TYPES[tool]
                 and rows == expected and len(rows) == len(keys))
        out = dict(**common, status="ok" if valid else "unknown", verified=valid, columns=columns,
                   rows=[[_json_cell(x) for x in row] for row in rows], verification="ordered_filing_facts",
                   reference_sha256=reference.signature(expected), sql_calls=1, sql_ms=elapsed,
                   null_cells=sum(x is None for row in rows for x in row))
        if not valid:
            out["error"] = "filing_detail_contract_or_value_mismatch"
        return out



TEXT = {
    RANK: (
        "按营运资本从高到低列出 {report_day} 期末可计算的前 {k} 家公司，同额按公司编号升序。列出申报号、营运资本、总资产、总负债及该年报关联问题数。"
        "再按原序列出各家现金及现金等价物、流动负债。只在现金非负且流动负债为正的可比公司中，对照营运资本名次和现金除以流动负债的名次，后者从高到低、同值按公司编号升序。"
        "列明上升名次，下降用负数。不可比者保留原位置，比较名次留空。",
        "For {report_day}, list up to {k} issuers with calculable working capital in descending order, breaking ties by ascending CIK. "
        "Include accession, working capital, assets, liabilities and linked question count. In that order show cash and cash equivalents and current liabilities. "
        "Among entries with nonnegative cash and positive current liabilities, compare working-capital rank with rank by cash divided by current liabilities, highest first, ties by CIK. "
        "Show positions gained, negative for a fall. Keep other entries with blank comparison ranks."),
    SHARE: (
        "按公司编号升序列出最近两份可见年报中流动资产占总资产比例可比的公司、两期期末和占比变化的精确分数。"
        "再核对相同公司、相同两期的申报号，计算流动资产除以流动负债所得流动比率的变化，仍用分数表示。"
        "区分两项同向、反向、均持平、仅占比持平或仅流动比率持平。两项变化均为新期减旧期。流动负债缺失或非正时保留该行，比率变化及方向留空。",
        "In ascending CIK order, for issuers with comparable current assets as a share of total assets in their two latest visible reports, show both period ends and the exact fractional change in that share. "
        "For the same issuers and periods give both accession numbers and the exact fractional change in the current ratio, current assets divided by current liabilities. "
        "Use newer minus older. Classify the two changes as moving together, moving apart, both flat, only the share flat or only the ratio flat. "
        "Keep rows with missing or nonpositive current liabilities but leave ratio change and classification blank."),
}


def text(tool, portfolio, params, at):
    zh, en = TEXT[tool]
    p = {"report_day": "2024-12-31", "k": 5, **params}
    return dict(zh=f"截至 {at}，请在{PORTFOLIOS[portfolio]}范围内分析。" + zh.format(**p),
                en=f"As of {at}, consider {EN_COMPANIES[portfolio]}. " + en.format(**p))


def audit(recompute_parent=True):
    """Every matching single-step source, including empty and unauthorized cases."""
    original = json.loads(_checked(FROZEN / "manifest.json", MANIFEST_SHA256))
    summary = json.loads(_checked(FROZEN / "dual/summary.json", SUMMARY_SHA256))
    _check(summary["manifest_sha256"] == MANIFEST_SHA256, "original execution release")
    def lines(name, checksum):
        path = FROZEN / name
        with path.open("rb") as src:
            h = sha256()
            while chunk := src.read(1024 * 1024):
                h.update(chunk)
            _check(h.hexdigest() == checksum, "source digest " + name)
        with gzip.open(path, "rb") as f:
            yield from f
    source = [lines(k, original["files"][k]) for k in ("requests.jsonl.gz", "bindings.jsonl.gz")]
    source.append(lines("dual/trace.jsonl.gz", summary["trace_sha256"]))
    by_parent = {parent: child for child, parent in PARENTS.items()}
    stats = {t: Counter(requests=0, parent_sql=0, parent_empty=0, denied=0, no_key=0,
                        verified_sql=0, returned_rows=0, selected_keys=0, mismatches=0) for t in TOOLS}
    evidence, days, scopes, tenants = sha256(), set(), set(), set()
    checks, examples = [], {}
    actions = {t: Counter() for t in TOOLS}
    unique = {t: set() for t in TOOLS}
    engine = Backend()
    try:
        outcomes = {t: Counter() for t in TOOLS}
        for n, (rq, binding, trace) in enumerate(zip(*source, strict=True), 1):
            context = json.loads(binding)
            parent = context["intent"]
            if parent not in by_parent:
                continue
            req, original_step = json.loads(rq), json.loads(trace)
            _check(req["id"] == context["id"] == original_step["id"] and req["at"].startswith("2025-02-")
                   and original_step["at"] == req["at"], "request alignment")
            _check(context["steps"] == [parent] and context["deliverable"] == "single"
                   and len(original_step["steps"]) == 1, "source step")
            t = by_parent[parent]
            s = stats[t]
            actions[t][context["action"]] += 1
            params = dict(context["params"], portfolio=context["object"])
            at, tenant = req["at"], req["tenant"]
            first = original_step["steps"][0]
            _check(first["host"] == "gpu05" and first["tool"] == parent, "source filing step")
            if recompute_parent:
                fresh = engine.execute(parent, params, at, tenant)
                _check(all(first[k] == value for k, value in fresh.items() if k != "sql_ms"),
                       "historical parent differs " + req["id"])
            second = engine.execute(t, params, at, tenant, first)
            _check(first["verified"] and second["verified"], "failed recheck " + req["id"])
            s["requests"] += 1
            s["parent_sql"] += first["sql_calls"]
            s["parent_empty"] += first["status"] == "empty"
            s["denied"] += second["status"] == "denied"
            s["no_key"] += second["status"] == "skipped"
            s["verified_sql"] += second["sql_calls"]
            s["returned_rows"] += len(second["rows"])
            s["selected_keys"] += len(second.get("bindings", {}).get(KEYS[t], ()))
            if second["sql_calls"]:
                unique[t].add(second["reference_sha256"])
                for row in second["rows"]:
                    if t == RANK:
                        state = "not_comparable" if row[-1] is None else ("gained" if row[-1] > 0
                                else "lost" if row[-1] < 0 else "unchanged")
                    else:
                        state = row[-1] or "not_comparable"
                    outcomes[t][state] += 1
                if t not in examples:
                    examples[t] = dict(v5_row=n, id=req["id"], portfolio=params["portfolio"], at=at,
                                       proposed_text=text(t, params["portfolio"], context["params"], at),
                                       first_rows=first["rows"], next_rows=second["rows"])
            _check(first["snapshot"] == second["snapshot"] and
                   (first["status"] == "denied") == (second["status"] == "denied"), "snapshot or policy")
            line = [req["id"], tenant, at, params, parent, first["status"], first.get("reference_sha256"),
                    t, second["status"], second.get("bindings"), second.get("reference_sha256"), second["snapshot"]]
            evidence.update((json.dumps(line, sort_keys=True, separators=(",", ":"))+"\n").encode())
            checks.append(dict(v5_row=n, id=req["id"], action=context["action"], parent=parent, detail=t, status=second["status"],
                               parent_sha256=first.get("reference_sha256"), rows=len(second["rows"]),
                               detail_sha256=second.get("reference_sha256"), verified=second["verified"]))
            days.add(at[:10])
            scopes.add(params["portfolio"])
            tenants.add(tenant)
            if sum(r["requests"] for r in stats.values()) % 1000 == 0:
                print("validated", sum(r["requests"] for r in stats.values()), flush=True)
        _check(n == original["count"] == summary["requests"] and len(days) == 28 and
               len({r["id"] for r in checks}) == len(checks) == 4697, "partial February projection")
        for t, s in stats.items():
            _check(s["requests"] == s["denied"]+s["no_key"]+s["verified_sql"], t)
            s["distinct_nonempty_ordered_results"] = len(unique[t])
        return dict(requests_generated=False, request_stream_modified=False, original_requests_scanned=n,
                    matched_parent_requests=sum(s["requests"] for s in stats.values()),
                    source_month="2025-02", covered_days=len(days), portfolios=len(scopes), tenants=sorted(tenants),
                    mode="local follow-up validation on existing single-step contexts, not observed user demand",
                    examples=examples, example_rule="first nonempty follow-up in frozen order",
                    cash_evidence=engine.cash_receipt, row_outcomes=outcomes,
                    actions=actions, cache_measured=False, parent_reexecuted=recompute_parent,
                    results=stats, ordered_check_sha256=evidence.hexdigest(), source_hashes=engine.source_hashes,
                    parent_sql_hashes={t: engine.sql_hashes[t] for t in by_parent}), checks
    finally:
        engine.close()


def contracts():
    selectors = {
        RANK: "All ranked (CIK, accession) pairs, without adding outside issuers or replacing missing cash.",
        SHARE: "All (CIK, latest period, prior period, sign of share change) rows. Sign is -1, 0 or 1.",
    }
    inputs = dict(portfolio="opening portfolio name, default all", at="UTC YYYY-MM-DDTHH:MM:SSZ",
                  tenant="authorized filing tenant at arrival")
    tools = {}
    for t in TOOLS:
        fields = [dict(name=n, type=ty) for n, ty in zip(COLUMNS[t], TYPES[t], strict=True)]
        public = dict(inputs)
        if t == RANK:
            public.update(report_day="ISO date, default 2024-12-31", k="positive integer, default 5")
        tools[t] = dict(parent=PARENTS[t], parent_columns=PARENT_COLUMNS[t], public_inputs=public,
                        derived_input={KEYS[t]: "VARCHAR[][]"}, selector=selectors[t],
                        outputs=fields, text=dict(zip(("zh", "en"), TEXT[t])),
                        sql_path=PATHS[t].relative_to(HERE.parent).as_posix(),
                        sql_sha256=SQL_HASHES[t], scoped_sql_sha256=SCOPED_HASHES[t])
    return dict(tools=tools, order="One-based position in the complete parent output. One detail row per parent.",
                policy="Validate tenant, clock, portfolio, snapshot and complete parent output. Reject caller keys.",
                empty="Empty parent skips the child. Inactive tenant returns no rows and no business SQL.",
                correction="Visible amendments block original amounts. Never substitute a different report.",
                cash_tag=CASH, cash_source="Exact consolidated USD at period end from the original 10-K.",
                rank="On comparable rows only. Sort cash/current liabilities descending by exact cross products, "
                     "ties by CIK. Positions gained = comparable capital rank minus cash coverage rank.",
                ratio="Unreduced fraction for current ratio change. The denominator is the product of two positive "
                      "current liabilities. Unknown or invalid denominator gives null fraction and alignment.",
                templates="Prepend as-of time and portfolio label using affinity.reports.text.")


def main():
    report, checks = audit()
    payload = {"audit.json": _bytes(report), "contracts.json": _bytes(contracts()),
               "checks.jsonl.gz": gzip.compress(b"".join(map(_bytes, checks)), mtime=0)}
    files = {name: sha256(blob).hexdigest() for name, blob in payload.items()}
    inputs = {"results/scale_feb_v5/manifest.json": MANIFEST_SHA256,
              "results/scale_feb_v5/dual/summary.json": SUMMARY_SHA256}
    for path in [Path(__file__), Path(xml.__file__), RESULTS / "filing_source_audit.json", *PATHS.values()]:
        inputs[path.relative_to(HERE.parent).as_posix()] = sha256(path.read_bytes()).hexdigest()
    payload["manifest.json"] = _bytes(dict(files=files, inputs=inputs))
    OUTPUT.mkdir(exist_ok=True)
    for name, data in payload.items():
        dst = OUTPUT / name
        if not dst.exists():
            with dst.open("xb") as out:
                out.write(data)
        _check(dst.read_bytes() == data, "existing receipt differs " + name)
    print(json.dumps(report["results"]), report["ordered_check_sha256"], flush=True)


if __name__ == "__main__":
    main()
