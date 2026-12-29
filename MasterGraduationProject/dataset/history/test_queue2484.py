"""Exercise the 1,909..2,484 queue in memory without starting a job or issuing a receipt."""
from collections import Counter
from types import SimpleNamespace
import sys
import unittest
from unittest.mock import Mock, patch

import continue_ranges as queue
import extend_bodies as worker
import resume_body_jobs as recovery
from placement import host_for


class Queue2484(unittest.TestCase):
    def test_boundaries_and_early_staging(self):
        with patch.object(sys, 'argv', ['offline','--after1908']):
            self.assertEqual(list(queue.batches()),list(range(1909,2485,24)))
        with patch.object(worker,'choices',side_effect=AssertionError('crossed queue ownership')):
            for start in (1309,1885,2461):
                worker.prefetch_next(start,None,stage=True)
        with patch.object(worker,'_prepare_following_inputs') as prepare, patch.object(worker,'R') as root:
            (root/'path').is_file.side_effect=[False,False,True,True]
            (root/'path').exists.side_effect=[True,False,False]
            self.assertRaises(RuntimeError,worker.prepare_first_1909)
            worker.prepare_first_1909()
            prepare.assert_not_called()
            worker.prepare_first_1909()
            self.assertEqual(prepare.call_count,1)
            self.assertEqual(prepare.call_args.args[::2],(1885,True))
        with patch.object(queue,'R') as root:
            (root/'path').is_file.return_value=True
            for start, required in [(1909,1860),(1957,1908),(2461,2412)]:
                queue.wait_review(start)
                root.__truediv__.assert_called_with(f'history_checkpoint{required}.json')

    def test_remote_merge_boundaries(self):
        publish=Mock()
        with patch.dict(sys.modules,remote_merge=SimpleNamespace(publish_batch=publish)), \
             patch.object(worker,'checkpoint',side_effect=AssertionError('local merge')):
            for start in (1909,2461):
                worker.publish_batch(start,start+23)
                publish.assert_called_with(start,start+23)
            for start,end in [(1909,1931),(1910,1933),(3109,3132)]:
                self.assertRaises(ValueError,worker.publish_batch,start,end)
            self.assertEqual(publish.call_count,2)

    def test_recovery_accepts_new_checkpoints_only(self):
        for first in [1909,2461,3109]:
            with patch.object(sys,'argv',['offline','--start',str(first),'--after-catalog']), \
                 patch.object(recovery,'read',return_value=[{}, {}, {}]), \
                 patch.object(recovery,'R') as root, patch.object(recovery,'extend') as extend:
                (root/'path').exists.side_effect=[False,False,True]
                if first>3085:
                    self.assertRaises(AssertionError,recovery.main)
                    extend.assert_not_called()
                else:
                    recovery.main()
                    extend.assert_called_once_with(first)
        self.assertRaises(ValueError,host_for,3109)
        self.assertRaises(AssertionError,worker.choices,3109)
        self.assertRaises(AssertionError,recovery.recover,3109)

    def test_whole_manifest_without_writes(self):
        import placement2484 as alloc
        plan=worker.read(alloc.PLAN)
        selected=worker.read(alloc.ROUTES)['selected']
        seen={x['file'] for x in worker.read(alloc.R/'catalog_xml1428_months18.json')['routes']}
        for start in range(1429,1909,24):
            seen.update(x['file'] for x in worker.read(alloc.R/f'ranges_{start}_{start+23}.json'))
        self.assertEqual(len(seen),1910)
        real=worker.read
        virtual={}
        def read(path):
            return virtual[path] if path in virtual else real(path)
        with patch.object(worker,'read',side_effect=read), patch.object(worker,'inventory',return_value=worker.inventory()):
            for start in range(1909,2485,24):
                batch=[]
                actual=worker.choices(start)
                self.assertEqual(len(actual),24)
                for n,x in enumerate(actual,start):
                    pin=selected[n-1909]
                    key=f'p{n}'
                    self.assertNotIn(x['file'],seen)
                    seen.add(x['file'])
                    self.assertEqual((x['file'],int(x['bytes']),x['official_sha256']),
                                     (pin['file'],pin['size'],pin['sha256']))
                    row=dict(file=pin['file'],bytes=pin['size'],sha256=pin['sha256'],host=host_for(n,pin['sha256']))
                    self.assertEqual(row,plan['jobs'][key])
                    batch.append(dict(row,job=key))
                by_host=Counter(x['host'] for x in batch)
                self.assertEqual(set(by_host),{'gpu04','gpu05'})
                self.assertTrue(all(8<=v<=16 for v in by_host.values()))
                path=alloc.R/f'ranges_{start}_{start+23}.json'
                if path.exists():
                    self.assertEqual(real(path),batch)
                virtual[path]=batch
        self.assertEqual(len(seen),2486)
        self.assertTrue(seen.isdisjoint(x['file'] for x in real(alloc.R/'independent_after2484.json')['independent']))
        self.assertRaises(ValueError,host_for,1909,'0'*64)


if __name__=='__main__':
    unittest.main()
