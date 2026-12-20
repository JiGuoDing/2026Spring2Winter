from unittest import TestCase
from types import SimpleNamespace
from .runtime import EXP,read
from .test_policy_guard import evidence


VALID=('总账 350 元。\n合同专项全币种原值合计 3 笔 123.45，未折算。\n'
       '其中人民币子集 2 笔 78.90 元。\n细则要求复核，缺乏匹配证据，尚未完成逐笔交叉复核。')


def visible(e):
    # The frozen fixture predates the public clarification of the two currency scopes.
    online=read(EXP/f'events/{e}.json')['online_visible']
    online['question']+='总账按有效人民币口径。专项审计独立覆盖全币种有效记录，按4月原值核对笔数和金额，不做汇率换算。'
    return online


def session(extra=True):
    from .answer_guard import AnswerGate
    client=SimpleNamespace(turns=[])
    g=AnswerGate(visible('E16'),{},client)
    g.before_turn({},{})
    rag=dict([evidence(g,'finance','audit_threshold','当月待处理合同金额超过 50 元须开展合同专项审查'),
              evidence(g,'finance','audit_detail','与未完结合同进行交叉复核'),
              evidence(g,'finance','finance_standard','总账仅统计人民币')])
    g.before_turn(rag,{})
    sql={}
    for key in (['all','subset']if extra else ['all']):
        query="SELECT COUNT(*) AS cnt, ROUND(SUM(net_amount), 2) AS amt FROM fact_contracts WHERE date_key BETWEEN 20240401 AND 20240430 AND status_code = 'pending' AND is_deleted=0"
        if key=='subset':
            query+=" AND currency_code = 'CNY'"
        assert not g.defer('sql_query',dict(step_id=key,sql=query))
        sql[key]=dict(columns=['cnt','amt'],rows=[[3,123.45] if key=='all' else [2,78.9]])
    g.before_turn(rag,sql)
    def submit(text):
        client.turns.append(dict(choice=dict(message=dict(content=text))))
        return g.final_feedback(rag,sql)
    return g,submit


class AnswerQuality(TestCase):
    def test_error_replay(self):
        g,submit=session(False)
        self.assertTrue(submit('待处理合同合计 123.45 CNY，已完成明细核对和交叉复核。'))
        self.assertFalse(g.terminal)

    def test_no_currency_bleed(self):
        for unit in (' CNY',' 元','人民币'):
            g,submit=session()
            self.assertTrue(submit(VALID.replace('123.45','123.45'+unit)))

    def test_mixed_value_cannot_trigger_threshold(self):
        g,submit=session()
        self.assertTrue(submit(VALID.replace('，未折算','，超过50元门槛，未折算')))

    def test_linkage_is_not_completed(self):
        for claim in ('已对发票和合同进行了交叉复核。','已完成合同专项审计。','已核对每笔合同明细。'):
            g,submit=session()
            self.assertTrue(submit(VALID+claim),claim)

    def test_allow_limit_and_single_correction(self):
        g,submit=session()
        self.assertTrue(submit(VALID.replace('尚未完成','已完成')))
        g.before_turn({},{})
        self.assertIsNone(submit(VALID))
        self.assertFalse(g.terminal)
        self.assertEqual(len(g.policy['feedback']),1)

    def test_fail_closed(self):
        g,submit=session()
        for _ in range(2):
            self.assertTrue(submit('已完成逐笔交叉复核'))
            g.before_turn({},{})
        self.assertTrue(g.terminal)

    def test_no_special_review(self):
        from .answer_guard import AnswerGate
        c=SimpleNamespace(turns=[dict(choice=dict(message=dict(content='政策明确免审，未开展合同专项。')))])
        g=AnswerGate(visible('E17'),{},c)
        g.before_turn({},{})
        self.assertIsNone(g.final_feedback({},{}))
