"""Offline checks of projected identities and two-table requests."""
import unittest
from live.quality import measure
from live.generate import params_for,language
from live.replay import assemble

class Workload(unittest.TestCase):
    def setUp(self):
        self.rows=[]
        self.trace=[]

    def add(self,intent,day=1,sec=None,empty=False,**options):
        i=len(self.rows)
        if sec is None: sec=i
        r=dict(id=str(i),tenant="a",user="reader"+str(i),text=str(i),scope="wiki",mode="daily",
               object="all",action="independent",intent=intent,steps=language.BRIEFS.get(intent,[intent]),
               params={"min_days":3,"width_days":7},at=f"2025-02-{day:02}T01:00:{sec:02}Z")
        r.update(options)
        self.rows.append(r)
        self.trace.append(dict(id=str(i),at=r["at"],status="empty" if empty else "ok",steps=[
            dict(tool=tool,snapshot=r["at"],columns=["x"],rows=[] if empty else [[1]],bindings={}) for tool in r["steps"]]))

    def metric(self):
        return measure(self.rows,self.trace)[0]["panels"]["wiki"]

    def test_projection(self):
        self.add("edit_days",params={"width_days":7})
        self.add("editing_brief")
        self.assertEqual(params_for(self.rows[1],"edit_days"),{"width_days":7})
        self.assertEqual(self.metric()["multi_partial"],1)
        self.assertEqual(self.metric()["cross_into_multi_no_whole"],1)

    def test_boundaries(self):
        for change in (dict(user="reader0"),dict(tenant="b"),dict(day=2),dict(sec=0),
                       dict(action="resend"),dict(object="football")):
            self.setUp()
            self.add("edit_days")
            self.add("editing_brief",**change)
            self.assertEqual(self.metric()["any_at_request_level"],0)

    def test_empty(self):
        self.add("edit_days",empty=True)
        self.add("editing_brief",empty=True)
        self.assertEqual(self.metric()["any_at_request_level"],0)

    def test_earlier_tables_and_whole(self):
        self.add("edit_days")
        self.add("repeat_edits")
        self.add("editing_brief")
        self.add("editing_brief")
        c=self.metric()
        self.assertEqual((c["multi_all_separately"],c["same_complete_intent"],c["multi_partial"]),(1,1,0))

    def test_single_after_report(self):
        self.add("editing_brief")
        self.add("edit_days")
        self.assertEqual(self.metric()["single_from_larger"],1)

    def test_change_in_same_snapshot_fails(self):
        self.add("edit_days")
        self.add("editing_brief")
        self.trace[1]["steps"][0]["rows"]=[[2]]
        with self.assertRaises((AssertionError,ValueError,RuntimeError)):
            self.metric()

    def test_new_entrants(self):
        r=dict(intent="traffic_brief",steps=language.BRIEFS["traffic_brief"],params={"k":3})
        steps=[dict(tool=tool,scope_sha256="fixed",snapshot="day",rows=rows) for tool,rows in zip(
            r["steps"],[[[21],[8],[6]],[[6,6,1],[21,4,3],[8,2,4]]],strict=True)]
        self.assertEqual(assemble(r,steps),("ok",{"newly_popular_growth_leaders":[21,6]}))
        steps[1]["snapshot"]="tomorrow"
        with self.assertRaises((AssertionError,ValueError,RuntimeError)):
            assemble(r,steps)
