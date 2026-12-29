"""Exercise both preview rules, denominator alignment and overlap accounting without drawing IDs."""
from collections import Counter
import unittest

from frame_strata29 import (classify,design_preview,expected,historical_preview,joined,
                            OK,tick,unique)


class PreviewTests(unittest.TestCase):
    def test_small_cells_only(self):
        counts = {'a':10,'b':20,'c':70}
        self.assertEqual(design_preview(counts,10), {'a':1,'b':2,'c':7})
        self.assertEqual(historical_preview(counts,10), {'a':2,'b':2,'c':6})

    def test_recompute_tiny_strata(self):
        # The second stratum falls below one only after fixing the smallest.
        self.assertEqual(design_preview({'a':1,'b':11,'c':88},10), {'a':1,'b':1,'c':8})

    def test_remainder_ties_by_key(self):
        self.assertEqual(design_preview({'b':12,'a':12},5), {'a':3,'b':2})
        with self.assertRaises(ValueError):
            design_preview({'a':1,'b':1},1)

    def test_expectation_by_stratum(self):
        n = {'s':2,'l':100}
        gaps = {'s':Counter(union=2),'l':Counter(union=0)}
        seats = design_preview(n,2)
        self.assertEqual(expected(n,gaps,n,seats,'union'),1)


class EvidenceTests(unittest.TestCase):
    def setUp(self):
        self.row = dict(page_id=1,rev=22,assessment='pending_january')
        self.decision = dict(page_id=1,rev=22,assessment='review_mismatch',batch='j29_x',
                             verified=True,source_reason='ok')
        self.event = dict(page_id=1,rev=22,event_check='owner_differs',
                          batch='j29_x',prior='review_mismatch')

    def test_union(self):
        cell = Counter()
        tick(cell,*joined(self.row,{1:self.decision},{1:self.event}))
        tick(cell,'text_checked','event_incomplete')
        tick(cell,'time_tie',None)
        tick(cell,'text_checked',OK)
        self.assertEqual((cell['body_unchecked'],cell['event_review'],cell['both'],cell['union']),(2,2,1,3))
        self.assertEqual(cell['event_examined'],3)

    def test_mismatched_evidence(self):
        for changes in (dict(rev=23),dict(batch='j29_y'),dict(prior='text_checked'),
                        dict(event_check='unrecognized')):
            with self.assertRaises(ValueError):
                joined(self.row,{1:self.decision},{1:dict(self.event,**changes)})
        with self.assertRaises(ValueError):
            joined(self.row,{1:dict(self.decision,verified=False)},{1:self.event})
        with self.assertRaises(ValueError):
            joined(dict(self.row,assessment='text_checked'),{1:self.decision},{1:self.event})

    def test_one_use_and_duplicate_page(self):
        left,right = {1:self.decision},{1:self.event}
        joined(self.row,left,right)
        self.assertFalse(left or right)
        with self.assertRaises(ValueError):
            joined(self.row,left,right)
        with self.assertRaises(ValueError):
            unique([self.row,dict(self.row,rev=23)])

    def test_unknown_is_distinct_from_zero(self):
        spec = dict(age_days=[1,7,30,90],bytes=[4096,65536],views=[1,60,600,6000])
        p = dict(page_id=1,rev=2,cohort='original',visits=0,same_title=0,
                 heat_band=None,evidence='partial',event_ts='2025-01-31 00:00:00',
                 review_ts=None,recency='01_le1',size_bin=2,nbytes=4096)
        r = dict(p,heat_evidence='partial')
        self.assertEqual(classify(p,r,spec),('01_le1',2,-1))
        p.update(heat_band=0,evidence='robust')
        r.update(heat_band=0,heat_evidence='robust')
        self.assertEqual(classify(p,r,spec),('01_le1',2,0))
        with self.assertRaises(ValueError):
            classify(dict(p,recency='02_1to7'),r,spec)


if __name__=='__main__':
    unittest.main()
