"""Offline checks for the two shared HTTP workers. No fetch or upload is performed."""
from collections import Counter
from contextlib import ExitStack
from threading import Barrier, Event, Lock, get_ident
import unittest
from unittest.mock import patch

import extend_bodies as worker


class BalancedPrefetch(unittest.TestCase):
    def setUp(self):
        stack=ExitStack()
        self.addCleanup(stack.close)
        # Large files sit at both ends of the real queue and are not sorted by ID.
        self.rows=[dict(file=f'{i}.xml.7z',bytes=10+i%7,job=f'p{i}',host=worker.host_for(i),
                        sha256=f'{i:064x}') for i in range(781,805)]
        self.sources=[dict(file=r['file'],bytes=str(r['bytes']),official_sha256=r['sha256'])
                      for r in self.rows]
        self.order=sorted(range(24),key=lambda i:-self.rows[i]['bytes'])
        self.stop=Event()
        self.choose=stack.enter_context(patch.object(worker,'choices',return_value=self.sources))
        self.read=stack.enter_context(patch.object(worker,'read',side_effect=lambda p:
            self.rows if p.name=='ranges_781_804.json' else []))
        self.fetch=stack.enter_context(patch.object(worker.fetch,'get_one'))
        self.upload=stack.enter_context(patch.object(worker,'prepare_input'))
        stack.enter_context(patch.object(worker,'ensure_space'))
        stack.enter_context(patch.object(worker,'process_one',side_effect=AssertionError('unexpected decode')))
        stack.enter_context(patch('builtins.print'))

    def test_other_lane_drains_all_remaining_files(self):
        lock=Lock()
        first_two=Barrier(2,timeout=5)
        release=Event()
        claims=[]
        owners=Counter()
        def get(src,stop):
            i=self.sources.index(src)
            with lock:
                claims.append(i)
                owners[get_ident()]+=1
                n=len(claims)
            if n<=2:first_two.wait()
            if i==self.order[0]:
                if not release.wait(5):raise TimeoutError('unused download lane')
            elif n==24:release.set()
        self.fetch.side_effect=get
        worker.prefetch_next(757,self.stop)
        self.assertEqual(sorted(owners.values()),[1,23])
        self.assertCountEqual(claims[:2],self.order[:2])
        self.assertEqual(claims[2:],self.order[2:])
        self.assertFalse(self.stop.is_set())
        self.upload.assert_not_called()

    def test_one_upload_per_host_and_original_job_numbers(self):
        lock=Lock()
        active=Counter()
        seen=[]
        both=Barrier(2,timeout=5)
        def stage(i,src):
            slot=i+1-781
            self.assertIs(self.sources[slot],src)
            row=self.rows[slot]
            host=row['host']
            with lock:
                active[host]+=1
                self.assertEqual(active[host],1)
                first=host not in seen
                seen.append(host)
            if first:both.wait()
            with lock:active[host]-=1
            return row
        self.upload.side_effect=stage
        worker.prefetch_next(757,self.stop,stage=True)
        self.assertCountEqual([a.args[0]+1 for a in self.upload.call_args_list],range(781,805))
        self.assertEqual([r['job'] for r in self.rows],[f'p{i}' for i in range(781,805)])
        self.assertFalse(self.stop.is_set())

    def test_bad_hash_rejected_before_prefetch(self):
        self.rows[-1]['sha256']='bad'
        with self.assertRaises(AssertionError):
            worker.prefetch_next(757,self.stop,stage=True)
        self.fetch.assert_not_called()
        self.upload.assert_not_called()

    def test_boundaries_and_cancel(self):
        for i in (733,877,1021):worker.prefetch_next(i,self.stop,stage=True)
        self.choose.assert_not_called()
        self.stop.set()
        worker.prefetch_next(757,self.stop,stage=True)
        self.fetch.assert_not_called()
        self.upload.assert_not_called()

    def test_failure_signals_sibling_and_stops_staging(self):
        first_two=Barrier(2,timeout=5)
        def get(src,stop):
            first_two.wait()
            if src is self.sources[self.order[0]]:raise ValueError('bad response')
            if not stop.wait(5):raise TimeoutError('lost cancel signal')
        self.fetch.side_effect=get
        with self.assertRaisesRegex(ValueError,'bad response'):
            worker.prefetch_next(757,self.stop,stage=True)
        self.assertTrue(self.stop.is_set())
        self.assertEqual(self.fetch.call_count,2)
        self.upload.assert_not_called()

    def test_upload_failure_propagates(self):
        self.upload.side_effect=OSError('upload interrupted')
        with self.assertRaisesRegex(OSError,'upload interrupted'):
            worker.prefetch_next(757,self.stop,stage=True)
        self.assertTrue(self.stop.is_set())


if __name__=='__main__':unittest.main()
