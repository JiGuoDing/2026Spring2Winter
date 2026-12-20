"""Fast offline design checks. No remote calls and no trial starts."""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch, Mock
from types import SimpleNamespace
from . import experiment3 as trial, protocol, retention, trial_report as report
from .runtime import eng, read, save, digest, timing
from .trial_audit import verify_timing, match_logs, canonical


class TrialTests(unittest.TestCase):
    def setUp(self):
        d=tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.path=Path(d.name)

    def test_schedule(self):
        with patch.object(trial,'streams',return_value=dict.fromkeys(range(4))):
            for kind,n,smoke in [('controlled',288,72),('autonomous',288,20),('short',64,16)]:
                rows=trial.schedule(self.path,kind,True)
                self.assertEqual(n,len(rows)*4)
                self.assertEqual(smoke,len(trial.schedule(self.path,kind,False))*4)
                for i in range(0,len(rows),4):
                    for pos in range(4):
                        self.assertEqual(4,len({v['order'][pos] for v in rows[i:i+4]}))
                self.assertNotEqual(trial.folder_for(self.path,kind,'scale',True),
                                    trial.folder_for(self.path,kind,'scale',False))

    def test_preserve_original_branch_only(self):
        from .trial_engine import TrialGate
        from .runtime import old
        ov=old._load_dataset()[-1]['E11']['online_visible']
        log={}
        gate=TrialGate(ov,log)
        gate.before_turn({}, {})
        rank=ov['sql_steps'][0]
        args=dict(step_id=rank['step_id'],sql=rank['sql'])
        self.assertIsNone(gate.defer('sql_query',args))
        self.assertEqual('control',args['branch'])
        gate.done.update(gate.controls)
        st=ov['rag_steps'][0]
        query=dict(step_id=st['step_id'],query_text=st['query_text'],**st['rag_filters'])
        other=dict(query,region_scope='RG04')
        explicit=dict(query,branch='new')
        for x in (query,other,explicit):
            self.assertIsNone(gate.defer('rag_search',x))
        self.assertEqual(st['branch'],query['branch'])
        self.assertNotIn('branch',other)
        self.assertEqual('new',explicit['branch'])
        self.assertEqual(2,len(log['inherited_branch']))

    def test_receipt_requires_complete_order(self):
        case={'order':['a','b','c','d']}
        raw=dict(case=case,rows=[dict(arm=x) for x in case['order']])
        save(self.path/'data.json',raw)
        self.assertIsNone(trial.receipt(self.path,case,'stamp'))
        def commit():
            save(self.path/'accepted.json',dict(file='data.json',lock='stamp',digest=digest(raw)))
        commit()
        self.assertEqual(raw,trial.receipt(self.path,case,'stamp'))
        with self.assertRaises(ValueError):
            trial.receipt(self.path,case,'drift')
        raw['rows'].pop()
        save(self.path/'data.json',raw)
        with self.assertRaises(ValueError):
            trial.receipt(self.path,case,'stamp')
        commit()
        with self.assertRaises(ValueError):
            trial.receipt(self.path,case,'stamp')

    def test_drift_rejected(self):
        f=self.path/'lock.json'
        trial.freeze(f,{'a':1})
        with self.assertRaises(ValueError):
            trial.freeze(f,{'a':2})
        self.assertEqual({'a':1},read(f))

    def test_call_accounting(self):
        calls=[dict(id='a',tool='sql',service_ms=8,client_ms=10),dict(id='b',tool='schema',service_ms=1,client_ms=2)]
        seen=set()
        match_logs(calls,list(reversed(calls)),seen)
        with self.assertRaises(AssertionError):
            match_logs(calls,calls,seen)
        with self.assertRaises(AssertionError):
            match_logs(calls,calls[:1],set())
        t=timing(calls,[dict(error=400,latency_ms=60)],73)
        verify_timing(t)
        measured=report.measured(dict(log={},timing=t))
        self.assertEqual((1,10,3),(measured['calls'],measured['backend_ms'],measured['other_ms']))
        t['wall_ms']+=1
        with self.assertRaises(AssertionError):
            verify_timing(t)

    def test_rejected_credit(self):
        self.assertIsNone(report.ratio(1,0))
        review=self.path/'review.json'
        save(review,[dict(id='a',answer='pass',scope='pending',basis='',reviewer='anonymous')])
        with self.assertRaises(ValueError):
            report.decisions(review)
        save(review,[dict(id='a',scope='pending',answer='pending')]*2)
        with self.assertRaises(ValueError):
            report.decisions(review)

    def test_complete_is_not_correct(self):
        r=dict(lock='123',event='E01',round=1,position=1)
        t=dict(answer_text='不确定',timing=dict(inference=[]),log={},trace=[],rag_results={})
        p=report.review_packet(r,'target',{'sql':[{'rows':[[43586]]}]},t)
        self.assertTrue(p['complete'])
        self.assertEqual(['43586'],p['unmatched_values'])
        self.assertFalse(set(p)&{'arm','position','wall','lock','timing','calls'})
        t['timing']['inference']=[dict(choice=dict(finish_reason='length'))]
        self.assertFalse(report.review_packet(r,'target',dict(sql=[]),t)['complete'])

    def test_sql_equivalence_is_narrow(self):
        q='SELECT status_code FROM fact_shipments WHERE is_deleted = 0 ORDER BY status_code'
        self.assertEqual(canonical(dict(sql=q)),canonical(dict(sql=q+' ASC')))
        self.assertNotEqual(canonical(dict(sql=q)),canonical(dict(sql=q+' DESC')))
        self.assertNotEqual(canonical(dict(sql=q)),canonical(dict(sql=q.replace(' WHERE is_deleted = 0',''))))

    def test_unit_warning_is_not_a_verdict(self):
        r=dict(lock='123',event='E15',round=1,position=1)
        t=dict(answer_text='数量 **296** 件，合计 43,586 件',timing=dict(inference=[]),log={},trace=[],rag_results={})
        facts={'sql':[dict(columns=['cnt','qty_total'],rows=[[296,43586]])]}
        p=report.review_packet(r,'target',facts,t)
        self.assertTrue(p['unit_flags'])
        self.assertFalse(p['unmatched_values'])
        t['answer_text']='共296条记录，合计43,586件'
        self.assertFalse(report.review_packet(r,'target',facts,t)['unit_flags'])

    def test_percentage_screening(self):
        r=dict(lock='123',event='E11',round=1,position=1)
        t=dict(answer_text='26.67%',timing=dict(inference=[]),log={},trace=[],rag_results={})
        facts={'sql':[dict(columns=['delay_rate','amount'],rows=[[.266667,26.67]])]}
        self.assertEqual(['26.67'],report.review_packet(r,'target',facts,t)['unmatched_values'])

    def test_event_median_and_failure_exclusion(self):
        batch=[]
        for e in ['A','B']:
            for i in range(4):
                for arm in eng.ARMS_ALL:
                    ok=not (i==0 and e=='A' and arm=='DepGraph-Base')
                    value=10 if arm!='DARP' else ([6,6,6,60][i] if e=='A' else 12)
                    bill=dict.fromkeys(report.COSTS,value)
                    batch.append(dict(phase='autonomous',backend='scale',event=e,round=i,task=e,
                                      arm=arm,steps=ok,dual=ok,pending=False,**bill))
        sums,_,_=report.paired(batch,True)
        by={(s['baseline'],s['method'],s['subset']):s for s in sums}
        primary=by['DepGraph-Base','DARP','both_all_rounds']
        self.assertEqual((1,4,-2),(primary['events'],primary['n'],primary['wall_ms']))
        self.assertEqual(1,by['DepGraph-Base','DARP','all_runs']['wall_ms'])
        self.assertEqual(8,by['DepGraph-Strong','DARP','both_all_rounds']['n'])
        self.assertEqual(4,by['DepGraph-Strong','DARP','four_all_rounds']['n'])
        self.assertTrue(by['DepGraph-Base','DARP','all_runs']['wall_ms_fraction']<0)


class ShortTests(unittest.TestCase):
    def setUp(self):
        self.cost=dict(response=40,rag=15,sql=20,join=30,hit=1)
        self.objects={'T/sql/x':dict(task='T',kind='sql',group='join',size=60,blocks={},clean=.8),
                      'T/resp':dict(task='T',kind='resp',group='response',size=90,blocks={},clean=.6)}

    def test_shared_chunks(self):
        a=dict(size=2,blocks={'a':10,'b':20})
        b=dict(size=4,blocks={'b':20})
        self.assertEqual(36,retention.used({'a':a,'b':b}))

    def test_competing_answer_eviction_requires_an_independent_base_delivery(self):
        from .runtime import old,base_view
        events=old._load_dataset()[-1]
        spec=dict(source_event='E05',target_task='T2',competing_task='T1')
        ex=Mock()
        warm=dict(timing([],[],2),metadata_bytes=0)
        def empty():
            return SimpleNamespace(sql_by_slot={},rag_by_slot={},sql_by_canon={},rag_by_canon={})
        ex.prepare.side_effect=[(empty(),warm),(empty(),warm)]
        bank={task:dict(question=events[e]['online_visible']['question'],
                        evidence=digest(retention.public(empty())),answer='historical '+task)
              for task,e in [('T2','E05'),('T1','E01')]}
        def delivery(ov,state,base=False):
            calls=[dict(tool='sql' if base else 'rag',client_ms=1,service_ms=.8)]
            return dict(timing=timing(calls,[dict(latency_ms=3)],6),marked={},answer_text='regenerated')
        ex.deliver.side_effect=delivery
        # Force a miss to check the integration branch independently of calibrated choices.
        cal=dict(bank=bank,historical=self.cost)
        with patch.object(retention,'select',return_value=dict(kept=['T2/resp'])), \
             patch.object(protocol,'grade',side_effect=[True,False]) as judge:
            row=retention.run_pair(ex,events,spec,'independent',cal)
        self.assertEqual(2,ex.deliver.call_count)
        self.assertTrue(ex.deliver.call_args.kwargs['base'])
        self.assertEqual(base_view(events['E01']['online_visible']),ex.deliver.call_args.args[0])
        self.assertTrue(judge.call_args.kwargs['base'])
        self.assertEqual('regenerated',row['competing']['answer_text'])
        self.assertFalse(row['steps'])
        self.assertFalse(row['competing_resp_hit'])
        self.assertNotIn('T2/resp',row['valid_after_update'])
        self.assertEqual(2,row['calls'])
        self.assertGreaterEqual(row['inclusive'],16)

    def test_group_or_resident_cost(self):
        def price(arm,kept):
            return retention.gain('T/resp',arm,self.objects,kept,self.cost)
        self.assertEqual(59,price('unified_gdsf_cover',self.objects))
        self.assertEqual(40,price('unified_gdsf_avoided',self.objects))
        self.assertEqual(69,price('unified_gdsf_avoided',{}))
        self.assertLess(price('path',self.objects),price('independent',self.objects))

    def test_budget(self):
        for arm in protocol.STRATEGIES:
            result=retention.select(self.objects,arm,self.cost)
            self.assertEqual(97,result['budget_bytes'])
            self.assertLessEqual(result['used_bytes'],97)
            self.assertEqual(1,len(result['kept']))

    def test_grouping(self):
        self.assertEqual('join',retention.group('select * from a join b using (id)'))
        self.assertEqual('nested_agg',retention.group('SELECT count(*) FROM x GROUP BY k'))
        self.assertEqual('single_table',retention.group('SELECT * FROM x'))
