"""Falsification checks for the two-month path criterion."""
import unittest
from inside_path29 import assess, analyse, load_targets, replay, CUT


def row(rev, parent, day, pid=1, title='One_Page', **kwargs):
    r = dict(page_id=pid, entity='revision', action='create', title=title, ns=0, rev=rev,
             parent=parent, source_month='2024-12', source_row=rev, ts=f'2024-12-{day:02} 01:00:00')
    r.update(kwargs)
    return r


class EventPaths(unittest.TestCase):
    def setUp(self):
        self.events = [row(12, 11, 5), row(13, 12, 6), row(14, 13, 7)]
        self.a = dict(page_id=1, rev=14, parent=13, ts=self.events[-1]['ts'], jan=dict(rev=14, title='One_Page'),
                      dec=dict(rev=11), relationship='intermediate_revisions_unchecked',
                      annual_identity='no_row_in_routed_opening_summary', annual_body='no_candidate_to_check',
                      january_body='text_checked')

    def test_earliest_roster_overlap(self):
        r = assess(self.a, [row(11, 10, 1)] + self.events)
        self.assertEqual(r['issues'], [])
        self.assertEqual(r['december_overlap'], [11])
        self.assertEqual(r['intermediate_revs'], [12, 13])
        self.assertEqual(r['ordered_path_after_december'], [12, 13, 14])

    def test_gap_and_branch(self):
        self.assertIn('missing_link_to_december', assess(self.a, self.events[1:])['issues'])
        self.assertIn('branch', assess(self.a, self.events + [row(18, 12, 6)])['issues'])
        self.assertIn('late_december_anchor', assess(self.a, [row(11, 10, 4)] + self.events)['issues'])

    def test_other_owner_and_competing_claim(self):
        extra = [row(80, 12, 8, pid=77, title='Different'), row(81, 2, 6, pid=78, title='One Page'),
                 row(12, 3, 5, pid=79, title='Other')]
        result = assess(self.a, self.events + extra)
        self.assertEqual(set(result['issues']), {'same_title_other_page', 'other_page_child', 'other_owner_of_reference'})

    def test_lifecycle_timing_namespace(self):
        deleted = row(99, 0, 9, action='delete', entity='page')
        self.assertIn('lifecycle_or_other_action', assess(self.a, self.events + [deleted])['issues'])
        self.assertIn('later_revision', assess(self.a, self.events + [row(15, 14, 9)])['issues'])
        self.assertIn('name_or_namespace_changed', assess(self.a, [row(12, 11, 5, ns=118)] + self.events[1:])['issues'])
        self.assertIn('time_order_unresolved', assess(self.a, [row(12, 11, 6)] + self.events[1:])['issues'])
        with self.assertRaises(ValueError):
            assess(self.a, [row(12, 11, 6, ts=CUT, source_month='2025-02')])

    def test_body_status_cannot_change_identity(self):
        alt = dict(self.a, annual_identity='unique_matching_annual_head',
                   annual_body='missing_in_annual_export', january_body='missing')
        self.assertEqual(assess(alt, self.events)['path_status'], assess(self.a, self.events)['path_status'])

    def test_replay(self):
        report, rows = analyse(load_targets(), replay())
        self.assertEqual(report['path_status'], {'consistent_in_two_months': 67})
        self.assertEqual(report['verified_intermediate_counts'], [1, 1, 1, 2, 3, 6])
        self.assertEqual(report['december_overlap'], 1)
        self.assertEqual(report['revisions_after_december_anchor'], 28)
        self.assertEqual(report['unique_hits'], 29)
        self.assertEqual(report['foreign_matches'], 0)
        self.assertFalse(report['membership_changed'] or report['draw_allowed'])
        self.assertEqual(sum(v['annual_identity'] == 'no_row_in_routed_opening_summary' for v in rows), 21)


if __name__ == '__main__':
    unittest.main()
