import json
import unittest
from unittest.mock import Mock,patch
from . import model
from .runtime import eng,old
from .dependencies import Gate

class CandidateTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.c,cls.docs,cls.ch,cls.events=old._load_dataset()

    def test_temperature(self):
        with patch('subprocess.check_output',return_value='0,1,0,30,30\n1,1,0,30,32.52\n2,1,0,30,42\n3,1,0,30,N/A'):
            self.assertEqual(model.available(),[1,2])

    def test_policy_batch(self):
        v=self.events['E06']['online_visible']
        def execute(online):
            log={}
            gate=Gate(online,log)
            gate.before_turn({}, {})
            rag={}
            for s in online['rag_steps']:
                self.assertIsNone(gate.defer('rag_search',dict(step_id=s['step_id'],**s['rag_filters'])))
                rag[s['step_id']]={'items':[{'source':'current'}]}
            self.assertTrue(gate.defer('sql_query',v['sql_steps'][0]))
            gate.before_turn(rag,{})
            self.assertIsNone(gate.defer('sql_query',v['sql_steps'][0]))
            return log
        self.assertEqual(execute(v),execute(dict(v,event_id='other')))
        self.assertFalse(execute(v)['missing_controls'])

    def test_rank_missing_then_ready(self):
        v=self.events['E11']['online_visible']
        g=Gate(v,{})
        a,b=v['sql_steps'][:2]
        for i in range(3):
            g.before_turn({}, {})
            self.assertIsNone(g.defer('sql_query',a))
            self.assertTrue(g.defer('sql_query',b))
            self.assertTrue(g.defer('rag_search',v['rag_steps'][0]))
        g.before_turn({},{a['step_id']:{'rows':[['RG02',.2]]}})
        self.assertIsNone(g.defer('sql_query',b))

    def test_independent(self):
        for eid in ('E01','E16'):
            v=self.events[eid]['online_visible']
            g=Gate(v,{})
            g.before_turn({}, {})
            self.assertIsNone(g.defer('sql_query',v['sql_steps'][0]))
            if eid=='E16':
                self.assertTrue(g.defer('sql_query',v['sql_steps'][-1]))

    def test_offline_overview_gate_only_releases_unchanged_reads(self):
        from .trace_check import FixedOverviewGate
        v=self.events['E14']['online_visible']
        gate=FixedOverviewGate(v,{})
        gate.before_turn({}, {})
        _,stock,refund=v['sql_steps']
        overview=v['rag_steps'][0]
        lookup=dict(step_id=overview['step_id'],query_text=overview['query_text'],**overview['rag_filters'])
        self.assertIsNone(gate.defer('sql_query',stock))
        self.assertIsNone(gate.defer('rag_search',lookup))
        self.assertTrue(gate.defer('sql_query',dict(stock,sql=stock['sql']+' LIMIT 1')))
        self.assertTrue(gate.defer('sql_query',dict(stock,branch='risk')))
        self.assertTrue(gate.defer('sql_query',refund))
        self.assertTrue(gate.defer('rag_search',dict(lookup,region_scope='RG01')))
        self.assertTrue(gate.defer('rag_search',dict(lookup,query_text='新政策')))

    def test_control_must_return_current_evidence(self):
        v=self.events['E06']['online_visible']
        gate=Gate(v,{})
        gate.before_turn({}, {})
        hits={}
        for step in v['rag_steps']:
            key=step['step_id']
            gate.defer('rag_search',dict(step_id=key,**step['rag_filters']))
            hits[key]={'items':[{'source':'reference'}]}
        gate.before_turn(hits,{})
        self.assertTrue(gate.defer('sql_query',v['sql_steps'][0]))

    def test_notice_after_rank(self):
        event=self.events['E12']
        v=event['online_visible']
        gate=Gate(v,{})
        rank=v['sql_steps'][0]
        extra=event['eval_only']['target_sql_steps'][-1]
        gate.before_turn({}, {})
        gate.defer('sql_query',rank)
        gate.before_turn({},{rank['step_id']:{'rows':[['RG02',.35]]}})
        gate.defer('rag_search',dict(step_id='notice',domain='supply',sub_topic='region_sla',region_scope='RG02'))
        self.assertTrue(gate.defer('sql_query',extra))
        gate.before_turn({'notice':{'items':[{'region_scope':'RG02','source':'current'}]}},{})
        self.assertIsNone(gate.defer('sql_query',extra))

    def test_held_or_replaced_answers_preserve_online_schedule(self):
        for event in self.events.values():
            def simulate(e):
                view=e['online_visible']
                log={}
                gate=Gate(view,log)
                gate.before_turn({}, {})
                for s in view['sql_steps']:
                    gate.defer('sql_query',s)
                for s in view['rag_steps']:
                    gate.defer('rag_search',dict(step_id=s['step_id'],**s['rag_filters']))
                return gate.prompt(),log
            clean={'online_visible':event['online_visible']}
            self.assertEqual(simulate(event),simulate(clean))
            self.assertEqual(simulate(event),simulate(dict(clean,eval_only={'truth_target':'altered'})))

    def test_balanced_pairs(self):
        from .paired_check import schedule
        cases=schedule()
        self.assertEqual(len(cases),33)
        self.assertEqual(sum(s['arm']=='Full-Reexec' for s in cases),18)
        for i,s in enumerate(cases):
            self.assertEqual(s['modes'],[bool(i%2),not i%2])

    def test_execution_not_just_prompt(self):
        # Same raw request stream across arms. No offline truth is supplied to the executor.
        v=self.events['E06']['online_visible']
        sql=dict(step_id='x',sql=v['sql_steps'][0]['sql'])
        rags=[dict(step_id=s['step_id'],query_text='policy',**s['rag_filters']) for s in v['rag_steps']]
        def turn(*calls):
            tools=[dict(id=str(i),function=dict(name='sql_query' if 'sql' in a else 'rag_search',
                      arguments=json.dumps(a))) for i,a in enumerate(calls)]
            return dict(choice=dict(message=dict(role='assistant',tool_calls=tools)),latency_ms=1)
        for arm in eng.ARMS_ALL:
            client=Mock()
            client.chat.side_effect=[turn(*rags,sql),turn(sql),turn()]
            ex=eng.Exp3Executor(contract=self.c,docs_v0=self.docs,docs_by_eid=self.ch,retriever=Mock(),llm_client=client)
            ex.gate_factory=Gate
            ex._build_public_table_schema=Mock(return_value={})
            ex._run_sql_step=Mock(return_value=dict(columns=[],rows=[[1]]))
            ex._run_rag_step=Mock(return_value=dict(items=[{'source':'current'}],doc_ids=[]))
            log={}
            ex._autonomous_plan_and_execute(arm=arm,online_visible=v,state=Mock(rag_by_slot={},sql_by_slot={}),active_docs=[],log=log)
            self.assertEqual(ex._run_sql_step.call_count,1)
            self.assertEqual(log['deferred'],1)
            self.assertEqual(log['ordering'][-1]['turn'],2)
