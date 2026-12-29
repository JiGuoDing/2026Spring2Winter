"""Regression cases for the five frozen SQL projections and the February receipts."""
import json
from pathlib import Path
import unittest
from version_rules import invalidations

def receipt(name):
    path = Path(__file__).resolve().parents[1] / "results" / (name + ".json")
    return json.loads(path.read_text(encoding="utf-8"))

class VersionRules(unittest.TestCase):
    def decisions(self, old, new, listed=True, complete=True, edits=3):
        p = dict(min_bytes=4096, min_edits=3, threshold=5)
        return invalidations(7, old, new, p, {7} if listed else set(),
                             {7} if complete else set(), {7: edits})

    def test_exact_count_is_visible(self):
        d = self.decisions((1, 9000, 219), (2, 9000, 217))
        self.assertEqual([k for k in d if d[k]], ["rank_then_check"])

    def test_possible_new_entrant(self):
        change = ((1, 50, 1), (2, 55, 0))
        d = self.decisions(*change, listed=False)
        self.assertTrue(d["check_then_rank"])
        self.assertFalse(d["rank_then_check"])
        self.assertFalse(self.decisions(*change, complete=False)["check_then_rank"])
        self.assertFalse(self.decisions(*change, edits=2)["check_then_rank"])

    def test_revision_and_threshold_crossings(self):
        self.assertTrue(self.decisions((1,4096,0), (2,4096,0))["long_uncited"])
        self.assertTrue(self.decisions((1,4096,0), (2,4095,0))["long_uncited"])
        self.assertTrue(self.decisions((1,12,4), (2,12,5))["ref_distribution"])

    def test_unknown_is_not_zero(self):
        for a, b in [(0,None), (None,0), (None,None)]:
            d = self.decisions((1,10,a), (2,10,b))
            self.assertFalse(d.pop("growth_top"))
            self.assertTrue(all(d.values()))

class Receipts(unittest.TestCase):
    def test_calendar(self):
        c = receipt("calendar_days")
        self.assertEqual((len(c["days"]), c["verified"], c["missing"]), (97,97,[]))
        dates = receipt("febdays540")["report"]["dates"]
        self.assertEqual(len({d[0] for d in dates}), 41)
        for day, ready, *_ in dates:
            self.assertEqual(c["days"][day]["ready"], ready)

    def test_replay_against_independent_audit(self):
        v = receipt("febversions540")["report"]
        r = receipt("febreplay540")["report"]
        a = receipt("febaudit540")["report"]
        self.assertEqual(sum(v["masks"].values()), v["comparable"])
        self.assertEqual(sum(v["states"].values()), v["events"])
        self.assertEqual(sum(x[2] for x in v["pairs"]), v["events"])
        self.assertEqual(len({tuple(x[:2]) for x in a["events"]}), 10)
        self.assertEqual(r["checks"], 10*v["events"])
        self.assertEqual(r["full_runs"], r["checks"]+280)
        for i, tag, n, boundary, changed, refresh, missed, *_ in a["events"]:
            s = r["summary"][i][tag]
            self.assertEqual((n, boundary, changed, refresh, missed),
                (v["events"], s["window_changes"], s["changed"], s["invalidated"], 0))
        self.assertFalse(r["draw_allowed"])

    def test_next_ranges(self):
        route = receipt("route_coverage540")
        self.assertEqual((route["reserved_through"],route["first"],route["last"]), (612,613,756))
        self.assertEqual(len({x["file"] for x in route["selected"]}), 144)
        for k, total in route["totals"].items():
            self.assertEqual(sum(x[k] for x in route["selected"]), total)
        self.assertFalse(route["draw_allowed"])

if __name__ == "__main__":
    unittest.main()
