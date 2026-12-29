"""Exercise the six new checkpoints without SSH, downloads or receipt writes."""
import json
import sys
import unittest
from types import SimpleNamespace
from unittest.mock import patch

import continue_ranges as queue
import follow_coverage as review
import follow_opening_checks as opening
import route_coverage as route


class Queue1044(unittest.TestCase):
    def test_batch_and_followers_agree(self):
        for prior in (756,900):
            with patch.object(sys,'argv',['offline',f'--after{prior}']):
                self.assertEqual(review.prior_batch(),prior)
                self.assertEqual(list(queue.batches()),list(range(prior+1,prior+145,24)))
                self.assertEqual(list(opening.checkpoints()),[first+23 for first in queue.batches()])

    def test_new_plan_preserves_original_selection_rule(self):
        counts=json.dumps([[i,i+2,i%9] for i in range(240)]).encode()
        with patch.object(sys,'argv',['offline','--after900']), \
                patch.object(route,'remote',return_value=SimpleNamespace(stdout=counts)) as remote:
            baseline,report=route.plan()
        self.assertIn(b'childguard660/combined.parquet',remote.call_args.kwargs['input'])
        self.assertEqual((baseline,report['reserved_through'],report['first'],report['last']),(660,900,901,1044))
        self.assertFalse(report['uses_activity'] or report['membership_changed'] or report['draw_allowed'])
        taken={r['file'] for r in route.read('catalog_xml660_months18')['routes']}
        for start in range(661,901,24):
            taken.update(r['file'] for r in route.read(f'ranges_{start}_{start+23}'))
        self.assertEqual(len(taken),902)
        self.assertEqual(report['reservation_sha256'],[
            route.sha(route.R/f'ranges_{i}_{i+23}.json') for i in range(661,901,24)])
        selected=report['selected']
        for i in range(0,144,24):
            group=selected[i:i+24]
            self.assertEqual([r['reason'] for r in group],['pending']*12+['review']*8+['grid']*4)
            self.assertTrue(taken.isdisjoint(r['file'] for r in group))
            taken.update(r['file'] for r in group)
        self.assertEqual(len(taken),1046)
        self.assertEqual(report['totals']['size'],sum(x['size'] for x in selected))

    def test_bad_reservation_fails_before_remote_lookup(self):
        original=route.read
        def tampered(key):
            obj=original(key)
            if key=='ranges_877_900':
                obj[-1]['bytes']+=1
            return obj
        with patch.object(sys,'argv',['offline','--after900']), \
                patch.object(route,'read',side_effect=tampered),patch.object(route,'remote') as remote:
            with self.assertRaises(AssertionError):
                route.plan()
            remote.assert_not_called()


if __name__=='__main__':
    unittest.main()
