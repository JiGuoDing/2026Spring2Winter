"""Offline coverage planner checks. Never start a download, write a receipt or access SSH."""
import json
import sys
import unittest
from types import SimpleNamespace
from unittest.mock import patch

import continue_ranges as queue
import extend_bodies as worker
import route_coverage as route


class Queue900(unittest.TestCase):
    def test_disjoint_batches(self):
        for boundary in (324,468,612,756):
            with patch.object(sys,'argv',['continue_ranges.py',f'--after{boundary}']):
                self.assertEqual(list(queue.batches()),list(range(boundary+1,boundary+145,24)))
        for bad in (756,758,3109):
            with self.assertRaises(AssertionError):
                worker.choices(bad)

    def test_legacy_route(self):
        pinned=route.read('ranges_733_756')
        self.assertEqual([r['file'] for r in worker.choices(733)],[r['file'] for r in pinned])

    def test_six_future_batches(self):
        # Only the remote counts are simulated. Read official file identities,
        # six reservations and catalog hashes from the closed checkpoint.
        replies=json.dumps([[i,i+2,i%9] for i in range(240)]).encode()
        with patch.object(sys,'argv',['route_coverage.py','--after756']), \
                patch.object(route,'remote',return_value=SimpleNamespace(stdout=replies)):
            baseline,report=route.plan()
        self.assertEqual((baseline,report['reserved_through'],report['first'],report['last']),(612,756,757,900))
        self.assertEqual(len(report['reservation_sha256']),6)
        self.assertFalse(report['uses_activity'] or report['membership_changed'] or report['draw_allowed'])
        taken={r['file'] for r in route.read('catalog_xml612_months18')['routes']}
        for start in range(613,757,24):
            taken.update(r['file'] for r in route.read(f'ranges_{start}_{start+23}'))
        self.assertEqual(len(taken),758)
        simulated={'route_coverage612':report}
        def read(path):
            return simulated[path.stem] if path.stem in simulated else route.read(path.stem)
        with patch.object(worker,'read',side_effect=read),patch.object(worker,'inventory',return_value=worker.inventory()):
            for start in range(757,901,24):
                files=[r['file'] for r in worker.choices(start)]
                self.assertEqual(len(set(files)),24)
                self.assertTrue(taken.isdisjoint(files))
                taken.update(files)
                simulated[f'ranges_{start}_{start+23}']=[dict(job=f'p{i}',file=f) for i,f in enumerate(files,start)]
            self.assertEqual(len(taken),902)
            report['reservation_sha256'][0]='bad'
            with self.assertRaises(AssertionError):
                worker.choices(757)


if __name__=='__main__':
    unittest.main()
