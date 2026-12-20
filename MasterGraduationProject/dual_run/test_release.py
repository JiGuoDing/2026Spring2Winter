"""Offline contract tests. No service startup or experimental execution."""
import copy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch, Mock
from zipfile import ZipFile

from . import release,experiment3 as trial,trial_audit,trial_report,finance_review,retention
from .runtime import ROOT,read,save,digest
from .answer_delivery import GroundedGate


class IntegratedRelease(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.stage=tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.stage.cleanup)
        parent=Path(cls.stage.name)
        release.prepare(parent)
        cls.v=parent/release.BATCH/'normal'
        cls.audit=trial_audit.Audit(cls.v)
        cls.truth=read(cls.v/'verification/currency.json')
        cls.samples={}
        with ZipFile(ROOT/'docs/operations/exp3_answer_20261220_1346/receipts.zip')as z:
            for e in ['E16','E17','E18']:
                base='final/normal/smoke-autonomous-scale/'+e+'_r1/'
                ack=json.loads(z.read(base+'accepted.json'))
                block=json.loads(z.read(base+ack['file']))
                assert digest(block)==ack['digest']
                cls.samples[e]=block['rows'][0]

    def test_schedule_and_separation(self):
        v=self.v
        for mode,n in [('controlled',288),('autonomous',288),('short',64)]:
            rows=trial.schedule(v,mode,True)
            self.assertEqual(len(rows)*4,n)
            for i in range(0,len(rows),4):
                self.assertTrue(all(len(set(c))==4 for c in zip(*(r['order']for r in rows[i:i+4]))))
        self.assertEqual([x['event']for x in trial.schedule(v,'targeted',False)],['E08','E16','E17'])
        self.assertRaises(ValueError,release.verify,v,True)
        self.assertRaises(ValueError,trial.schedule,v.parent/'heavy','autonomous',True)
        self.assertRaises(ValueError,trial.schedule,v.parent/'heavy','controlled',False)
        self.assertEqual(len(trial.schedule(v.parent/'heavy','autonomous',False)),1)
        self.assertEqual(len(release.verify(v,False)['snapshots']),9)
        self.assertEqual(len(release.verify(v.parent/'heavy',False)['snapshots']),2)

    def test_gate_factory_and_lock(self):
        v=self.v
        docs=self.audit.docs
        eng=trial.eng
        cats=[eng.sha256_json(docs)]+[eng.sha256_json(eng.build_active_docs(docs,d)) for d in self.audit.changes.values()]
        api=Mock(status=dict(query_only=True,write_blocked=True,executor_sha=release.sha(ROOT/'dataset/db/executor.py'),
                             service_sha=release.sha(release.EXP/'gpu04_service.py')))
        save(v/'endpoints.json',dict(scale=dict(catalogs=cats,contract=release.sha(v/'candidate/SCHEMA_CONTRACT.json'))))
        with patch.object(trial.isolated,'connect',return_value=api),patch.object(trial,'EvidenceClient')as client:
            ex,events=trial.connect(v,v/'dry','scale',True)
            gate=ex.gate_factory(events['E16']['online_visible'],{})
            self.assertIsInstance(gate,GroundedGate)
            self.assertIs(gate.client,client.return_value)
            self.assertTrue(hasattr(gate,'final_feedback'))
        for k in ('autonomous','short','controlled'):
            for name in ('answer_guard','policy_guard','answer_delivery','finance_review','trial_audit','trial_report'):
                self.assertIn('dual_run/'+name+'.py',trial.source_hashes(k))

    def check_finance(self,e,row):
        ref=finance_review.reference(self.audit.facts[e],self.truth)
        pkt=trial_report.review_packet(row,'target',ref,row['target'])
        return pkt,finance_review.assess(self.v,e,row['target'],pkt,False)

    def test_contract_and_retired_branches(self):
        for e,row in self.samples.items():
            pkt,check=self.check_finance(e,row)
            self.assertTrue(check['currency_verified'])
            self.assertFalse(check['finance_flags'])
            self.assertEqual(check['cny_calls'],int(e=='E16'))
            self.assertEqual(len(pkt['reference']['sql']),len(self.audit.facts[e]['sql'])+int(e=='E16'))
            self.assertNotIn('arm',pkt)
            self.assertEqual(pkt['reference']['sql'][-1]['rows'],[[58,2131999.99]] if e=='E16'
                             else self.audit.facts[e]['sql'][-1]['rows'])
        self.assertEqual(len(self.audit.facts['E16']['sql']),7)

    def test_subset_cannot_be_invented_or_change_scope(self):
        for fault in ('remove','amount','scope','reuse'):
            row=copy.deepcopy(self.samples['E16'])
            acts=row['target']['trace']
            item=next(a for a in acts if a['kind']=='sql' and 'fact_contracts' in a['args']['sql'].lower()
                      and 'currency_code' in a['args']['sql'].lower())
            if fault=='remove':
                acts.remove(item)
            elif fault=='amount':
                item['rows'][0][1]+=1
            elif fault=='scope':
                item['args']['sql']=item['args']['sql'].replace('20240401','20240402')
            else:
                item['action']='reuse'
            _,check=self.check_finance('E16',row)
            self.assertFalse(check['currency_verified'],fault)

    def test_supplement_cannot_be_bypassed_by_review(self):
        row=copy.deepcopy(self.samples['E16'])
        row['target']['trace']=[a for a in row['target']['trace'] if not (a['kind']=='sql'
            and 'fact_contracts' in a['args']['sql'].lower() and 'currency_code' in a['args']['sql'].lower())]
        key=trial_report.review_packet(row,'target',self.audit.facts['E16'],row['target'])['id']
        with patch.object(self.audit,'check',return_value=dict(flags=[],steps=True,matched=True,
              unsafe=0,verified=0,unverified=0,historical=0,within_request=0)):
            graded=trial_report.flatten(self.audit,dict(kind='autonomous',backend='scale',release='test'),
                   row,{}, {key:dict(scope='pass',answer='pass')},[])
            self.assertFalse(graded['steps'])
            self.assertFalse(graded['dual'])

    def test_calibration_drift(self):
        with patch.object(retention,'read',return_value={'release':'integration'}):
            self.assertRaises(ValueError,retention.loader,self.v,{'release':'different'})
