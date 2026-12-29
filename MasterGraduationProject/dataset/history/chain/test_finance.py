"""From dataset/history run python -B -m unittest chain.test_finance."""
import json
import unittest

from chain.finance import Backend, COLUMNS, SQL_HASHES, SCOPED_HASHES, TOOLS
from unified.sec import SCRIPTS


OPEN = "2025-02-01T00:00:00Z"
END = "2025-02-28T23:59:59Z"


class RankedReports(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = Backend()
        cls.addClassCleanup(cls.source.close)
        cls.portable = Backend(SCRIPTS / "portable_staging")
        cls.addClassCleanup(cls.portable.close)

    def test_both_tools_follow_input_order_even_for_non_ranked_subsets(self):
        for at, day in [(OPEN, "2023-12-31"), (END, "2024-12-31")]:
            for portfolio in ("all", "december", "early_release", "pair_abnb_cat", "company_cat"):
                p = dict(portfolio=portfolio, report_day=day, k=10)
                rank = self.source.execute("filings/working_capital", p, at, "alpha")
                self.assertTrue(rank["verified"])
                self.assertTrue(rank["rows"])
                keys = [r[:2] for r in rank["rows"]]
                for tool in TOOLS:
                    with self.subTest(at=at, portfolio=portfolio, tool=tool):
                        params = dict(portfolio=portfolio, reports=keys)
                        a = self.source.execute(tool, params, at, "alpha")
                        b = self.portable.execute(tool, params, at, "alpha")
                        for result in (a, b):
                            self.assertTrue(result["verified"])
                            self.assertEqual(result["status"], "ok")
                            self.assertEqual(result["sql_calls"], 1)
                            self.assertEqual(result["columns"], COLUMNS[tool])
                            self.assertEqual(result["sql_sha256"], SQL_HASHES[tool])
                            self.assertEqual(result["scoped_sql_sha256"],
                                             (SQL_HASHES if portfolio == "all" else SCOPED_HASHES)[tool])
                            self.assertEqual(result["bindings"], dict(clock=at, tenant="alpha", reports=keys))
                            self.assertEqual(result["snapshot"], rank["snapshot"])
                            self.assertEqual([r[:2] for r in result["rows"]], keys)
                            self.assertEqual(json.loads(json.dumps(result)), result)
                            result.pop("sql_ms")
                        self.assertEqual(a, b)
                        reverse = self.source.execute(tool, dict(params, reports=keys[::-2]), at, "alpha")
                        self.assertEqual(reverse["rows"], a["rows"][::-2])

    def test_exact_version_changes_latest_and_no_links_is_zero(self):
        tool = "filings/citations_for_reports"
        old = self.source.execute("filings/latest_report", {}, OPEN, "alpha")
        new = self.source.execute("filings/latest_report", {}, END, "alpha")
        before = [[r[0], r[3]] for r in old["rows"]]
        after = [[r[0], r[3]] for r in new["rows"]]
        self.assertNotEqual(before, after)
        first = self.source.execute(tool, dict(reports=before), OPEN, "alpha")["rows"]
        later = self.source.execute(tool, dict(reports=before), END, "alpha")["rows"]
        for a, b, latest in zip(first, later, after, strict=True):
            self.assertIs(a[2], True)
            self.assertEqual(b[2], b[:2] == latest)
            self.assertEqual(a[3:], b[3:])
        self.assertTrue(any(r[3:] == [0, 0, 0] for r in first))
        self.assertEqual(sum(r[3] for r in first), 132)
        balances = self.source.execute("filings/balance_for_reports", dict(reports=before), END, "alpha")
        self.assertTrue(balances["verified"])
        self.assertTrue(any(None in r[2:4] for r in balances["rows"]))
        for _, _, a, b, diff in balances["rows"]:
            self.assertEqual(diff, None if a is None or b is None else a - b)

    def test_invalid_scope_unavailable_key_permission_and_empty_rank(self):
        old = self.source.execute("filings/latest_report", {}, OPEN, "alpha")
        new = self.source.execute("filings/latest_report", {}, END, "alpha")
        before = [[r[0], r[3]] for r in old["rows"]]
        future = next([r[0], r[3]] for r in new["rows"] if [r[0], r[3]] not in before)
        empty = self.source.execute("filings/working_capital",
                                    dict(portfolio="off_cycle", report_day="2024-12-31", k=5), OPEN, "alpha")
        self.assertEqual(empty["rows"], [])
        for tool in TOOLS:
            for invalid in [[future], [before[0], before[0]], [[before[0][0], before[1][1]]],
                            [before[0] + [123]], [["bad", "key"]]]:
                with self.assertRaises(ValueError):
                    self.source.execute(tool, dict(reports=invalid), OPEN, "alpha")
            with self.assertRaises(ValueError):
                self.source.execute(tool, dict(reports=before, portfolio="company_cat"), OPEN, "alpha")
            with self.assertRaises(ValueError):
                self.source.execute(tool, dict(reports=before, k=5), OPEN, "alpha")
            for reports in ([], before, [future]):
                denied = self.source.execute(tool, dict(reports=reports), END, "beta")
                self.assertEqual((denied["status"], denied["rows"], denied["sql_calls"]), ("denied", [], 0))
                self.assertNotIn("bindings", denied)
            skipped = self.source.execute(tool, dict(portfolio="off_cycle", reports=[]), OPEN, "alpha")
            self.assertEqual((skipped["status"], skipped["rows"], skipped["sql_calls"]), ("skipped", [], 0))
            self.assertEqual(skipped["snapshot"], empty["snapshot"])


if __name__ == "__main__":
    unittest.main()
