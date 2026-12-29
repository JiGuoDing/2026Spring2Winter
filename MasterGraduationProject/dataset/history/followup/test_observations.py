"""Run python -B -m unittest followup.test_observations from dataset/history."""
import json
import unittest
from unittest.mock import patch

from followup import observations as obs


class ObservedSubscriptions(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = obs.build()

    def test_json_and_profiles(self):
        self.assertEqual(json.loads(json.dumps(self.data, allow_nan=False)), self.data)
        p = self.data["periodic"]
        self.assertEqual((p["users"], p["reporter"], p["roots"]), (156, 59, 4368))
        self.assertEqual(p["domains"], {"wiki": 92, "filings": 64})
        self.assertEqual(p["interval_seconds"], dict(count=4212, minimum=82924, median=86405,
                                                     maximum=89926, exactly_24h=1))
        self.assertEqual(len(self.data["tasks"]), 15)
        self.assertEqual(sum(r["users"] for r in self.data["tasks"].values()), 156)

    def test_explicit_children_only(self):
        p = self.data["periodic_follow_current"]
        self.assertEqual((p["total"], p["resends"]), (222, 147))
        self.assertEqual(p["sources"], {"growth_top": 143, "filings/working_capital": 79})
        self.assertEqual(p["users_by_source"], {"growth_top": 11, "filings/working_capital": 6})
        self.assertEqual(p["status"], dict(ok=210, empty=7, denied=5))
        self.assertEqual(p["interval_seconds"], dict(count=222, minimum=33, median=247.5,
                                                     maximum=1799, exactly_24h=0))
        self.assertEqual(sum(sum(v.values()) for v in p["by_intent"].values()), 222)

    def test_changes_can_leave_target_empty(self):
        s = self.data["tasks"]["screen_comparison"]
        self.assertEqual((s["visible_pairs"], s["changed"], s["different_members"], s["reordered"]),
                         (324, 324, 312, 12))
        self.assertEqual((s["requests"], s["empty_second_table"], s["empty_new_page_ids"]), (336, 336, 336))
        self.assertEqual(self.data["tasks"]["check_then_rank"]["empty"], 336)
        self.assertEqual(self.data["first_tables_only_below_or_cited"]["follow_current/rank_then_check"], 720)

    def test_unique_transitions_and_missing_values(self):
        p = self.data["tasks"]["filings/asset_brief"]
        self.assertEqual((p["visible_pairs"], p["changed"], p["updated_company_rows"], p["newly_computable_rows"]),
                         (310, 63, 86, 78))
        f = self.data["asset_updates"]
        self.assertEqual((f["distinct"], f["newly_computable"]), (13, 11))
        ibm, mo = f["other"]
        self.assertEqual((ibm["symbol"], ibm["latest_assets"], ibm["prior_assets"]), ("IBM", None, None))
        self.assertEqual((mo["symbol"], mo["prior_held"], mo["prior_assets"]), ("MO", True, None))

    def test_profile_drift_rejected(self):
        with patch.dict(obs.PROFILES, {"unified_feb_v1": "wrong"}):
            with self.assertRaisesRegex(ValueError, "user archive drift"):
                obs.profiles({})


if __name__ == "__main__":
    unittest.main()
