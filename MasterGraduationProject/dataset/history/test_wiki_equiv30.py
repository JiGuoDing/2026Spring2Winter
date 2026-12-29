"""Regression checks for the Wiki step identities and signed source boundaries."""
from copy import deepcopy
from datetime import datetime
import unittest
from unittest.mock import patch

import wiki_equiv30 as w
from wiki_equiv30_boundaries import Clock, group_key, probes
from wiki_equiv30_linked import key as linked_key


def daily():
    r = dict(tenant="alpha", at="2025-02-01T00:02:14Z", object="screen", params={"width_days":3,"k":10},
             action="independent", scope="wiki")
    s = dict(scope="screen", scope_size=273,
             scope_sha256="dfa7ec6a45ae9a876eb6d81cd64dcdccae4d7a9bff21f939eed217dc53c51dc1",
             snapshot="daily/screen/2025-02-01", input_snapshot="wiki-p325-v2/2025-02-01/revision-events-0",
             tool="growth_top", sql_sha256=w.HASH["growth_top"], as_of="2025-02-01T00:00:00Z",
             bindings=dict(k=10,start="2025-01-25",split="2025-01-28",stop="2025-01-31"))
    return r,s


def arrival():
    r,s = daily()
    r.update(mode="arrival", params={"threshold":16})
    s.update(tool="ref_distribution", bindings={"threshold":16}, as_of=r["at"],
             snapshot="arrival/screen/2025-02-01/0", sql_sha256=w.HASH["ref_distribution"])
    return r,s


class Identity(unittest.TestCase):
    def test_contracts(self):
        self.assertEqual((len(w.ENTRIES),len(w.LIVE),len(w.GRAPH),len(w.PAIRS),len(w.SQL)), (57,23,17,10,67))
        self.assertEqual(w.LIVE, w.GRAPH | {k for k,v in w.ENTRIES.items() if "sources" in v["dependencies"]})

    def test_daily(self):
        r,s = daily()
        later = dict(r, at="2025-02-01T00:24:01Z")
        observed = dict(s, input_snapshot="wiki-p325-v2/2025-02-01/revision-events-1")
        self.assertNotEqual(w.key(r,s,"strict"), w.key(later,observed,"strict"))
        self.assertEqual(w.key(r,s), w.key(later,observed))
        with self.assertRaises(ValueError):
            w.key(dict(r,at="2025-02-02T00:00:00Z"),s)
        with self.assertRaises(ValueError):
            w.key(r,dict(s,bindings=dict(s["bindings"],start="2025-01-24")))
        with self.assertRaises(ValueError):
            w.key(r,dict(s,as_of=r["at"]))

    def test_unscheduled_daily_reuse_preserves_actual_window(self):
        r,s = daily()
        later = dict(r, at="2025-02-02T08:00:00Z", action="scheduled_review")
        self.assertEqual(w.key(r,s),w.key(later,s))
        with patch.dict(w.GRANTS, alpha=("2025-02-02T00:00:00Z","2025-03-01T00:00:00Z")):
            self.assertIsNone(w.key(later,s))

    def test_arrival(self):
        r,s = arrival()
        later = dict(r,at="2025-02-01T00:02:15Z")
        same = dict(s,as_of=later["at"])
        self.assertEqual(w.key(r,s),w.key(later,same))
        self.assertNotEqual(w.key(r,s,"strict"),w.key(later,same,"strict"))
        new = dict(s, input_snapshot="wiki-p325-v2/2025-02-01/revision-events-1",
                   as_of="2025-02-01T00:23:32Z",snapshot="arrival/screen/2025-02-01/1")
        r2 = dict(r,at=new["as_of"])
        self.assertNotEqual(w.key(r,s),w.key(r2,new))
        self.assertEqual(w.key(r,s,"unsafe"),w.key(r2,new,"unsafe"))
        self.assertEqual(group_key(r,s,0),group_key(r2,new,0))
        self.assertNotEqual(group_key(r,s,0),group_key(r2,new,1))
        with self.assertRaises(ValueError):
            w.key(r2,dict(new,input_snapshot=s["input_snapshot"]))

    def test_reject_bad_evidence(self):
        r,s = daily()
        for patch_ in (dict(sql_sha256="0"*64), dict(origin_tenant="beta"), dict(scope="people"),
                       dict(input_snapshot="wiki-other/2025-02-01"), dict(bindings={"k":10}),
                       dict(sql_variant="original"), dict(snapshot="daily/screen/2025-02-02")):
            with self.subTest(patch=patch_), self.assertRaises(ValueError):
                w.key(r,s|patch_)
        with self.assertRaises(NotImplementedError):
            w.key(r,dict(s,tool="new_sql"))

    def test_acl_and_scope(self):
        r,s = daily()
        self.assertIsNone(w.key(dict(r,tenant="gamma"),{}))
        self.assertIsNone(w.key(dict(r,at="2025-03-08T00:00:00Z"),{}))
        self.assertNotEqual(w.key(r,s),w.key(dict(r,tenant="beta"),s))
        self.assertNotEqual(w.key(r,s),w.key(r,dict(s,scope_sha256="a"*64)))
        original = w.key(r,s)
        with patch.dict(w.GRANTS, alpha=("2025-02-01T00:00:00Z","2025-03-01T00:00:00Z")):
            self.assertNotEqual(w.key(r,s),original)

    def test_no_output_leak(self):
        r,s = arrival()
        polluted = dict(s, elapsed_ms=999, rows=[["invented"]], columns=["x"], verified=False, status="denied",
                        reference_sha256="?", group_revision_count=800, source_rows_sha256="?", host="other")
        for mode in ("strict","dependency","unsafe"):
            self.assertEqual(w.key(r,s,mode),w.key(dict(r,user="other",text="rewritten"),polluted,mode))
        self.assertNotEqual(w.key(r,s),w.key(r,dict(s,bindings={"threshold":17})))

    def test_parent_order_and_prior_values_matter(self):
        r,s = daily()
        r.update(at="2025-02-02T10:00:00Z",action="scheduled_review")
        s.pop("input_snapshot")
        s.update(tool=w.ROLL, sql_sha256=w.HASH[w.ROLL], source_snapshot=s["snapshot"],
                 source_tool="growth_top",snapshot="daily/screen/2025-02-02",as_of="2025-02-02T00:00:00Z",
                 bindings=dict(k=10,start="2025-01-26",split="2025-01-29",stop="2025-02-01",
                               page_ids=[22,33],old_deltas=[5,4]))
        for mod in (dict(page_ids=[33,22]),dict(old_deltas=[6,4])):
            other = deepcopy(s)
            other["bindings"].update(mod)
            self.assertNotEqual(w.key(r,s),w.key(r,other))
        with self.assertRaises(ValueError):
            w.key(r,dict(s,bindings=dict(s["bindings"],old_deltas=[5])))

    def test_linked_requires_both_clocks(self):
        r,s = daily()
        r["action"] = "linked_review"
        name = "pages_leader_review"
        s.update(tool=name, source_tool="repeat_leaders", source_snapshot=s["snapshot"],
                 sql_sha256=w.HASH[name], bindings=dict(start="2025-01-25",stop="2025-01-31",page_ids=[45]))
        later = dict(r,at="2025-02-01T00:24:01Z")
        current = dict(s,input_snapshot="wiki-p325-v2/2025-02-01/revision-events-1")
        self.assertNotEqual(linked_key(r,s,"strict"),linked_key(later,current,"strict"))
        self.assertEqual(linked_key(r,s),linked_key(later,current))
        for wrong in (s,dict(current,input_snapshot=None),dict(current,source_snapshot=None),
                      dict(current,source_snapshot="daily/screen/2025-01-31")):
            with self.assertRaises(ValueError):
                linked_key(later,wrong)

    def test_linked_wide_has_no_revision_label(self):
        r,s = daily()
        r.update(action="linked_review",object="cohort")
        name = "pages_edit_followup"
        s.update(scope="cohort", scope_size=50000,
                 scope_sha256="d319ae6d278b2f8bc4b0e82d2d99c4c552ab1109608972d6a6483a8db609599c",
                 snapshot="daily/cohort/2025-02-01", source_snapshot="daily/cohort/2025-02-01",
                 input_snapshot="wiki-cohort-v1/2025-02-01",tool=name,source_tool="rolling/edit_neighbors",
                 sql_sha256=w.HASH[name],
                 bindings=dict(start="2025-01-25",stop="2025-01-31",page_ids=[45],edit_days=["2025-01-28"]))
        self.assertTrue(linked_key(r,s))
        with self.assertRaises(ValueError):
            linked_key(r,dict(s,input_snapshot="wiki-p325-v2/2025-02-01/revision-events-0"))


class Timelines(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.clock = Clock()

    def test_visible_prefix_and_future(self):
        r,s = arrival()
        before = self.clock.bind(r,s)
        with patch.dict(self.clock.times, screen=self.clock.times["screen"]+[datetime(2025,2,28,23,59,59)]):
            self.assertEqual(before, self.clock.bind(r,s))
        bad = dict(s, input_snapshot="wiki-p325-v2/2025-02-01/revision-events-1",
                   snapshot="arrival/screen/2025-02-01/1")
        with self.assertRaises(ValueError):
            self.clock.bind(r,bad)
        with self.assertRaises(ValueError):
            self.clock.bind(r,dict(s,scope_sha256="0"*64))

    def test_actual_business_sql(self):
        data = probes(self.clock)
        self.assertFalse(data["inside_scope"]["adjacent"][0]["same_output"])
        self.assertTrue(data["outside_scope"]["adjacent"][0]["same_output"])
        self.assertEqual([v["same_output"] for v in data["midnight"]["adjacent"]], [False,True])


if __name__ == "__main__":
    unittest.main()
