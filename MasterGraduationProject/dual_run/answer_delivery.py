"""Attach descriptive labels to the actual tool results. No oracle or answer rewriting."""
import json
import re
from .runtime import Client,eng
from .answer_guard import AnswerGate,scope,amounts
from . import overview_delivery as overview


LABELS={
    'contract':'待处理合同，全币种原值合计，未折算，不标货币单位',
    'cny':'待处理合同，人民币子集，仅用于人民币门槛核验',
    'cancelled':'取消回款，全币种原值合计，未折算，不标货币单位',
}
BOOKS={'invoices':'发票','costs':'成本','payments':'回款'}


def label(sql):
    key=scope(sql)
    if key:
        return LABELS[key]
    code=eng.executor._mask(sql)
    if (len(re.findall(r'\bselect\b',code,re.I))!=1 or
            re.search(r'\b(?:join|union|or|group|intersect|except|status_code)\b',code,re.I) or
            not re.search(r"\bcurrency_code\s*=\s*'CNY'",sql,re.I)):
        return None
    table=re.search(r'\bfrom\s+fact_(invoices|costs|payments)\b',code,re.I)
    date=re.search(r'\bdate_key\s+between\s+(\d{6})\d\d\s+and\s+\1\d\d\b',code,re.I)
    if table and date:
        value=date[1]
        return value[:4]+'-'+value[4:]+' '+BOOKS[table[1].lower()]+'总账，人民币'


def annotate(messages):
    # Resolve per assistant turn, even if tool IDs reoccur in later turns.
    result=[]
    calls={}
    for m in messages:
        if m['role']=='assistant':
            calls={}
            for call in m.get('tool_calls') or []:
                f=call['function']
                if f['name']!='sql_query':
                    continue
                try:
                    args=json.loads(f['arguments'])
                    note=label(args['sql'])
                except (KeyError,TypeError,ValueError):
                    continue
                if note:
                    calls[call['id']]=note
        if m['role']=='tool' and m.get('tool_call_id') in calls:
            data=json.loads(m['content'])
            if data.get('columns')==['cnt','amt'] and len(data.get('rows',[]))==1:
                data['scope_note']=calls[m['tool_call_id']]
                m=dict(m,content=json.dumps(data,ensure_ascii=False))
        result.append(m)
    return result


class EvidenceClient(Client):
    def chat(self,*,messages,tools=None,**kw):
        return super().chat(messages=annotate(messages)if tools else messages,tools=tools,**kw)


def corresponding(name,n,line):
    if not re.search(r'(?<![\d.])'+str(n)+r'(?![\d.])',line):
        return False
    # Rows in a multi-column table may inherit their subject from the header.
    subjects=set(re.findall('发票|成本|回款',line))
    months={int(v)for v in re.findall(r'(?:20\d\d[-年/]|(?<!\d)(?=\d{1,2}\s*月))(\d{1,2})(?!\d)',line)}
    return (not subjects or any(v in name for v in subjects)) and (not months or int(name[5:7])in months)


def ledger_issues(text,books):
    notes=[]
    for name,(n,value) in books.items():
        lines=amounts(text,value)
        if not any(corresponding(name,n,s)for s in lines):
            notes.append(name+'的笔数和金额未完整对应工具结果')
    return notes


def retired_requirement(text,policy):
    if '取消' not in policy or re.search('逐笔|交叉复核',policy):
        return False
    for sentence in re.split('[。；\\n]',text):
        if re.search('无需|不要求|无须|未要求|没有要求|不涉及',sentence):
            continue
        if (re.search('逐笔|交叉复核',sentence)
                and re.search('尚未完成|需要|需将|须|应当|待办|后续|已完成|已进行',sentence)):
            return True
    return False


class GroundedGate(AnswerGate):
    def __init__(self,online,log,client):
        super().__init__(online,log,client)
        self.books={}
        self.overview={}

    def prompt(self):
        if self.task=='T5':
            return super().prompt()+overview.RULES
        addition=('\n总账请每个统计项独立写一行，明确月份与业务名称，逐项原样引用工具返回的 cnt 笔数、amt 金额。'
                  '工具的 scope_note 标识对应范围。不要重算、合并或跨行引用。'
                  '仅在现行细则要求发票和合同交叉复核时说明该项待办，免审或取消回款时不要讨论旧专项。')
        return super().prompt()+(addition if self.finance else '')

    def before_turn(self,rag,sql):
        if self.task=='T5':
            for key,(name,args) in self.requests.items():
                if name=='sql_query' and key in sql:
                    value=sql[key]
                    if not value.get('error') and not value.get('truncated'):
                        overview.observe(self.overview,args['sql'],value.get('columns',[]),value.get('rows',[]))
        if self.finance:
            for key,(name,args) in self.requests.items():
                if name!='sql_query' or key not in sql:
                    continue
                obj=sql[key]
                note=label(args['sql'])
                if (note and '总账'in note and obj.get('columns')==['cnt','amt'] and
                        not obj.get('error') and not obj.get('truncated') and len(obj['rows'])==1):
                    self.books[note]=obj['rows'][0]
        super().before_turn(rag,sql)

    def reminder(self):
        # Only rows actually seen by the model. Never consult answer keys.
        entries={**getattr(self,'books',{}),**{LABELS[k]:v for k,v in self.values.items()}}
        return '\n'.join(f'{name}，工具返回 {n} 笔，金额 {v:.2f}'for name,(n,v)in entries.items())

    def feedback(self,issues,step,sql=None):
        msg=super().feedback(issues,step,sql)
        if step=='answer' and (self.values or self.books) and not self.terminal:
            msg+='\n请根据已收到的工具结果纠正草稿，保留总账每项笔数和金额。\n'+self.reminder()
            msg+='\n专项单列一行填写“全币种原值合计 … 笔，…（未折算）”，保留括号说明。'
            if 'cny' in self.values:
                msg+='\n另起一行填写人民币子集笔数、金额与判定依据。只做了汇总时，按现行细则区分待办和已完成事项。'
            elif 'cancelled'in self.values:
                msg+='\n按本轮取消回款政策结束报告，勿沿用已退出的审计要求。'
        return msg

    def final_feedback(self,rag,sql):
        result=super().final_feedback(rag,sql)
        if self.task=='T5' and not result:
            text=self.client.turns[-1]['choice']['message'].get('content') or ''
            check=overview.record(text,self.overview,self.turn)
            self.checks.append(check)
            if check['issues']:
                feedback=self.feedback(check['issues'],'answer')
                return feedback if self.terminal else feedback+'\n'+overview.reminder(self.overview)
            return None
        if not self.finance or not self.checks or self.checks[-1]['turn']!=self.turn:
            return result
        record=self.checks[-1]
        record['books']=self.books.copy()
        problems=ledger_issues(self.client.turns[-1]['choice']['message'].get('content') or '',self.books)
        policy=' '.join(self.docs.get(('finance','audit_threshold'),[]))
        if 'cancelled'in self.values and retired_requirement(self.client.turns[-1]['choice']['message'].get('content') or '',policy):
            problems.append('当前取消回款政策只要求汇总，不得增设逐笔核对义务。删除与该专项无关的交叉复核及待办。')
        if problems:
            record['issues'].extend(problems)
            if result:
                return result+'\n'+'。'.join(problems)
            return self.feedback(record['issues'],'answer')
        return result
