"""Read only existing metadata. Never start jobs, read source archives or publish."""
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

import audit_body_queue as monitor
import follow_coverage as review
import follow_opening_checks as opening
import run_evidence as evidence


class Follow1332(unittest.TestCase):
    def test_contiguous_and_nonoverlapping(self):
        for prior,end in ((756,900),(900,1044),(1044,1332),(1332,1908)):
            with patch.object(sys,'argv',['audit',f'--after{prior}']):
                self.assertEqual(review.prior_batch(),prior)
                self.assertEqual(list(review.checkpoints(prior)),list(range(prior+24,end+1,24)))
                self.assertEqual(opening.checkpoints(),review.checkpoints(prior))

    def test_gate_only_changes_for_current_checkpoint(self):
        path=evidence.D/'node_reframe252.py'
        old=evidence.read(evidence.R/'reframe876.json')['report']['inputs']
        self.assertEqual(evidence.hashlib.sha256(evidence.evidence_source(path,876)).hexdigest(),old['script'])
        for n in (1044,1068,1332,1356,1908):
            self.assertIn(f'252,276,300,{n})'.encode(),evidence.evidence_source(path,n))
        for n in (1045,1333,1909,2485,3109,3132):
            with self.assertRaises(AssertionError):
                evidence.evidence_source(path,n)

    def test_reject_old_sources_and_single_host(self):
        reserved,selected=monitor.new_reservations()
        batch=[dict(file=r['file'],bytes=r['size'],sha256=r['sha256'],job=f'p{i}',
                    host='gpu04' if i%2 else 'gpu05') for i,r in enumerate(selected[:24],1045)]
        monitor.check_batch(batch,1045,selected,reserved)
        with self.assertRaises(AssertionError):
            monitor.check_batch(batch,1045,selected,reserved)
        with self.assertRaises(AssertionError):
            monitor.check_batch([dict(x,host='gpu04') for x in batch],1045,selected,set())
        with self.assertRaises(AssertionError):
            monitor.check_batch([dict(x,bytes=0) for x in batch],1045,selected,set())

    def test_inheritance_required(self):
        for flag in ('--after1044','--inherit1044','--after1332','--inherit1332'):
            with patch.object(sys,'argv',['audit',flag]),patch.object(monitor,'js') as publish:
                with self.assertRaises(ValueError):
                    monitor.snapshot({})
                publish.assert_not_called()

    def test_inheritance_only_probes_new_sources(self):
        if not (monitor.R/'ranges_1309_1332.json').is_file():
            self.skipTest('run after planning all 12 batches')
        reserved,selected=monitor.new_reservations()
        new=[r['file'] for r in selected]
        self.assertEqual(len(reserved),1046)
        self.assertTrue(reserved.isdisjoint(new))
        parent,pin=monitor.previous_report(1044)
        real=monitor.load_json
        def frozen_guard(path):
            if path.name=='guarded_status.json':
                return dict(continuous=parent['integrated_through'],additional=[],bodies=parent['bodies'])
            return real(path)
        with patch.object(sys,'argv',['audit','--after1044','--inherit1044']), \
                patch.object(monitor,'previous_report',return_value=(parent,pin)), \
                patch.object(monitor,'home',Path('no-proofs-for-this-test')), \
                patch.object(monitor,'source',return_value=Path('no-sources-for-this-test')) as sources, \
                patch.object(monitor,'js') as publish,patch('builtins.print'), \
                patch.object(monitor,'load_json',side_effect=frozen_guard):
            self.assertFalse(monitor.snapshot({}))
        self.assertEqual([call.args[0] for call in sources.call_args_list],new)
        dest,out=publish.call_args.args
        self.assertEqual(dest.name,'body_queue1332.json')
        self.assertEqual(out['inherited']['sha256'],pin)
        self.assertEqual(out['inherited']['path'],'body_queue1044.json')
        self.assertEqual(sum(x['planned'] for x in out['batches'].values()),1332)
        for key in ('verified','integrated_through','counts','awaiting_review','awaiting_counts','bodies'):
            self.assertEqual(out[key],parent[key])


if __name__=='__main__':
    unittest.main()
