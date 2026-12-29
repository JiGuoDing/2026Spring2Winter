"""Offline assertions over released data. Never dispatch SQL or create requests."""
import unittest
from chain import execute,generate as g,quality

class Release(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows=g.frozen()
        cls.answers=g.load_lines(g.OUT/"dual/trace.jsonl.gz")
        cls.chains=[(r,a) for r,a in zip(cls.rows,cls.answers,strict=True) if r["intent"] in g.BRANCHES]

    def test_payload_does_not_contain_rank(self):
        for r,_ in self.chains:
            jobs=execute.build_steps(r)
            self.assertEqual(len(jobs),1)
            source,p=jobs[0]
            self.assertEqual([source,p.pop("_after_ranking")],r["steps"])
            self.assertEqual(set(p), {"k","width_days" if r["scope"]=="wiki" else "report_day"})

    def test_ordered_objects(self):
        short=set()
        for r,a in self.chains:
            root=a["steps"][0]
            if a["status"]!="ok":
                self.assertEqual(len(a["steps"]),1)
                if a["status"]=="denied": self.assertEqual(root["sql_calls"],0)
                continue
            second=a["steps"][1]
            self.assertEqual(root["snapshot"],second["snapshot"])
            if r["params"]["k"]>len(root["rows"]): short.add(r["scope"])
            if r["scope"]=="wiki":
                self.assertEqual(second["bindings"]["page_ids"],[x[0] for x in root["rows"]])
            else:
                self.assertEqual(second["bindings"]["reports"],[x[:2] for x in root["rows"]])
        self.assertEqual(short,{"wiki","filings"})

    def test_examples_and_denominators(self):
        report,examples=quality.measure(self.rows,self.answers)
        mapping={r["id"]:r for r in self.rows}
        for x in examples:
            later=mapping[x["id"]]
            for s in x["steps"]:
                prev=mapping[s["prior"]]
                self.assertEqual(later["tenant"],prev["tenant"])
                self.assertNotEqual(later["user"],prev["user"])
                self.assertLess(prev["at"],later["at"])
                self.assertEqual(prev["action"],"independent")
                self.assertEqual(later["action"],"independent")
        chain=report["panels"]["chain"]
        self.assertEqual(chain["requests"],len(self.chains))
        self.assertLessEqual(chain["other_intent_rank_no_whole"],chain["nonempty_independent"])
        self.assertEqual(chain["other_intent_rank_no_whole"],chain["from_another_chain"]+chain["from_standard_task"])

    def test_one_stream(self):
        self.assertTrue(set(g.BRANCHES)<={r["intent"] for r in self.rows})
        users=g.data(g.OUT/"users.json")
        original=set(users["inherited"])
        self.assertFalse(original & set(users["additional"]["roles"]))
        self.assertEqual([r for r in self.rows if r["user"] in original],g.live.frozen())
