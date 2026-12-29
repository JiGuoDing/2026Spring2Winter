import unittest
from exception30 import allocation,chain,log_state,relations,T1,T2,CUT,A

class Exceptions(unittest.TestCase):
    def e(self,**kw):
        base=dict(ts=T1,entity='page',action='create-page',page_id=A,ns=0,title='X',rev=None,parent=None,is_root=None)
        base.update(kw)
        return base

    def test_local_range_is_not_assignment(self):
        before=self.e(page_id=A-1)
        after=self.e(page_id=A+1,ts='2025-01-25 21:08:25')
        result=allocation([before,after],A,T1)
        self.assertTrue(result['create_page_windows_seconds'][30]['within_range'])
        self.assertEqual(result['adjacent_id_delta_seconds'],{-1:[0],0:[],1:[1]})

    def test_exclude_future(self):
        with self.assertRaises(ValueError):allocation([self.e(ts=CUT)],A,T1)
        with self.assertRaises(ValueError):chain([self.e(ts=CUT)],A,T1)

    def test_sparse_ids(self):
        ctx=allocation([self.e(page_id=A-100),self.e(page_id=A-101)],A,T1)
        self.assertFalse(ctx['create_page_windows_seconds'][300]['within_range'])
        self.assertEqual(ctx['same_second']['creation_logs'],2)
        self.assertFalse(allocation([],A,T1)['create_page_windows_seconds'][60]['within_range'])

    def test_order(self):
        birth=self.e(action='create')
        a=self.e(entity='revision',action='create',rev=15,parent=0)
        b=self.e(entity='revision',action='create',rev=14,parent=15)
        self.assertEqual(chain([birth,b,a],A,T1),[a,b])
        for bad in (dict(b,parent=0),dict(b,ns=118),dict(b,rev=15),dict(b,title='Y'),dict(b,parent=20)):
            with self.assertRaises(ValueError):chain([birth,a,bad],A,T1)

    def test_redacted_not_linked(self):
        r=log_state([dict(at_utc=T1,kind='move',op='move_redir',src=None,dst=None,associated=None)],T1)
        self.assertEqual(r['unlinked_move_count'],1)
        self.assertFalse(r['inferred_link'])
        self.assertNotIn('src',r)

    def test_revision_ownership_is_distinct_from_matching_title(self):
        item=self.e(rev=9,nbytes=42)
        other=self.e(rev=9,nbytes=42,page_id=A+1,ns=118,is_redirect=False,title=None)
        got=relations(dict(events=[],roster=[other]),A,[item])
        self.assertEqual(got['same_title_main_roster'],0)
        self.assertEqual(got['head_on_roster'][0]['ns'],118)
        self.assertFalse(got['head_on_roster'][0]['has_title'])

if __name__=='__main__':unittest.main()
