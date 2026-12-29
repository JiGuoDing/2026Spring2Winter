"""Integration tests over real page histories and filing facts."""
import unittest
from unittest.mock import patch

from affinity.test_workflows import ARGS
from relations import workflows as w

BEGIN = "2025-02-01T00:00:00Z"
END = "2025-02-28T23:59:59Z"
CITE = w.pages.FOLLOW[w.pages.CITATION]
PEAK = w.pages.FOLLOW[w.pages.PEAK]
FLOW,ASSET = w.reports.TOOLS


class Integration(unittest.TestCase):
    def test_unchanged_existing_plans(self):
        self.assertEqual(len(w.PATHS),13)
        for child,params in ARGS.items():
            with self.subTest(child=child):
                self.assertEqual(w.prepare(child,"all",params,END,"alpha"),
                                 w.prior.prepare(child,"all",params,END,"alpha"))

    def test_language_has_no_effect_on_plan(self):
        for child,params in {**ARGS,CITE:{"width_days":3},PEAK:{"width_days":7},FLOW:{},ASSET:{}}.items():
            args = child,"all",params,END,"alpha"
            zh,a = w.request(*args,"zh")
            en,b = w.request(*args,"en")
            self.assertEqual(a,b)
            self.assertNotEqual(zh["text"],en["text"])
            self.assertEqual(set(zh),{"tenant","at","language","text"})
            self.assertEqual(a["steps"],list(w.PATHS[child]))
            self.assertEqual(a["params"],params)
            self.assertIsNot(a["params"],params)

    def test_authorization_and_no_answer_inputs(self):
        with patch.object(w.pages,"Inputs") as inp,patch.object(w.reports,"Backend") as db:
            for child,scope,params in [(CITE,"cohort",{"width_days":3}),(PEAK,"all",{"width_days":True}),
                                       (CITE,"all",{"width_days":7,"moments":[]}),
                                       (FLOW,"all",{"reports":[]}), (ASSET,"all",{"pairs":[]}),
                                       (FLOW,"unregistered",{}), (None,"all",{})]:
                with self.subTest(child=child,params=params),self.assertRaises(ValueError):
                    w.execute(child,scope,params,END,"alpha")
            with self.assertRaises(PermissionError):
                w.execute(ASSET,"all",{},END,"beta")
            with self.assertRaises(PermissionError):
                w.execute(CITE,"all",{"width_days":7},BEGIN,"gamma")
            with self.assertRaises(ValueError):
                w.request(FLOW,"all",{},END,"alpha","unknown")
            inp.assert_not_called()
            db.assert_not_called()

    def test_original_citation_contexts(self):
        for scope,width,at,status in [
            ("bot",3,"2025-02-01T07:21:16Z","no_selected_keys"),
            ("screen",7,"2025-02-01T09:27:33Z","verified"),
            ("villages",3,"2025-02-25T14:18:24Z","empty_parent_skipped")]:
            with self.subTest(scope=scope):
                r = w.execute(CITE,scope,{"width_days":width},at,"alpha")
                self.assertEqual(r["status"],status)
                self.assertEqual(r["sql_calls"],1+int(status=="verified"))
                self.assertEqual(bool(r["first"]),status!="empty_parent_skipped")
                self.assertEqual(len(r["second"]),sum(t is not None for row in r["first"] for t in row[1:3]))

    def test_peak_counts(self):
        r = w.execute(PEAK,"screen",{"width_days":3},BEGIN,"alpha")
        self.assertTrue(r["second"])
        for row in r["second"]:
            _,p,peak,edited,n,k,num,den = row
            self.assertEqual(peak+n,6)
            self.assertEqual((num,den),(edited*n-k*peak,peak*n) if n else (None,None))

    def test_reports_and_empty_selection(self):
        r = w.execute(ASSET,"all",{},BEGIN,"alpha")
        self.assertTrue(r["first"])
        self.assertEqual((r["sql_calls"],r["second"]),(1,[]))
        for child in (ASSET,FLOW):
            r = w.execute(child,"all",{},END,"alpha")
            self.assertEqual(r["sql_calls"],2)
            self.assertTrue(r["second"])
            self.assertEqual(len(r["second"]),len(w.reports._keys(child,r["first"])))


if __name__=="__main__":
    unittest.main()
