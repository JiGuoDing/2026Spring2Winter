import unittest
from stable_identity29 import (period_actions,disposition,reason,event_checks,decode_field,revision_action,
                              decode_number,join,START,enrich)

class TestStableIdentity(unittest.TestCase):
    def setUp(self):
        self.stub=dict(page_id=7,rev=13,title='A',ts='2024-12-03 10:00:00',parent=11,nbytes=100,digest='d')
        self.e=dict(page_id=7,ns=0,title='A',rev=13,nbytes=None,content_hash=None,
                    parent=11,entity='revision',ts=self.stub['ts'])
        self.item=dict(page_id=7,rev=13,stub=self.stub,events=[self.e],in_fixed=False,
                       alternate_rev=13,event_check='event_payload_incomplete',opening_relation='same_revision_unreadable')
        self.head=dict(page_id=7,ns=0,title='A',rev=13,is_redirect=False,is_wikitext=True,nbytes=100)
        self.data=dict(dec01=[self.head],jan23=[self.head],events=[self.e])

    def test_december_head_is_not_its_own_change(self):
        row,=join({7:self.item},self.data,[])
        self.assertEqual(row['position'],'aligned_observed_identity')
        self.assertEqual(row['period']['head_observed'],1)
        self.assertFalse(row['identity']['same_digest_and_size'])
        self.assertEqual(reason(row,[]),'aligned_identity_annual_body_missing')

    def test_nonchild_same_id_change(self):
        event=dict(self.e,rev=17,parent=16,ts='2025-01-20 09:00:00')
        row,=join({7:self.item},dict(self.data,events=[self.e,event]),[])
        self.assertEqual(row['position'],'change_or_competitor')
        self.assertEqual(row['period']['children'],[])
        self.assertEqual(row['period']['own_after_or_tied'],[event])
        self.assertEqual(reason(row,[]),'change_or_competitor')

    def test_alternative_owns_another_revision(self):
        self.item['events']=[dict(self.e,page_id=8,title='B')]
        alt=dict(self.head,page_id=8,title='B',rev=17,is_redirect=True)
        for k in ['dec01','jan23']:self.data[k].append(alt)
        self.data['events']=self.item['events']
        row,=join({7:self.item},self.data,[])
        self.assertEqual(row['position'],'other_owner_also_observed')
        self.assertEqual(row['other_roster_hits']['dec01']['rev'],17)
        self.assertEqual(row['page_id'],7)

    def test_competing_named_event(self):
        self.item['events']=[dict(self.e,page_id=8)]
        self.data['events']=self.item['events']
        row,=join({7:self.item},self.data,[])
        self.assertEqual(row['position'],'change_or_competitor')
        self.assertEqual(row['period']['other_title_claims'],self.item['events'])

    def test_title_move_needs_associated_revision(self):
        self.item['events']=[dict(self.e,title='B',ts='2024-09-10 11:00:00')]
        self.item['stub']['ts']=self.item['events'][0]['ts']
        self.data['events']=[]
        for rev,want in [(13,'exact_move_before_december'),(14,'unexplained_name_change')]:
            logs=[dict(log_id=5,kind='move',op='move',src='B',dst='A',associated=rev,
                       merged=None,revision_ids=[],at='2024-09-10 11:00:01')]
            result=join({7:self.item},self.data,logs)
            enrich(result,{7:self.item},logs)
            self.assertEqual(result[0]['evidence'],want)

    def test_window_and_title_uniqueness(self):
        with self.assertRaises(ValueError):
            join({7:self.item},dict(self.data,events=[dict(self.e,ts='2025-02-01 00:00:00')]),[])
        with self.assertRaises(ValueError):
            join({7:self.item},dict(self.data,dec01=[self.head,dict(self.head,page_id=8,rev=17)]),[])

    def test_log_decoding(self):
        source=b's:9:"4::target";s:3:"A B";s:17:"associated_rev_id";i:21;'
        self.assertEqual(decode_field(source,b'4::target'),'A_B')
        self.assertEqual(decode_number(source,b'associated_rev_id'),21)
        self.assertEqual(revision_action(b's:6:"5::ids";a:2:{i:0;i:11;i:1;i:13;}'),[11,13])
        self.assertEqual(revision_action(b's:6:"5::ids";a:2:{i:0;i:11;}'),[])

if __name__=='__main__':unittest.main()
