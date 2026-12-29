"""Counterexamples for historical ownership versus payload checks."""
from conflict_body29 import equality,check_payload,check_archive,link_case
import unittest

class Case(unittest.TestCase):
    def setUp(self):
        self.ref=dict(page_id=10,event_owner=80,monthly_event_owner=80,rev=120,parent=114,ts='2024-07-01 00:00:00',
                      title='Original',nbytes=5021,source_digest='abc',expected_digest='abc',kind='no_directive')
        self.roster=dict(page_id=10,rev=120,ns=0,title='Original',nbytes=5021,is_wikitext=True,is_redirect=False)
        self.event=dict(page_id=80,rev=120,parent=114,ts='2024-07-01 00:00:00',created='2025-04-02 00:00:00',
                        title='Different',ns=0,nbytes=5021,content_hash='abc',entity='revision',action='create',
                        source_month='2024-07',source_row=31)
        self.parent=dict(self.event,rev=114,parent=100,ts='2024-06-01 00:00:00',source_month='2024-06',source_row=8)
    def test_roster(self):
        self.assertTrue(equality(self.ref,self.roster))
        self.assertFalse(equality(self.ref,None))
        for k,v in [('page_id',80),('ns',118),('title','Different'),('rev',121),('is_redirect',True),('nbytes',0),('is_wikitext',False)]:
            self.assertFalse(equality(self.ref,dict(self.roster,**{k:v})))
    def test_exact(self):
        self.assertTrue(check_payload(self.ref,self.event))
        for k,v in [('page_id',10),('rev',121),('parent',0),('nbytes',0),('content_hash','different'),('ts','2024-07-01 00:00:01')]:
            self.assertFalse(check_payload(self.ref,dict(self.event,**{k:v})))
        for at in ('2025-02-01 00:00:00','2025-02-01 00:00:01'):
            self.assertFalse(check_payload(dict(self.ref,ts=at),dict(self.event,ts=at)))
        before='2025-01-31 23:59:59'
        self.assertTrue(check_payload(dict(self.ref,ts=before),dict(self.event,ts=before)))
        self.assertFalse(check_payload(dict(self.ref,kind='qualified'),self.event))
    def test_reverse(self):
        self.assertEqual(check_archive(self.ref,None),'no_reverse_match')
        rec=dict(self.ref,ties=1,quality='ok',association='other_page',exported_page=80,digest='abc')
        self.assertEqual(check_archive(self.ref,rec),'same_payload_other_owner')
        for k,v in [('exported_page',10),('digest','bad'),('parent',113),('nbytes',5020),('ties',2)]:
            self.assertEqual(check_archive(self.ref,dict(rec,**{k:v})),'archive_disagrees')
    def test_no_post(self):
        earlier=link_case(self.ref,[self.parent,self.event])
        later=dict(self.event,parent=120,rev=121,ts='2025-02-01 00:00:00')
        self.assertEqual(earlier,link_case(self.ref,[self.parent,self.event,later]))
        self.assertEqual(earlier['parent_role'],'matches_monthly_owner')
        self.assertTrue(earlier['clock_at_or_after_opening'])
        self.assertFalse(earlier['historical_chain_confirmed'])
        self.assertEqual(earlier['ownership'],'hold_other_event_owner')
    def test_wrong_head(self):
        for ev in [[],[self.event,self.event],[dict(self.event,page_id=5)],[dict(self.event,parent=115)]]:
            with self.assertRaises(ValueError):link_case(self.ref,ev)
    def test_parent_roles(self):
        for p,answer in [([], 'parent_not_found'),([self.parent]*2,'multiple_parents'),
                ([dict(self.parent,page_id=10)],'matches_january_owner'),
                ([dict(self.parent,page_id=102)],'third_owner'),
                ([dict(self.parent,ts='2024-08-01 00:00:00')],'later_parent')]:
            self.assertEqual(link_case(self.ref,[self.event]+p)['parent_role'],answer)
    def test_competing_events(self):
        e=dict(self.event,ts='2025-01-29 00:00:00',parent=120,rev=127,source_month='2025-01',source_row=8,
               page_id=81,title='Original')
        proof=link_case(self.ref,[self.parent,self.event,e])
        self.assertEqual(proof['direct_children'],[['2025-01',8]])
        self.assertEqual(proof['dec_jan_other_main_title_claims'],proof['direct_children'])
        self.assertFalse(proof['dec_jan_candidate_events'])
if __name__=='__main__':unittest.main()
