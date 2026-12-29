"""Small offline invariants for the 34 outside-queue cases."""
import unittest
from ties_identity29 import tie,verify_move

class TestTie(unittest.TestCase):
    def setUp(self):
        self.p=dict(page_id=3,jan_rev=5,dec_rev=5,jan_bytes=12,stable=True,dec_ordinary=True,jan_ordinary=True,
            children=0,other_claims=0,lifecycle_events=0,bridge_events=0,revision_collision=False,title_collision=False)
        self.first=dict(page_id=3,rev=9,parent=4,quality='ok',kind='no_directive',ts='2025-01-01',nbytes=9,
                        digest='ab',raw_sha256='xyz')
        self.second=dict(self.first,rev=5,parent=9,nbytes=12,digest='bc',raw_sha256='yyy')

    def test_order_independent_even_when_revision_numbers_decrease(self):
        for order in ([self.first,self.second],[self.second,self.first]):
            self.assertEqual(tie(self.p,order),'unique_child_anchored')

    def test_common_parent(self):
        sibling=dict(self.second,rev=7)
        self.assertEqual(tie(self.p,[sibling,self.second]),'same_payload_siblings_anchored')
        self.assertEqual(tie(self.p,[dict(sibling,raw_sha256='q'),self.second]),'review_disconnected')

    def test_cycle(self):
        self.assertEqual(tie(self.p,[dict(self.first,parent=5),self.second]),'inconsistent_ancestry')

    def test_timestamp_and_redirect(self):
        self.assertEqual(tie(self.p,[dict(self.first,ts='2025-02-01'),self.second]),'review_source')
        self.assertEqual(tie(self.p,[dict(self.first,ts='2025-01-02'),self.second]),'review_tie')
        self.assertEqual(tie(self.p,[self.first,dict(self.second,kind='direct')]),'review_source')

    def test_conflicting_context(self):
        for key in ('children','other_claims','bridge_events','title_collision'):
            self.assertEqual(tie(dict(self.p,**{key:1}),[self.first,self.second]),'review_anchor')
        self.assertEqual(tie(dict(self.p,jan_bytes=8),[self.first,self.second]),'review_revision')

    def test_title_reassignment(self):
        t=dict(page_id=2,jan_title='Old',jan_rev=1)
        log=dict(src='Old',dst='New',kind='move',associated=3,no_redirect=0,at_utc='2025-01-27')
        red=dict(page_id=9,title='Old',rev=4,destination='New',ts='2025-01-27',nbytes=8,digest='zz')
        move=dict(entity='page',page_id=2,action='move',rev=None,ts='2025-01-27',ns=0,title='New',parent=None)
        create=dict(move,page_id=9,action='create',title='Old')
        revision=dict(red,parent=0,ns=0,entity='revision',action='create')
        child=dict(page_id=8,rev=2,parent=1,entity='revision',action='create',ns=118,ts='2025-01-25')
        linked=dict(child,rev=3,parent=2,ts='2025-01-26')
        body=dict(active=[red],events=[move,create,revision,child,linked])
        self.assertEqual(verify_move(t,body,log,red)['page_id'],2)
        with self.assertRaises(AssertionError):verify_move(t,body,log,dict(red,destination='Other'))
        with self.assertRaises(AssertionError):verify_move(t,body,dict(log,no_redirect=1),red)
        with self.assertRaises(AssertionError):verify_move(t,body,dict(log,at_utc='2025-02-01'),red)

if __name__=='__main__':unittest.main()
