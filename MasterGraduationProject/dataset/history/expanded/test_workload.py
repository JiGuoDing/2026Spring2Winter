"""Regression checks on the immutable monthly stream and hand-audited boundaries."""
from copy import deepcopy
from datetime import datetime
from hashlib import sha256
import json
import unittest
from expanded.generate import generate,validate,first,frozen,OUT,CONFIG,CAT,scopes,canon,load_lines
from expanded.quality import measure
from expanded.replay import expected,verify,scopes as fingerprints
from expanded.requests import compare

class Workload(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows=frozen()
        cls.initial=first.frozen(month=True)
        cls.objects=json.loads((OUT/"objects.json").read_bytes())
        cls.trace=load_lines(OUT/"dual/trace.jsonl.gz")

    def test_clock_identity_and_plans(self):
        self.assertEqual(len(self.rows),7780)
        self.assertEqual({t for r in self.rows for t in r["steps"]},set(CAT))
        self.assertEqual(len(self.rows),len(self.initial))
        self.assertEqual(len(set(t for values in CONFIG["desks"].values() for t in values)),52)
        self.assertEqual(sum(map(len,CONFIG["desks"].values())),52)
        self.assertEqual({r["object"] for r in self.rows if r["scope"]=="wiki"},set(self.objects["wiki"]))
        self.assertEqual({r["object"] for r in self.rows if r["scope"]=="filings"},set(self.objects["filings"]))

    def test_no_future_child_or_calendar_needed(self):
        through=next(i for i,r in enumerate(self.rows) if r["at"].startswith("2025-02-09"))
        events=json.loads((OUT/"activity.json").read_bytes())
        users=json.loads((first.OUT/"users.json").read_bytes())
        early={k:v for k,v in events.items() if k<"2025-02-09"}
        _,preview=generate(self.initial[:through],users,early)
        self.assertEqual(preview,self.rows[:through])
        orphan_free=[r for r in self.initial[:through] if not r["parent"]]
        _,roots=generate(orphan_free,users,early)
        self.assertEqual(roots,[r for r in preview if not r["parent"]])

    def test_frozen_members(self):
        self.assertEqual(self.objects["wiki"],scopes.roster())
        for domain in ("wiki","filings"):
            groups=self.objects[domain]
            self.assertEqual(len(groups),len(set(tuple(x) for x in groups.values())))
            for members in groups.values():
                self.assertTrue(members and members==sorted(set(members)))
                self.assertTrue(set(members)<=set(groups["all"]))

    def test_scope_and_time_tampering(self):
        r=dict(self.rows[0])
        r["object"]="people" if r["object"]!="people" else "all"
        with self.assertRaises(ValueError):
            validate([r],self.initial[:1])
        a=deepcopy(self.trace[0]["steps"][0])
        a["scope_sha256"]="0"*64
        with self.assertRaises(ValueError):
            verify(self.rows[0],a["tool"],a,fingerprints(),True)
        with self.assertRaises(ValueError):
            validate([dict(self.rows[0],at=self.rows[-1]["at"])],self.initial[:1])

    def test_follow_and_authorization(self):
        seen={}
        denied=0
        for r,t in zip(self.rows,self.trace,strict=True):
            if r["parent"]:
                p=seen[r["parent"]]
                self.assertEqual(p["object"],r["object"])
                self.assertLess(p["at"],r["at"])
            if t["status"]=="denied":
                denied+=1
                self.assertEqual(sum(s["sql_calls"] for s in t["steps"]),0)
                self.assertIsNone(expected(r,r["steps"][0])[1])
            seen[r["id"]]=r
        self.assertEqual(denied,86)

    def test_same_tenant_earlier_independent_only(self):
        k=next(i for i,(r,t) in enumerate(zip(self.rows,self.trace))
               if r["mode"]=="daily" and r["action"]=="independent" and t["status"]=="ok")
        a,b=self.rows[k],self.trace[k]
        other=dict(a,id="next",user="another")
        def count(r):
            panels,_=compare([a,r],[b,dict(b,id="next")])
            return panels["all"].get("whole",0)
        self.assertEqual(count(other),1)
        self.assertEqual(count(dict(other,user=a["user"])),0)
        self.assertEqual(count(dict(other,tenant="unrelated")),0)
        self.assertEqual(count(dict(other,action="resend")),0)
        self.assertEqual(count(dict(other,object="different")),0)
        self.assertEqual(count(dict(other,at="2025-02-28T20:10:00Z")),0)
        bad=deepcopy(b)
        bad["id"]="next"
        bad["steps"][0]["rows"][0][0]=None
        with self.assertRaises(ValueError): measure([a,other],[b,bad])

    def test_coverage_not_success_filter(self):
        q=json.loads((OUT/"dual/summary.json").read_bytes())
        self.assertEqual(set(q["calls_by_script"])-set(q["nonempty"]),{"prefix_roots"})
        self.assertEqual(q["empty"]["prefix_roots"],q["calls_by_script"]["prefix_roots"])
        self.assertEqual(q["requests"],sum(q["status"].values()))
        self.assertEqual(set(q["calls_by_host"]),{"gpu04","gpu05"})
        self.assertEqual(len(q["calls_by_script"]),65)

if __name__=="__main__":
    unittest.main()
