"""From dataset/history run python -B -m unittest continuation.finance.test_finance."""
from copy import deepcopy
from datetime import datetime, timedelta
import gzip
import json
import unittest

from continuation.finance import Backend, PARENT, TOOL, NEXT, recompute, reference, text
from continuation.finance.__main__ import OUTPUT
from unified.sec import _checked

OPEN = "2025-02-01T00:00:00Z"
END = "2025-02-28T23:59:59Z"
PARAMS = dict(report_day="2023-12-31", k=5)


class Retention(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db = Backend()
        cls.addClassCleanup(cls.db.close)

    def pair(self, at, group="december", tenant="alpha", k=5):
        args = dict(PARAMS, portfolio=group, k=k)
        first = self.db.execute(PARENT, args, at, tenant)
        return first, self.db.execute(TOOL, args, at, tenant, prior=first)

    def test_full_portfolio_not_just_original_companies(self):
        first, latest = self.pair(END)
        self.assertTrue(latest["verified"])
        self.assertEqual([r[1:3] for r in latest["rows"]], [r[:2] for r in first["rows"]])
        self.assertTrue(all(r[6] == 15 for r in latest["rows"]))
        self.assertEqual(latest["rows"][0][5], 2)
        self.assertEqual(latest["rows"][0][7:10], ["0000010456", 2342000000, 11068000000])
        self.assertEqual(latest["rows"][2][-1], "no_visible_filing")
        self.assertTrue(all(r[-1] == "no_visible_filing" and r[6] == 3 and r[7:10] == [None]*3
                            for r in self.pair(OPEN)[1]["rows"]))
        self.assertNotEqual(self.pair(OPEN)[1]["snapshot"], latest["snapshot"])

    def test_scope_empty_denied_and_temporal_boundary(self):
        self.assertEqual(self.pair(OPEN, "off_cycle")[1]["status"], "skipped")
        self.assertEqual(self.pair(END, "pair_abnb_cat")[1]["rows"][0][6], 2)
        self.assertEqual(self.pair("2025-02-21T23:59:59Z", tenant="beta")[1]["status"], "ok")
        denied = self.pair("2025-02-22T00:00:00Z", tenant="beta")[1]
        self.assertEqual((denied["status"], denied["sql_calls"], denied["rows"]), ("denied", 0, []))
        self.assertNotIn("bindings", denied)
        for args in [dict(PARAMS, reports=[]), dict(PARAMS, report_day="2024-12-31"), dict(PARAMS, k=True)]:
            with self.assertRaises(ValueError):
                self.db.execute(TOOL, args, OPEN, "alpha")
        with self.assertRaises(ValueError):
            self.db.execute(TOOL, PARAMS, "2025-03-01T00:00:00Z", "alpha")
        self.assertEqual(set(text(TOOL, "all", PARAMS, END)), {"zh", "en"})

    def test_prior_receipt_is_bound_to_request(self):
        args = dict(PARAMS, portfolio="all")
        original = self.db.execute(PARENT, args, END, "alpha")
        changed = deepcopy(original)
        changed["rows"].reverse()
        for p, at, tenant, receipt in [(args, END, "alpha", changed), (args, OPEN, "alpha", original),
                                      (dict(args, portfolio="december"), END, "alpha", original),
                                      (args, END, "gamma", original), (args, END, "alpha", None)]:
            with self.assertRaises(ValueError):
                self.db.execute(TOOL, p, at, tenant, prior=receipt)

    def test_reference_tied_cutoff_incomplete_and_pending(self):
        now = datetime(2025, 2, 5)
        docs = [("new"+x, x, x, NEXT, now) for x in "ABCD"]
        docs.append(("newE", "E", "E", NEXT, now + timedelta(seconds=1)))
        facts = {("new"+x, t): v for x in "ABC" for t, v in zip(reference.TAGS[2:], (8, 9), strict=True)}
        keys = [[x, "old"+x] for x in "BACDE"]
        rows = recompute(keys, 1, now, docs, {"newC":[now]}, facts)
        self.assertEqual([r[-1] for r in rows],
                         ["below_cut", "retained", "pending_correction", "missing_balance", "no_visible_filing"])
        self.assertEqual(rows[0][7:10], ("A", -1, 0))
        self.assertTrue(all(r[4] is None and r[5] is None and r[9] is None for r in rows[2:]))

    def test_signed_observations(self):
        report = json.loads((OUTPUT/"summary.json").read_bytes())
        data = _checked(OUTPUT/"checks.jsonl.gz", report["files"]["checks.jsonl.gz"])
        checks = [json.loads(line) for line in gzip.decompress(data).splitlines()]
        self.assertEqual(reference.signature(checks), report["output_sha256"])
        self.assertEqual(len(checks), 1137)
        self.assertEqual(len(set(x["id"] for x in checks)), len(checks))
        self.assertEqual(sum(len(x["rows"]) for x in checks), report["returned_rows"])
        self.assertGreater(report["outcomes"]["below_cut"], 0)
        self.assertGreater(report["outcomes"]["no_visible_filing"], 0)


if __name__ == "__main__":
    unittest.main()
