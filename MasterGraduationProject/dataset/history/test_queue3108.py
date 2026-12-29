"""Exercise the 26 reserved batches without starting a downloader, decoder, or SSH."""
from collections import Counter
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

import continue_ranges as queue
import extend_bodies as worker
import placement3108 as placement
import remote_merge as merge
import resume_body_jobs as recovery
from base import R,sha


class Queue3108(unittest.TestCase):
    def test_batch_manifest_and_disjoint_tail(self):
        with patch.object(sys,'argv',['offline','--after2484']):
            starts=queue.batches()
        self.assertEqual(starts,range(2485,3109,24))
        plan=worker.read(placement.PLAN)
        self.assertEqual(plan,placement.reservations())
        previous={x['file'] for x in worker.read(R/'catalog_xml2484_months18.json')['routes']}
        tail=worker.read(R/'independent_after3108.json')
        remaining={x['file'] for x in tail['independent']}
        excluded={x['file'] for x in tail['excluded_overlap']}
        self.assertEqual((len(previous),len(remaining),len(excluded)),(2486,25,58))
        files=set()
        sizes=Counter()
        for first in starts:
            batch=worker.read(R/f'ranges_{first}_{first+23}.json')
            self.assertEqual(len(batch),24)
            for n,(r,src) in enumerate(zip(batch,worker.choices(first),strict=True),first):
                self.assertEqual(r,dict(plan['jobs'][f'p{n}'],job=f'p{n}'))
                self.assertEqual((r['file'],r['bytes'],r['sha256'],r['host']),
                    (src['file'],int(src['bytes']),src['official_sha256'],worker.host_for(n,src['official_sha256'])))
                files.add(r['file'])
                sizes[r['host']]+=r['bytes']
            for h in ('gpu04','gpu05'):
                self.assertIn(sum(r['host']==h for r in batch),range(8,17))
        self.assertEqual(sizes,plan['source_bytes'])
        self.assertEqual(len(files),624)
        self.assertTrue(files.isdisjoint(remaining|excluded|previous))
        self.assertEqual(files|remaining,{r['file'] for r in worker.read(R/'independent_after2484.json')['independent']})
        self.assertRaises(ValueError,worker.host_for,2485,'0'*64)
        self.assertRaises(ValueError,worker.host_for,3109)
        self.assertRaises(AssertionError,worker.choices,3109)

    def test_review_and_prefetch_boundaries(self):
        with patch.object(queue,'R') as root:
            (root/'path').is_file.return_value=True
            for start,required in [(2485,2484),(2533,2484),(2557,2508),(3085,3036)]:
                queue.wait_review(start)
                root.__truediv__.assert_called_with(f'history_checkpoint{required}.json')
        with patch.object(worker,'_prepare_following_inputs') as prepare, \
             patch.object(worker,'read',return_value=[{}, {}, {}]),patch.object(worker,'R') as root:
            worker.prefetch_next(2461,None,stage=True)
            worker.prefetch_next(3085,None,stage=True)
            (root/'path').is_file.return_value=False
            self.assertRaises(RuntimeError,worker.prepare_first_2485)
            (root/'path').is_file.return_value=True
            (root/'path').exists.return_value=True
            worker.prepare_first_2485()
            prepare.assert_not_called()
            (root/'path').exists.return_value=False
            worker.prepare_first_2485()
            self.assertEqual(prepare.call_args.args[::2],(2461,True))
            worker.prefetch_next(3061,None,stage=True)
            prepare.assert_called_with(3061,None,True)

    def test_disk_reserve_before_download(self):
        batch=worker.read(R/'ranges_2485_2508.json')
        with patch.object(worker,'source') as source,patch.object(worker,'ensure_space') as check:
            source.return_value.is_file.return_value=False
            worker.ensure_batch_space(batch)
            check.assert_called_once_with(232)
            source.return_value.is_file.return_value=True
            worker.ensure_batch_space(batch)
            check.assert_called_with(230)
        with patch.object(worker,'ensure_space',side_effect=OSError('reserve')), \
             patch.object(worker.fetch,'get_one') as get,patch.object(worker,'prepare_input') as send:
            self.assertRaises(OSError,worker._prepare_following_inputs,2461,None,True)
            get.assert_not_called()
            send.assert_not_called()

    def test_local_and_remote_merge_windows(self):
        old=(merge.D/'remote_merge_node.py').read_bytes()
        for end in (1428,*range(1932,2485,24)):
            self.assertEqual(merge.node_source(end),old)
            if end!=1428:
                self.assertEqual(merge.result(f'remote_merge{end}')['inputs']['node_sha256'],merge.digest(old))
        code=merge.node_source(2508)
        self.assertEqual(code.replace(b'range(2508,3109,24)',b'range(1932,2485,24)'),old)
        namespace={'__name__':'offline'}
        exec(compile(code,'remote_merge_node.py','exec'),namespace)
        with patch.object(merge,'publish_batch') as publish, \
             patch.object(worker,'checkpoint',side_effect=AssertionError('unexpected local merge')):
            for end in range(2508,3109,24):
                merge.validate_window(end,False)
                namespace['validate_window'](end,False)
                self.assertEqual(merge.node_source(end),code)
                worker.publish_batch(end-23,end)
                publish.assert_called_with(end-23,end)
            self.assertEqual(publish.call_count,26)
        for end in (2507,2509,3109,3132):
            self.assertRaises(ValueError,merge.node_source,end)
            self.assertRaises(ValueError,namespace['validate_window'],end,False)
        self.assertRaises(ValueError,merge.validate_window,2508,True)
        self.assertRaises(ValueError,worker.publish_batch,3109,3132)

    def test_recover_previous_receipts(self):
        for first in (2485,3085):
            with patch.object(sys,'argv',['offline','--start',str(first),'--after-catalog']), \
                 patch.object(recovery,'read',return_value=[{}, {}, {}]) as read, \
                 patch.object(Path,'exists',side_effect=[False,False,True]),patch.object(recovery,'extend') as extend:
                recovery.main()
                read.assert_called_once_with(R/f'xml{first-1}_months18_storage.json')
                extend.assert_called_once_with(first)
        with patch.object(sys,'argv',['offline','--start','2485','--after-catalog']), \
             patch.object(recovery,'read',return_value=[{}, {}]),patch.object(recovery,'extend') as extend:
            self.assertRaises(AssertionError,recovery.main)
            extend.assert_not_called()
        self.assertRaises(AssertionError,recovery.recover,3109)


if __name__=='__main__':
    unittest.main()
