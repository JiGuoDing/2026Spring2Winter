"""Offline tests of the 1908 handover. No network, downloads or receipt writes."""
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

import audit_body_queue as audit
import follow_coverage as review
import follow_opening_checks as opening
import follow_release_checks_after1908 as release
from run_evidence import QUEUE_WAIT_SECONDS, evidence_source


class Follow2484(unittest.TestCase):
    def test_24_batches_share_one_timetable(self):
        self.assertEqual(release.LOG.name, 'resume2484a28.out')
        self.assertEqual(QUEUE_WAIT_SECONDS, 48*3600)
        with patch.object(sys,'argv',['test','--after1908']):
            self.assertEqual(review.prior_batch(),1908)
            self.assertEqual(review.checkpoints(1908),opening.checkpoints())
            self.assertEqual(opening.checkpoints(),release.ENDS)
        self.assertEqual(release.ENDS,range(1932,2485,24))
        path=release.D/'node_reframe252.py'
        for n in (1908,1932,2484):
            self.assertIn(f'252,276,300,{n})'.encode(),evidence_source(path,n))
        for n in (1909,2485,3109,3132):
            with self.assertRaises(AssertionError):
                evidence_source(path,n)

    def test_no_raw_scan_on_invalid_flags(self):
        for flags in (['--after1908'],['--inherit1908'],['--after1908','--inherit1332']):
            with patch.object(sys,'argv',['test']+flags),patch.object(audit,'source') as probe, \
                    patch.object(audit,'js') as publish,self.assertRaises(ValueError):
                audit.snapshot({})
            probe.assert_not_called()
            publish.assert_not_called()

    def test_route_reserves_every_old_file_once(self):
        taken,new=audit.new_reservations(1908)
        self.assertEqual(len(taken),1910)
        self.assertEqual(len({x['file'] for x in new}),576)
        self.assertTrue(taken.isdisjoint(x['file'] for x in new))
        jobs=release.load('placement_1909_2484')['jobs']
        for n in release.ENDS:
            plan=[dict(job=f'p{i}',**jobs[f'p{i}']) for i in range(n-23,n+1)]
            audit.check_batch(plan,n-23,new,taken,1908)
        self.assertEqual(len(taken),2486)

    def test_active_parent_is_inherited_without_pending_loss(self):
        parent,pin=audit.previous_report(1908)
        real=audit.load_json
        def frozen(path):
            if path.name=='guarded_status.json':
                return dict(continuous=parent['integrated_through'],additional=[],bodies=parent['bodies'])
            if path.name.startswith('ranges_') and path.stem.split('_')[-1].isdigit():
                first=int(path.stem.split('_')[1])
                if first>=1909 and not path.exists():
                    jobs=release.load('placement_1909_2484')['jobs']
                    return [dict(job=f'p{i}',**jobs[f'p{i}']) for i in range(first,first+24)]
            return real(path)
        flags=['audit','--after1908','--inherit1908']
        isfile=Path.is_file
        with patch.object(sys,'argv',flags),patch.object(audit,'previous_report',return_value=(parent,pin)), \
                patch.object(audit,'home',Path('no-local-proofs')),patch('builtins.print'), \
                patch.object(Path,'is_file',lambda p:p.name=='ranges_2461_2484.json' or isfile(p)), \
                patch.object(audit,'load_json',side_effect=frozen),patch.object(audit,'js') as publish, \
                patch.object(audit,'source',return_value=Path('no-local-inputs')) as probe:
            self.assertFalse(audit.snapshot({}))
        path,out=publish.call_args.args
        self.assertEqual(path.name,'body_queue2484.json')
        self.assertEqual(out['inherited']['sha256'],pin)
        self.assertEqual(out['inherited']['path'],'body_queue1908.json')
        self.assertEqual([c.args[0] for c in probe.call_args_list],[r['file'] for r in audit.new_reservations(1908)[1]])
        self.assertEqual(sum(b['planned'] for b in out['batches'].values()),2484)
        for key in ('verified','integrated_through','counts','bodies','awaiting_counts','awaiting_review'):
            self.assertEqual(out[key],parent[key])

    def test_remote_merge_checks_do_not_read_local_snapshot(self):
        # Reuse a genuine signed checkpoint without claiming an actual remote merge.
        load=release.load
        ref=load('xml1428_months18')
        signed=load('mergeaudit1428')['report']['inputs']
        spec=dict(end=1428,prior=signed['old'],anchor=signed['frame'],inputs=signed['pieces'],
                  queue=release.sha(release.R/'ranges_1405_1428.json'),shadow=False)
        binding=hashlib.sha256(json.dumps(spec,sort_keys=True,separators=(',',':')).encode()).hexdigest()
        ack=json.loads((release.P/'logs/gpu04_xml1428_months18_evidence.json').read_bytes())
        merge=dict(n=1428,opening_ids=ref['opening_ids'],opening_rows=ref['counts']['opening_rows'],
                   inputs=spec,binding=binding,sample_drawn=False,draw_allowed=False,
                   opening_sha256=ref['opening_sha256'],opening_groups=ref['opening_groups'],
                   added=load('mergeaudit1428')['report']['added'],bytes=ack['bytes'],ack=ack,
                   checked=[[0,0,0,0]]*3+[[ref['opening_ids'],0,0,0]])
        def examine(m):
            with patch.object(release,'load',side_effect=lambda key:m if key=='remote_merge1428' else load(key)):
                release.check_remote_merge(1428)
        examine(merge)
        for key,val in [('opening_sha256','0'*64),('opening_rows',0),('bytes',0),('added',0),('binding','')]:
            with self.assertRaises(AssertionError):
                examine(dict(merge,**{key:val}))
        mismatch=deepcopy(merge)
        mismatch['checked'][3][3]=1
        with self.assertRaises(AssertionError):
            examine(mismatch)

    def test_retry_interval_preserves_start_and_final_confirmation(self):
        lines=['2026-12-28T07:00:00+00:00 dispatch 1909 1932 workers_per_host 12',
               '2026-12-28T07:01:00+00:00 verified all revisions via ledger 456',
               '2026-12-28T07:02:00+00:00 dispatch 1909 1932 workers_per_host 6',
               '2026-12-28T07:03:00+00:00 verified all revisions 456',
               '2026-12-28T07:04:00+00:00 dispatch 1933 1956 workers_per_host 12',
               '2026-12-28T07:05:00+00:00 verified all revisions 4560']
        selected,detail=release.batch_events(1932,456,lines)
        self.assertEqual(selected,[lines[0],lines[3]])
        self.assertEqual([x['workers_per_host'] for x in detail['dispatch_attempts']],[12,6])
        self.assertEqual(len(detail['confirmation_times']),2)
        with self.assertRaises(AssertionError):
            release.batch_events(1932,456,lines[:3])
        with self.assertRaises(ValueError):
            release.batch_events(1932,45,lines)


if __name__=='__main__':
    unittest.main()
