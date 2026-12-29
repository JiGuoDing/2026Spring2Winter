"""Check the new observer against existing signed records, offline and without writes."""
import sys
import unittest
from unittest.mock import patch

import follow_release_checks_after1044 as review
import release_space
import storage_budget


def sample(host, root):
    assert root == storage_budget.DATASET_ROOT
    n = {'gpu04': 900_000_000_000, 'gpu05': 600_000_000_000}[host]
    return dict(bytes=n, parts={'phase2_20261225': n}, changed_during_scan=0)


class Storage(unittest.TestCase):
    def test_new_measurements_have_no_combined_limit(self):
        with patch.object(storage_budget, 'scan', side_effect=sample), \
             patch.object(storage_budget, 'local', return_value={}), patch('builtins.print'):
            record = storage_budget.measure(whole_root=True, historical=False)
            for flag in ('--whole-root', '--require-budget'):
                with patch.object(sys, 'argv', ['storage_budget.py', flag]):
                    storage_budget.main()
            with patch.object(sys, 'argv', ['release_space.py', '--check']):
                release_space.main()
        self.assertFalse({'within_budget', 'budget_bytes', 'target_bytes', 'remaining_bytes'} & record.keys())
        self.assertEqual(release_space.verify_storage(record), dict(
            allocated=1_500_000_000_000, within_balance=False, preferred_next_host='gpu05'))

    def test_reject_bad_inventories(self):
        with patch.object(storage_budget, 'scan', side_effect=sample), \
             patch.object(storage_budget, 'local', return_value={}):
            record = storage_budget.measure(whole_root=True, historical=False)
        for bad in (dict(record, physical=1), dict(record, stable_paths=False),
                    dict(record, hosts={'gpu04': record['hosts']['gpu04']})):
            with self.assertRaises(ValueError):
                release_space.verify_storage(bad)
        record['hosts']['gpu05']['changed_during_scan'] = 1
        with self.assertRaises(ValueError):
            release_space.verify_storage(record)


class Follow(unittest.TestCase):
    def test_12_disjoint_signed_batches(self):
        self.assertEqual(list(review.ENDS), list(range(1068, 1333, 24)))
        self.assertEqual(review.LOG.name, 'resume1332d28.out')
        with self.assertRaises(AssertionError):
            review.summarize(1044)
        with self.assertRaises(AssertionError):
            review.summarize(1333)

    def test_exact_host_file_and_hash_required(self):
        self.assertEqual(review.distribution(876), {'gpu04': 12, 'gpu05': 12})
        read = review.load
        for key in ('host', 'file', 'sha256', 'job'):
            def bad(name):
                found = read(name)
                if name == 'ranges_853_876':
                    found[0][key] = found[1][key]
                return found
            with patch.object(review, 'load', side_effect=bad), self.assertRaises(AssertionError):
                review.distribution(876)

    def test_unmodified_prior_digests(self):
        self.assertEqual(review.verified_checkpoint(876)['stats']['through'], 876)
        with patch.object(review, 'sha', return_value='invalid'), self.assertRaises(AssertionError):
            review.verified_checkpoint(876)

    def test_reproduce_interval_from_previous_receipt(self):
        # Check an immutable historical example. The old snapshot referenced 732,
        # while this continuation references its immediate predecessor (852 here).
        origin = review.load
        expected = origin('receipt_timing876')
        expected.update(script=review.SCRIPT, prior=review.sha(review.R / 'receipt_timing852.json'))
        def replay(name):
            return expected if name == 'receipt_timing876' else origin(name)
        with patch.object(review, 'ENDS', (876,)), patch.object(review, 'load', side_effect=replay), \
             patch.object(review, 'LOG', review.P / 'logs' / 'resume900d27.out'):
            self.assertEqual(review.timing(876), expected['batches'][-1])


if __name__ == '__main__':
    unittest.main()
