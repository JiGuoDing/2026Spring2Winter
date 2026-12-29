"""Small synthetic controls for the planner and business-subject coverage counts."""
from copy import deepcopy
from datetime import datetime
from unittest import TestCase

from linked30 import plan
from linked30.audit import exposure


def pair(key,at="2025-02-07T06:30:00Z",tenant="alpha",action="independent",rows=None):
    goal = "filings/publication_batches"
    r = dict(id=key,user=tenant+"-001",tenant=tenant,scope="filings",object="all",topic="coverage",
             steps=[goal],intent=goal,at=at,mode="filings",language="zh",params={"days":1},
             action=action,parent=None)
    if rows is None:
        rows = [["2025-02-07T00:00:00Z","annual",2,2]]
    s = dict(verified=True,tool=goal,status="ok" if rows else "empty",reference_sha256="prior",
             sql_calls=1,rows=rows)
    return r,dict(id=key,at=at,steps=[s],status=s["status"])


class Logic(TestCase):
    def setUp(self):
        self.roles = {"alpha-001":"coverage", "beta-001":"coverage"}

    def test_clock_and_no_forced_repetition(self):
        records = [pair("a"),pair("b"),pair("c","2025-02-07T07:00:01Z",tenant="beta")]
        req,cases = plan.plan(records,self.roles)
        self.assertEqual([r["at"][:13] for r in req], ["2025-02-07T08", "2025-02-08T08"])
        self.assertEqual(cases[1]["state"],"already_observed")
        self.assertNotIn("case_source",req[0])
        self.assertEqual(req[0]["source_request"],"a")
        self.assertEqual(req[0]["params"],{"days":1})
        self.assertEqual(plan.plan(records,self.roles),(req,cases))

    def test_coalescing_and_stopping(self):
        newer = pair("b",rows=[["2025-02-07T00:00:00Z","amendment",1,1]])
        last = pair("c","2025-02-28T23:30:00Z",rows=[["2025-02-28T00:00:00Z","annual",1,1]])
        req,cases = plan.plan([pair("a"),newer,last], self.roles)
        self.assertEqual(len(req),1)
        self.assertEqual([r["state"] for r in cases],["issued","combined","pending_at_end"])

    def test_empty_and_denied_sources(self):
        rejected = pair("a",rows=[])
        rejected[1].update(status="denied")
        rejected[1]["steps"][0].update(status="denied",sql_calls=0)
        req,cases = plan.plan([rejected,pair("b",rows=[]),pair("c",action="resend")],self.roles)
        self.assertFalse(req)
        self.assertEqual([c["state"] for c in cases],["denied_source","empty_source","prior_followup_or_resend"])

    def test_mandate_and_interest(self):
        req,cases = plan.plan([pair("a"),pair("b",action="periodic")],{"alpha-001":"liquidity"})
        self.assertEqual([c["state"] for c in cases],["other_desk","issued"])
        self.assertEqual(len(req),1)
        self.assertEqual(plan.issues("filings/current_share",{"rows":[["x","new","old",10,50]]}),
                         plan.issues("filings/current_share",{"rows":[["x","new","old",-10,50]]}))
        self.assertEqual(plan.issues("filings/question_versions",{"rows":[["x","a",False,True,4]]}),[])
        self.assertEqual(plan.issues("filings/period_coverage",{"rows":[["x",2,0,2,2,2]]}),[])

    def test_later_loss_of_permission_does_not_cancel_incoming_question(self):
        r,t = pair("m","2025-02-21T17:31:00Z",tenant="beta")
        q,_ = plan.plan([(r,t)],self.roles)
        self.assertEqual(q[0]["at"][:10],"2025-02-22")
        self.assertNotIn("2025-02-07",q[0]["text"])

    def test_reedit_waits_for_publication(self):
        r,_ = pair("c")
        r["intent"] = "rolling/edit_neighbors"
        observation = dict(bindings={"stop":"2025-02-06"},rows=[[8,"2025-02-03"],[9,"2025-02-05"]])
        fresh = plan.issues(r["intent"],observation)
        self.assertEqual(fresh,[(9,"2025-02-05")])
        self.assertEqual(plan.inbox(r,fresh).date().isoformat(),"2025-02-09")

    def test_earlier_schedule_invariant_to_future(self):
        initial = [pair("a")]
        extended = deepcopy(initial)+[pair("b","2025-02-12T08:00:00Z",
                                       rows=[["2025-02-12T00:00:00Z","annual",3,3]])]
        self.assertEqual(plan.plan(initial,self.roles)[0],plan.plan(extended,self.roles)[0][:1])
        with self.assertRaises(ValueError):
            plan.plan(list(reversed(extended)),self.roles)

    def test_new_scope_list_may_exclude_trigger(self):
        from collections import Counter
        outcomes = Counter()
        exposure(outcomes,"rolling/edit_neighbors",[(3,"2025-02-03")],
                 {"status":"ok","steps":[{"rows":[[3,"2025-02-04"]]},{}]})
        self.assertEqual(outcomes["different_list_only"],1)
        self.assertEqual(outcomes["some_original_detailed"],0)
