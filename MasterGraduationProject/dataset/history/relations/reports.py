"""Validate two filing follow-ups on the unchanged February V5 release.

Run from dataset/history with python -B -m relations.reports. No network
access or files outside results/relations_reports are needed for output.
"""
from collections import Counter
import csv
from datetime import date, datetime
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
OUTPUT = RESULTS / "relations_reports"
FLOW, ASSET = TOOLS = ("filings/cash_flow_bridge", "filings/asset_bridge")
PARENTS = {FLOW: "filings/latest_report", ASSET: "filings/asset_changes"}
PARENT_COLUMNS = {
    FLOW: "cik symbol period accession ready held".split(),
    ASSET: "cik latest_period prior_period latest_held prior_held latest_assets prior_assets change_usd".split(),
}
KEYS = {FLOW: "reports", ASSET: "pairs"}
COLUMNS = {
    FLOW: ("list_position cik accession annual_start operating_usd investing_usd financing_usd "
           "before_financing_usd three_activity_sum_usd availability").split(),
    ASSET: ("list_position cik latest_accession prior_accession latest_liabilities_usd prior_liabilities_usd "
            "liabilities_change_usd net_assets_change_usd offset_each_other").split(),
}
TYPES = {
    FLOW: "BIGINT VARCHAR VARCHAR DATE HUGEINT HUGEINT HUGEINT HUGEINT HUGEINT VARCHAR".split(),
    ASSET: "BIGINT VARCHAR VARCHAR VARCHAR HUGEINT HUGEINT HUGEINT HUGEINT BOOLEAN".split(),
}
PATHS = {t: HERE / "sql" / ("reports_" + t.split("/")[1] + ".sql") for t in TOOLS}
SQL = {t: p.read_text(encoding="utf8") for t, p in PATHS.items()}
SCOPED = {t: scoped_sql(q) for t, q in SQL.items()}
SQL_HASHES = {t: sha256(q.encode()).hexdigest() for t, q in SQL.items()}
SCOPED_HASHES = {t: sha256(q.encode()).hexdigest() for t, q in SCOPED.items()}
FLOW_TAGS = tuple("us-gaap:NetCashProvidedByUsedIn" + kind + "Activities"
                  for kind in ("Operating", "Investing", "Financing"))


def _annual_flows(document, row):
    """Determine the year from the filed DEI context, independently of SQL's duration rule."""
    parser = etree.XMLParser(no_network=True, resolve_entities=False, load_dtd=False,
                             recover=False, remove_comments=True)
    root = etree.fromstring(document, parser)
    def find(expr, **params):
        return root.xpath(expr, namespaces=xml.NS, **params)
    def identity(field):
        nodes = find("//i:nonNumeric[@name=$tag]", tag="dei:"+field)
        values = {(" ".join("".join(n.itertext()).split()), n.get("contextRef")) for n in nodes}
        _check(len(values) == 1, "ambiguous filing identity")
        return values.pop()
    issuer, _ = identity("EntityCentralIndexKey")
    form, _ = identity("DocumentType")
    _, key = identity("DocumentPeriodEndDate")
    end = find("//x:context[@id=$key]/x:period/x:endDate/text()", key=key)
    start = find("//x:context[@id=$key]/x:period/x:startDate/text()", key=key)
    _check((issuer.zfill(10), form, end) == (row["cik"], "10-K", [row["period"]]) and len(start) == 1,
           "10-K identity or reporting interval")
    contexts = set()
    for ctx in find("//x:context[count(*)=2 and count(x:entity/*)=1 and count(x:period/*)=2 "
                    "and count(x:entity/x:identifier[@scheme='http://www.sec.gov/CIK'])=1 "
                    "and normalize-space(x:period/x:startDate)=$lo and normalize-space(x:period/x:endDate)=$hi]",
                    lo=start[0], hi=end[0]):
        cik = ctx.xpath("normalize-space(x:entity/x:identifier)", namespaces=xml.NS)
        if cik.zfill(10) == row["cik"]:
            _check(ctx.get("id") and ctx.get("id") not in contexts, "duplicate context")
            contexts.add(ctx.get("id"))
    units = {u.get("id") for u in xml.USD(root) if u.get("id") and
             u[0].nsmap.get("iso4217") == "http://www.xbrl.org/2003/iso4217"}
    results = []
    for tag in FLOW_TAGS:
        values = []
        for el in find("//i:nonFraction[@name=$tag]", tag=tag):
            if el.get("contextRef") in contexts and el.get("unitRef") in units:
                valid = re.fullmatch("http://fasb.org/us-gaap/[0-9]{4}", el.nsmap.get("us-gaap", ""))
                amount = xml.amount(el) if valid else None
                values.append(amount if amount is not None and abs(amount) < 10**17 else None)
        results.append(values[0] if values and len(set(values)) == 1 else None)
    return (date.fromisoformat(start[0]) if any(x is not None for x in results) else None, *results)


@lru_cache(maxsize=1)
def flow_evidence():
    """Release the previous XML tree before reading another original annual report."""
    receipt = json.loads((RESULTS / "filing_source_audit.json").read_bytes())
    _checked(xml.CSV, receipt["manifest_sha256"])
    _checked(Path(xml.__file__), receipt["script_sha256"])
    with xml.CSV.open(encoding="utf-8-sig", newline="") as source:
        rows = list(csv.DictReader(source))
    _check(len(rows) == receipt["verified_sha256"] == 40, "source manifest length")
    values, metadata, durations = {}, {}, Counter()
    for row in rows:
        acc = row["accession"]
        _check(re.fullmatch(r"[0-9]{10}-[0-9]{2}-[0-9]{6}", acc) and acc not in values, "filing ID")
        doc = _checked(xml.AUDIT / "raw" / (acc + ".html"), row["sha256"])
        _check(len(doc) == int(row["bytes"]), "10-K source size")
        values[acc] = _annual_flows(doc, row)
        del doc
        metadata[acc] = (row["cik"], row["period"])
        start = values[acc][0]
        if start is not None:
            durations[(date.fromisoformat(row["period"])-start).days+1] += 1
    return values, metadata, dict(files=len(rows), tags=FLOW_TAGS, eligible_annual_durations=dict(durations),
                                  complete_reports=sum(None not in vals for vals in values.values()),
                                  value_sha256=reference.signature(sorted(values.items())),
                                  source_index_sha256=receipt["manifest_sha256"])


def _keys(tool, rows):
    if tool == FLOW:
        return [[row[0], row[3]] for row in rows]
    return [[row[0], row[1], row[2], str(row[7])] for row in rows if row[7] is not None]


def recompute(tool, keys, docs, amendments, known, flows, clock):
    """Read original facts only. No re-ranking or substitution of a different report."""
    owners = {a: cik for a, cik, _, _, ready in docs if ready <= clock}
    held = {a for a in owners if any(t <= clock for t in amendments.get(a, ()))}
    periods = {(cik, str(end)): a for a, cik, _, end, ready in docs if ready <= clock and a not in held}
    out = []
    if tool == FLOW:
        for pos, (cik, acc) in enumerate(keys, 1):
            _check(owners.get(acc) == cik, "unexpected report")
            start, ops, inv, fin = (None,)*4 if acc in held else flows[acc]
            before = None if None in (ops, inv) else ops + inv
            total = None if None in (before, fin) else before + fin
            status = "pending_correction" if acc in held else "incomplete" if total is None else "complete"
            out.append((pos, cik, acc, start, ops, inv, fin, before, total, status))
        return out
    _check(tool == ASSET, "unknown detail")
    for pos, (cik, latest, prior, delta) in enumerate(keys, 1):
        a, b = periods[cik, latest], periods[cik, prior]
        assets, liabilities = reference.TAGS[:2]
        x, y = known[a, assets], known[b, assets]
        _check(str(x-y) == delta, "incorrect asset change")
        u, v = known.get((a, liabilities)), known.get((b, liabilities))
        change = net = offset = None
        if None not in (u, v):
            change = u-v
            net = (x-u)-(y-v)
            offset = change*net < 0
        out.append((pos, cik, a, b, u, v, change, net, offset))
    return out


class Backend(Previous):
    def __init__(self, portable_dir=None):
        # The signed projection avoids loading source_xml BLOBs into DuckDB.
        super().__init__(portable_dir or SCRIPTS / "portable_staging")
        try:
            self.queries.update(SQL)
            self.scoped.update(SCOPED)
            self.sql_hashes.update(SQL_HASHES)
            self.scoped_hashes.update(SCOPED_HASHES)
            self.flows, metadata, self.flow_receipt = flow_evidence()
            _check(metadata == {a: (cik, str(end)) for a, cik, _, end, _ in self.data[0]}, "issuer-period map")
            self.source_hashes["flow_xml"] = self.flow_receipt["value_sha256"]
            self.source_hashes["relations_scope_sql"] = reference.signature(sorted(SCOPED_HASHES.items()))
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
        expected = recompute(tool, keys, selected, amendments, known, self.flows, clock)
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
    FLOW: (
        "按公司编号升序列出各公司当前可读的最新年报，列明股票代码、期末、申报号、可读时间和更正状态。"
        "再按原序列出该年度起日和经营、投资、筹资三类现金流量净额（美元），计算经营与投资两项合计及三项合计。"
        "三项合计不含汇率等其他调整。已收到更正的报告保留位置并暂停采用原金额，各项缺失时只留空相关计算。",
        "List each issuer’s latest visible annual report in ascending CIK order with symbol, period end, accession, "
        "availability time and amendment status. In that order give the year start and net operating, investing "
        "and financing cash flows in USD. Sum operating and investing, then all three, excluding exchange-rate "
        "and other adjustments. Keep amended reports with amounts withheld. Leave affected sums blank for missing inputs."),
    ASSET: (
        "按公司编号升序列出最近两份可读年报的期末、更正状态、总资产和新期减旧期的资产变化。"
        "只对资产变化可计算的公司，依原序列出这两份申报号、两期总负债、负债变化及资产减负债余额的变化（美元），"
        "并标记这两项变化是否一正一负。保留负债缺项的公司，相关变化和标记留空。",
        "For each issuer in ascending CIK order show period ends, amendment flags and total assets in the latest "
        "two visible reports and the asset change, newer minus older. Where that change is known, keep the order "
        "and show both accessions, both liabilities and the changes in liabilities and in assets minus liabilities, "
        "in USD. Flag strictly opposite signs. Keep rows with unavailable liabilities and leave affected changes and flags blank."),
}


def text(tool, portfolio, params, at):
    _check(not params, "no public analysis slots")
    zh, en = TEXT[tool]
    return dict(zh=f"截至 {at}，请在{PORTFOLIOS[portfolio]}范围内分析。" + zh,
                en=f"As of {at}, consider {EN_COMPANIES[portfolio]}. " + en)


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
            s["parent_rows"] += len(first["rows"])
            s["denied"] += second["status"] == "denied"
            s["no_key"] += second["status"] == "skipped"
            s["verified_sql"] += second["sql_calls"]
            s["returned_rows"] += len(second["rows"])
            s["selected_keys"] += len(second.get("bindings", {}).get(KEYS[t], ()))
            if second["sql_calls"]:
                unique[t].add(second["reference_sha256"])
                for row in second["rows"]:
                    if t == FLOW:
                        state = row[-1]
                    else:
                        state = "unknown" if row[-1] is None else "offset" if row[-1] else "no_offset"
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
               len({r["id"] for r in checks}) == len(checks) == 4969, "partial February projection")
        for t, s in stats.items():
            _check(s["requests"] == s["denied"]+s["no_key"]+s["verified_sql"], t)
            s["distinct_nonempty_ordered_results"] = len(unique[t])
        return dict(requests_generated=False, request_stream_modified=False, original_requests_scanned=n,
                    matched_parent_requests=sum(s["requests"] for s in stats.values()),
                    source_month="2025-02", covered_days=len(days), portfolios=len(scopes), tenants=sorted(tenants),
                    mode="local follow-up validation on existing single-step contexts, not observed user demand",
                    examples=examples, example_rule="first nonempty follow-up in frozen order",
                    flow_evidence=engine.flow_receipt, row_outcomes=outcomes,
                    actions=actions, cache_measured=False, parent_reexecuted=recompute_parent,
                    results=stats, ordered_check_sha256=evidence.hexdigest(), source_hashes=engine.source_hashes,
                    parent_sql_hashes={t: engine.sql_hashes[t] for t in by_parent}), checks
    finally:
        engine.close()


def contracts():
    selectors = {
        FLOW: "All (CIK, accession) pairs. Keep amended reports with unavailable amounts.",
        ASSET: "Only rows with a known asset change, including zero. Select CIK, two period ends and the signed asset change.",
    }
    inputs = dict(portfolio="opening portfolio name, default all", at="UTC YYYY-MM-DDTHH:MM:SSZ",
                  tenant="authorized filing tenant at arrival")
    tools = {}
    for t in TOOLS:
        fields = [dict(name=n, type=ty) for n, ty in zip(COLUMNS[t], TYPES[t], strict=True)]
        tools[t] = dict(parent=PARENTS[t], parent_columns=PARENT_COLUMNS[t], public_inputs=inputs,
                        derived_input={KEYS[t]: "VARCHAR[][]"}, selector=selectors[t],
                        outputs=fields, text=dict(zip(("zh", "en"), TEXT[t])),
                        sql_path=PATHS[t].relative_to(HERE.parent).as_posix(),
                        sql_sha256=SQL_HASHES[t], scoped_sql_sha256=SCOPED_HASHES[t])
    return dict(tools=tools, order="One-based positions in the retained parent order.",
                policy="Validate tenant, clock, portfolio, snapshot and complete parent output. Reject caller keys.",
                empty="No selected keys skips the child. Inactive tenant returns no rows and no business SQL.",
                correction="Visible amendments withhold original amounts. No substitution from other reports.",
                flow_tags=FLOW_TAGS, units="Consolidated USD observations, unrounded integer dollars.",
                flow="Fiscal duration ends at the selected report end. SQL accepts one start date and annual "
                     "durations of 364, 365, 366 or 371 days in this source. Independently checked against "
                     "issuer and exact DEI interval in each original 10-K. The three activities exclude FX and "
                     "other reconciliation items. An unknown component makes dependent sums unknown.",
                assets="New minus old. A change in assets equals the change in liabilities plus the change in "
                       "assets less liabilities. This is an accounting decomposition with no causal interpretation. "
                       "An offset requires strictly opposite signs. Unknown liabilities give an unknown offset.",
                templates="Prepend as-of time and portfolio label using relations.reports.text.")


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
