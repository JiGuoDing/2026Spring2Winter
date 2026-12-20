"""Opt-in answer checks against model-visible results, never reference answers."""
import re
from .policy_guard import PolicyGate
from .runtime import digest,eng


REPORT_RULES="""
最终报告严格区分总账、专项汇总与政策要求。总账用人民币，专项保持全币种有效原值统计。
仅在当前政策要求合同专项且门槛为人民币时，在原有全部查询之外另用一个新步骤，
复制待处理合同统计的查询，保持期间、状态、有效条件及 cnt、amt 列，只增加人民币币种过滤，使用独立 step_id。
保留原全币种查询与当前专项细则。门槛判断单独依据人民币子集，不把不同币种相加后与元比较。
在报告中将专项统计单列一行，写“全币种原值合计 … 笔，…（未折算）”，金额不标元或任何币种。
如有门槛核验，另起一行列人民币子集的笔数、金额和判断依据。金额保留两位小数。
细则写的是要求。只有汇总时说明缺少经验证的逐笔对应证据，明确写“尚未完成逐笔交叉复核”，
把需核对的单据列为后续事项，不能声称已完成明细核对、审计通过或已发现逐笔问题。
免审或改查其他专项时遵从当前政策，不追加合同统计或合同细则。
"""


def scope(sql):
    code=eng.executor._mask(sql)
    if not re.search(r'\bfact_(?:contracts|payments)\b',code,re.I):
        return None
    if re.search(r'\b(?:join|union|or|group|except|intersect)\b',code,re.I):
        return None
    if not (re.search(r'\bcount\s*\(',code,re.I) and re.search(r'\bsum\s*\(',code,re.I)):
        return None
    if re.search(r'\bfact_contracts\b',code,re.I) and re.search(r"\bstatus_code\s*=\s*'pending'",sql,re.I):
        if not re.search(r'\bcurrency_code\b',code,re.I):
            return 'contract'
        if re.search(r"\bcurrency_code\s*=\s*'CNY'",sql,re.I):
            return 'cny'
    if (re.search(r'\bfact_payments\b',code,re.I) and re.search(r"\bstatus_code\s*=\s*'cancelled'",sql,re.I)
            and not re.search(r'\bcurrency_code\b',code,re.I)):
        return 'cancelled'
    return None


def amounts(text,amount):
    # Preserve sentence boundaries. Strip only digit grouping commas.
    clean=re.sub(r'(?<=\d),(?=\d{3}(?:\D|$))','',text.replace('*','').replace(chr(96),''))
    value=f'{amount:.2f}'
    return [s.strip() for s in re.split(r'[。；;\n]',clean) if re.search(r'(?<![\d.])'+re.escape(value)+r'(?!\d)',s)]


def has_count(s,n):
    return bool(re.search(r'(?<![\d.])'+str(n)+r'(?![\d.])',s))


def claims(text):
    # A negative disclosure cannot excuse an affirmative claim elsewhere.
    clean=re.sub(r'[\s*_]','',text)
    limitation=bool(re.search(r'(?:未能|未|无法|不能|不足以|尚待|待补充|待进行|有待)[^。，；！？]{0,18}(?:逐笔|明细|交叉复核)',clean))
    clean=re.sub(r'(?:尚未|未能|没有|并未|不代表|不能声称|无法|不可)(?:进行|完成|核实|确认|证明|认定|已|过|了)*','',clean)
    action=r'(?:交叉(?:复核|核对|验证|审查)|明细(?:核查|核对|复核)|逐笔(?:对应|匹配|核验|复核|核对)|合同专项(?:审计|审查)|专项审计|每笔合同明细)'
    done=r'(?:已|完成了|进行了|执行了|开展了|落实了|通过了|确认了)'
    unsupported=bool(re.search(done+r'[^。，；！？]{0,36}'+action+'|'+action+r'[^。，；！？]{0,6}(?:已完成|通过|无异常|一致)',clean))
    return limitation,unsupported


def issues(text,values,threshold,cross):
    findings=[]
    for key in ('contract','cancelled'):
        if key not in values:
            continue
        n,v=values[key]
        lines=amounts(text,v)
        if not lines or not any('全币种' in s and '原值' in s and has_count(s,n) for s in lines):
            findings.append('专项请单列一行列出全币种原值合计的笔数、两位小数金额及未折算说明')
        if not re.search('(?:未|不)(?:经|进行|做|作)?(?:汇率)?(?:折算|换算)',text):
            findings.append('明确专项未折算')
        if any(re.search('人民币|CNY|RMB|美元|港币|元|￥|¥|超过|高于|低于|阈值|门槛',s,re.I)for s in lines):
            findings.append('全币种原值不可标注单币种单位或用于人民币门槛比较，判定依据另起一行')
    if 'contract'in values:
        if threshold:
            if 'cny'not in values:
                findings.append('请另查同期间同状态的人民币有效合同子集，保留原统计，仅增加币种过滤')
            else:
                n,v=values['cny']
                if not any(has_count(s,n) and re.search('人民币|CNY',s,re.I)for s in amounts(text,v)):
                    findings.append('另列人民币合同子集的笔数及两位小数金额，以该子集核对元门槛')
        if cross:
            limited,over=claims(text)
            if over or not limited:
                findings.append('汇总不能证明已做明细核对。删除已完成的断言，明确尚未完成逐笔交叉复核及所缺证据')
    return findings


class AnswerGate(PolicyGate):
    def __init__(self,online,log,client):
        super().__init__(online,log)
        self.client=client
        self.finance=self.task=='T6' and '全币种' in online['question']
        self.values={}
        self.checks=log['answer_checks']=[]

    def prompt(self):
        return super().prompt()+(REPORT_RULES if self.finance else '')

    def before_turn(self,rag,sql):
        if self.finance:
            for key,(name,args)in self.requests.items():
                if name!='sql_query' or key not in sql:
                    continue
                obj=sql[key]
                kind=scope(args['sql'])
                if kind and not obj.get('error') and not obj.get('truncated') and len(obj['rows'])==1:
                    row=obj['rows'][0]
                    if len(row)==2 and all(isinstance(v,(int,float))for v in row):
                        self.values[kind]=row
        super().before_turn(rag,sql)

    def final_feedback(self,rag,sql):
        result=super().final_feedback(rag,sql)
        if result or not self.finance:
            return result
        message=self.client.turns[-1]['choice']['message']
        assert not message.get('tool_calls')
        draft=message.get('content')or ''
        rule=' '.join(self.docs.get(('finance','audit_threshold'),[]))
        detail=' '.join(self.docs.get(('finance','audit_detail'),[]))
        flags=issues(draft,self.values,'元' in rule,'交叉复核' in detail)
        if 'contract' in self.need and 'contract' not in self.values:
            flags.append('保留要求的全币种待处理合同笔数与金额汇总')
        self.checks.append(dict(turn=self.turn,draft=digest(draft),values=self.values.copy(),issues=flags))
        if flags:
            return self.feedback(flags,'answer')
        return None
