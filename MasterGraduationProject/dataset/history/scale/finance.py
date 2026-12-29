"""Scale and time comparisons for ordered working-capital report keys."""
from datetime import datetime
from hashlib import sha256
from pathlib import Path
from time import perf_counter_ns

from expanded.sec import OPENING, scoped_sql
from chain.finance import Backend as RankedReports, report_keys
from unified.sec import _bind, _check, _columns, _json_cell, reference

COLUMNS = {
    "filings/liquidity_for_reports": [
        "cik", "accession", "capital_numerator", "assets_denominator",
        "current_liabilities_numerator", "liabilities_denominator"
    ],
    "filings/capital_change_for_reports": [
        "cik", "accession", "prior_accession", "prior_period",
        "current_assets_change", "current_liabilities_change", "working_capital_change"
    ],
}
TOOLS = tuple(COLUMNS)
HERE = Path(__file__).resolve().parent
SQL = {t: (HERE / "sql" / ("finance_" + t.split("/")[1] + ".sql")).read_text(encoding="utf8") for t in TOOLS}
SCOPED = {t: scoped_sql(sql) for t, sql in SQL.items()}
SQL_HASHES = {t: sha256(sql.encode()).hexdigest() for t, sql in SQL.items()}
SCOPED_HASHES = {t: sha256(sql.encode()).hexdigest() for t, sql in SCOPED.items()}


def _diff(a, b):
    return None if a is None or b is None else a - b


def _ratio(a, b):
    return (None, None) if a is None or b is None or b <= 0 else (a, b)


def recompute(tool, reports, clock, docs, amendments, known):
    """Read all visible metadata before selecting a predecessor, even when amounts are unknown."""
    periods = {(cik, acc): end for acc, cik, _, end, ready in docs if ready <= clock}

    def amounts(acc):
        if acc is None or any(t <= clock for t in amendments.get(acc, ())):
            return (None,) * 4
        return tuple(known.get((acc, tag)) for tag in reference.TAGS)

    expected = []
    for cik, acc in reports:
        assets, liabilities, ca, cl = amounts(acc)
        capital = _diff(ca, cl)
        if tool == "filings/liquidity_for_reports":
            expected.append((cik, acc, *_ratio(capital, assets), *_ratio(cl, liabilities)))
            continue
        current = periods[cik, acc]
        previous_period, previous = max(((d, other) for (owner, other), d in periods.items()
                                         if owner == cik and d < current), default=(None, None))
        _, _, prev_ca, prev_cl = amounts(previous)
        expected.append((cik, acc, previous, previous_period, _diff(ca, prev_ca),
                         _diff(cl, prev_cl), _diff(capital, _diff(prev_ca, prev_cl))))
    return expected


class Backend(RankedReports):
    def __init__(self, portable_dir=None):
        super().__init__(portable_dir)
        self.queries.update(SQL)
        self.scoped.update(SCOPED)
        self.sql_hashes.update(SQL_HASHES)
        self.scoped_hashes.update(SCOPED_HASHES)
        self.source_hashes["liquidity_scope_sql"] = reference.signature(sorted(SCOPED_HASHES.items()))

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
        docs, amendments, _, known = self.data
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
        expected = recompute(tool, reports, clock, selected, amendments, known)
        valid = (cols == COLUMNS[tool] and rows == expected
                 and actual_sha == (SQL_HASHES if key == "all" else SCOPED_HASHES)[tool])
        result = dict(**common, status="ok" if valid else "unknown", verified=valid,
                      columns=cols, rows=[[_json_cell(v) for v in row] for row in rows],
                      verification="ordered_liquidity_facts", reference_sha256=reference.signature(expected),
                      null_cells=sum(v is None for row in rows for v in row), sql_calls=1, sql_ms=sql_ms)
        if not valid:
            result["error"] = "ordered_filing_contract_or_value_mismatch"
        return result
