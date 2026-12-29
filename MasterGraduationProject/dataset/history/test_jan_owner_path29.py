"""Offline tests. No generated files, SQL workload changes or roster reads."""
import unittest
from copy import deepcopy
from jan_owner_path29 import indexed,roster_view,classify,period,build_rows,START,CUT,END,metrics

class TestJanOwnerPath(unittest.TestCase):
    def setUp(self):
        self.page=dict(page_id=7,rev=9,title='a',nbytes=123,event_page_id=10,route='stable_main',
             prior='text_checked',batch='j29_0001',event_payload_matches=True,event=dict(page_id=10,rev=9,
             ts='2023-10-02 00:00:00',ns=0,title='a',source_month='2023-10',source_row=1))
        self.head=dict(page_id=7,title='a',rev=9,nbytes=123,ns=0,is_wikitext=True,is_redirect=False)
        self.inputs=dict(pairs=[self.page],evidence=dict(activity=[],logs=[],
             **{k:dict(rows=[deepcopy(self.head)]) for k in ('dec01','jan23','feb01')}))
        self.clocks=dict(clocks={'7':dict(self.page['event'],event_page_id=10,created=CUT,
                        created_after_revision=True,created_at_or_after_opening=True)})
    def run_case(self):
        row,=build_rows(self.inputs,self.clocks)
        return row

    def test_early_record_alone_is_not_confirmation(self):
        row=self.run_case()
        self.assertEqual(row['assessment'],'corroborated_only')
        self.assertEqual(metrics([row])['retrospective']['creation_at_or_after_opening'],1)

    def test_late_changes_do_not_affect_pre_opening(self):
        baseline=self.run_case()
        self.inputs['evidence']['activity'].append(dict(entity='page',action='restore',page_id=7,ts=CUT))
        self.inputs['evidence']['activity'].append(dict(entity='revision',page_id=30,parent=9,rev=33,ts=CUT))
        self.inputs['evidence']['feb01']['rows']=[]
        row=self.run_case()
        self.assertEqual(row['pre'],baseline['pre'])
        self.assertEqual(row['assessment'],baseline['assessment'])
        self.assertEqual(len(row['post']['page_actions']),1)
        self.assertEqual(len(row['post']['direct_children']),1)
        self.assertFalse(row['post']['feb01']['heads'])

    def test_other_page_direct_child_inside(self):
        self.inputs['evidence']['activity'].append(dict(entity='revision',page_id=12,ts=START,parent=9))
        row=self.run_case()
        self.assertEqual(row['assessment'],'unresolved')
        self.assertEqual(len(row['pre']['direct_children']),1)
        self.assertFalse(row['pre']['later_revisions'])

    def test_ambiguous_heads_fail(self):
        alt=dict(self.head,page_id=10)
        view=roster_view(self.page,indexed([self.head,alt]))
        self.assertFalse(view['exact_candidate'])
        with self.assertRaises(ValueError):indexed([self.head,self.head])

    def test_edges(self):
        events=[dict(entity='page',page_id=10,ts=t) for t in (START,CUT,END)]
        self.assertEqual(period(self.page,events,START,CUT)['page_actions'],events[:1])
        self.assertEqual(period(self.page,events,CUT,END)['page_actions'],events[1:2])

    def test_redirect_not_plain(self):
        self.inputs['evidence']['jan23']['rows'][0]['is_redirect']=True
        self.assertEqual(self.run_case()['reason'],'roster_not_exact')

    def test_title_log_does_not_prove_transfer(self):
        self.inputs['evidence']['logs'].append(dict(at_utc=START,src='a',dst='b',associated=None))
        self.assertEqual(self.run_case()['reason'],'log_requires_review')

    def test_unrelated_owner_late_title_not_used(self):
        self.inputs['evidence']['feb01']['rows'][0]['title']='c'
        self.inputs['evidence']['logs'].append(dict(at_utc=START,src='c',dst='d',associated=None))
        self.assertEqual(self.run_case()['assessment'],'corroborated_only')

    def test_clock_key_mismatch(self):
        self.clocks['clocks']['7']['event_page_id']=1
        with self.assertRaises(ValueError):self.run_case()

if __name__=='__main__':unittest.main()
