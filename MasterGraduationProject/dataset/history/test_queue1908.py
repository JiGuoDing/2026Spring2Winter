"""Local replay of host, source and queue boundaries. No network calls."""
import sys
import unittest
from unittest.mock import patch
import continue_ranges as queue
import extend_bodies as worker
import placement1908 as alloc
from placement import host_for


class NewQueue(unittest.TestCase):
    def test_exact_manifest(self):
        plan=worker.read(alloc.PLAN)
        self.assertEqual(plan,alloc.reservations())
        with patch.object(sys,'argv',['offline','--after1332']):
            starts=queue.batches()
        self.assertEqual(list(starts),list(range(1333,1909,24)))
        names={r['file'] for r in worker.read(alloc.R/'catalog_xml1332_months18.json')['routes']}
        for lo in starts:
            batch=worker.read(alloc.R/f'ranges_{lo}_{lo+23}.json')
            for n,(x,y) in enumerate(zip(batch,worker.choices(lo),strict=True),lo):
                self.assertNotIn(x['file'],names)
                names.add(x['file'])
                self.assertEqual(x,dict(plan['jobs'][f'p{n}'],job=f'p{n}'))
                self.assertEqual((x['file'],x['bytes'],x['sha256'],x['host']),
                    (y['file'],int(y['bytes']),y['official_sha256'],host_for(n,y['official_sha256'])))
            for host in alloc.HOSTS:
                self.assertIn(sum(x['host']==host for x in batch),range(8,17))
        self.assertEqual(len(names),1910)
        self.assertRaises(ValueError,host_for,1333,'0'*64)
        self.assertRaises(ValueError,host_for,3109)
        self.assertRaises(AssertionError,worker.choices,3109)

    def test_queue_boundaries(self):
        with patch.object(worker,'choices',side_effect=AssertionError('crossed owner')):
            for start in (1309,1885):
                worker.prefetch_next(start,None,stage=True)
        with patch.object(queue,'R') as root,patch.object(queue.time,'sleep') as sleep:
            (root/'checkpoint').is_file.return_value=True
            for start,prior in ((1333,1332),(1381,1332),(1405,1356),(1885,1836)):
                queue.wait_review(start)
                root.__truediv__.assert_called_with(f'history_checkpoint{prior}.json')
            sleep.assert_not_called()
            (root/'checkpoint').is_file.return_value=False
            self.assertRaises(TimeoutError,queue.wait_review,1405)
            self.assertEqual(sleep.call_count,1440)
