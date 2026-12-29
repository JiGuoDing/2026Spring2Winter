import unittest
from unittest.mock import patch
from pathlib import Path
from build_status29 import archived,HOSTS
from queue_map29 import classify
from queue_jan_read29 import source_class

class QueueTest(unittest.TestCase):
    def setUp(self):
        self.row=dict(jan_rev=8,jan_ordinary=True,dec_ordinary=True,stable=True,opening_rev=8,
                      revision_collision=False,title_collision=False,children=0,other_claims=0,
                      lifecycle_events=0,bridge_events=0,ties=1,readable=True,quality='ok',exact_jan=True)

    def test_blockers_before_stability(self):
        for field,expected in [('title_collision','candidate_collision'),('revision_collision','candidate_collision'),
                                 ('children','requires_event_replay'),('lifecycle_events','requires_event_replay'),
                                 ('bridge_events','requires_event_replay'),('other_claims','requires_event_replay'),
                                 ('ties','tied')]:
            self.assertEqual(classify(dict(self.row,**{field:2})),expected)

    def test_annual_missing_is_not_a_new_revision(self):
        row=dict(self.row,quality='missing',exact_jan=False)
        self.assertEqual(classify(row),'stable_rosters_different_opening')
        self.assertEqual(source_class(row,True),'snapshot_found_annual_missing_text')
        self.assertEqual(source_class(dict(row,opening_rev=9),True),'snapshot_found_annual_differs')
        self.assertEqual(source_class(dict(row,opening_rev=None),True),'snapshot_found_no_annual_head')

    def test_stable_keeps_review(self):
        self.assertEqual(classify(self.row),'stable_and_matching_needs_prior_review')
        self.assertEqual(source_class(self.row,True),'snapshot_found_retain_prior_review')
        self.assertEqual(source_class(self.row,False),'snapshot_requires_review')

class ReceiptTest(unittest.TestCase):
    def stage(self,label):
        v=dict(fixed_denominator=6945523,checked_same_frame=6942788,overlay_size=195312,
               cells=[{}]*75,separate_review_population=3869,draw_allowed=False,membership_changed=False,
               full_history=False,flags=dict(body_open=2735,event_flag=293,overlap=28,union=3000))
        file='phase2_20261225/'+label+'/'+label+'.json'
        receipts={h:dict(receipt=dict(host=h,hashes={file:'ok'})) for h in HOSTS}
        w=dict(frame='ok',receipts=receipts,draw_allowed=False,integrated=False,
               recomputed=dict(rows=6945523,joined=195312,missing_keys=0,checked=6942788,
                               strata=75,overlaps_with_external_queue=0,draw_allowed=False))
        return {label:v,label+'_storage':w}

    def load(self,data,exists):
        with patch('build_status29.data',side_effect=lambda p,n:data[n]),patch('build_status29.hash_file',return_value='ok'), \
             patch.object(Path,'exists',return_value=exists):
            return archived(Path('ignored'))

    def test_no_credit_before_final_receipt(self):
        values=self.stage('opening_checked29')
        values['opening_feb29']={'checked_same_frame':6945523}
        self.assertEqual(self.load(values,False)['name'],'opening_checked29')

    def test_credit_only_with_consistent_frame(self):
        data=self.stage('opening_feb29')
        self.assertEqual(self.load(data,True)['name'],'opening_feb29')
        data['opening_feb29_storage']['recomputed']['overlaps_with_external_queue']=1
        with self.assertRaises(ValueError):self.load(data,True)

    def test_reject_missing_host(self):
        data=self.stage('opening_feb29')
        del data['opening_feb29_storage']['receipts']['gpu05']
        with self.assertRaises(ValueError):self.load(data,True)

if __name__=='__main__':unittest.main()
