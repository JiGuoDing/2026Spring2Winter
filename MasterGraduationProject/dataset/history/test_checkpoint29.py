import unittest
from frame_checkpoint29 import apply_feb,require_row,summary
from feb_read29 import groups

class TestOpening(unittest.TestCase):
    def setUp(self):
        self.x=dict(page_id=1,rev=345,body='pending_february')
        self.r=dict(page_id=1,rev=345,assessment='exact_opening',verified=True,event_digest_verified=True,
                    index_title_matches=True,kind='no_directive',ts='2025-01-31 23:59:59')

    def test_match(self):
        apply_feb(self.x,self.r)
        self.assertEqual('text_checked',self.x['body'])

    def test_later_and_mismatch(self):
        for edits in (dict(rev=346),dict(page_id=2),dict(verified=False),dict(ts='2025-02-01 00:00:00'),
                      dict(event_digest_verified=False),dict(index_title_matches=False),dict(kind='direct')):
            with self.assertRaises(ValueError):apply_feb(self.x,dict(self.r,**edits))

    def test_no_double_count(self):
        apply_feb(self.x,self.r)
        with self.assertRaises(ValueError):apply_feb(self.x,self.r)

    def test_no_observation(self):
        apply_feb(self.x,dict(page_id=1,rev=345,assessment='no_index_entry'))
        self.assertEqual('february_no_index_entry',self.x['body'])

    def test_all_strata_including_no_prior_gap(self):
        from frame_checkpoint29 import build
        result=summary(*build(False))
        self.assertEqual(75,len(result['cells']))
        for field in ('body_open','event_flag','overlap','union'):
            self.assertEqual(sum(c[field] for c in result['cells']),result['flags'][field])
        self.assertEqual(sum(r['design_preview'] for r in result['cells']),1_000_000)
        self.assertEqual(result['flags']['union'],3000)

    def test_reject_join_by_id_alone(self):
        with self.assertRaises(ValueError):require_row({1:self.x},dict(self.r,rev=321))

    def test_group_by_file_and_block(self):
        a=dict(xml='first',source_no=1,start=0,end_inclusive=9,page_id=1)
        b=dict(xml='second',source_no=2,start=0,end_inclusive=12,page_id=2)
        jobs=groups([a,b,dict(a,page_id=3),dict(page_id=4)])
        self.assertEqual([[[0,9,[1,3]]],[[0,12,[2]]]],[x['blocks'] for x in jobs])
