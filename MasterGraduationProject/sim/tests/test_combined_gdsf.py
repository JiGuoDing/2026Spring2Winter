"""Regression tests for shared-byte accounting and selective eviction."""
import unittest
from types import SimpleNamespace
from sim import combined_gdsf as cg
from sim.formal_costs import ReusePolicy
from sim.unified_byte_scheduler import ByteCacheItem, load_cost_profile

def item(kind,key,n=10,chunks='',seq=1,stamp=0):
    x=ByteCacheItem((kind,key),kind,key,n,'s',rag_chunks=frozenset(chunks))
    if kind=='resp':
        # Synthetic clock uses 86,400 notices/day, no observed notices.
        x.resp_entry=SimpleNamespace(reuse_stamp=86400*stamp,domain='sales',req_id=key,
                                     store_seq=seq,suspended=False,known_stale=False)
    return x

def make(method=cg.COMBINED,n=20):
    gate=ReusePolicy(True,budget=2,daily_counts=(('sales',86400),))
    events=[]
    _,policy=cg.variant(method,gate,{},events)
    c=policy(policy=method,budget_bytes=n,cost=load_cost_profile(),
             fixed_pool_quotas=dict(resp=20,plan=10,act=20,rag=50),
             chunk_byte_map=dict(x=10,y=10,z=10))
    c._gain=lambda it:100 if it.obj_type=='resp' else 1
    return c,events

class TestCombined(unittest.TestCase):
    def test_meter_scope(self):
        before=(cg.fc.FULL,cg.fc.PRIORITY,cg.engine.variant,cg.byte.GDSF_POLICIES,cg.byte.VALID_EXP2_POLICIES)
        with self.assertRaises(RuntimeError):
            with cg.bind(cg.COMBINED):
                self.assertIn(cg.COMBINED,cg.byte.GDSF_POLICIES)
                raise RuntimeError()
        self.assertEqual(before,(cg.fc.FULL,cg.fc.PRIORITY,cg.engine.variant,cg.byte.GDSF_POLICIES,cg.byte.VALID_EXP2_POLICIES))

    def test_share_charges_new_and_present_only_once(self):
        for method in (cg.FIXED,cg.COMBINED,cg.SHARED):
            c,_=make(method,100)
            a,b=item('rag','a',10,'xy'),item('rag','b',10,'yz')
            self.assertTrue(c.admit_or_replace(a,0))
            self.assertEqual(c.incremental_bytes(b.uid,'rag',10,b.rag_chunks),20)
            self.assertAlmostEqual(c._score(b,1),1/25)
            self.assertTrue(c.admit_or_replace(b,1))
            self.assertAlmostEqual(c._score(a,1),1/25)
            self.assertEqual(c.releasable_bytes(a),20)
            self.assertEqual(c.audit()['end_apportioned_rag_bytes'],50)
            c._remove_item_raw(a.uid)
            self.assertAlmostEqual(c._score(b,1),1/30)
            self.assertEqual(c.audit()['end_apportioned_rag_bytes'],30)

    def test_no_cross_partition(self):
        c,events=make(cg.FIXED,100)
        c.admit_or_replace(item('resp','old',20),0)
        self.assertFalse(c.admit_or_replace(item('act','new',21),10))
        self.assertIn(('resp','old'),c.items)
        self.assertFalse(events)
        c.audit()

    def test_exact_boundary_then_priority(self):
        for kind in ('plan','act','rag'):
            c,events=make(n=10)
            c.admit_or_replace(item('resp','old'),0)
            self.assertFalse(c.admit_or_replace(item(kind,'new'),4))
            self.assertTrue(c.admit_or_replace(item(kind,'new'),4.01))
            self.assertEqual(events,[(4.01,'old','sales',0,10,kind)])
            self.assertEqual(c.clocks['all'],0)
            c.audit()

    def test_response_never_triggers_priority(self):
        c,events=make(n=10)
        c.admit_or_replace(item('resp','old'),0)
        c.admit_or_replace(item('resp','new',seq=2,stamp=5),5)
        self.assertEqual(c.clocks['all'],10)
        self.assertFalse(events)
        c.audit()

    def test_multi_victim_rollback(self):
        c,events=make()
        c.admit_or_replace(item('resp','old'),0)
        c.admit_or_replace(item('resp','fresh',seq=2,stamp=3),3)
        self.assertFalse(c.admit_or_replace(item('plan','big',20),5))
        self.assertEqual(c.total_bytes,20)
        self.assertFalse(events)
        self.assertEqual(c.counts['restored'],1)
        self.assertTrue(c.admit_or_replace(item('plan','small'),6))
        self.assertEqual([v[1] for v in events],['old'])
        self.assertTrue(('resp','fresh') in c.items)
        c.audit()

    def test_stale_heap_entry_after_refresh(self):
        c,events=make(n=10)
        c.admit_or_replace(item('resp','r'),0)
        c.admit_or_replace(item('resp','r',seq=2,stamp=3),3)
        self.assertFalse(c.admit_or_replace(item('act','sql'),5))
        self.assertFalse(events)
        self.assertTrue(c.admit_or_replace(item('act','sql'),8))
        c.audit()

    def test_suspended_before_expired(self):
        c,events=make()
        c.admit_or_replace(item('resp','old'),0)
        x=item('resp','pending',seq=2)
        c.admit_or_replace(x,0)
        x.suspended=True
        c._push(x,-1)
        c.admit_or_replace(item('act','sql'),6)
        self.assertNotIn(x.uid,c.items)
        self.assertFalse(events)
        self.assertEqual(c.audit()['restored'],1)

    def test_ablation_no_share(self):
        c,_=make(cg.SELECTIVE,100)
        c.admit_or_replace(item('rag','a',10,'xy'),0)
        self.assertAlmostEqual(c._score(item('rag','b',10,'yz'),1),1/30)

if __name__=='__main__':
    unittest.main()
