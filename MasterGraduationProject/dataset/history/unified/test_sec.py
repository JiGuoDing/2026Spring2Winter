"""Run from dataset/history via python -B -m unittest unified.test_sec."""
import json
import unittest

from unified.sec import Backend, RESULTS, SCRIPTS


class AnnualReportRequests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.original = Backend()
        cls.addClassCleanup(cls.original.close)
        cls.portable = Backend(portable_dir=SCRIPTS / "portable_staging")
        cls.addClassCleanup(cls.portable.close)

    def test_all_frozen_days_and_independent_reference(self):
        receipt = json.loads((RESULTS / "filing_business_v1.json").read_bytes())["report"]
        self.assertEqual(len(receipt["daily"]), 35)
        for day in receipt["daily"]:
            at = day["day"] + "T00:00:00Z"
            for name, signed in day["outputs"].items():
                with self.subTest(day=at, task=name):
                    result = self.original.execute("filings/" + name, {}, at, "alpha")
                    self.assertTrue(result["verified"])
                    self.assertEqual(result["sql_calls"], 1)
                    self.assertEqual(result["visible_reports"], day["reports"])
                    self.assertEqual(len(result["rows"]), signed["rows"])
                    self.assertEqual(result["reference_sha256"], signed["sha256"])
                    self.assertEqual(len(result["columns"]), len(set(result["columns"])))
                    self.assertEqual(json.loads(json.dumps(result)), result)

    def test_portable_same_order_and_values(self):
        for tool in self.original.queries:
            params = {}
            if tool.endswith(("working_capital", "ranked_evidence")):
                params = {"report_day": "2023-12-31", "k": 10}
            elif tool.endswith("publication_batches"):
                params = {"days": 1}
            for at, tenant in (("2025-02-21T23:59:59Z", "beta"), ("2025-02-22T00:00:00Z", "gamma")):
                with self.subTest(tool=tool, at=at):
                    first = self.original.execute(tool, params, at, tenant)
                    second = self.portable.execute(tool, params, at, tenant)
                    self.assertTrue(first["verified"] and second["verified"])
                    self.assertEqual(first["visible_reports"], 27 if tenant == "beta" else 30)
                    for row in (first, second):
                        row.pop("sql_ms")
                    self.assertEqual(first, second)

    def test_access_expiry_is_not_an_empty_answer(self):
        for tool in self.original.queries:
            for tenant, at in (("beta", "2025-02-22T00:00:00Z"), ("unknown", "2025-02-01T00:00:00Z"),
                               ("alpha", "2025-03-08T00:00:00Z")):
                denied = self.original.execute(tool, {}, at, tenant)
                self.assertEqual(denied["status"], "denied")
                self.assertEqual((denied["rows"], denied["sql_calls"], denied["snapshot"]), ([], 0, ""))
                self.assertTrue(denied["verified"])
        empty = self.original.execute("filings/current_share", {}, "2025-02-01T03:12:23Z", "alpha")
        self.assertEqual((empty["status"], empty["sql_calls"], empty["rows"]), ("empty", 1, []))
        partial = self.original.execute("filings/asset_changes", {}, "2025-02-01T03:12:23Z", "alpha")
        self.assertEqual(partial["status"], "ok")
        self.assertEqual(len(partial["rows"]), 20)
        self.assertTrue(all(row[-1] is None for row in partial["rows"]))

    def test_publication_lookback_can_expire_without_an_arrival(self):
        tool, params = "filings/publication_batches", {"days": 1}
        before = self.original.execute(tool, params, "2025-02-01T23:59:59Z", "alpha")
        after = self.original.execute(tool, params, "2025-02-02T00:00:00Z", "alpha")
        self.assertEqual(before["visible_reports"], after["visible_reports"])
        self.assertNotEqual(before["snapshot"], after["snapshot"])
        self.assertEqual(before["rows"], [["2025-02-01T00:00:00Z", "annual", 1, 1]])
        self.assertEqual(after["rows"], [])
        # Executing a later request must not contaminate a subsequent historical read.
        again = self.original.execute(tool, params, "2025-02-01T23:59:59Z", "alpha")
        self.assertEqual(before["rows"], again["rows"])
        self.assertEqual(before["snapshot"], again["snapshot"])

    def test_corrupted_comparison_is_not_reported_as_verified(self):
        tool = "filings/latest_report"
        old = self.portable.queries[tool]
        try:
            self.portable.queries[tool] = old + " LIMIT 1"
            result = self.portable.execute(tool, {}, "2025-02-02T04:00:00Z", "alpha")
            self.assertFalse(result["verified"])
            self.assertEqual(result["status"], "unknown")
        finally:
            self.portable.queries[tool] = old

    def test_reject_non_contract_arguments(self):
        at = "2025-02-01T00:00:00Z"
        for name, params, stamp in [
                ("working_capital", {"k": True}, at), ("working_capital", {"report_day": "20240201"}, at),
                ("publication_batches", {"days": 0}, at), ("latest_report", {"tenant": "beta"}, at),
                ("period_coverage", {}, at[:-1]), ("unknown", {}, at)]:
            with self.assertRaises(ValueError):
                self.original.execute("filings/" + name, params, stamp, "alpha")


if __name__ == "__main__":
    unittest.main()
