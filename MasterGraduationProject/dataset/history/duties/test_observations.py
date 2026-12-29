"""Run python -B -m unittest duties.test_observations from dataset/history."""
from copy import deepcopy
import json
import unittest

from duties import observations as obs


class Evidence(unittest.TestCase):
    def test_position_free_and_multitable(self):
        first = dict(tool="rows", columns=["cik", "n"], rows=[["a", 1], ["a", None], ["b", 2]])
        second = dict(tool="detail", columns=["cik", "n"], rows=[["a", 1]])
        before = dict(status="ok", steps=[first, second])
        after = deepcopy(before)
        after["steps"][0]["rows"].reverse()
        left = obs.by_object(before, "cik")
        self.assertEqual(len(left), 2)
        self.assertEqual(left, obs.by_object(after, "cik"))
        after["steps"][1]["rows"][0][1] = 2
        self.assertEqual(obs.differences(left, obs.by_object(after, "cik"))["affected"], 1)
        with self.assertRaises(ValueError):
            obs.by_object(dict(before, status="denied"), "cik")

    def test_transitions(self):
        self.assertEqual(obs.differences({1: "a", 2: "b", 4: "z"}, {2: "c", 3: "x", 4: "z"}),
                         dict(entered=1, exited=1, retained=2, retained_changed=1, affected=3))


class Subscriptions(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.d = obs.build()

    def test_consistency(self):
        self.assertEqual(self.d, json.loads(json.dumps(self.d, allow_nan=False)))
        self.assertEqual(self.d, obs.read())
        self.assertEqual(self.d["requests"], 50101)
        self.assertEqual(len(self.d["tasks"]), 15)
        for key in ("roots", "users", "none", "resend", "follow_current", "id_pairs", "multi_entered"):
            self.assertEqual(self.d["overall"]["counts"][key],
                             sum(o["counts"].get(key, 0) for o in self.d["tasks"].values()))
        for i, task in self.d["tasks"].items():
            c = task["counts"]
            self.assertEqual(c["roots"], sum(c.get(a, 0) for a in ("none", "resend", "follow_current")))
            self.assertEqual(c["no_explicit"], c.get("none", 0) + c.get("resend", 0))
            self.assertEqual(c["roots"], sum(sum(v.values()) for v in task["child_by_pair"].values()))
            self.assertEqual(c["roots"], sum(sum(v.values()) for v in task["next_by_child"].values()))
            if i in obs.GROUPED:
                self.assertNotIn("id_roots", c)
            frequency = task["users_by_changed_days"]
            self.assertEqual(sum(frequency.values()), c["users"])
            self.assertEqual(sum(int(k)*n for k, n in frequency.items()),
                             sum(task["child_by_pair"].get("changed", {}).values()))

    def test_no_child_does_not_rule_out_other_requests(self):
        o = self.d["overall"]
        c = o["counts"]
        self.assertEqual((c["roots"], c["none"], c["resend"], c["follow_current"]), (4368, 3999, 147, 222))
        self.assertEqual((c["none_later_any"], c["none_later_same_roster"], c["none_later_same_task"]),
                         (2360, 1155, 120))
        self.assertEqual(o["child_by_pair"]["changed"], dict(none=1151, follow_current=149, resend=34))
        self.assertEqual((o["users_by_changed_days"]["0"], o["users_by_changed_days"]["27"]), (55, 36))
        self.assertEqual((c["id_pairs"], c["multi_affected"], c["multi_entered"]), (3162, 1060, 794))
        self.assertEqual(o["multi_entered_child"], dict(none=677, follow_current=94, resend=23))

    def test_followed_ranks_and_next_day_censoring(self):
        wiki = self.d["tasks"]["growth_top"]
        finance = self.d["tasks"]["filings/working_capital"]
        self.assertEqual(wiki["next_by_child"]["follow_current"], dict(changed=138, end=5))
        self.assertEqual(finance["next_by_child"]["follow_current"],
                         dict(unchanged=57, changed=12, blocked=7, end=3))
        for task, expected in ((wiki, (138, 116, 1962, 1393)), (finance, (62, 3, 386, 382))):
            f = task["next_after_follow_current"]
            self.assertEqual((f["nonempty_with_authorized_next"], f["some_original_ids_lost"],
                              f["original_ids"], f["retained_ids"]), expected)
        for i, v in self.d["first_exit_after_follow"].items():
            self.assertEqual(sorted(set(v["original_ids"]) - set(v["next_ids"])), v["exited_ids"])
            self.assertEqual(len(v["exited_ids"]), 4 if i == "growth_top" else 1)

    def test_filing_event_multiplicity(self):
        brief, both = self.d["asset_brief"], self.d["annual_lists"]
        for obj in (brief, both):
            self.assertEqual((obj["distinct"], obj["days_with_updates"], obj["cross_tenant_transitions"]),
                             (13, 9, 13))
            self.assertEqual(sum(obj["roots_by_updates"].values()), obj["roots"])
            self.assertEqual(sum(int(n)*u for n, u in obj["roots_by_updates"].items()), obj["observations"])
            self.assertEqual(sum(r["users"] for r in obj["transitions"]), obj["observations"])
        self.assertEqual(brief["roots_by_updates"], {"1": 43, "2": 17, "3": 3})
        self.assertEqual(both["roots_by_updates"], {"1": 66, "2": 26, "3": 4})
        self.assertEqual((both["observations"], both["users"], both["multi_update_roots"]), (130, 13, 30))
        self.assertEqual(both["child"], {"none": 95, "resend": 1})


if __name__ == "__main__":
    unittest.main()
