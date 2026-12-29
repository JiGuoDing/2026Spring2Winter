from copy import deepcopy
import json
import unittest

from unified import generate as g
from unified import replay as r


class OrderedReplay(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cfg=json.loads(g.CONF.read_bytes())
        cls.month=g.frozen(month=True)
        cls.prefix=g.frozen()

    def test_rebuild_prefix(self):
        cal=list(g.calendar(self.cfg))
        users,rows=g.generate(self.cfg,cal)
        self.assertEqual(users,json.loads((g.OUT/"users.json").read_bytes()))
        self.assertEqual(rows,self.month)
        # Mutating later external activity cannot alter the first 48 hours.
        for day in cal[2:]:
            day["wiki"]=day["filings"]=0
        _,changed=g.generate(self.cfg,cal)
        self.assertEqual([x for x in changed if x["at"]<"2025-02-03"],self.prefix)
        self.assertTrue(self.month[len(self.prefix):])

    def test_public_input_does_not_reveal_route(self):
        for row in g.load_lines(g.OUT/"requests.jsonl.gz"):
            self.assertEqual(set(row),{"id","at","session","parent","tenant","user","language","text"})

    def test_invalid_context_and_binding(self):
        follow=next(r for r in self.prefix if r["parent"])
        sample=[next(x for x in self.prefix if x["id"]==follow["parent"]),follow.copy()]
        g.validate(sample,r.CAT)
        sample[1]["user"]="wrong-user"
        self.assertRaises(ValueError,g.validate,sample,r.CAT)
        sample[1]=dict(follow,params={"k":1})
        self.assertRaises(ValueError,g.validate,sample,r.CAT)

    def test_revoked_context(self):
        req=next(x for x in self.month if x["scope"]=="filings" and x["tenant"]=="beta")
        before=dict(req,at="2025-02-21T23:59:59Z")
        after=dict(req,at="2025-02-22T00:00:00Z")
        self.assertIsNotNone(r.contract(before,req["steps"][0]))
        self.assertIsNone(r.contract(after,req["steps"][0]))
        self.assertRaises(ValueError,r.verify_step,after,req["steps"][0],
                          dict(verified=True,status="empty",columns=[],rows=[],sql_calls=1))

    def test_corrupt_rows_and_mixed_snapshots(self):
        req=next(x for x in self.prefix if x["intent"]=="screen_comparison")
        with r.Local() as pair:
            result=r.run_one(pair,req)
        wrong=deepcopy(result["steps"])
        wrong[1]["snapshot"]+="x"
        self.assertRaises(ValueError,r.assemble,req,wrong)
        wrong[0]["rows"][0][0]=True
        self.assertRaises(ValueError,r.verify_step,req,req["steps"][0],wrong[0])
        wrong[0]["bindings"]["k"]=999
        self.assertRaises(ValueError,r.verify_step,req,req["steps"][0],wrong[0])

    def test_one_case_per_business_intent(self):
        cases={x["intent"]:x for x in self.prefix}
        with r.Local() as pair:
            for key,x in cases.items():
                with self.subTest(key=key):
                    result=r.run_one(pair,x)
                    self.assertEqual([s["tool"] for s in result["steps"]],x["steps"])
        self.assertEqual(set(cases),{v for d in ("wiki","filings") for group in
                         self.cfg[d+"_topics"].values() for v in group})
