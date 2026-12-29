"""Synthetic records only. No real sampling frame or seed is loaded."""
import hashlib
from datetime import datetime,timedelta,timezone
import unittest
from unittest.mock import patch
from sample_design import CUTOFF,quotas,bucket,sample
from sampling_ready29 import features,key_from_columns,scenario
from frame_strata29 import AGES,design_preview

SPEC=dict(age_days=[1,7,30,90],bytes=[4096,65536],views=[1,60,600,6000],seed='synthetic-not-project-seed')
BEFORE=CUTOFF-timedelta(seconds=1)

class MappingTests(unittest.TestCase):
    def setUp(self):
        self.row=dict(page_id=1,rev=222,recency=AGES[0],nbytes=4096,size_bin=2,
                      visits=600,evidence='robust',heat_band=3)
    def test_edges(self):
        for i,d in enumerate(SPEC['age_days']):
            edge=CUTOFF-timedelta(days=d)
            self.assertEqual(bucket(edge,1,None,SPEC),(i,0,-1))
            self.assertEqual(bucket(edge-timedelta(seconds=1),1,None,SPEC),(i+1,0,-1))
        for n,i in [(1,0),(4095,0),(4096,1),(65535,1),(65536,2)]:
            self.assertEqual(bucket(BEFORE,n,0,SPEC),(0,i,0))
        for v,i in [(None,-1),(0,0),(1,1),(59,1),(60,2),(599,2),(600,3),(5999,3),(6000,4)]:
            self.assertEqual(bucket(BEFORE,1,v,SPEC),(0,0,i))

    def test_unknown_is_not_partial_total_or_zero(self):
        for reason in ('partial','anchor_uncertain','title_conflict'):
            for visits in (0,1,5000,10000):
                k,args=features(dict(self.row,evidence=reason,heat_band=None,visits=visits),BEFORE,SPEC)
                self.assertEqual(k,(0,1,-1))
                self.assertIsNone(args[-1])
        key,args=features(dict(self.row,evidence='sensitive',heat_band=0,visits=0),BEFORE,SPEC)
        self.assertEqual((key,args[-1]),((0,1,0),0))

    def test_drift_rejected(self):
        for field,v in [('page_id',True),('rev',0),('visits',-1),('size_bin',1),('heat_band',None),
                        ('heat_band',2),('recency','99'),('evidence','partial'),('evidence','unknown')]:
            with self.assertRaises(ValueError):features(dict(self.row,**{field:v}),BEFORE,SPEC)
        for ts in (CUTOFF,None,BEFORE.replace(tzinfo=timezone.utc),CUTOFF-timedelta(days=8)):
            with self.assertRaises(ValueError):features(self.row,ts,SPEC)

    def test_numeric_key_order(self):
        keys=[(a,b,h) for a in AGES for b in (1,2,3) for h in (-1,0,1,2,3,4)]
        projected=[key_from_columns(a,b,None if h<0 else h) for a,b,h in keys]
        self.assertEqual(projected,sorted(set(projected)))
        self.assertEqual(len(projected),90)

class SyntheticChecks(unittest.TestCase):
    def test_minimum_then_recompute(self):
        for n in range(4,19):
            sizes={0:1,1:2,2:5,3:10}
            q=design_preview(sizes,n)
            self.assertEqual(sum(q.values()),n)
            self.assertTrue(all(1<=q[k]<=sizes[k] for k in q))
        self.assertEqual(quotas({0:1,1:2,2:7,3:80},5),{0:1,1:1,2:1,3:2})

    def test_tied_remainders(self):
        self.assertEqual(quotas({4:8,3:8,2:8},5),{2:2,3:2,4:1})

    def test_capacity_guard(self):
        for sizes,n in [({1:10,2:4},1),({1:1},2),({1:0},1),({},1)]:
            with self.assertRaises(ValueError):design_preview(sizes,n)

    def test_fixture_matches_full_sort(self):
        rows=[(i,BEFORE,100,None if i%2 else 25) for i in range(1,25)]
        cells={(0,0,-1):12,(0,0,1):12}
        keys=sample(rows,cells,9,SPEC)
        def priority(i):
            return hashlib.sha256((SPEC['seed']+'|enwiki|20250201|'+str(i)).encode()).digest(),i
        for k in cells:
            ids=[i for i,ts,n,v in rows if bucket(ts,n,v,SPEC)==k]
            self.assertEqual(keys[k],sorted(sorted(ids,key=priority)[:quotas(cells,9)[k]]))
        self.assertEqual(len({i for vals in keys.values() for i in vals}),9)

    def test_duplicate_unsorted_and_missing(self):
        records=[(i,BEFORE,12,0) for i in range(1,4)]
        for wrong in (records[::-1],records[:2]+records[1:],records[:-1]):
            with self.assertRaises(ValueError):sample(wrong,{(0,0,0):3},2,SPEC)

    def test_priority_ties_break_by_page(self):
        with patch('sample_design.hashlib.sha256') as f:
            f.return_value.hexdigest.return_value='00'*32
            d=sample([(i,BEFORE,12,0) for i in range(1,6)],{(0,0,0):5},2,SPEC)
            self.assertEqual(d[(0,0,0)],[1,2])

    def test_moved_seats_counted_once(self):
        counts={(0,0,-1):7,(1,0,1):13}
        prior={(0,0,-1):5,(1,0,1):5}
        q,r=scenario(counts,prior,10)
        self.assertEqual(q[(0,0,-1)],4)
        self.assertEqual(r['seats_moved'],1)
        self.assertEqual(r['unknown_delta'],-1)

if __name__=='__main__':unittest.main()
