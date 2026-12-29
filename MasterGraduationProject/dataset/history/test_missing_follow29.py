import unittest
from missing_follow29 import walk,root_check,review,diagnostic,linked_moves

class PageEvidence(unittest.TestCase):
    def setUp(self):
        self.root=dict(page_id=11,rev=21,ts='2025-01-24 03:00:00',parent=0,ns=0,title='X',
            entity='revision',action='create',source_row=1,nbytes=24,content_hash='s')
        self.head=dict(self.root,ts='2025-01-24 04:00:00',rev=22,parent=21,source_row=4)
        self.t={k:self.head[k] for k in ('page_id','rev','ts','parent','title','nbytes')}
        self.t['expected_digest']='s'
        self.created=dict(self.root,entity='page',rev=None,source_row=2)
        self.raw=dict(self.created,action='create-page',source_row=3)
        self.prior=dict(jan_rev='',january_status='absent')
        self.events=[self.root,self.created,self.raw,self.head]
        self.log=dict(at_utc=self.root['ts'],kind='move',src='X',dst='Other',associated=29,no_redirect=0,log_id=103)
    def test_two_anchor_modes(self):
        self.assertEqual(walk(self.t,0,[self.root,self.head])[0],[22,21])
        self.assertEqual(walk(self.t,21,[self.head])[0],[22])
    def test_reject_invalid_or_missing_links(self):
        for edit in (dict(self.root,ts='2025-02-01 00:00:00'),dict(self.root,page_id=12),
                     dict(self.root,parent=22),dict(self.root,ts='2025-01-24 04:01:10')):
            with self.assertRaises(ValueError):walk(self.t,0,[edit,self.head])
        with self.assertRaises(ValueError):walk(self.t,0,[self.head])
        with self.assertRaises(ValueError):walk(self.t,0,[self.root,self.root,self.head])
        with self.assertRaises(ValueError):walk(dict(self.t,expected_digest='z'),0,[self.root,self.head])
    def test_reject_other_owner_and_competitor(self):
        for bad in (dict(self.head,page_id=12),dict(self.head,rev=23,parent=22,page_id=12),
                    dict(self.head,page_id=12,rev=24,ts='2025-01-29 00:00:00')):
            with self.assertRaises(ValueError):review(self.t,self.prior,None,None,self.events+[bad],[],[])
    def test_event_pair_required(self):
        self.assertEqual(root_check(self.root,[self.created],[],None)[0],'creation_not_corroborated')
        self.assertEqual(root_check(self.root,[self.created,self.raw],[],None)[0],'same_id_creation')
        self.assertEqual(root_check(self.root,[self.created,dict(self.raw,page_id=12)],[],None)[0],'creation_not_corroborated')
    def test_move_requires_name_time_and_marker(self):
        self.assertEqual(root_check(self.root,[self.created],[self.log],None),('same_second_move_source',[103]))
        for m in [dict(self.log,src=None),dict(self.log,dst=None),dict(self.log,no_redirect=None),
                  dict(self.log,no_redirect=1),dict(self.log,at_utc=self.head['ts'])]:
            self.assertEqual(root_check(self.root,[self.created],[m],None),('creation_not_corroborated',[]))
    def test_draft_collision_held(self):
        alert=dict(own_creation=False,first_rev=21,stamp=self.root['ts'])
        self.assertEqual(root_check(self.root,[self.created],[],alert)[0],'competing_draft_creation')
        with self.assertRaises(ValueError):root_check(self.root,[self.raw],[],alert)
    def test_later_move_references_revision(self):
        moved=dict(self.created,action='move',ts='2025-01-24 04:00:01')
        log=dict(self.log,at_utc=moved['ts'],src='Draft:X',dst='X',associated=22)
        events=[self.root,self.created,self.raw,dict(self.head,ns=118),moved]
        r=review(self.t,self.prior,None,None,events,[log],[])
        self.assertTrue(r['last_moved_after_revision'])
        self.assertFalse(r['body_verified'])
        with self.assertRaises(ValueError):review(self.t,self.prior,None,None,events,[dict(log,associated=24)],[])
    def test_post_status_never_changes_prior(self):
        before=review(self.t,self.prior,None,None,self.events,[],[])
        post=dict(page_id=11,rev=22,classification='deletion_with_log',delete_steps=[{}],outside_ranges=False)
        table=dict(page_id=11,rev=22,after_rev=22)
        for role in ('equal','redirect','not_main'):
            after=diagnostic(before,dict(post,early_table=dict(table,after_state=role)))
            self.assertEqual(before,{k:after[k] for k in before})
            self.assertEqual(after['post_roster'],role)
            self.assertFalse(after['eligibility_changed'])
            self.assertFalse(after['body_verified'])
if __name__=='__main__':unittest.main()
