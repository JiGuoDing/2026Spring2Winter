"""Test the title decision with redacted evidence and deliberate counterexamples."""
import copy
import gzip
import json
import unittest

from name_path30 import CUT, DETAILS, classify, evaluate


class TitleAudit(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with gzip.open(DETAILS) as stream:
            cls.rows = {r['evidence']['page_id']: r['evidence'] for r in map(json.loads, stream)}

    def example(self, pid):
        return copy.deepcopy(self.rows[pid])

    def test_replay(self):
        report, _ = evaluate(list(self.rows.values()))
        self.assertEqual(report['decisions'], {
            'maintain_opening_with_prior_move_witness': 37,
            'maintain_opening_earlier_name_unexplained': 4,
            'maintain_opening_with_verified_move': 8,
            'hold_for_review': 5})
        self.assertEqual(report['destination_handover'], {
            'no_destination_rival_observed': 51, 'prior_redirect_deleted': 2, 'prior_redirect_exchanged': 1})
        self.assertEqual(report['own_revisions'], 29)
        self.assertEqual(report['own_moves'], 11)
        self.assertFalse(report['post_opening']['used'] or report['draw_allowed'])

    def test_earlier_alternative_title_does_not_prove_a_move(self):
        result = classify(self.example(28237143))
        self.assertEqual(result['decision'], 'maintain_opening_earlier_name_unexplained')

    def test_missing_movement_link(self):
        row = self.example(31521297)
        row['logs'][0]['associated'] = -1
        self.assertIn('final_move_binding', classify(row)['issues'])

    def test_unexplained_during_window(self):
        for pid in (57393262, 62290692, 76982923):
            self.assertEqual(classify(self.example(pid))['issues'], ['in_period_revision_title_not_explained'])

    def test_foreign_source_or_revision(self):
        for pid in (696224, 52371687):
            self.assertIn('source_claim_before_release', classify(self.example(pid))['issues'])
        row = self.example(31521297)
        foreign = next(e for e in row['events'] if e['page_id'] != row['page_id'])
        foreign['parent'] = row['rev']
        self.assertIn('foreign_revision_or_child', classify(row)['issues'])

    def test_ordered_deletion_is_required(self):
        row = self.example(73122698)
        self.assertEqual(classify(row)['handover'], 'prior_redirect_deleted')
        log = next(l for l in row['logs'] if l['kind'] == 'delete')
        log['at'] = next(l for l in row['logs'] if l['kind'] == 'move')['at']
        self.assertIn('unresolved_destination_claim', classify(row)['issues'])

    def test_swap_needs_the_other_revision_chain(self):
        row = self.example(77878699)
        self.assertEqual(classify(row)['handover'], 'prior_redirect_exchanged')
        row['prior_holders'][0]['jan']['rev'] = -1
        self.assertIn('unresolved_destination_claim', classify(row)['issues'])

    def test_replay_after_january_roster(self):
        row = self.example(61044317)
        self.assertEqual(classify(row)['january_status'], 'after_january_dump_before_opening')
        row['jan']['rev'] = -1
        self.assertIn('january_replay_needed', classify(row)['issues'])

    def test_exclusive_boundary(self):
        row = self.example(31521297)
        row['events'][-1]['ts'] = CUT
        with self.assertRaises(ValueError):
            classify(row)


if __name__ == '__main__':
    unittest.main()
