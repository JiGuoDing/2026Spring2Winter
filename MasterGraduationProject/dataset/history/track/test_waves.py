"""Invariants for constructed monthly cohorts and local receipt validation."""
from datetime import date,datetime
from copy import deepcopy
from collections import Counter
import gzip
import json
import unittest
from track import waves as w

class Plan(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.batches=[w.plan(n) for n in (11,12)]

    def test_whole_month(self):
        for (g,rows),size in zip(self.batches,(3890,3780),strict=True):
            self.assertEqual(len(rows),size)
            self.assertEqual(len(g['users']),60)
            self.assertEqual(len({r['at'][:10] for r in rows}),28)
            self.assertEqual(rows,sorted(rows,key=lambda r:(r['at'],r['id'])))

    def test_disjoint_batches(self):
        rows=[r for _,batch in self.batches for r in batch]
        self.assertEqual(len(set(r['id'] for r in rows)),len(rows))
        self.assertEqual(len(set(r['user'] for r in rows)),120)
        with self.assertRaises(ValueError): w.plan(10)

    def test_prior_members_untouched(self):
        with gzip.open(w.g.OUT/'requests.jsonl.gz','rb') as f:
            prior={r['user'] for r in map(json.loads,f)}
        self.assertEqual(len(prior),780)
        for group,rows in self.batches:
            members={r['user'] for r in group['users']}
            self.assertEqual(Counter(r['tenant'] for r in group['users']),dict(alpha=30,beta=20,gamma=10))
            self.assertTrue(prior.isdisjoint(members))
            prior.update(members)
            seen={}
            for r in rows:
                if r['parent']:
                    parent=seen[r['parent']]
                    self.assertLess(parent['at'],r['at'])
                    for k in ('tenant','user','scope','object','session','language'):
                        self.assertEqual(parent[k],r[k])
                self.assertNotIn(r['id'],seen)
                seen[r['id']]=r
        self.assertEqual(len(prior),900)

    def test_same_month_seeds(self):
        for n,batch in zip(w.WAVES,self.batches,strict=True):
            self.assertEqual(w.plan(n),batch)

    def test_nonempty_dependency(self):
        request=next(r for _,batch in self.batches for r in batch if r['scope']=='filings'
                     and r['intent'] in w.g.BRANCHES and w.replay.expected(r,r['steps'][0])[1] is not None)
        class Engine:
            def __init__(self):self.bindings=[]
            def execute(self,tool,args,at,tenant):
                self.bindings.append(args)
                return dict(verified=True,status='ok',rows=[['c2','a2',9],['c1','a1',7]],snapshot='current')
        engine=Engine()
        output=w.run_one(request,engine)
        self.assertEqual(len(output['steps']),2)
        self.assertEqual(engine.bindings[1],dict(portfolio=request['object'],reports=[['c2','a2'],['c1','a1']]))
        self.assertNotIn('reports',engine.bindings[0])

    def test_wire(self):
        self.assertEqual(w.wire(datetime(2025,2,4)),'2025-02-04T00:00:00Z')
        self.assertEqual(w.wire(date(2025,2,4)),'2025-02-04')
        with self.assertRaises(TypeError):w.wire(b'x')

    def test_gate(self):
        row=self.batches[0][1][0]
        with self.assertRaises(ValueError):
            w.validate(row,dict(at=row['at'],id='other'),{})

    def test_denied_does_not_call_second(self):
        r=next(r for _,batch in self.batches for r in batch
               if r['intent'] in w.g.BRANCHES and w.replay.expected(r,r['steps'][0])[1] is None)
        class Deny:
            calls=0
            def execute(self,*args,**kwargs):
                self.calls+=1
                return dict(verified=True,status='denied',rows=[],columns=[],sql_calls=0)
        engine=Deny()
        result=w.run_one(r,engine)
        self.assertEqual((engine.calls,result['derived']['follow_up']),(1,'denied'))
        w.validate(r,result,{})
        spoof=deepcopy(result)
        spoof['steps'][0]['host']='gpu05'
        with self.assertRaises(ValueError):w.validate(r,spoof,{})

if __name__=='__main__':unittest.main()
