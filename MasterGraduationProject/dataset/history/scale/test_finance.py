"""Run python -B -m unittest scale.test_finance from dataset/history."""
from datetime import date, datetime
import unittest

from chain.finance import TOOLS as EARLIER
from scale.finance import Backend, COLUMNS, TOOLS, SQL_HASHES, SCOPED_HASHES, recompute
from unified.sec import SCRIPTS, reference

OPEN = "2025-02-01T00:00:00Z"
END = "2025-02-28T23:00:00Z"
LIQUIDITY, CHANGE = TOOLS


class FinancialComparisons(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = Backend()
        cls.addClassCleanup(cls.source.close)
        cls.portable = Backend(SCRIPTS / "portable_staging")
        cls.addClassCleanup(cls.portable.close)

    def rank(self, key, day, at):
        return self.source.execute("filings/working_capital",
                                   dict(portfolio=key, report_day=day, k=10), at, "alpha")

    def test_full_and_scoped_actual_rank_outputs(self):
        self.assertFalse(set(TOOLS) & set(EARLIER))
        for section in (COLUMNS, SQL_HASHES, SCOPED_HASHES):
            self.assertEqual(set(section), set(TOOLS))
        for at, day in [(OPEN, "2023-12-31"), (END, "2024-12-31")]:
            for key in ("all", "december", "company_cat", "pair_abnb_cat"):
                rank = self.rank(key, day, at)
                ids = [r[:2] for r in rank["rows"]]
                self.assertTrue(ids)
                params = dict(portfolio=key, reports=ids)
                for tool in TOOLS:
                    with self.subTest(tool=tool, key=key, day=day):
                        a = self.source.execute(tool, params, at, "alpha")
                        b = self.portable.execute(tool, params, at, "alpha")
                        for result in (a, b):
                            self.assertTrue(result["verified"])
                            self.assertEqual(result["columns"], COLUMNS[tool])
                            self.assertEqual(result["sql_sha256"], SQL_HASHES[tool])
                            self.assertEqual(result["scoped_sql_sha256"],
                                             (SQL_HASHES if key == "all" else SCOPED_HASHES)[tool])
                            self.assertEqual(result["bindings"], dict(tenant="alpha", clock=at, reports=ids))
                            self.assertEqual(result["snapshot"], rank["snapshot"])
                            self.assertEqual([r[:2] for r in result["rows"]], ids)
                            result.pop("sql_ms")
                        self.assertEqual(a, b)
                        reverse = self.source.execute(tool, dict(params, reports=ids[::-2]), at, "alpha")
                        self.assertEqual(reverse["rows"], a["rows"][::-2])
                        if tool == CHANGE:
                            for row in a["rows"]:
                                if row[3] is None:
                                    self.assertEqual(row[2:], [None] * 5)
                                else:
                                    self.assertLess(row[3], day)
                                if row[-1] is not None:
                                    self.assertEqual(row[-1], row[-3] - row[-2])
                        else:
                            balance = self.source.execute("filings/balance_for_reports", params, at, "alpha")
                            for row, source, prior in zip(a["rows"], balance["rows"], rank["rows"], strict=True):
                                self.assertEqual(row[2:4], [prior[-1], source[2]] if source[2] and source[2] > 0
                                                 else [None, None])
                                self.assertEqual(row[4:], [prior[3], source[3]] if source[3] and source[3] > 0
                                                 else [None, None])

    def test_predecessor_is_relative_to_pinned_report(self):
        for day, count in (("2023-12-31", 0), ("2024-12-31", 8)):
            rank = self.rank("all", day, END)
            ids = [r[:2] for r in rank["rows"]]
            changes = self.source.execute(CHANGE, dict(reports=ids), END, "alpha")
            self.assertEqual(len(changes["rows"]), 10)
            self.assertEqual(sum(r[-1] is not None for r in changes["rows"]), count)

    def test_privacy_time_and_empty(self):
        ids = [r[:2] for r in self.rank("all", "2024-12-31", END)["rows"]]
        for tool in TOOLS:
            for args in (dict(reports=ids, portfolio="company_cat"), dict(reports=ids[:1] * 2),
                         dict(reports=ids, clock=OPEN)):
                with self.assertRaises(ValueError):
                    self.source.execute(tool, args, END, "alpha")
            with self.assertRaises(ValueError):
                self.source.execute(tool, dict(reports=ids), OPEN, "alpha")
            denied = self.source.execute(tool, dict(reports=ids), END, "beta")
            self.assertEqual((denied["status"], denied["rows"], denied["sql_calls"]), ("denied", [], 0))
            skipped = self.source.execute(tool, dict(reports=[]), END, "alpha")
            self.assertEqual((skipped["status"], skipped["rows"], skipped["sql_calls"]), ("skipped", [], 0))

    def test_reference_ignores_future_and_does_not_skip_amended_or_incomplete_periods(self):
        now = datetime(2025, 2, 2)
        docs = [(str(y), "c", "T", date(y, 12, 31), now) for y in (2021, 2022, 2024)]
        docs.append(("2023", "c", "T", date(2023, 12, 31), datetime(2025, 2, 3)))
        known = {("2024", tag): n for tag, n in zip(reference.TAGS, [0, 80, 4, 6], strict=True)}
        known["2022", "us-gaap:AssetsCurrent"] = 3
        def check(tool, amendments):
            return recompute(tool, [["c", "2024"]], now, docs, amendments, known)[0]
        self.assertEqual(check(LIQUIDITY, {})[2:], (None, None, 6, 80))
        known["2024", "us-gaap:Assets"] = 100
        known["2024", "us-gaap:Liabilities"] = -1
        self.assertEqual(check(LIQUIDITY, {})[2:], (-2, 100, None, None))
        self.assertEqual(check(CHANGE, {})[2:], ("2022", date(2022, 12, 31), 1, None, None))
        self.assertEqual(check(CHANGE, {"2022": [now]})[2:],
                         ("2022", date(2022, 12, 31), None, None, None))


if __name__ == "__main__":
    unittest.main()
