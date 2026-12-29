"""Real issuer and matched-period pair scopes for the annual-report backend."""
from datetime import datetime
from hashlib import sha256
import json
import re
from time import perf_counter_ns

from expanded.sec import Backend as OpeningBackend, OPENING
from unified.sec import RESULTS, _bind, _check, _checked, _columns, _json_cell, reference

MANIFEST = RESULTS / "live_sources/finance.json"
SHA = "aac38fe5789220078437e5e529fd84d282aba1e3a8378bdd6fb54c653967ac8a"
FIN = json.loads(_checked(MANIFEST, SHA))
PORTFOLIOS = FIN["labels"]
EN_COMPANIES = FIN["labels_en"]
KINDS = FIN["kind"]


class Backend(OpeningBackend):
    def __init__(self, portable_dir=None):
        super().__init__(portable_dir)
        try:
            data = json.loads(_checked(MANIFEST, SHA))
            _check(data["source"] == self.source_sha256 and data["sql"] == self.sql_hashes
                   and data["scoped_sql"] == self.scoped_hashes and data["freeze"] == _json_cell(OPENING),
                   "company manifest source")
            # Independently reconstruct the complete pair frame, including ties.
            rows = self.db.execute("""
                WITH latest AS (
                    SELECT symbol,cik,period,CAST(ready AS DATE) AS day FROM filing WHERE ready<=?
                    QUALIFY row_number() OVER (PARTITION BY cik ORDER BY period DESC,ready DESC,accession DESC)=1
                )
                SELECT a.symbol,a.cik,b.symbol,b.cik FROM latest a JOIN latest b
                ON a.symbol<b.symbol AND a.period=b.period AND abs(a.day-b.day)<=2
            """, [OPENING]).fetchall()
            additions = {"company_" + r["symbol"].lower(): [r["cik"]] for r in self.evidence}
            additions.update({f"pair_{a}_{b}".lower(): sorted([ca, cb]) for a, ca, b, cb in rows})
            self.rosters.update(additions)
            _check(data["groups"] == self.rosters, "opening companies and pairs")
            self.source_hashes["finance.json"] = SHA
        except Exception:
            self.close()
            raise

    def execute(self, tool, params, at, tenant):
        _check(tool in self.queries and type(params) is dict, "tool or parameters")
        params = params.copy()
        key = params.pop("portfolio", "all")
        _check(type(key) is str and key in self.rosters, "portfolio")
        if KINDS[key] == "group":
            return super().execute(tool, dict(params, portfolio=key), at, tenant)

        # The previous backend explicitly limits its keys to the six old scopes.
        # Keep those semantics and all frozen SQL unchanged for the new lists.
        name = tool.split("/")[-1]
        args = _bind(name, params, at, tenant)
        clock = args["clock"]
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
        sql = self.scoped[tool]
        bindings = {k: args[k] for k in sorted(set(re.findall(r"\$([a-z_]+)", self.queries[tool])))}
        start = perf_counter_ns()
        cursor = self.db.execute(sql, dict(bindings, members=members))
        rows = cursor.fetchall()
        sql_ms = (perf_counter_ns() - start) / 1e6
        docs, amendments, questions, known = self.data
        selected = [r for r in docs if r[1] in members and r[4] <= clock]
        expected = reference.answers((selected, amendments, questions, known), args)[name]
        visible = sorted((a, ready, sorted(t for t in amendments[a] if t <= clock))
                         for a, _, _, _, ready in selected)
        digest = reference.signature([OPENING, key, members])
        stamp = reference.signature([self.source_sha256, digest, visible])
        result = dict(status="ok" if rows else "empty", verified=rows == expected, columns=_columns(cursor.description),
                      rows=[[_json_cell(v) for v in row] for row in rows], sql_ms=sql_ms, sql_calls=1,
                      sql_sha256=self.sql_hashes[tool], scoped_sql_sha256=sha256(sql.encode()).hexdigest(),
                      scope_bindings={"members": members}, portfolio=key, portfolio_size=len({r[1] for r in selected}),
                      portfolio_sha256=digest, verification="python_filing_facts",
                      snapshot=f"filings-v2/{clock.date()}/{stamp}", visible_reports=len(visible),
                      pending_corrections=sum(bool(row[2]) for row in visible),
                      null_cells=sum(v is None for row in rows for v in row),
                      reference_sha256=reference.signature(expected),
                      bindings={k: _json_cell(v) for k, v in bindings.items()})
        if not result["verified"]:
            result.update(status="unknown", error="independent_ordered_result_mismatch",
                          expected=[[_json_cell(v) for v in row] for row in expected])
        return result
