"""Adversarial small examples of the pre-opening evidence checks."""
import unittest
from cross_open29 import assess,derive,byid,START,STOP

class CrossOpening(unittest.TestCase):
    def setUp(self):
        self.x=dict(page_id=9,rev=50,dec_rev=30,parent=40,title='Example',nbytes=128,jan_sha1='digest',
            ts='2025-01-08 12:00:00',prior='review',old_flag=True,fixed=True,old_event=None,
            jan_verified=True,role='no_directive')
        self.j=dict(page_id=9,rev=50,ns=0,title='Example',is_wikitext=True,is_redirect=False,nbytes=128)
        self.d=dict(self.j,rev=30,nbytes=75)
        self.e=dict(page_id=9,rev=50,ns=0,title='Example',entity='revision',action='create',parent=40,
            source_month='2025-01',source_row=2,ts=self.x['ts'],content_hash=None,nbytes=None)
        self.a=dict(self.e,source_row=1,rev=40,parent=30,ts='2025-01-01 11:00:00')

    def audit(self,*,x=None,events=None,roster=None,logs=(),linked=()):
        return assess(x or self.x,self.d,roster or self.j,events if events is not None else [self.a,self.e],
                      set(),logs,linked)

    def test_prior_hold_not_cleared(self):
        r=self.audit()
        self.assertTrue(r['old_flag'])
        self.assertEqual(r['conflicts'],[])
        self.assertEqual(r['path_newest_first'],[50,40])
        self.assertTrue(r['metadata_match'])
        self.assertIsNone(r['payload_match'])

    def test_same_second_unique_path(self):
        r=self.audit(events=[self.e,dict(self.a,ts=self.e['ts'])])
        self.assertEqual(r['conflicts'],[])
        r=self.audit(events=[dict(self.a,ts='2025-01-09 00:00:00'),self.e])
        self.assertIn('time_inversion',r['conflicts'])

    def test_sibling_and_cycle(self):
        for events in [[self.e],[self.a,self.e,dict(self.e,rev=71)],[dict(self.a,parent=50),self.e]]:
            self.assertIn('chain_not_unique',self.audit(events=events)['conflicts'])

    def test_labels(self):
        self.assertIn('roster',self.audit(roster=dict(self.j,ns=1))['conflicts'])
        self.assertIn('head_metadata',self.audit(events=[self.a,dict(self.e,title='Other')])['conflicts'])

    def test_window(self):
        with self.assertRaises(ValueError):self.audit(events=[dict(self.e,ts=STOP)])
        with self.assertRaises(ValueError):self.audit(events=[dict(self.e,ts=START)])
        with self.assertRaises(ValueError):self.audit(logs=[dict(stamp=STOP)])

    def test_payload_conflict(self):
        self.assertFalse(self.audit(events=[self.a,dict(self.e,nbytes=129,content_hash='digest')])['payload_match'])
        self.assertTrue(self.audit(events=[self.a,dict(self.e,nbytes=128,content_hash='digest')])['payload_match'])
        self.assertIn('one_payload_field_missing',self.audit(events=[self.a,dict(self.e,nbytes=128)])['conflicts'])

    def test_log_visibility_is_version_specific(self):
        l=dict(log_id=1,stamp='2025-01-03 10:00:00',kind='delete',op='revision',src='Example',dst=None,associated=None)
        m=dict(log_id=1,stamp=l['stamp'],target_revisions=[40],title='Example',decoded_ids=1)
        self.assertEqual(self.audit(logs=[l],linked=[m])['revision_action_hits'],[40])
        self.assertEqual(self.audit(logs=[l],linked=[m])['conflicts'],[])
        self.assertIn('revision_action_on_head',self.audit(logs=[l],linked=[dict(m,target_revisions=[50])])['conflicts'])
        self.assertIn('log_revision_unknown',self.audit(logs=[l],linked=[dict(m,decoded_ids=0)])['conflicts'])
        self.assertIn('title_log',self.audit(logs=[dict(l,op='delete')])['conflicts'])

    def test_competition(self):
        src=dict(events=[self.a,self.e],dec01=[self.d],jan23=[self.j],active=[],logs=[])
        for extra,issue in [(dict(self.e,page_id=10,title='Other',rev=100,parent=50),'child_of_other_page'),
                           (dict(self.e,page_id=10,title='Other'),'other_revision_owner'),
                           (dict(self.e,page_id=10,rev=100,parent=90),'other_title_owner')]:
            observed=dict(src,events=src['events']+[dict(extra,source_row=3)])
            r,=derive({9:self.x},observed,dict(found=[]))
            self.assertIn(issue,r['conflicts'])
        with self.assertRaises(AssertionError):byid([self.j,self.j])

    def test_older_reference(self):
        prior=dict(self.e,ts='2024-10-01 12:00:00',source_month='2024-10')
        x=dict(self.x,ts=prior['ts'],old_event=prior,dec_rev=self.j['rev'])
        r=assess(x,self.j,self.j,[],set(),[],[])
        self.assertTrue(r['earlier_source'])
        self.assertTrue(r['metadata_match'])
        self.assertEqual(r['conflicts'],[])
        self.assertIn('source_absent',assess(dict(x,old_event=None),self.j,self.j,[],set(),[],[])['conflicts'])

if __name__=='__main__':unittest.main()
