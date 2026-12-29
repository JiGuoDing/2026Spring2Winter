"""Run from dataset/history with python -B -m unittest live.test_finance."""
from collections import Counter
import json
import unittest

from live.finance import Backend, FIN, KINDS, PORTFOLIOS, EN_COMPANIES
from live.finance_build import OUTPUT, manifest, candidates
from expanded.sec import Backend as Previous
from unified.sec import SCRIPTS


class Issuers(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = Backend()
        cls.addClassCleanup(cls.source.close)
        cls.portable = Backend(SCRIPTS / "portable_staging")
        cls.addClassCleanup(cls.portable.close)

    def test_inventory_and_full_frame(self):
        self.assertEqual(Counter(KINDS.values()), dict(group=6, company=20, pair=19))
        for values in [KINDS, PORTFOLIOS, EN_COMPANIES]:
            self.assertEqual(set(values), set(FIN["groups"]))
        self.assertEqual(len({tuple(ids) for ids in FIN["groups"].values()}), 45)
        original = Previous()
        try:
            self.assertEqual(manifest(original), FIN)
            self.assertEqual(set(original.rosters), {k for k, kind in KINDS.items() if kind == "group"})
        finally:
            original.close()
        backlog = candidates(FIN["groups"]["all"])
        self.assertEqual(backlog, json.loads((OUTPUT / "finance_candidates.json").read_bytes()))
        groups = {r["cik"] for r in backlog["excluded_from_replay"]}
        self.assertEqual(len(groups), 477)
        self.assertTrue(groups.isdisjoint(FIN["groups"]["all"]))

    def test_original_and_portable_all_tools_all_scopes(self):
        at = "2025-02-28T21:24:00Z"
        for key, members in FIN["groups"].items():
            for tool in self.source.queries:
                with self.subTest(key=key, tool=tool):
                    params = dict(portfolio=key)
                    if tool.endswith(("working_capital", "ranked_evidence")):
                        params.update(k=1, report_day="2023-12-31")
                    a = self.source.execute(tool, params, at, "alpha")
                    b = self.portable.execute(tool, params, at, "alpha")
                    for result in [a, b]:
                        self.assertTrue(result["verified"])
                        self.assertEqual(result["sql_calls"], 1)
                        self.assertEqual(result["portfolio_size"], len(members))
                        self.assertEqual(result["scope_bindings"], {} if key == "all" else {"members": members})
                        self.assertEqual(result["scoped_sql_sha256"],
                                         FIN["sql" if key == "all" else "scoped_sql"][tool])
                        if tool.endswith(("asset_changes", "latest_report")):
                            self.assertEqual([r[0] for r in result["rows"]], members)
                        result.pop("sql_ms")
                    self.assertEqual(a, b)

    def test_no_future_members_or_reports_and_no_access_after_revocation(self):
        at = "2025-02-01T00:00:00Z"
        opening = {r["cik"]: r["accession"] for r in FIN["evidence"]}
        for key, ids in FIN["groups"].items():
            earlier = self.source.execute("filings/latest_report", dict(portfolio=key), at, "beta")
            self.assertEqual([r[3] for r in earlier["rows"]], [opening[cik] for cik in ids])
            changes = self.source.execute("filings/asset_changes", dict(portfolio=key), at, "beta")
            self.assertEqual(changes["snapshot"], earlier["snapshot"])
            self.assertTrue(all(r[-1] is None for r in changes["rows"]))
            denied = self.source.execute("filings/latest_report", dict(portfolio=key),
                                         "2025-02-22T00:00:00Z", "beta")
            self.assertEqual((denied["status"], denied["rows"], denied["sql_calls"]), ("denied", [], 0))
            self.assertNotIn("scope_bindings", denied)
        for key in ("company_aapl", "pair_bax_cat", ["company_tmus"]):
            with self.assertRaises(ValueError):
                self.source.execute("filings/latest_report", dict(portfolio=key), at, "alpha")


if __name__ == "__main__":
    unittest.main()
