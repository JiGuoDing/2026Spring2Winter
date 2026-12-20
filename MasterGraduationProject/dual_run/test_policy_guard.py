"""Online evidence only. These tests require neither SQLite snapshots nor inference."""
from unittest import TestCase
from .policy_guard import PolicyGate,conflicting_filters
from .runtime import EXP,read


def gate(code):
    obj=PolicyGate(read(EXP/f'events/{code}.json')['online_visible'],{})
    obj.before_turn({},{})
    return obj


def evidence(g,domain,topic,text,source='current'):
    sid=next(k for k,v in g.rag.items()if v['rag_filters']['sub_topic']==topic)
    g.requests[sid]=('rag_search',dict(domain=domain,sub_topic=topic))
    return sid,{'items':[dict(domain=domain,sub_topic=topic,text=text,source=source,permission=g.permission,
                             doc_id='policy',version=2)]}


def ready(g,text,source='current'):
    docs=dict([evidence(g,'sales','refund_policy',text,source),evidence(g,'sales','tax_compliance','按最新政策复核')])
    g.before_turn(docs,{})


def submit(g,table,expr):
    return g.defer('sql_query',dict(sql=f'SELECT COUNT(*) FROM {table} WHERE '+expr,step_id='generated_'+table))


class Controls(TestCase):
    def test_batch_and_corrected_sql(self):
        g=gate('E04')
        ready(g,'退款与退货改为全币种合并，含作废标识待复核')
        for table in ('fact_returns','fact_refunds'):
            self.assertTrue(submit(g,table,'is_deleted = 0'))
        self.assertEqual(1,len(set(x['turn'] for x in g.policy['feedback'])))
        self.assertFalse(g.terminal)
        g.before_turn({}, {})
        for table in ('fact_returns','fact_refunds'):
            self.assertFalse(submit(g,table,'date_key BETWEEN 20240424 AND 20240430'))
        g.before_turn({}, {k:dict(rows=[[101]])for k in g.requests})
        self.assertFalse(g.final_feedback({},{}))

    def test_currency_only(self):
        g=gate('E05')
        ready(g,'改为全币种合并，仍为有效记录')
        self.assertFalse(submit(g,'fact_returns','is_deleted=0'))
        self.assertTrue(submit(g,'fact_refunds',"currency_code='CNY'"))

    def test_window_only(self):
        g=gate('E06')
        ready(g,'扩大为 30 天。仍采用人民币有效口径。')
        self.assertFalse(submit(g,'fact_refunds',"currency_code='CNY' AND is_deleted=0"))

    def test_reference_cannot_trigger_rule(self):
        g=gate('E06')
        ready(g,'全币种合并，含作废标识','reference')
        self.assertIn('rag_t2_policy',submit(g,'fact_returns','is_deleted=0'))
        self.assertFalse(g.policy['feedback'])
        self.assertFalse(g.docs.get(('sales','refund_policy')))

    def test_ambiguous_and_unrelated(self):
        for expr in ('a.is_deleted=0 OR a.is_deleted=1','coalesce(is_deleted,0)=0','is_deleted=0 /* comment */'):
            self.assertEqual(([],True),conflicting_filters('select count(*) from fact_returns a where '+expr,True,True))
        self.assertEqual(([],False),conflicting_filters('select count(*) from fact_orders where is_deleted=0',True,True))

    def test_repeat_is_failure(self):
        g=gate('E06')
        ready(g,'含作废标识')
        for _ in range(2):
            self.assertTrue(submit(g,'fact_returns','is_deleted=0'))
            g.before_turn({},{})
        self.assertTrue(g.terminal)
        self.assertIn('model_failure',g.log)

    def test_evidence_at_final(self):
        g=gate('E18')
        docs=dict([evidence(g,'finance','audit_threshold','须开展中风险合同专项审查')])
        g.before_turn(docs,{})
        self.assertFalse(submit(g,'fact_contracts',"status_code='pending'"))
        g.before_turn(docs,{'generated_fact_contracts':{'rows':[[55,700000]]}})
        self.assertTrue(g.final_feedback(docs,{}))
        docs.update([evidence(g,'finance','audit_detail','核对合同金额')])
        g.before_turn(docs,{})
        self.assertFalse(g.final_feedback(docs,{}))
        self.assertFalse(g.terminal)

    def test_retired_contract(self):
        for text in ('无需开展中风险合同专项审查','合同专项切换为取消回款专项'):
            g=gate('E16')
            docs=dict([evidence(g,'finance','audit_threshold',text)])
            g.before_turn(docs,{})
            g.need.add('contract')
            self.assertFalse(g.final_feedback(docs,{}))

    def test_final_limit(self):
        g=gate('E16')
        g.before_turn(dict([evidence(g,'finance','audit_threshold','应做合同专项')]),{})
        g.need.add('contract')
        g.turn=16
        self.assertTrue(g.final_feedback({},{}))
        self.assertTrue(g.terminal)
