"""Offline checks only. No SSH, staging, or production paths are written."""
from unittest import TestCase
from unittest.mock import patch

import benchmark_merge as b
import benchmark_merge_report as report


class BenchmarkTest(TestCase):
    def test_progress_handling_only_for_control(self):
        data=b'75% #########\r100% ##########\n{"seconds":30}'
        self.assertEqual(b.decode('readback',data)['seconds'],30)
        for mode in ('merge','catalog'):
            with self.assertRaises(ValueError):b.decode(mode,data)
        with self.assertRaises(ValueError):b.decode('readback',data+b'{}')
        with self.assertRaises(AssertionError):b.decode('readback',b'error {}')

    def test_exclude_other_hosts_and_batches_before_ssh(self):
        with patch.object(b.m,'remote') as remote:
            for host,n in [('gpu05',1476),('gpu04',1932),('gpu04',1428)]:
                with self.assertRaises(AssertionError):
                    b.rpc(host,'merge',dict(end=n,shadow=False,benchmark=True))
            remote.assert_not_called()

    def test_all_buckets_required(self):
        parts=[[2,0,0,0] for _ in range(4)]
        b.check_parts(parts,8)
        for bad in (parts[:3],parts+parts[:1],[[0,0,0,0]]+parts[1:]):
            with self.assertRaises(AssertionError):b.check_parts(bad,8)
        for column in range(1,4):
            parts[0][column]=1
            with self.assertRaises(AssertionError):b.check_parts(parts,8)
            parts[0][column]=0

    def test_ack_bound_to_benchmark(self):
        hashes={'phase2_20261225/benchmark_merge1476/table':'abc'}
        ack=dict(host='gpu04',bytes=500,files=1,hashes=hashes,
                 manifest='phase2_20261225/UPLOAD_SHA256_20261228_benchmark_merge1476.txt')
        b.verify_ack(ack,'gpu04','benchmark_merge1476',hashes,500)
        for wrong in (dict(host='gpu05'),dict(bytes=501),dict(hashes={}),dict(manifest='production')):
            with self.assertRaises(AssertionError):
                b.verify_ack({**ack,**wrong},'gpu04','benchmark_merge1476',hashes,500)

    def test_conservative_margins_may_be_negative(self):
        old=dict(seconds_between_receipts=500,seconds_unique_to_receipt=120)
        local=dict(inputs_s=2,ledger_s=8)
        r=report.timing(old,115,local,25)
        self.assertEqual(r['old_minus_new_s'],5)
        self.assertEqual(r['after_reserve_s'],-5)
        self.assertEqual(r['after_reserve_and_control_s'],-30)
        self.assertEqual(r['illustrative_interval_s'],505)

    def test_saved_receipts(self):
        self.assertEqual(report.build(),b.m.result('benchmark_merge_summary'))
