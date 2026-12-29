"""Fixed opening watchlists over the audited annual reports. Run from dataset/history."""
from datetime import date, datetime
from hashlib import sha256
import json
import re
from time import perf_counter_ns

from unified.sec import Backend as Original, _bind, _check, _columns, _json_cell, reference

OPENING = datetime(2025, 2, 1)
PORTFOLIOS = {
    "all": "全部样本公司",
    "december": "期初最新年报在12月结账的公司",
    "off_cycle": "期初最新年报在非12月结账的公司",
    "february_release": "期初最新年报在2月可读的公司",
    "early_release": "期初最新年报在期末后50天内可读的公司",
    "awaiting_update": "期初最新年报期末早于2024年的公司",
}


def opening_rosters(docs):
    """Use only opening metadata, never availability of a financial measure."""
    latest = {}
    for accession, cik, symbol, period, ready in docs:
        if ready <= OPENING:
            latest[cik] = max(latest.get(cik, ()), (period, ready, accession, symbol))
    groups = {key: [] for key in PORTFOLIOS}
    evidence = []
    for cik, (period, ready, accession, symbol) in sorted(latest.items()):
        lag = (ready.date() - period).days
        _check(lag >= 0, "report available before period end")
        groups["all"].append(cik)
        groups["december" if period.month == 12 else "off_cycle"].append(cik)
        if ready.month == 2:
            groups["february_release"].append(cik)
        if lag <= 50:
            groups["early_release"].append(cik)
        if period < date(2024, 1, 1):
            groups["awaiting_update"].append(cik)
        evidence.append(dict(cik=cik, symbol=symbol, accession=accession,
                             period=str(period), ready=_json_cell(ready), lag_days=lag))
    return groups, evidence


def scoped_sql(sql):
    # The frozen statements all derive their result from this CTE. A final
    # output filter would be incorrect for LIMIT, aggregates and amendments.
    anchor = "WHERE f.ready<=$clock::TIMESTAMP AND EXISTS ("
    _check(sql.count(anchor) == 1 and sql.startswith("WITH visible AS ("), "visible CTE")
    return sql.replace(anchor, "WHERE list_contains($members::VARCHAR[], f.cik) AND " + anchor[6:])


class Backend(Original):
    def __init__(self, portable_dir=None):
        super().__init__(portable_dir)
        try:
            self.rosters, self.evidence = opening_rosters(self.data[0])
            # Independently validate the Python grouping against SQL metadata.
            rows = self.db.execute("""
                WITH latest AS (
                    SELECT cik,period,ready FROM filing WHERE ready<=?
                    QUALIFY row_number() OVER (PARTITION BY cik ORDER BY period DESC,ready DESC,accession DESC)=1
                )
                SELECT cik,TRUE,month(period)=12,month(period)<>12,month(ready)=2,
                       CAST(ready AS DATE)-period BETWEEN 0 AND 50,year(period)<2024
                FROM latest ORDER BY cik
            """, [OPENING]).fetchall()
            for i, key in enumerate(PORTFOLIOS, 1):
                _check(self.rosters[key] == [r[0] for r in rows if r[i]], "opening roster " + key)
            self.scoped = {k: scoped_sql(q) for k, q in self.queries.items()}
            self.scoped_hashes = {k: sha256(q.encode()).hexdigest() for k, q in self.scoped.items()}
            self.source_hashes["opening_portfolios"] = reference.signature([self.rosters, self.evidence])
            self.source_hashes["portfolio_sql"] = reference.signature(sorted(self.scoped_hashes.items()))
        except Exception:
            self.close()
            raise

    def execute(self, tool, params, at, tenant):
        _check(tool in self.queries and type(params) is dict, "tool or parameters")
        params = params.copy()
        key = params.pop("portfolio", "all")
        _check(type(key) is str and key in PORTFOLIOS, "portfolio")
        name = tool.split("/")[-1]
        args = _bind(name, params, at, tenant)
        clock = args["clock"]
        authorized = any(owner == tenant and scope == "filings" and
                         datetime.fromisoformat(lo) <= clock < datetime.fromisoformat(hi)
                         for owner, scope, lo, hi in self.rules)
        bound = self.db.execute("""
            SELECT count(*) FROM policy WHERE tenant=? AND scope='filings' AND valid_from<=? AND ?<valid_until
        """, [tenant, clock, clock]).fetchone()[0] > 0
        if not authorized or not bound:
            return dict(status="denied", verified=authorized == bound, columns=[], rows=[], sql_ms=0.0,
                        snapshot="", sql_calls=0, verification="tenant_policy",
                        reason="no_active_filing_scope" if authorized == bound else "policy_mismatch")
        _check(clock >= OPENING, "before roster freeze")
        members = self.rosters[key]
        # The all-sample scope remains unrestricted, including any new issuer.
        sql = self.queries[tool] if key == "all" else self.scoped[tool]
        extra = {} if key == "all" else {"members": list(members)}
        bindings = {k: args[k] for k in sorted(set(re.findall(r"\$([a-z_]+)", self.queries[tool])))}
        start = perf_counter_ns()
        cursor = self.db.execute(sql, {**bindings, **extra})
        rows = cursor.fetchall()
        sql_ms = (perf_counter_ns() - start) / 1e6
        columns = _columns(cursor.description)

        # answers() joins corrections, citations and XML-derived facts only via
        # the selected documents. Recalculate for every call with no result cache.
        docs, amendments, questions, known = self.data
        selected = [r for r in docs if (key == "all" or r[1] in members) and r[4] <= clock]
        expected = reference.answers((selected, amendments, questions, known), args)[name]
        visible = sorted((a, ready, sorted(t for t in amendments[a] if t <= clock))
                         for a, _, _, _, ready in selected)
        portfolio_hash = reference.signature([OPENING, key, members])
        snapshot = f"filings-v2/{clock.date()}/" + reference.signature([self.source_sha256, portfolio_hash, visible])
        result = dict(status="ok" if rows else "empty", verified=rows == expected, columns=columns,
                      rows=[[_json_cell(cell) for cell in row] for row in rows],
                      sql_ms=sql_ms, sql_calls=1, sql_sha256=self.sql_hashes[tool],
                      scoped_sql_sha256=sha256(sql.encode()).hexdigest(), scope_bindings=extra,
                      portfolio=key, portfolio_size=len({r[1] for r in selected}),
                      portfolio_sha256=portfolio_hash,
                      verification="python_filing_facts", snapshot=snapshot, visible_reports=len(visible),
                      pending_corrections=sum(bool(row[2]) for row in visible),
                      null_cells=sum(cell is None for row in rows for cell in row),
                      reference_sha256=reference.signature(expected),
                      bindings={k: _json_cell(value) for k, value in bindings.items()})
        if not result["verified"]:
            result.update(status="unknown", error="independent_ordered_result_mismatch",
                          expected=[[_json_cell(cell) for cell in row] for row in expected])
        return result


if __name__ == "__main__":
    db = Backend()
    try:
        print(json.dumps(dict(freeze=_json_cell(OPENING), source=db.source_sha256,
                              groups=db.rosters, labels=PORTFOLIOS, evidence=db.evidence,
                              sql=db.sql_hashes, scoped_sql=db.scoped_hashes),
                         ensure_ascii=False, indent=2))
    finally:
        db.close()
