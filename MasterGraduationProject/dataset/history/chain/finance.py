"""Ordered report-key tools consuming the output of filings/working_capital."""
from datetime import datetime
from hashlib import sha256
from pathlib import Path
import re
from time import perf_counter_ns

from expanded.sec import OPENING, scoped_sql
from live.finance import Backend as AnnualReports
from unified.sec import _bind, _check, _columns, _json_cell, reference

COLUMNS = {
    "filings/balance_for_reports": ["cik", "accession", "assets", "liabilities", "assets_minus_liabilities"],
    "filings/citations_for_reports": ["cik", "accession", "latest", "questions", "citations", "located"],
}
TOOLS = tuple(COLUMNS)
HERE = Path(__file__).resolve().parent
SQL = {t: (HERE / "sql" / ("finance_" + t.split("/")[1] + ".sql")).read_text(encoding="utf8") for t in TOOLS}
SCOPED = {t: scoped_sql(sql) for t, sql in SQL.items()}
SQL_HASHES = {t: sha256(sql.encode()).hexdigest() for t, sql in SQL.items()}
SCOPED_HASHES = {t: sha256(sql.encode()).hexdigest() for t, sql in SCOPED.items()}


def report_keys(value, available):
    """Only ordered unique issuer/report pairs from the accessible snapshot."""
    _check(type(value) is list and len(value) <= len(available), "report collection")
    reports = []
    seen = set()
    for pair in value:
        _check(type(pair) in (list, tuple) and len(pair) == 2, "report pair")
        cik, acc = pair
        _check(type(cik) is str and re.fullmatch(r"[0-9]{10}", cik)
               and type(acc) is str and re.fullmatch(r"[0-9]{10}-[0-9]{2}-[0-9]{6}", acc)
               and (cik, acc) in available and cik not in seen, "invalid or unavailable report")
        seen.add(cik)
        reports.append([cik, acc])
    return reports


def recompute(tool, reports, clock, docs, amendments, questions, known):
    # Read already audited XML values and the static question links directly.
    # Never call the ranking query or use amounts passed by the previous tool.
    latest = {}
    for acc, cik, _, end, ready in docs:
        latest[cik] = max(latest.get(cik, ()), (end, ready, acc))
    expected = []
    for cik, acc in reports:
        if tool == "filings/balance_for_reports":
            held = any(t <= clock for t in amendments.get(acc, ()))
            a = None if held else known.get((acc, "us-gaap:Assets"))
            b = None if held else known.get((acc, "us-gaap:Liabilities"))
            expected.append((cik, acc, a, b, None if a is None or b is None else a - b))
        else:
            refs = questions.get(acc, ())
            expected.append((cik, acc, acc == latest[cik][-1], len(refs),
                             sum(n for n, _ in refs), sum(n for _, n in refs)))
    return expected


class Backend(AnnualReports):
    def __init__(self, portable_dir=None):
        super().__init__(portable_dir)
        self.queries.update(SQL)
        self.scoped.update(SCOPED)
        self.sql_hashes.update(SQL_HASHES)
        self.scoped_hashes.update(SCOPED_HASHES)
        self.source_hashes["report_scope_sql"] = reference.signature(sorted(SCOPED_HASHES.items()))

    def execute(self, tool, params, at, tenant):
        if tool not in TOOLS:
            return super().execute(tool, params, at, tenant)
        _check(type(params) is dict and "reports" in params and params.keys() <= {"reports", "portfolio"},
               "report parameters")
        key = params.get("portfolio", "all")
        _check(type(key) is str and key in self.rosters, "portfolio")
        clock = _bind(tool.split("/")[-1], {}, at, tenant)["clock"]
        allowed = any(t == tenant and s == "filings"
                      and datetime.fromisoformat(lo) <= clock < datetime.fromisoformat(hi)
                      for t, s, lo, hi in self.rules)
        active = self.db.execute("""
            SELECT count(*) FROM policy WHERE tenant=? AND scope='filings' AND valid_from<=? AND ?<valid_until
        """, [tenant, clock, clock]).fetchone()[0] > 0
        if not active or not allowed:
            return dict(status="denied", verified=allowed == active, columns=[], rows=[], sql_ms=0.0,
                        snapshot="", sql_calls=0, verification="tenant_policy",
                        reason="no_active_filing_scope" if allowed == active else "policy_mismatch")
        _check(clock >= OPENING, "before roster freeze")
        members = list(self.rosters[key])
        docs, amendments, questions, known = self.data
        selected = [r for r in docs if (key == "all" or r[1] in members) and r[4] <= clock]
        reports = report_keys(params["reports"], {(r[1], r[0]) for r in selected})
        visible = sorted((a, ready, sorted(t for t in amendments.get(a, ()) if t <= clock))
                         for a, _, _, _, ready in selected)
        digest = reference.signature([OPENING, key, members])
        stamp = reference.signature([self.source_sha256, digest, visible])
        extra = {} if key == "all" else {"members": members}
        bindings = dict(tenant=tenant, clock=clock, reports=reports)
        sql = self.queries[tool] if key == "all" else self.scoped[tool]
        actual_sha = sha256(sql.encode()).hexdigest()
        common = dict(snapshot=f"filings-v2/{clock.date()}/{stamp}", portfolio=key,
                      portfolio_sha256=digest, portfolio_size=len({r[1] for r in selected}),
                      scope_bindings=extra, visible_reports=len(visible),
                      pending_corrections=sum(bool(row[2]) for row in visible),
                      bindings=dict(bindings, clock=at), sql_sha256=self.sql_hashes[tool],
                      scoped_sql_sha256=actual_sha)
        if not reports:
            return dict(**common, status="skipped", reason="empty_rank", verified=True, sql_calls=0,
                        sql_ms=0.0, columns=[], rows=[], null_cells=0, verification="empty_report_input")

        start = perf_counter_ns()
        cursor = self.db.execute(sql, dict(bindings, **extra))
        rows = cursor.fetchall()
        sql_ms = (perf_counter_ns() - start) / 1e6
        cols = _columns(cursor.description)
        expected = recompute(tool, reports, clock, selected, amendments, questions, known)
        valid = (cols == COLUMNS[tool] and rows == expected
                 and actual_sha == (SQL_HASHES if key == "all" else SCOPED_HASHES)[tool])
        result = dict(**common, status="ok" if valid else "unknown", verified=valid,
                      columns=cols, rows=[[_json_cell(v) for v in row] for row in rows],
                      verification="ordered_filing_facts", reference_sha256=reference.signature(expected),
                      null_cells=sum(v is None for row in rows for v in row), sql_calls=1, sql_ms=sql_ms)
        if not valid:
            result["error"] = "ordered_filing_contract_or_value_mismatch"
        return result
