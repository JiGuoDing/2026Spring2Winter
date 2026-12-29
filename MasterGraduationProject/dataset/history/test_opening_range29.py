"""Negative and positive controls for the retrospective draft discrepancy check."""
import unittest
from opening_range29 import infer_pair,trace,title_match

class RangeEvidence(unittest.TestCase):
    def setUp(self):
        self.a=dict(page_id=7,ns=0,ts='2025-01-27 11:00:00',entity='page',action='create')
        self.b=dict(self.a,page_id=4,ns=118,action='create-page')
        self.first=dict(self.a,entity='revision',rev=105,parent=0)
        self.last=dict(self.first,rev=215,parent=105,ts='2025-01-27 11:00:01')

    def test_singleton_with_other_namespace(self):
        other=dict(self.a,ns=1,page_id=10)
        rows=[self.b,other,dict(other,action='create-page'),self.a]
        self.assertEqual(infer_pair(self.a,rows),self.b)

    def test_ambiguous_or_absent(self):
        for rows in [[self.a],[self.a,self.b,dict(self.b,page_id=99)],
                     [self.a,self.b,dict(self.a,page_id=10)],[self.a,dict(self.b,ns=119)]]:
            with self.assertRaises(ValueError):infer_pair(self.a,rows)

    def test_with_matching_create(self):
        for extra in (dict(self.a,action='create-page'),dict(self.b,action='create')):
            with self.assertRaises(ValueError):infer_pair(self.a,[self.a,self.b,extra])

    def test_temporal_guard(self):
        with self.assertRaises(ValueError):infer_pair(self.a,[self.a,dict(self.b,ts=self.last['ts'])])
        late=dict(self.a,ts='2025-02-01 00:00:00')
        with self.assertRaises(ValueError):infer_pair(late,[late,dict(self.b,ts=late['ts'])])
        with self.assertRaises(ValueError):trace(215,[self.first,dict(self.last,ts=late['ts'])])

    def test_complete_chain(self):
        self.assertEqual(trace(215,[self.last,self.first]),[self.first,self.last])

    def test_missing_or_invalid_chain(self):
        for rows in ([self.last],[self.first,dict(self.last,parent=0)],[self.first,dict(self.last,page_id=4)],
                     [self.first,self.last,self.last],[dict(self.first,parent=215),self.last],
                     [self.first,dict(self.last,ts='2025-01-12 00:00:00')]):
            with self.assertRaises(ValueError):trace(215,rows)

    def test_name_grades(self):
        self.assertEqual(title_match('A','A'),'same')
        self.assertEqual(title_match('A','a'),'case_only')
        self.assertEqual(title_match('A_(series)','A'),'qualifier')
        self.assertEqual(title_match('A_(series)','B'),'other')

if __name__=='__main__':unittest.main()
