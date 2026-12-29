"""Run from dataset/history with python -B -m unittest unified.test_wiki.

For a local machine without the staged copy, point UNIFIED_WIKI_ROOT at the
original signed phase2_20261225 directory. No test writes to the source.
"""
from datetime import datetime, timedelta
import hashlib
import json
import os
from pathlib import Path
import unittest
from unittest.mock import patch

from unified.wiki import Backend, DEFAULT_ROOT, HISTORY, PARAMETERS, _bindings, _instant


ROOT = Path(os.getenv("UNIFIED_WIKI_ROOT", DEFAULT_ROOT))
T0 = "2025-02-01T00:00:00Z"


class InputChecks(unittest.TestCase):
    def test_calendar_boundary_and_offset(self):
        self.assertEqual(_instant("2025-02-01T08:00:00+08:00"), _instant(T0))
        for t in ["2025-01-31T23:59:59Z", "2025-02-01T00:00:00", "2025-03-01T00:00:00Z"]:
            with self.assertRaises(ValueError):
                _instant(t)

    def test_bind_only_authorized_arguments(self):
        for p in [dict(width_days=True, k=10), dict(width_days=7, k=0),
                  dict(width_days=14, k=10), dict(width_days=7, k=10, stop="2025-03-01")]:
            with self.assertRaises(ValueError):
                _bindings("growth_top", p, _instant(T0))
        self.assertEqual(_bindings("growth_top", dict(width_days=7, k=10), _instant(T0)),
                         dict(start="2025-01-17", split="2025-01-24", stop="2025-01-31", k=10))


@unittest.skipUnless(ROOT.is_dir(), "supply UNIFIED_WIKI_ROOT for real-data tests")
class VerifiedWikimedia(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.backend = Backend(ROOT)
        cls.addClassCleanup(cls.backend.close)

    def query(self, name, params, at=T0):
        r = self.backend.execute(name, params, at, "beta")
        self.assertTrue(r["verified"], r)
        self.assertEqual(r["status"], "ok" if r["rows"] else "empty")
        self.assertTrue(r["sql_ms"] > 0)
        return r

    def test_both_cases_all_28_days(self):
        # Recompute the full rows, also anchor the first day to the earlier
        # gpu04 audit produced before any workload generation.
        report = json.loads((HISTORY / "results/bizcheck420.json").read_bytes())["report"]
        for j in range(28):
            at = (datetime(2025, 2, 1) + timedelta(days=j)).isoformat() + "Z"
            for case, width in zip(report["cases"], (7, 3), strict=True):
                supplied = dict(case["parameters"], width_days=width)
                for tool, keys in PARAMETERS.items():
                    with self.subTest(day=at, width=width, tool=tool):
                        r = self.query(tool, {k: supplied[k] for k in keys}, at)
                        if not j:
                            encoded = json.dumps(r["rows"], separators=(",", ":")).encode()
                            expected = case["outputs"][tool]
                            self.assertEqual(len(r["rows"]), expected["rows"])
                            self.assertEqual(hashlib.sha256(encoded).hexdigest(), expected["sha256"])

    def test_pre_filter_can_include_an_outside_page(self):
        p = dict(width_days=3, min_edits=1, k=20)
        self.assertEqual(self.query("check_then_rank", p)["rows"], [[57322811, 23, 1]])
        self.assertNotIn(57322811, [r[0] for r in self.query("rank_then_check", p)["rows"]])
        self.assertEqual(self.query("check_then_rank", dict(width_days=7, min_edits=3, k=10))["status"],
                         "empty")

    def test_release_day_rolls_at_utc_boundary(self):
        p = dict(width_days=7, k=10)
        before = self.query("growth_top", p, "2025-02-01T23:59:59Z")
        after = self.query("growth_top", p, "2025-02-02T00:00:00Z")
        self.assertEqual(before["bindings"]["stop"], "2025-01-31")
        self.assertEqual(after["bindings"]["stop"], "2025-02-01")
        self.assertNotEqual(before["rows"], after["rows"])

    def test_new_unknown_does_not_carry_a_stale_value(self):
        def unknown(at):
            return dict(self.query("ref_distribution", dict(threshold=5), at)["rows"])["unknown"]
        self.assertEqual(unknown("2025-02-01T12:30:26Z"), 20)
        self.assertEqual(unknown("2025-02-01T12:30:27Z"), 21)

    def test_effective_at_event_and_reverse_order(self):
        p = dict(width_days=7, k=10, min_edits=3)
        def refs(at):
            result = self.query("rank_then_check", p, at)
            return next(r[3] for r in result["rows"] if r[0] == 57316762)
        self.assertEqual(refs("2025-02-03T14:03:09Z"), 217)
        self.assertEqual(refs("2025-02-03T14:03:08Z"), 219)

    def test_auth_before_dispatch(self):
        for tenant in ("gamma", "unknown"):
            response = self.backend.execute("growth_top", dict(k=10, width_days=7), T0, tenant)
            self.assertEqual(response["status"], "denied")
            self.assertEqual((response["sql_calls"], response["sql_ms"], response["rows"]), (0, 0, []))

    def test_verifier_failure_is_not_accepted(self):
        with patch.object(self.backend, "_reference", return_value=[]):
            r = self.backend.execute("ref_distribution", dict(threshold=5), T0, "alpha")
        self.assertFalse(r["verified"])
        self.assertEqual(r["status"], "unknown")


if __name__ == "__main__":
    unittest.main()
