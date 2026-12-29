"""Three filing drill-downs. Run python -B -m continuity.reports from dataset/history.

The audit reuses the original February request identities, clocks, parameters,
tenants and company lists. It does not append follow-ups to the request stream.
"""
from collections import Counter, defaultdict
from datetime import date, datetime
from hashlib import sha256
import gzip
import json
from pathlib import Path
from time import perf_counter_ns

from expanded.sec import OPENING, scoped_sql
from live.finance import PORTFOLIOS, EN_COMPANIES
from scale.finance import Backend as Published
from unified.sec import RESULTS, _bind, _check, _checked, _columns, _json_cell, reference

HERE = Path(__file__).resolve().parent
FROZEN = RESULTS / "scale_feb_v5"
MANIFEST_SHA256 = "f375b8ac2b22398860651a0ef5b01370efb63a99c273095e3bc43ad37b467f72"
SUMMARY_SHA256 = "ee80c75e623a2082d3152a4c96149b462dbfbd9df8d5a04293b5bea14fdf5451"
OUTPUT = RESULTS / "continuity_reports"
NOTICES, QUESTIONS, GAPS = TOOLS = (
    "filings/notice_items", "filings/questions_to_review", "filings/coverage_exceptions")
PARENTS = {NOTICES: "filings/publication_batches", QUESTIONS: "filings/question_versions",
           GAPS: "filings/period_coverage"}
PARENT_COLUMNS = {
    NOTICES: "ready kind notices companies".split(),
    QUESTIONS: "cik accession held latest questions citations located".split(),
    GAPS: "period reports pending_correction assets_known liabilities_known working_capital_known".split(),
}
KEYS = {NOTICES: "batches", QUESTIONS: "reports", GAPS: "periods"}
COLUMNS = {
    NOTICES: "batch_position ready kind cik symbol period original_accession notice_accession days_after_period".split(),
    QUESTIONS: "review_position cik accession period qid citations located answer_state".split(),
    GAPS: ("period_position period cik accession pending_correction assets_usable liabilities_usable "
           "current_assets_usable current_liabilities_usable").split(),
}
TYPES = {
    NOTICES: "BIGINT TIMESTAMP VARCHAR VARCHAR VARCHAR DATE VARCHAR VARCHAR BIGINT".split(),
    QUESTIONS: "BIGINT VARCHAR VARCHAR DATE VARCHAR INTEGER INTEGER VARCHAR".split(),
    GAPS: "BIGINT DATE VARCHAR VARCHAR BOOLEAN BOOLEAN BOOLEAN BOOLEAN BOOLEAN".split(),
}
TEXT = {
    NOTICES: (
        "按可读时间和通知类型汇总最近 {days} 天新增的年报及更正通知数和公司数，再逐批列出公司、报告期末、原申报号、通知申报号及从期末到这条通知可读的天数。",
        "Group annual and amendment notices made available in the last {days} days by release time and type. "
        "Count notices and issuers, then list each issuer, period end, original and notice accession numbers, "
        "and the days from period end to that notice becoming available."),
    QUESTIONS: (
        "汇总每份有问题引用的年报是否已有更正、是否仍最新，以及问题数、引用数和已定位数。对已有更正或不再最新的报告，列出原报告期、问题编号、引用和定位数及答案核验状态，便于复核。",
        "For each report linked to questions, give its amendment and latest-version flags and the counts of "
        "questions, citations and located citations. For amended or superseded reports, list the original period, "
        "question IDs, citation and location counts and answer verification status for review."),
    GAPS: (
        "按报告期末统计年报总数、待处理更正数及总资产、总负债、营运资本可用的报告数。对有缺口的期间，逐份列出未齐备的报告、更正状态和总资产、总负债、流动资产、流动负债四项能否使用。",
        "For each period end, count reports, pending corrections and reports with usable assets, liabilities "
        "and working capital. In incomplete periods, list each affected report, correction status and usability "
        "of total assets, total liabilities, current assets and current liabilities."),
}
PATHS = {t: HERE / "sql" / ("reports_" + t.split("/")[1] + ".sql") for t in TOOLS}
SQL = {t: path.read_text(encoding="utf8") for t, path in PATHS.items()}
SCOPED = {t: scoped_sql(sql) for t, sql in SQL.items()}
SQL_HASHES = {t: sha256(q.encode()).hexdigest() for t, q in SQL.items()}
SCOPED_HASHES = {t: sha256(q.encode()).hexdigest() for t, q in SCOPED.items()}


def _keys(tool, rows):
    """Take keys only from the independently checked parent, in its actual order."""
    if tool == NOTICES:
        return [r[:2] for r in rows]
    if tool == QUESTIONS:
        return [r[:2] for r in rows if r[2] or not r[3]]
    return [r[0] for r in rows if r[2] or min(r[3:]) < r[1]]


def recompute(tool, keys, clock, docs, corrections, question_rows, known):
    """Reduce raw input rows without reading a SQL result or diagnostic join."""
    selected = {a: (cik, symbol, end, ready) for a, cik, symbol, end, ready in docs if ready <= clock}
    out = []
    if tool == NOTICES:
        batches = defaultdict(list)
        for a, (cik, symbol, end, ready) in selected.items():
            batches[_json_cell(ready), "annual"].append(
                (ready, "annual", cik, symbol, end, a, a, (ready.date()-end).days))
            for notice, t in corrections.get(a, ()):
                if t <= clock:
                    batches[_json_cell(t), "amendment"].append(
                        (t, "amendment", cik, symbol, end, a, notice, (t.date()-end).days))
        for pos, key in enumerate(keys, 1):
            out.extend((pos, *row) for row in sorted(batches[tuple(key)], key=lambda x: (x[2], x[6])))
    elif tool == QUESTIONS:
        for pos, (cik, a) in enumerate(keys, 1):
            owner, _, end, _ = selected[a]
            _check(owner == cik, "question issuer")
            out.extend((pos, cik, a, end, *item) for item in sorted(question_rows[a]))
    else:
        for pos, key in enumerate(keys, 1):
            period = date.fromisoformat(key)
            for a, (cik, _, end, _) in selected.items():
                if end != period:
                    continue
                held = any(t <= clock for _, t in corrections.get(a, ()))
                flags = [not held and known.get((a, tag)) is not None for tag in reference.TAGS]
                if not all(flags):
                    out.append((pos, end, cik, a, held, *flags))
        out.sort(key=lambda row: (row[0], row[2], row[3]))
    return out


class Backend(Published):
    """Invoke the child with the same public parameters and the verified parent receipt."""
    def __init__(self, portable_dir=None):
        super().__init__(portable_dir)
        try:
            self.queries.update(SQL)
            self.scoped.update(SCOPED)
            self.sql_hashes.update(SQL_HASHES)
            self.scoped_hashes.update(SCOPED_HASHES)
            self.source_hashes["reports_scope_sql"] = reference.signature(sorted(SCOPED_HASHES.items()))
            self.corrections, self.question_rows = defaultdict(list), defaultdict(list)
            for a, code, ts in self.db.execute("SELECT original,accession,ready FROM amendment").fetchall():
                self.corrections[a].append((code, ts))
            for a, *row in self.db.execute(
                    "SELECT accession,qid,ref_count,matched,answer_state FROM question_ref").fetchall():
                self.question_rows[a].append(tuple(row))
            docs, amendments, questions, _ = self.data
            for a, *_ in docs:
                _check(sorted(t for _, t in self.corrections[a]) == sorted(amendments[a]), "amendment source")
                _check(sorted(r[1:3] for r in self.question_rows[a]) == sorted(questions[a]), "question source")
        except BaseException:
            self.close()
            raise

    def execute(self, tool, params, at, tenant, prior=None):
        if tool not in TOOLS:
            _check(prior is None, "unexpected parent")
            return super().execute(tool, params, at, tenant)
        _check(type(params) is dict, "follow-up parameters")
        options = params.copy()
        group = options.pop("portfolio", "all")
        _check(type(group) is str and group in self.rosters, "portfolio")
        parent = PARENTS[tool]
        name = parent.split("/")[-1]
        args = _bind(name, options, at, tenant)
        clock = args["clock"]
        allowed = any(t == tenant and domain == "filings"
                      and datetime.fromisoformat(lo) <= clock < datetime.fromisoformat(hi)
                      for t, domain, lo, hi in self.rules)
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
        if tool == NOTICES:
            expected_bindings["days"] = args["days"]
        parent_rows = reference.answers((selected, amendments, questions, known), args)[name]
        wire_rows = [[_json_cell(x) for x in row] for row in parent_rows]
        applied = self.sql_hashes if group == "all" else self.scoped_hashes
        _check(type(prior) is dict and prior.get("verified") is True and
               prior.get("status") == ("ok" if parent_rows else "empty") and
               prior.get("tool", parent) == parent and prior.get("columns") == PARENT_COLUMNS[tool] and
               prior.get("sql_sha256") == self.sql_hashes[parent] and
               prior.get("scoped_sql_sha256") == applied[parent] and prior.get("bindings") == expected_bindings and
               prior.get("portfolio") == group and prior.get("portfolio_sha256") == digest and
               prior.get("scope_bindings") == extra and prior.get("snapshot") == snapshot and
               prior.get("reference_sha256") == reference.signature(parent_rows) and
               prior.get("rows") == wire_rows and reference.signature(prior["rows"]) == reference.signature(wire_rows),
               "incorrect, incomplete or stale parent receipt")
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
        types = [str(c[1]) for c in cursor.description]
        expected = recompute(tool, keys, clock, selected, self.corrections, self.question_rows, known)
        valid = (columns == COLUMNS[tool] and types == TYPES[tool] and rows == expected and
                 {row[0] for row in rows} == set(range(1, len(keys)+1)))
        out = dict(**common, status="ok" if valid else "unknown", verified=valid, columns=columns,
                   rows=[[_json_cell(x) for x in r] for r in rows], verification="ordered_filing_facts",
                   reference_sha256=reference.signature(expected), sql_calls=1, sql_ms=elapsed,
                   null_cells=sum(x is None for row in rows for x in row))
        if not valid:
            out["error"] = "filing_detail_contract_or_value_mismatch"
        return out


def text(tool, portfolio, params, at):
    zh, en = TEXT[tool]
    return dict(zh=f"截至 {at}，请在{PORTFOLIOS[portfolio]}范围内分析。" + zh.format(**params),
                en=f"As of {at}, consider {EN_COMPANIES[portfolio]}. " + en.format(**params))


def audit(recompute_parent=True):
    """Every matching single-step source, including empty and unauthorized cases."""
    original = json.loads(_checked(FROZEN / "manifest.json", MANIFEST_SHA256))
    summary = json.loads(_checked(FROZEN / "dual/summary.json", SUMMARY_SHA256))
    _check(summary["manifest_sha256"] == MANIFEST_SHA256, "original execution release")
    def lines(name, checksum):
        path = FROZEN / name
        _checked(path, checksum)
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
                if t not in examples:
                    examples[t] = dict(v5_row=n, id=req["id"], portfolio=params["portfolio"], at=at,
                                       proposed_text=text(t, params["portfolio"], context["params"], at),
                                       first_rows=first["rows"], next_rows=second["rows"])
            _check(first["snapshot"] == second["snapshot"] and
                   (first["status"] == "denied") == (second["status"] == "denied"), "snapshot or policy")
            line = [req["id"], tenant, at, params, parent, first["status"], first.get("reference_sha256"),
                    t, second["status"], second.get("bindings"), second.get("reference_sha256"), second["snapshot"]]
            evidence.update((json.dumps(line, sort_keys=True, separators=(",", ":"))+"\n").encode())
            checks.append(dict(v5_row=n, id=req["id"], parent=parent, detail=t, status=second["status"],
                               parent_sha256=first.get("reference_sha256"), rows=len(second["rows"]),
                               detail_sha256=second.get("reference_sha256"), verified=second["verified"]))
            days.add(at[:10])
            scopes.add(params["portfolio"])
            tenants.add(tenant)
            if sum(r["requests"] for r in stats.values()) % 1000 == 0:
                print("validated", sum(r["requests"] for r in stats.values()), flush=True)
        _check(n == original["count"] == summary["requests"] and len(days) == 28 and
               len({r["id"] for r in checks}) == len(checks) == 6146, "partial February projection")
        for t, s in stats.items():
            _check(s["requests"] == s["denied"]+s["no_key"]+s["verified_sql"], t)
            s["distinct_nonempty_ordered_results"] = len(unique[t])
        return dict(requests_generated=False, request_stream_modified=False, original_requests_scanned=n,
                    matched_parent_requests=sum(s["requests"] for s in stats.values()),
                    source_month="2025-02", covered_days=len(days), portfolios=len(scopes), tenants=sorted(tenants),
                    mode="local follow-up validation on existing single-step contexts, not observed user demand",
                    examples=examples, example_rule="first nonempty follow-up in frozen order",
                    actions=actions, cache_measured=False, parent_reexecuted=recompute_parent,
                    results=stats, ordered_check_sha256=evidence.hexdigest(), source_hashes=engine.source_hashes,
                    parent_sql_hashes={t: engine.sql_hashes[t] for t in by_parent}), checks
    finally:
        engine.close()


def contracts():
    selectors = {
        NOTICES: "All (UTC ready timestamp, notice kind) pairs in the parent interval (clock-days, clock].",
        QUESTIONS: "Every (cik, accession) pair where held is true or latest is false. Retain each pair once.",
        GAPS: "Periods with a pending correction or fewer usable assets, liabilities or working capital than reports.",
    }
    order = {
        NOTICES: "Batch position, CIK, notice accession. Day count is UTC ready date minus period end.",
        QUESTIONS: "Selected report position, question ID. Review status does not determine answer correctness.",
        GAPS: "Selected period position, CIK, accession. Return only reports lacking at least one usable tag.",
    }
    inputs = dict(portfolio="opening portfolio name, default all", at="UTC YYYY-MM-DDTHH:MM:SSZ",
                  tenant="authorized filing tenant at arrival")
    tools = {}
    for t in TOOLS:
        fields = [dict(name=n, type=ty) for n, ty in zip(COLUMNS[t], TYPES[t], strict=True)]
        public = dict(inputs)
        if t == NOTICES:
            public["days"] = "positive integer, default 7, observed 1 and 7"
        tools[t] = dict(parent=PARENTS[t], parent_columns=PARENT_COLUMNS[t], public_inputs=public,
                        derived_input={KEYS[t]: "DATE[]" if t == GAPS else "VARCHAR[][]"},
                        selector=selectors[t], order=order[t], outputs=fields, text=dict(zip(("zh", "en"), TEXT[t])),
                        sql_path=PATHS[t].relative_to(HERE.parent).as_posix(),
                        sql_sha256=SQL_HASHES[t], scoped_sql_sha256=SCOPED_HASHES[t])
    return dict(tools=tools, input_order="One-based positions in the selected subsequence of parent rows.",
                policy="Validate tenant, clock, portfolio, snapshot and complete parent output. Reject caller keys.",
                empty="No selected keys skips the child. Inactive tenant returns no rows and no business SQL.",
                correction="Visible amendments block all four tags. An unusable amount is not a reported zero.",
                question_source="Static benchmark links. These are not historical question arrival times.",
                templates="Prepend as-of time and portfolio label using continuity.reports.text.")


def _bytes(obj):
    return (json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"))+"\n").encode()


def main():
    report, checks = audit()
    payload = {"audit.json": _bytes(report), "contracts.json": _bytes(contracts()),
               "checks.jsonl.gz": gzip.compress(b"".join(map(_bytes, checks)), mtime=0)}
    files = {name: sha256(blob).hexdigest() for name, blob in payload.items()}
    inputs = {"results/scale_feb_v5/manifest.json": MANIFEST_SHA256,
              "results/scale_feb_v5/dual/summary.json": SUMMARY_SHA256}
    for path in [Path(__file__), *PATHS.values()]:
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
