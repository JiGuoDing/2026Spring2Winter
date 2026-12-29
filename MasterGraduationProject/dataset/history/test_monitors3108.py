"""Read-only checks of the 2,484 handover, 26 reservations and restart rules."""
import hashlib
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

import audit_body_queue as audit
import follow_coverage as coverage
import follow_opening_checks as opening
import follow_release_checks_after2484 as release
import remote_merge
from run_evidence import QUEUE_WAIT_SECONDS, evidence_source


class Follow3108(unittest.TestCase):
    def test_all_consumers_follow_26_batches(self):
        with patch.object(sys,'argv',['offline','--after2484']):
            self.assertEqual(coverage.prior_batch(),2484)
            self.assertEqual(coverage.checkpoints(2484),opening.checkpoints())
            self.assertEqual(opening.checkpoints(),release.ENDS)
        self.assertEqual(release.ENDS,range(2508,3109,24))
        self.assertEqual(len(release.ENDS),26)
        self.assertEqual(QUEUE_WAIT_SECONDS,48*3600)
        source=release.D/'node_reframe252.py'
        for n in (2484,2508,3108):
            self.assertIn(f'252,276,300,{n})'.encode(), evidence_source(source,n))
        for n in (2485,3109,3132):
            self.assertRaises(AssertionError,evidence_source,source,n)
            self.assertRaises(AssertionError,release.summarize,n)

    def test_parent_is_complete(self):
        parent=release.validate_handover()
        q,_=audit.previous_report(2484)
        self.assertEqual(parent['stats']['through'],2484)
        self.assertEqual(parent['stats']['body_checked'],q['bodies']['text_checked'])
        self.assertEqual(parent['pins']['remote_merge2484'],release.sha(release.R/'remote_merge2484.json'))
        spec=release.load('remote_merge2484')['inputs']
        release.verify_node_program(2484,spec)
        for n in (2508,3108):
            self.assertRaises(AssertionError,release.verify_node_program,n,dict(spec,end=n))
            digest=hashlib.sha256(remote_merge.node_source(n)).hexdigest()
            release.verify_node_program(n,dict(end=n,node_sha256=digest))

    def test_new_26_batches_use_both_hosts_and_exclude_tail(self):
        names,selected=audit.new_reservations(2484)
        self.assertEqual(len(names),2486)
        placement=release.load('placement_2485_3108')['jobs']
        tail=release.load('independent_after3108')['independent']
        self.assertEqual(len(tail),25)
        for n in release.ENDS:
            plan=release.load(f'ranges_{n-23}_{n}')
            audit.check_batch(plan,n-23,selected,names,2484)
            self.assertEqual(plan,[dict(job=f'p{i}',**placement[f'p{i}']) for i in range(n-23,n+1)])
            self.assertEqual(sum(r['host']=='gpu04' for r in plan),8)
            self.assertEqual(sum(r['host']=='gpu05' for r in plan),16)
            flipped=[dict(r,host='gpu05' if r['host']=='gpu04' else 'gpu04') for r in plan]
            self.assertRaises(AssertionError,audit.check_batch,flipped,n-23,selected,set(),2484)
            self.assertRaises(AssertionError,audit.check_batch,plan,n-23,selected,names,2484)
        self.assertEqual(len(names),3110)
        self.assertTrue(names.isdisjoint(x['file'] for x in tail))

    def test_inherit_no_old_probes(self):
        parent,pin=audit.previous_report(2484)
        real=audit.load_json
        def frozen(path):
            if path.name=='guarded_status.json':
                return dict(continuous=2484,additional=[],bodies=parent['bodies'])
            return real(path)
        with patch.object(sys,'argv',['offline','--after2484','--inherit2484']), \
                patch.object(audit,'home',Path('absent-proofs')),patch('builtins.print'), \
                patch.object(audit,'load_json',side_effect=frozen),patch.object(audit,'js') as publish, \
                patch.object(audit,'source',return_value=Path('absent-inputs')) as probe:
            self.assertFalse(audit.snapshot({}))
        path,item=publish.call_args.args
        self.assertEqual(path.name,'body_queue3108.json')
        self.assertEqual(item['inherited']['sha256'],pin)
        self.assertEqual(item['inherited']['path'],'body_queue2484.json')
        self.assertEqual([c.args[0] for c in probe.call_args_list],[r['file'] for r in audit.new_reservations(2484)[1]])
        self.assertEqual(sum(x['planned'] for x in item['batches'].values()),3108)
        for k in ('counts','integrated_through','verified','bodies','awaiting_counts','awaiting_review'):
            self.assertEqual(item[k],parent[k])

    def test_wrong_inheritance_never_writes(self):
        for flags in (['--after2484'],['--inherit2484'],['--after2484','--inherit1908']):
            with patch.object(sys,'argv',['audit']+flags),patch.object(audit,'source') as probe, \
                    patch.object(audit,'js') as publish,self.assertRaises(ValueError):
                audit.snapshot({})
            probe.assert_not_called()
            publish.assert_not_called()

    def test_retry_preserves_first_dispatch_and_last_confirmation(self):
        logs=release.log_paths(['resume3108b28.out'])
        self.assertEqual([p.name for p in logs],['resume3108a28.out','resume3108b28.out'])
        for invalid in ('resume3108a28.out','../resume3108b28.out','resume2484a28.out','resume3108a28.err'):
            self.assertRaises(ValueError,release.log_paths,[invalid])
        attempts=['2026-12-28T13:00:00+00:00 dispatch 2485 2508 workers_per_host 12',
                  '2026-12-28T13:01:00+00:00 verified all revisions 500',
                  '2026-12-28T13:02:00+00:00 dispatch 2485 2508 workers_per_host 4',
                  '2026-12-28T13:03:00+00:00 verified all revisions 500']
        chosen,details=release.batch_events(2508,500,attempts)
        self.assertEqual(chosen,attempts[::3])
        self.assertEqual(len(details['dispatch_attempts']),2)
        self.assertEqual(len(details['confirmation_times']),2)


if __name__=='__main__':
    unittest.main()
