"""Run from dataset/history with python -B -m unittest expanded.test_wiki."""
from collections import Counter
import hashlib
import json
import unittest
from unittest.mock import patch

from expanded.wiki import Backend, ENTRIES, HISTORY, _instant, profile
from expanded.wiki_audit import ROOT, T0, T1, example


class Contract(unittest.TestCase):
    def test_profiles(self):
        self.assertEqual(Counter(map(profile, ENTRIES)), {"opening": 32, "daily": 20, "arrival": 5})
        self.assertEqual(profile("extended/ref_per_size"), "opening")
        self.assertEqual(profile("rolling/attention_by_refs"), "arrival")
        self.assertEqual(profile("extended/leader_edits"), "daily")

    def test_clock(self):
        self.assertEqual(_instant(T0), _instant("2025-02-01T08:00:00+08:00"))
        for at in ("2025-01-31T23:59:59Z", "2025-03-01T00:00:00Z", "2025-02-02"):
            with self.assertRaises(ValueError):
                _instant(at)


@unittest.skipUnless(ROOT.is_dir(), "Supply UNIFIED_WIKI_ROOT to test signed inputs")
class RealData(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db = Backend(ROOT)
        cls.addClassCleanup(cls.db.close)

    def call(self, name, at=T1, scope="all", variant=0):
        response = self.db.execute(name, example(name, variant), at, "alpha", scope)
        self.assertTrue(response["verified"], name)
        self.assertEqual(response["status"], "ok" if response["rows"] else "empty")
        self.assertEqual(response["sql_calls"], 1)
        self.assertEqual(response["scope_size"], len(self.db.groups[scope]))
        self.assertEqual(response["scope_sha256"], hashlib.sha256(json.dumps(
            sorted(self.db.groups[scope]), separators=(",", ":")).encode()).hexdigest())
        json.dumps(response, allow_nan=False)
        return response

    def test_every_script_inside_one_real_cohort(self):
        for tool in ENTRIES:
            with self.subTest(tool=tool):
                self.call(tool, scope="bot", variant=1)

    def test_old_opening_receipts(self):
        report = json.loads((HISTORY / "results/bizcheck420.json").read_bytes())["report"]
        for variant, case in enumerate(report["cases"]):
            for tool in ("growth_top", "long_uncited", "ref_distribution",
                         "rank_then_check", "check_then_rank"):
                result = self.call(tool, T0, variant=variant)
                self.assertEqual(result["reference_sha256"], case["outputs"][tool]["sha256"])

    def test_scope_before_ranking_and_counting(self):
        overall = self.call("growth_top")["rows"]
        for scope, ids in self.db.groups.items():
            rows = self.call("ref_distribution", scope=scope)["rows"]
            self.assertEqual(sum(row[1] for row in rows), len(ids))
            ranked = self.call("growth_top", scope=scope)["rows"]
            self.assertTrue(all(row[0] in ids for row in ranked))
            if scope == "bot":
                self.assertNotEqual(ranked, [row for row in overall if row[0] in ids])

    def test_historical_and_live_views_do_not_leak(self):
        initial = self.call("extended/daily_coverage", T0)
        late = self.call("edit_days", T1)
        fixed = self.call("extended/daily_coverage", T1)
        self.assertEqual(initial["rows"], fixed["rows"])
        self.assertEqual(fixed["as_of"], T0)
        self.assertEqual(fixed["bindings"]["stop"], "2025-01-31")
        self.assertEqual(late["as_of"], "2025-02-28T00:00:00Z")
        self.assertEqual(late["bindings"]["stop"], "2025-02-27")
        self.assertEqual(fixed["snapshot"], late["snapshot"])
        self.assertNotEqual(fixed["snapshot"], initial["snapshot"])

    def test_unknown_and_reverse_replay(self):
        after = self.call("ref_distribution", "2025-02-01T12:30:27Z")
        before = self.call("ref_distribution", "2025-02-01T12:30:26Z")
        self.assertEqual(dict(after["rows"])["unknown"], 21)
        self.assertEqual(dict(before["rows"])["unknown"], 20)

    def test_policy_before_dispatch_and_bad_arguments(self):
        result = self.db.execute("growth_top", {}, T0, "gamma", "nonexistent")
        self.assertEqual((result["status"], result["sql_calls"], result["rows"]), ("denied", 0, []))
        self.assertEqual((result["scope_size"], result["scope_sha256"]), (0, ""))
        for extra in (dict(k=True), dict(width_days=9), dict(stop="2025-02-19"), dict(tenant="beta")):
            with self.assertRaises(ValueError):
                self.db.execute("growth_top", dict(example("growth_top", 0), **extra), T0, "beta")
        with self.assertRaises(ValueError):
            self.db.execute("growth_top", example("growth_top", 1), T0, "beta", "nonexistent")

    def test_disagreement_is_not_silently_accepted(self):
        with patch.object(self.db.reference, "answers", return_value=[]):
            response = self.db.execute("edit_days", dict(width_days=7), T0, "beta")
        self.assertFalse(response["verified"])
        self.assertEqual(response["status"], "unknown")


if __name__ == "__main__":
    unittest.main()
