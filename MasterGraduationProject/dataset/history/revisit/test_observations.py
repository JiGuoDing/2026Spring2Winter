"""Run python -B -m unittest revisit.test_observations from dataset/history."""
from collections import Counter, defaultdict
from copy import deepcopy
import unittest
from unittest.mock import patch

from revisit import observations as obs


class Comparisons(unittest.TestCase):
    def test_metadata_excluded_business_dates_kept(self):
        t = dict(status="ok", derived={"ids": [8]}, at="a", steps=[
            dict(tool="report", columns=["id", "ready"], rows=[[8, "2025-02-02"], [9, None]],
                 status="ok", snapshot="old", bindings={"clock": "a"}, as_of="a")])
        copy = deepcopy(t)
        copy.update(at="b")
        copy["steps"][0].update(snapshot="new", bindings={"clock": "b"}, as_of="b", sql_ms=1)
        self.assertEqual(obs.content(t), obs.content(copy))
        for rows in ([[8, "2025-02-03"], [9, None]], [[8, "2025-02-02"], [9, 0]],
                     [[9, None], [8, "2025-02-02"]]):
            changed = deepcopy(copy)
            changed["steps"][0]["rows"] = rows
            self.assertNotEqual(obs.content(t), obs.content(changed))
        copy["derived"]["ids"].append(9)
        self.assertNotEqual(obs.content(t), obs.content(copy))

    def test_projection_preserves_order_and_measures(self):
        a = dict(columns=["page_id", "before", "after", "delta"], rows=[[5, 1, 4, 3], [2, 3, 2, -1]])
        b = dict(columns=["delta", "page_id", "edits"], rows=[[3, 5, 0], [-1, 2, 1]])
        self.assertEqual(obs.projection("wiki", a), obs.projection("wiki", b))
        b["rows"].reverse()
        self.assertNotEqual(obs.projection("wiki", a), obs.projection("wiki", b))
        b["rows"] = [[4, 5, 0], [-1, 2, 1]]
        self.assertNotEqual(obs.projection("wiki", a), obs.projection("wiki", b))

    def test_denials_not_empty_results(self):
        p = dict(tenant="a", user="x", scope="filings", language="zh", object="all", at="2025-02-21T01:00:00Z",
                 id="first", action="periodic", intent="filings/latest_report", steps=["filings/latest_report"],
                 params={}, mode="filings")
        r = dict(p, at="2025-02-22T01:00:00Z", id="second")
        counts = defaultdict(Counter)
        obs.compare((p, {"status": "empty"}), (r, {"status": "denied"}), counts, {}, defaultdict(set))
        self.assertEqual(counts["all"], {"pairs": 1, "empty_to_denied": 1, "contains_denial": 1})
        with self.assertRaises(ValueError):
            obs.compare((p, {}), (dict(r, object="other"), {}), counts, {}, defaultdict(set))

    def test_reject_unpinned_input(self):
        with patch.object(obs, "MANIFEST", "invalid"):
            with self.assertRaisesRegex(ValueError, "manifest.json"):
                obs.provenance()


class FrozenEvidence(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = obs.build()

    def test_input_and_recorded_output(self):
        self.assertEqual(self.data["requests"], 50101)
        self.assertEqual(self.data, obs.read())

    def test_follow(self):
        f = self.data["follow_current"]["all"]
        self.assertEqual((f["pairs"], f["ok_to_ok"], f["empty_to_empty"], f["contains_denial"]),
                         (2463, 2393, 26, 44))
        self.assertEqual((f["same_snapshot"], f["different_snapshot"], f["cross_utc_day"]), (1696, 723, 6))
        self.assertEqual(f["same_day_daily_to_arrival_different_snapshot"], 717)
        self.assertEqual((f["same_first_tool"], f["same_first_table"], f["same_first_table_ok"]), (1267, 1264, 1250))
        self.assertEqual((f["same_day_same_rank"], f["cross_day_changed_rank"]), (2387, 6))
        e = self.data["examples"]["ranking_across_midnight"]
        self.assertEqual(e["after"]["at"][:10], "2025-02-14")
        self.assertEqual(e["after_rank"][1], ["0001559720", "0001559720-25-000010", 7019000000])
        self.assertEqual(e["before_rank"][1], e["after_rank"][2])

    def test_subscriptions(self):
        s, p = self.data["series"], self.data["periodic"]["all"]
        self.assertEqual((s["users"], s["stable_membership"], s["two_wordings"], s["users_with_change_both_ok"]),
                         (156, 156, 156, 101))
        self.assertEqual((p["pairs"], p["contains_denial"], p["visible"], p["different_snapshot"]), (4212, 126, 4086, 4086))
        self.assertEqual((p["changed"], p["changed_both_ok"], p["unchanged"], p["empty_to_ok"], p["ok_to_empty"]),
                         (1334, 1305, 2752, 18, 11))
        self.assertEqual((p["asset_brief_changed"], p["updated_company_rows"], p["newly_computable_rows"]), (63, 86, 78))
        self.assertEqual((s["accession_updates"], s["newly_computable_updates"]), (13, 11))
        for key, difference in (("unp", 583000000), ("cvs", 3487000000)):
            change, = self.data["examples"][key]["changes"]
            self.assertIsNone(change["before"]["change_usd"])
            self.assertEqual(change["after"]["change_usd"], difference)


if __name__ == "__main__":
    unittest.main()
