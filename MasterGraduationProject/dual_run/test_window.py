"""Small contract tests for the windowed workload. No GPU, remote DB or model."""
import unittest
from pathlib import Path
from unittest.mock import Mock,patch
from . import experiment3,isolated
from .runtime import TransportError
from .window_candidate import changes,semantics
from .window_pilot import GROUPS,decide


def level(n,medians,errors=0):
    return [dict(n=str(n),threads=1,query=q,errors=errors,client_ms=[ms])
            for group,ms in zip(GROUPS,medians,strict=True)for q in group]


class WindowContracts(unittest.TestCase):
    def test_selection_order(self):
        rows=level(1,[2,10,200])+level(20,[20,250,1800])+level(50,[30,550,2700])
        self.assertEqual(decide(rows[::-1])['selected'],'20')

    def test_timeout_disqualifies(self):
        self.assertIsNone(decide(level(20,[2,50,1600],1))['selected'])

    def test_rank_alone_insufficient(self):
        self.assertIsNone(decide(level(20,[25,20,1400]))['selected'])

    def test_keep_legacy_smoke(self):
        self.assertEqual([c['event']for c in experiment3.schedule(None,'autonomous',False)],
                         ['E01','E06','E11','E15','E18'])
        self.assertEqual([c['event']for c in experiment3.schedule(None,'targeted',False)],['E08','E16'])
        with self.assertRaises(ValueError):
            experiment3.schedule(None,'targeted',True)

    def test_digest_not_snapshot_count(self):
        api=Mock(status={'snapshots':9,'background':90910,'db_manifest':'wrong','dataset':'batch'})
        with patch.object(isolated,'policy_source',return_value=None),patch.object(isolated,'Tools',return_value=api),patch.object(isolated,'read',return_value={
                'scale':dict(path='mock',port=0)}),patch.object(Path,'exists',return_value=True),\
                patch.object(isolated.candidate,'sha',return_value='correct'):
            with self.assertRaises(TransportError):
                isolated.connect(Path('batch'),None,'scale')
            api.close.assert_called_once()

    def test_result_equality_cannot_replace_partition_proof(self):
        def item(h):
            return dict(sha256=h,tables={'inv':dict(hash=h,partitions={'04':h})})
        db={'base':item('1'),'target':item('2')}
        v=dict(event_id='E16',base_db='base',target_db='target',
            notification=dict(changed_tables=['inv'],changed_partitions=[],snapshot_bumped=False),
            base_version_catalog=dict(tables={'inv':1},partitions={'inv':{'04':1}},snapshot='v0'))
        with self.assertRaises(AssertionError):
            changes({'online_visible':v},db)

    def test_invoice_only_april(self):
        data={'sql_inv_2024-04':[[4,10]],'sql_inv_2024-01':[[3,1]]}
        after={'sql_inv_2024-04':[[4,51]],'sql_inv_2024-01':[[3,1]]}
        r=dict(truth_v0=data,truth_target=after)
        self.assertEqual(semantics('E16',r,{})['preserved'],['sql_inv_2024-01'])
        after['sql_inv_2024-01']=[[3,2]]
        with self.assertRaises(AssertionError):
            semantics('E16',r,{})

    def test_risk_branch(self):
        b=[[101,.25],[102,.2],[103,.15]]
        r=dict(truth_v0=dict(sql_store_rank=b),truth_target=dict(sql_store_rank=[[105,.26],[103,.15],[104,.1]]))
        with self.assertRaises(AssertionError):
            semantics('E09',r,{})
        r['truth_target']['sql_store_rank'][0][1]=.27
        self.assertEqual(semantics('E09',r,{})['changed'],['sql_store_rank'])
