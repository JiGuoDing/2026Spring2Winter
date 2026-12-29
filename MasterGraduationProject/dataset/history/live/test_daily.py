"""Real-data regression checks. Run from dataset/history with python -B -m unittest live.test_daily."""
from datetime import timedelta
from hashlib import sha256
import json
import unittest

from live.daily import Backend, CATALOG, ENTRIES, HISTORY, SIZE, TOOLS, _state, _verified
from expanded.wiki import START


class DailyFacts(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.backend = Backend()
        cls.addClassCleanup(cls.backend.close)
        rel = "results/bizmore420.json"
        cls.cases = json.loads(_verified(HISTORY / rel, CATALOG["receipt_sha256"][rel]))["report"]["cases"]

    def call(self, tool, p, at, group="all"):
        result = self.backend.execute(tool, p, at, "beta", group)
        self.assertTrue(result["verified"], (tool, p, at, group))
        self.assertEqual(result["sql_calls"], 1)
        self.assertEqual(result["sql_sha256"], ENTRIES[tool]["sql_sha256"])
        self.assertEqual(result["executed_sql_sha256"] != result["sql_sha256"], tool == SIZE)
        return result

    def test_all_28_days_two_real_parameter_sets(self):
        for j in range(28):
            at = (START + j*timedelta(days=1)).isoformat() + "Z"
            for width, case in zip([7, 3], self.cases, strict=True):
                for tool in sorted(TOOLS):
                    with self.subTest(at=at, width=width, tool=tool):
                        p = {k: case["parameters"][k] for k in ENTRIES[tool]["inputs"] if k not in ("start", "stop")}
                        if tool != SIZE:
                            p["width_days"] = width
                        r = self.call(tool, p, at)
                        if j == 0:
                            expected = case["outputs"][tool.split("/")[-1]]
                            self.assertEqual(len(r["rows"]), expected["rows"])
                            self.assertEqual(r["reference_sha256"], expected["sha256"])
                        if tool == "extended/daily_coverage":
                            self.assertEqual(sum(row[2] for row in r["rows"]), 12596*width*2)
                            self.assertEqual(r["rows"][-1][0], str((START + timedelta(days=j-2)).date()))

    def test_unknown_length_enters_and_leaves_at_the_visible_instant(self):
        def unknown(t):
            r = self.call(SIZE, {"min_bytes": 4096}, f"2025-02-24T{t}Z")
            self.assertEqual(sum(row[1] for row in r["rows"]), 12596)
            self.assertEqual(r["rows"][-1][0], "unknown")
            self.assertEqual(r["rows"][-1][2:], [0, None, None])
            return r["rows"][-1][1]
        old = unknown("16:32:55")
        self.assertEqual(unknown("16:32:56"), old + 1)
        self.assertEqual(unknown("16:44:11"), old)
        self.assertEqual(unknown("16:44:10"), old + 1)

    def test_missing_parent_length_remains_unknown(self):
        r = self.call("extended/byte_changes", {"width_days": 3}, "2025-02-26T12:45:00Z")
        self.assertEqual(next(row for row in r["rows"] if row[0] == 57307464), [57307464, 0, 2, None, None])

    def test_priority_preserves_zero_and_distinguishes_absence(self):
        self.assertEqual(_state(0, 2, 3, 4), "direct_zero")
        self.assertEqual(_state(None, 2, 3, 4), "other_id")
        self.assertEqual(_state(None, 2, None, 4), "other_title")
        self.assertEqual(_state(None, 2, None, None), "missing_id_only")
        self.assertEqual(_state(None, None, None, None), "no_row")

    def test_scope_and_utc_change(self):
        p = {"width_days": 7}
        for group in self.backend.groups:
            r = self.call("extended/daily_coverage", p, "2025-02-22T07:59:59+08:00", group)
            self.assertEqual(r["as_of"], "2025-02-21T00:00:00Z")
            self.assertEqual(sum(row[2] for row in r["rows"]), r["scope_size"]*14)
            changed = self.call("extended/daily_coverage", p, "2025-02-22T08:00:00+08:00", group)
            self.assertEqual(changed["bindings"]["stop"], "2025-02-21")

    def test_no_untrusted_windows_or_unapproved_scopes(self):
        p = dict(width_days=3)
        t = "2025-02-22T07:59:59Z"
        denied = self.backend.execute("extended/edited_missing", p, t, "gamma")
        self.assertEqual((denied["status"], denied["sql_calls"], denied["rows"]), ("denied", 0, []))
        for bad in [dict(p, stop="2025-02-25"), dict(width_days=8), dict(width_days=True)]:
            with self.assertRaises(ValueError):
                self.backend.execute("extended/edited_missing", bad, t, "alpha")
        with self.assertRaises(ValueError):
            self.backend.execute("extended/edited_missing", p, t, "alpha", "unknown_scope")


if __name__ == "__main__":
    unittest.main()
