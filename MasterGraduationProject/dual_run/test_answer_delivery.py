from unittest import TestCase
from unittest.mock import patch
import json
from .runtime import Client
from .test_answer_guard import session,VALID


class ToolEvidence(TestCase):
    def test_tag_live_result_without_editing_values(self):
        from .answer_delivery import EvidenceClient
        c=EvidenceClient.__new__(EvidenceClient)
        query="SELECT COUNT(*) AS cnt, ROUND(SUM(net_amount),2) AS amt FROM fact_contracts WHERE status_code='pending'"
        messages=[dict(role='assistant',tool_calls=[
            dict(id=key,function=dict(name='sql_query',arguments=json.dumps(dict(step_id=key,sql=sql))))
            for key,sql in [('x',query),('y',query+" AND currency_code='CNY'")]])]
        items=[dict(columns=['cnt','amt'],rows=[v]) for v in [[13,22.86],[3,4.64]]]
        messages.extend(dict(role='tool',tool_call_id=k,content=json.dumps(obj))for k,obj in zip('xy',items))
        frozen=json.dumps(messages)
        with patch.object(Client,'chat',return_value={})as send:
            c.chat(messages=messages,tools=[{}])
            delivered=send.call_args.kwargs['messages']
        self.assertEqual(json.dumps(messages),frozen)
        for n,(msg,label)in enumerate(zip(delivered[1:],['全币种','人民币'])):
            obj=json.loads(msg['content'])
            self.assertIn(label,obj.pop('scope_note'))
            self.assertEqual(obj,items[n])

    def test_interleaved_tool_calls_and_errors(self):
        from .answer_delivery import annotate
        calls=[dict(id='a',function=dict(name='sql_query',arguments=json.dumps(dict(
            sql="SELECT COUNT(*) as cnt,SUM(net_amount) AS amt FROM fact_contracts WHERE status_code='pending'"))))]
        messages=[dict(role='assistant',tool_calls=calls),
                  dict(role='tool',tool_call_id='a',content=json.dumps(dict(error='query failed'))),
                  dict(role='assistant',tool_calls=[]),
                  dict(role='tool',tool_call_id='a',content=json.dumps(dict(columns=['cnt','amt'],rows=[[3,21.3]])))]
        self.assertEqual(annotate(messages),messages)

    def test_wrong_value_does_not_become_authoritative(self):
        _,submit=session()
        self.assertTrue(submit(VALID.replace('123.45','678.90')))
        self.assertTrue(submit(VALID.replace('78.90','65.40')))

    def test_book_values_are_paired(self):
        from .answer_delivery import ledger_issues
        books={'2024-04 回款总账，人民币':[250,1749742.39]}
        self.assertTrue(ledger_issues('4 月回款 689,613 笔 465,511,284.99',books))
        self.assertTrue(ledger_issues('4 月回款 250 笔 24.30。2 月发票 33 笔 1,749,742.39',books))
        self.assertFalse(ledger_issues('2024-04 回款 250 笔 1,749,742.39 元',books))

    def test_explicit_month_and_business_mismatch(self):
        from .answer_delivery import ledger_issues
        books={'2024-04 回款总账，人民币':[250,1749742.39]}
        self.assertTrue(ledger_issues('二月发票 250 笔 1,749,742.39 元',books))
        self.assertTrue(ledger_issues('2024-02 回款 250 笔 1,749,742.39 元',books))
        self.assertFalse(ledger_issues('2024-04 回款 250 笔 1,749,742.39 元',books))

    def test_withdrawn_obligation(self):
        from .answer_delivery import retired_requirement
        policy='转为取消回款汇总，按原值报告。'
        self.assertTrue(retired_requirement('尚未完成逐笔交叉复核，需将单据列为后续事项。',policy))
        self.assertFalse(retired_requirement('本次无需逐笔交叉复核。',policy))
        self.assertFalse(retired_requirement('尚未完成逐笔交叉复核。',policy+'须逐笔交叉复核。'))

    def test_correct_amount_feedback(self):
        from .answer_delivery import GroundedGate
        g,submit=session()
        self.assertTrue(submit(VALID.replace('123.45','800.00')))
        message=GroundedGate.reminder(g)
        self.assertIn('123.45',message)
        self.assertIn('78.90',message)
        self.assertNotIn('800.00',message)
