import json
import unittest
from unittest.mock import Mock
from .runtime import eng, old
from .overview_gate import FixedOverviewGate
from .overview_policy import OverviewGate
from .dependencies import Gate


class OverviewTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.c,cls.docs,cls.ch,cls.events=old._load_dataset()

    def test_unchanged_inputs_and_other_tasks(self):
        for event in self.events.values():
            view=event['online_visible']
            a,b=Gate(view,{}),FixedOverviewGate(view,{})
            self.assertEqual(a.prompt(),b.prompt())
            if view['task_id']=='T5':
                continue
            for name,steps in [('sql_query',view['sql_steps']),('rag_search',view['rag_steps'])]:
                for step in steps:
                    self.assertEqual(a.defer(name,step),b.defer(name,step))
            self.assertEqual(a.log,b.log)

    def test_wrong_scope_branch_or_identifier_waits(self):
        v=self.events['E15']['online_visible']
        gate=FixedOverviewGate(v,{})
        gate.before_turn({}, {})
        sales,stock,refund=v['sql_steps']
        overview,policy,warehouse=v['rag_steps']
        def lookup(s):
            return dict(step_id=s['step_id'],query_text=s['query_text'],**s['rag_filters'])
        for s in (dict(sales,branch='dynamic'),dict(stock,step_id='other'),
                  dict(stock,sql=stock['sql'].replace('CNY','USD')),refund):
            self.assertTrue(gate.defer('sql_query',s))
        for s in (dict(lookup(overview),permission='admin'),dict(lookup(overview),store_scope='101'),
                  dict(lookup(overview),query_text='other'),lookup(warehouse)):
            self.assertTrue(gate.defer('rag_search',s))
        self.assertIsNone(gate.defer('rag_search',lookup(policy)))
        self.assertTrue(gate.defer('sql_query',refund))
        gate.before_turn({policy['step_id']:{'items':[{'source':'current'}]}},{})
        self.assertIsNone(gate.defer('sql_query',refund))

    def test_existing_reads_wait_for_policy_but_new_sql_needs_notice(self):
        v=self.events['E13']['online_visible']
        gate=OverviewGate(v,{})
        gate.before_turn({}, {})
        refund=v['sql_steps'][-1]
        policy,rule=[dict(step_id=s['step_id'],query_text=s['query_text'],**s['rag_filters'])
                     for s in v['rag_steps'][1:]]
        notice=dict(step_id='notice',domain='ops',sub_topic='warehouse_exception',query_text='notice')
        dynamic=dict(refund,step_id='new',sql='SELECT COUNT(*) FROM fact_shipments')
        self.assertIsNone(gate.defer('rag_search',policy))
        self.assertTrue(gate.defer('rag_search',rule))
        self.assertTrue(gate.defer('sql_query',refund))
        self.assertEqual(gate.log['ordering'][-1]['wait'],[policy['step_id']])
        rag={policy['step_id']:{'items':[{'source':'current'}]}}
        gate.before_turn(rag,{})
        self.assertIsNone(gate.defer('rag_search',rule))
        self.assertIsNone(gate.defer('sql_query',refund))
        self.assertIsNone(gate.defer('rag_search',notice))
        self.assertTrue(gate.defer('rag_search',dict(rule,region_scope='RG01')))
        self.assertTrue(gate.defer('sql_query',dict(refund,sql=refund['sql']+' LIMIT 1')))
        self.assertTrue(gate.defer('sql_query',dynamic))
        self.assertEqual(gate.log['ordering'][-1]['wait'],['ops/warehouse_exception'])
        rag['notice']={'items':[{'source':'current'}]}
        gate.before_turn(rag,{})
        self.assertIsNone(gate.defer('sql_query',dynamic))

    def test_notice_alone_cannot_activate_previous_branch(self):
        v=self.events['E13']['online_visible']
        gate=OverviewGate(v,{})
        gate.before_turn({}, {})
        gate.defer('rag_search',dict(step_id='notice',domain='ops',sub_topic='warehouse_exception'))
        gate.before_turn({'notice':{'items':[{'source':'current'}]}},{})
        self.assertTrue(gate.defer('sql_query',v['sql_steps'][-1]))
        self.assertEqual(gate.log['ordering'][-1]['wait'],[v['rag_steps'][1]['step_id']])

    def test_same_turn_fixed_reads_all_arms(self):
        def turn(*args):
            tc=[dict(id=str(i),function=dict(name='sql_query' if 'sql' in item else 'rag_search',
                arguments=json.dumps(item))) for i,item in enumerate(args)]
            return dict(choice=dict(message=dict(role='assistant',tool_calls=tc)),latency_ms=1)
        for eid in ('E13','E14','E15'):
            v=self.events[eid]['online_visible']
            stock,refund=v['sql_steps'][1:]
            overview,policy,warehouse=[dict(step_id=s['step_id'],query_text=s['query_text'],**s['rag_filters'])
                                        for s in v['rag_steps']]
            controls=[policy]
            if eid=='E13':
                controls.append(dict(step_id='notice',query_text='notice',domain='ops',sub_topic='warehouse_exception'))
            for arm in eng.ARMS_ALL:
                client=Mock()
                client.chat.side_effect=[turn(*controls,stock,overview,refund,warehouse),turn(refund),turn()]
                ex=eng.Exp3Executor(contract=self.c,docs_v0=self.docs,docs_by_eid=self.ch,
                                    retriever=Mock(),llm_client=client)
                ex.gate_factory=FixedOverviewGate
                ex._build_public_table_schema=Mock(return_value={})
                ex._run_sql_step=Mock(return_value=dict(columns=[],rows=[[1]]))
                ex._run_rag_step=Mock(return_value=dict(items=[{'source':'current'}],doc_ids=[]))
                log={}
                ex._autonomous_plan_and_execute(arm=arm,online_visible=v,state=Mock(rag_by_slot={},sql_by_slot={}),
                                               active_docs=[],log=log)
                self.assertEqual([call.kwargs['st']['step_id'] for call in ex._run_sql_step.call_args_list],
                                 [stock['step_id'],refund['step_id']])
                self.assertEqual(ex._run_rag_step.call_count,len(controls)+1)
                self.assertEqual(log['deferred'],2)
                self.assertEqual(log['missing_controls'],[])
                self.assertEqual([s['turn'] for s in log['fixed_before_control']],[1,1])
