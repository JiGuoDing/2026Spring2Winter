"""Symmetric identity review. Exercises artificial counterexamples and the frozen local cohort."""
import unittest
import inside_review29 as review


class IdentityTest(unittest.TestCase):
    def setUp(self):
        self.c = dict(page_id=3, title='New_title', rev=11, nbytes=10)
        self.s = dict(page_id=3, rev=11, ts='2024-12-15 13:24:01', parent=10)
        self.e = dict(self.s, title='New title', ns=0, content_hash=None, nbytes=None)

    def test_missing_payload_is_not_an_owner_conflict(self):
        for status in ('missing', 'text_checked', None):
            candidate = dict(self.c, body=status, post_diagnostic='ignore', heat=999)
            self.assertEqual(review.compare(candidate, self.s, self.e, {}),
                             'same_identity_missing_event_payload')

    def test_foreign_owner_overrides_same_payload(self):
        for owner in (dict(self.e, page_id=4), dict(self.e, page_id=4, nbytes=10, content_hash='abc')):
            self.assertEqual(review.compare(self.c, self.s, owner, {}), 'different_monthly_owner')

    def test_bad_parent_and_boundary(self):
        self.assertEqual(review.compare(self.c, self.s, dict(self.e, parent=13), {}), 'revision_mismatch')
        self.assertEqual(review.compare(self.c, dict(self.s, ts=review.END), dict(self.e, ts=review.END), {}),
                         'revision_mismatch')

    def test_name_or_namespace_not_hidden_by_missing_payload(self):
        for event in (dict(self.e, title='Different'), dict(self.e, ns=118)):
            self.assertEqual(review.compare(self.c, self.s, event, dict(nearby_actions=[], associated_logs=[])),
                             'unexplained_historical_name')

    def test_move_link_requires_correct_revision_and_order(self):
        event = dict(self.e, title='Old')
        move = dict(action='move', page_id=3, ns=0, title='New_title', ts='2024-12-15 13:24:02')
        log = dict(kind='move', associated=11, src='Old', dst='New_title', at_utc=move['ts'])
        def reason(action, logs):
            return review.compare(self.c, self.s, event, dict(nearby_actions=[action], associated_logs=logs))
        self.assertEqual(reason(move, [log]), 'move_with_revision_log')
        self.assertEqual(reason(move, []), 'nearby_move_only')
        self.assertEqual(reason(move, [dict(log, associated=12)]), 'ambiguous_move')
        self.assertEqual(reason(dict(move, ts=event['ts']), [log]), 'ambiguous_move')
        self.assertEqual(reason(dict(move, page_id=4), [log]), 'ambiguous_move')

    def test_annual_identity_independent_of_readability(self):
        row = dict(self.s, comparison='unreadable', need='pending', candidate_rev=11, ties=1)
        for quality in ('ok', 'missing'):
            self.assertEqual(review.annual(self.c, self.s, dict(row, quality=quality)), 'unique_matching_annual_head')
        self.assertEqual(review.annual(self.c, self.s, dict(row, ties=2)), 'annual_identity_difference')
        self.assertEqual(review.annual(self.c, self.s, dict(row, comparison='not_targeted')), 'not_targeted')

    def test_pinned_subset(self):
        report, records = review.audit()
        self.assertEqual(len({r['page_id'] for r in records}), 265)
        self.assertEqual(report['decisions'], dict(hold_owner_conflict=144, hold_name_or_namespace=54,
                                                   no_monthly_identity_conflict=67))
        self.assertEqual(report['owner']['reverse']['annual_and_monthly_same_foreign_owner'], 137)
        self.assertEqual(report['owner']['pre_opening_foreign_later_revisions'], 2)
        self.assertEqual(report['incomplete']['annual_identity'], dict(unique_matching_annual_head=46, not_targeted=21))
        self.assertEqual(report['incomplete']['annual_body']['missing_in_annual_export'], 46)
        self.assertEqual(report['names']['title_status']['other_revision'], 1)
        self.assertEqual(report['other_unresolved_owner_flags'], 28)
        self.assertFalse(report['draw_allowed'] or report['membership_changed'] or report['integrated'])
        self.assertTrue(all(r['ts'] < review.END for r in records))


if __name__ == '__main__':
    unittest.main()
