"""Checks for early head evidence and isolation of later ownership clues."""
import unittest

from owner_bridge30 import CUT, after_path, distinguish, precheck, trace


class TestOwnerBridge(unittest.TestCase):
    def setUp(self):
        self.x = dict(page_id=10, other=20, title='A', rev=6, parent=4, dec_rev=6,
                      nbytes=123, ts='2024-11-12 00:00:01', event=dict(content_hash='abc',title='B'))
        self.d = dict(page_id=10,ns=0,title='A',is_redirect=False,is_wikitext=True,nbytes=123,rev=6)
        self.s = dict(page_id=10,rev=6,parent=4,nbytes=123,ts=self.x['ts'],wiki=True,redirect=False)
        self.tables = dict(dec01={10:self.d.copy()},jan23={10:self.d.copy()},stubs={10:self.s.copy()})

    @staticmethod
    def edit(**changes):
        e = dict(page_id=20,entity='revision',action='create',parent=6,rev=7,
                 ns=0,title='B',source_row=5,source_month='2025-01',ts='2025-01-28 00:00:00',
                 nbytes=123,content_hash='abc')
        return dict(e, **changes)

    def screen(self, events=(), logs=()):
        return precheck(self.x, self.tables, events, logs)

    def test_quiet_without_assuming_alternate_exists(self):
        self.assertEqual(self.screen()['status'], 'dated_head_no_observed_change')
        self.assertEqual(self.screen()['alternate_jan'], 'absent')

    def test_distinct_earlier_redirect(self):
        self.tables['jan23'][20] = dict(self.d, page_id=20,title='B',is_redirect=True,rev=2)
        self.tables['stubs'][20] = dict(self.s, page_id=20,rev=2,redirect=True,ts='2021-01-01 00:00:01')
        r = self.screen()
        self.assertEqual(r['alternate_jan'],'redirect')
        self.assertTrue(r['alternate_stub_older'] and r['alternate_same_as_own_january_head'])
        self.assertFalse(r['issues'])

    def test_competing_heads_and_titles(self):
        for rev, name in [(6,'B'),(9,'A')]:
            self.tables['jan23'][20] = dict(self.d, page_id=20,rev=rev,title=name)
            self.assertIn('competing_roster_claim', self.screen()['issues'])

    def test_xml_disagrees(self):
        self.tables['stubs'][10]['parent'] = 9
        self.assertIn('january_stub', self.screen()['issues'])

    def test_namespace_and_size(self):
        self.tables['dec01'][10]['ns'] = 2
        self.tables['jan23'][10]['nbytes'] = 130
        self.assertEqual(set(self.screen()['issues']), {'missing_ordinary_roster','january_head'})

    def test_children_and_siblings(self):
        self.assertIn('child_of_head', self.screen([self.edit(page_id=31)])['issues'])
        self.assertIn('unexplained_edit_or_branch', self.screen([self.edit(page_id=31,parent=4)])['issues'])

    def test_page_changes_and_log_boundaries(self):
        log = dict(associated=6,src='C',dst='D',log_id=89,at_utc='2025-01-31 23:59:59')
        self.assertIn('operation_log', self.screen(logs=[log])['issues'])
        self.assertEqual(self.screen(logs=[dict(log,at_utc=CUT)]),self.screen())
        for action in ('delete','merge','move','restore'):
            r = self.screen([self.edit(entity='page',action=action,parent=None,rev=None)])
            self.assertIn('state_change', r['issues'])

    def test_exact_midnight_is_later(self):
        events = [self.edit(ts=CUT),self.edit(ts='2025-02-01 01:00:00',rev=8,parent=7)]
        self.assertEqual(self.screen(events), self.screen())
        result = after_path(self.x,events,dict(after_rev=8,after_state='different_revision'))
        self.assertEqual([a['rev'] for a in result['path_to_february']],[7,8])
        self.assertTrue(result['february_head_monthly_other'])

    def test_ties_duplicates_and_cycles(self):
        a, b = self.edit(), self.edit(rev=8,parent=7)
        self.assertIsNone(trace(6,8,[a,b],CUT))
        self.assertIsNone(trace(6,7,[a,a],CUT))
        self.assertIsNone(trace(6,7,[dict(a,parent=7)],CUT))

    def test_december_overlap_separate_from_cross_id_chain(self):
        first = self.edit(rev=4,parent=2,ts='2024-12-01 01:00:00')
        end = self.edit(rev=6,parent=4,ts='2024-12-06 01:00:00')
        self.x.update(ts=end['ts'],dec_rev=4)
        self.tables['stubs'][10]['ts'] = end['ts']
        self.tables['dec01'][10]['rev'] = 4
        rows = [first,end]
        p = self.screen(rows)
        self.assertEqual(distinguish(self.x,p,self.tables,rows), 'foreign_chain_between_dated_heads')
        self.assertEqual(p['december_overlap'],[4])
        first['ts'] = '2024-12-04 01:00:00'
        self.assertEqual(distinguish(self.x,self.screen(rows),self.tables,rows),'requires_review')

    def test_namespace_activity_needs_its_own_anchor(self):
        rows = [self.edit(ns=2,rev=9,parent=3)]
        self.assertEqual(distinguish(self.x,self.screen(rows),self.tables,rows),'unanchored_alternate_activity')
        for month in ('dec01','jan23'):
            self.tables[month][20] = dict(self.d,page_id=20,ns=2,title=None,rev=3)
        self.assertEqual(distinguish(self.x,self.screen(rows),self.tables,rows),'different_namespace_chain')


if __name__ == '__main__':
    unittest.main()
