"""Small regression tests for both generation paths of the operating overview."""
from types import SimpleNamespace
from pathlib import Path
import unittest
from . import overview_delivery as overview,retention,experiment3 as trial,model
from .answer_delivery import GroundedGate

SQL={'sales':['SELECT * FROM fact_sales_daily',['cnt','net_total'],[[19,3110.60]]],
     'inventory':['SELECT * FROM fact_inventory_snapshot',['cnt','qty_total'],[[12,97]]],
     'refund':['SELECT * FROM fact_refunds',['net_total','cnt'],[[40.21,4]]]}
OK='销售 19 笔，净额 3,110.60 元\n库存 12 条，数量 97\n退款 4 笔，净额 40.21 元'


class Fake:
    def __init__(self,*drafts):
        self.turns=[]
        self.drafts=iter(drafts)

    def chat(self,*,messages,max_tokens):
        assert max_tokens==16384
        assert '背景噪声' not in messages[0]['content']
        choice=dict(message=dict(content=next(self.drafts)),finish_reason='stop')
        self.turns.append(dict(choice=choice,latency_ms=25))
        return self.turns[-1]


class OverviewEvidence(unittest.TestCase):
    def setUp(self):
        self.data=dict(sql=SQL,rag={'policy':[dict(text='背景噪声',source='reference')]})
        self.values=overview.collect(self.data)

    def test_numbers_and_units(self):
        self.assertEqual(overview.issues(OK,self.values),[])
        for fault in [OK.replace('12 条',''),OK.replace('19 笔','119 笔'),
                      OK.replace('12 条','12 件'),OK.replace('97','97 元'),
                      OK.replace('40.21','40.211'),OK.replace('3,110.60','-3,110.60'),
                      OK.replace('销售','旧数'),OK+'\n均为实时查询结果',
                      OK+'\n发货按人民币筛选',OK+'\n依据 arc_note_11']:
            self.assertTrue(overview.issues(fault,self.values),fault)
        self.assertFalse(overview.issues(OK+'\n发货不按币种过滤',self.values))
        self.assertFalse(overview.issues(OK.replace('库存 12 条，数量 97','库存\n记录笔数 12 条\n数量 97'),self.values))

    def test_fail_closed_without_evidence(self):
        empty={}
        overview.observe(empty,'SELECT * FROM fact_inventory_snapshot',['cnt','qty_total'],[])
        self.assertEqual(empty,{})
        self.assertTrue(overview.issues(OK,empty))

    def test_correction_once_then_admission(self):
        result=overview.historical(Fake(OK.split('\n',1)[1],OK),'问题',self.data)
        self.assertEqual(result['answer'],OK)
        self.assertTrue(result['cacheable'])
        self.assertEqual(len(result['overview_checks']),2)
        self.assertEqual(sum(t['latency_ms']for t in result['overview_turns']),50)

    def test_failed_draft_is_retained_but_not_cacheable(self):
        result=overview.historical(Fake('缺少销售','缺少销售'),'问题',self.data)
        self.assertFalse(result['cacheable'])
        self.assertEqual(len(result['overview_checks']),2)
        state=SimpleNamespace(rag_by_slot={},sql_by_slot={})
        from .runtime import digest
        result.update(evidence=digest(retention.public(state)),question='问题')
        items=retention.objects({'T5':state},{'T5':result})
        self.assertNotIn('T5/resp',items)

    def test_live_feedback_reads_tool_results_only(self):
        c=Fake()
        ov=dict(task_id='T5',permission='staff',sql_steps=[],rag_steps=[],notification={'changed_docs':[]})
        gate=GroundedGate(ov,{},c)
        values={}
        for key,(sql,cols,rows)in SQL.items():
            values[key]=dict(columns=cols,rows=rows)
            gate.requests[key]=('sql_query',dict(sql=sql))
        gate.before_turn({},values)
        c.turns.append(dict(choice=dict(message=dict(content=OK.replace('12 条','')))))
        feedback=gate.final_feedback({},values)
        self.assertIn('库存',feedback)
        self.assertIn('12',feedback)
        gate.before_turn({},values)
        c.turns.append(dict(choice=dict(message=dict(content=OK))))
        self.assertIsNone(gate.final_feedback({},values))
        self.assertEqual(gate.checks[-1]['issues'],[])

    def test_old_omissions_are_detected_without_penalizing_split_rows(self):
        from .overview_review import historical
        rows=historical()
        self.assertEqual(len(rows),12)
        for row in rows:
            missing='库存' if row['question']=='E15' else '销售'
            self.assertEqual(len(row['missing']),1)
            self.assertIn(missing,row['missing'][0])
            self.assertTrue(any(missing in x for x in row['issues']))

    def test_subset_cannot_be_formal(self):
        self.assertRaises(ValueError,trial.overview_schedule,Path('normal'),'short',True)
        self.assertRaises(ValueError,trial.overview_schedule,Path('heavy'),'autonomous',False)
        self.assertRaises(ValueError,trial.overview_schedule,Path('normal'),'controlled',False)

    def test_bad_port_refused_before_connection(self):
        for port in (0,65536,'8000',True):
            self.assertRaises(ValueError,model.launch,Path('.'),[1,2],remote_port=port)
