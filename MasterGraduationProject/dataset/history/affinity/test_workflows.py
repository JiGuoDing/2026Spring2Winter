"""Read-only regression checks. Run python -B -m unittest affinity.test_workflows."""
import unittest
from unittest.mock import patch

from affinity import workflows as w
from continuity import workflows as original


WHEN = "2025-02-28T23:59:59Z"
OPEN = "2025-02-01T00:00:00Z"
ARGS = {
    "pages_leader_review":{"width_days":7,"k":10,"min_days":2},
    "pages_cluster_neighbors":{"width_days":7,"k":20},
    "pages_edit_followup":{"width_days":7},
    "pages_gap_evidence":{"width_days":7,"k":10,"min_days":2},
    "filings/notice_items":{"days":7},
    "filings/questions_to_review":{},
    "filings/coverage_exceptions":{},
    "filings/ranked_cover":{"k":5,"report_day":"2024-12-31"},
    "filings/share_alignment":{},
}


class Routes(unittest.TestCase):
    def test_legacy_plans_and_live_execution(self):
        self.assertEqual(set(w.PATHS),set(ARGS))
        self.assertEqual(len(original.PATHS),5)
        for name,args in ARGS.items():
            with self.subTest(name=name):
                before = dict(args)
                plan = w.prepare(name,"all",args,WHEN,"alpha")
                if name in original.PATHS:
                    self.assertEqual(plan,original.prepare(name,"all",args,WHEN,"alpha"))
                result = w.execute(name,"all",args,WHEN,"alpha")
                self.assertEqual({key:result[key] for key in plan},plan)
                self.assertEqual(set(plan["text"]),{"zh","en"})
                self.assertEqual(result["sql_calls"],2)
                self.assertTrue(result["first"] and result["second"] and result["snapshot"])
                self.assertEqual(before,args)

    def test_missing_input_has_no_second_query(self):
        # Reproduce the window of an existing empty v5 parent, then a
        # real report group with no 2024 year-end result at the opening.
        page = w.execute("pages_edit_followup","villages",{"width_days":3},
                         "2025-02-02T14:59:49Z","beta")
        rank = w.execute(w.reports.RANK,"company_abnb",ARGS[w.reports.RANK],OPEN,"alpha")
        self.assertEqual(page["status"],"empty_parent_skipped")
        self.assertEqual(rank["status"],"skipped")
        for outcome in (page,rank):
            self.assertEqual((outcome["first"],outcome["second"],outcome["sql_calls"]),([],[],1))

    def test_policy_before_opening_evidence(self):
        with patch.object(w.reports,"Backend") as backend:
            with self.assertRaises(PermissionError):
                w.execute(w.reports.RANK,"all",ARGS[w.reports.RANK],"2025-02-22T00:00:00Z","beta")
            backend.assert_not_called()
        w.prepare(w.reports.SHARE,"all",{},"2025-02-21T23:59:59Z","beta")
        with self.assertRaises(PermissionError):
            w.execute("pages_gap_evidence","all",ARGS["pages_gap_evidence"],OPEN,"gamma")

    def test_untrusted_or_unsupported_inputs(self):
        bad = [
            ("pages_cluster_neighbors","all",{"k":True,"width_days":3}),
            ("pages_gap_evidence","cohort",ARGS["pages_gap_evidence"]),
            ("pages_gap_evidence","all",dict(ARGS["pages_gap_evidence"],min_days=3)),
            ("pages_edit_followup","all",dict(width_days=3,page_ids=[7])),
            ("pages_edit_followup","unregistered",dict(width_days=3)),
            ("pages_leader_review","all",dict(ARGS["pages_leader_review"],width_days=14)),
            (w.reports.RANK,"all",dict(k=5,report_day="2022-12-31")),
            (w.reports.RANK,"all",dict(k=1,report_day="2024-12-31")),
            (w.reports.RANK,"all",dict(k=5)),
            (w.reports.SHARE,"all",dict(pairs=[])),
            (w.reports.SHARE,"other",{}),
            ("filings/notice_items","all",dict(days=True)),
            ("filings/questions_to_review","all",dict(prior={})),
            ("filings/coverage_exceptions","all",dict(portfolio="company_abnb")),
        ]
        for name,scope,params in bad:
            with self.subTest(name=name,scope=scope,params=params), self.assertRaises(ValueError):
                w.prepare(name,scope,params,WHEN,"alpha")
        for at in ("2025-02-01T12:00:00","2025-03-01T00:00:00Z"):
            with self.assertRaises(ValueError):
                w.prepare("pages_edit_followup","all",dict(width_days=3),at,"alpha")

    def test_changed_parent_is_rejected_by_financial_backend(self):
        run = w.reports.Backend.execute
        def forged(engine,tool,*args,**kwargs):
            answer = run(engine,tool,*args,**kwargs)
            if tool == w.reports.PARENTS[w.reports.SHARE]:
                answer["rows"] = answer["rows"][::-1]
            return answer
        with patch.object(w.reports.Backend,"execute",forged), self.assertRaises(ValueError):
            w.execute(w.reports.SHARE,"all",{},WHEN,"alpha")

    def test_changed_detail_snapshot_is_rejected_by_dispatcher(self):
        run = w.earlier_reports.Backend.execute
        def changed(engine,tool,*args,**kwargs):
            answer = run(engine,tool,*args,**kwargs)
            if tool == w.earlier_reports.NOTICES:
                answer["snapshot"] = "different_snapshot"
            return answer
        with patch.object(w.earlier_reports.Backend,"execute",changed), self.assertRaises(ValueError):
            w.execute(w.earlier_reports.NOTICES,"all",dict(days=7),WHEN,"alpha")


if __name__ == "__main__":
    unittest.main()
