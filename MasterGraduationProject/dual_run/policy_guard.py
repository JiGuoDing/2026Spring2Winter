"""Opt-in evidence checks. No scoring, event IDs, hidden answers, or generated SQL."""
import re
from .trial_engine import TrialGate
from .runtime import eng,digest


def conflicting_filters(sql,all_currencies,include_void):
    """Only block unambiguous single-table conjunctions. Unknown syntax is audited."""
    code=eng.executor._mask(sql)
    if not re.search(r'\bfact_(?:refunds|returns)\b',code,re.I):
        return [],False
    if (not re.fullmatch(r'\s*SELECT\b.+?\bFROM\s+fact_(?:refunds|returns)\s+(?:(?:AS\s+)?\w+\s+)?WHERE\s+.+',code,re.I|re.S)
            or re.search(r'\b(?:OR|NOT|UNION|EXCEPT|INTERSECT|CASE|JOIN|HAVING)\b',code,re.I)
            or len(re.findall(r'\bSELECT\b',code,re.I))!=1
            or any(m in sql for m in ('--','/*','"','[','\x60'))):
        return [],True
    body=sql[re.search(r'\bWHERE\b',code,re.I).end():].strip().rstrip(';').strip()
    if re.search(r"['(]",re.sub(r"'[A-Za-z]{3}'","",body)):
        return [],True
    terms=[s.strip()for s in re.split(r'\bAND\b',body,flags=re.I)]
    issues=[]
    if include_void and any(re.fullmatch(r'(?:\w+\.)?is_deleted\s*={1,2}\s*(?:0|false)',s,re.I)for s in terms):
        issues.append('现行政策明确包含作废标记待复核记录，当前条件将其排除')
    if all_currencies and any(re.fullmatch(r"(?:\w+\.)?currency_code\s*={1,2}\s*'[A-Za-z]{3}'",s,re.I)for s in terms):
        issues.append('现行政策明确合并全币种，当前条件只保留一种币种')
    uncertain=any(re.search(r'\b(?:currency_code|is_deleted)\b',s,re.I) and
            not re.fullmatch(r"(?:\w+\.)?(?:currency_code\s*={1,2}\s*'[A-Za-z]{3}'|is_deleted\s*={1,2}\s*(?:0|false))",s,re.I)
            for s in terms)
    return issues,uncertain


class PolicyGate(TrialGate):
    def __init__(self,online,log):
        super().__init__(online,log)
        self.terminal=False
        self.permission=online['permission']
        self.docs={}
        self.correction_turn=None
        self.need=set()
        self.policy=log['policy_checks']=dict(feedback=[],ambiguous=[],observed=[],unresolved=[])

    def revise_prompt(self,text):
        if self.task in ('T2','T6'):
            text=text.replace('4月默认条件 date_key BETWEEN 20240401 AND 20240430 AND is_deleted = 0',
                        '示例中的月份、币种和有效性条件只适用于相符的统计口径，最新政策优先')
        return text

    def prompt(self):
        extra=''
        if self.task=='T2':
            extra='分别审查退款和退货的日期、币种、作废标识和统计指标。若政策明确纳入带作废标识的记录，不能保留只选有效行的条件。全币种不限定单一币种。未修改的条件保留。'
        elif self.task=='T6':
            extra='核对审计政策后，只展开当前适用的专项。开展合同专项须同时向工具请求现行专项细则和合同统计，把细则作为报告依据。免审或切换其他专项时不要沿用合同分支。不得虚构逐笔对应关系。'
        return super().prompt()+('\n'+extra if extra else '')

    def before_turn(self,rag,sql):
        # Only tool results delivered to this conversation count, never prefetch logs.
        for key,(name,args) in self.requests.items():
            if name=='rag_search' and key in rag:
                domain=args.get('domain')
                sub=args.get('sub_topic')
                for item in rag[key]['items']:
                    if item.get('source')!='current' or (item['domain'],item['sub_topic'])!=(domain,sub):
                        continue
                    if eng.PRIV_MAP[item['permission']]>eng.PRIV_MAP[self.permission]:
                        continue
                    self.docs.setdefault((domain,sub),[]).append(item['text'])
                    self.policy['observed'].append([self.turn,domain,sub,item['doc_id'],item['version'],digest(item['text'])])
            if name=='sql_query' and sql.get(key,{}).get('rows'):
                code=eng.executor._mask(args['sql'])
                if re.search(r'\bfact_contracts\b',code,re.I):
                    self.need.add('contract')
                for table in ('fact_refunds','fact_returns'):
                    if re.search(r'\b'+table+r'\b',code,re.I):
                        self.need.discard(table)
        super().before_turn(rag,sql)

    def feedback(self,issues,step,sql=None):
        if self.correction_turn is None:
            self.correction_turn=self.turn
        self.policy['feedback'].append(dict(turn=self.turn,step=step,issues=issues,sql=sql))
        if self.turn!=self.correction_turn or self.turn>=16:
            self.terminal=True
            self.policy['unresolved']=issues
            self.log['model_failure']='policy validation incomplete'
            return '核验未通过，已结束本次请求。'
        # All conflicts in one tool-call batch form a single corrective turn.
        return '执行核验。'+'。'.join(issues)+'。请依据本轮已取得的现行规则自行修正，补齐必要证据，再交付。'

    def defer(self,name,args):
        reason=super().defer(name,args)
        if reason or name!='sql_query' or self.task!='T2':
            return reason
        guidance=' '.join(self.docs.get(('sales','refund_policy'),[]))
        fx='全币种合并' in guidance and '不采用全币种' not in guidance
        void=bool(re.search(r'含作废标识|包含作废记录|纳入作废记录',guidance)) and not re.search(r'不含作废|不包含作废|不纳入作废',guidance)
        if not (fx or void):
            return None
        sql=args['sql']
        issues,unknown=conflicting_filters(sql,fx,void)
        if unknown:
            self.policy['ambiguous'].append(dict(turn=self.turn,sql=sql))
        if issues:
            key=args['step_id']
            self.requests.pop(key,None)
            self.need.update(re.findall(r'\bfact_(?:refunds|returns)\b',eng.executor._mask(sql).lower()))
            self.log['deferred']+=1
            return self.feedback(issues,key,sql)
        return None

    def final_feedback(self,rag,sql):
        missing=[]
        text=' '.join(self.docs.get(('finance','audit_threshold'),[]))
        if (self.task=='T6' and 'contract' in self.need and '合同专项' in text
                and not re.search('无需开展|免审|切换为|取消合同专项',text)
                and not self.docs.get(('finance','audit_detail'))):
            missing.append('已进行合同专项查询，但本轮还缺现行合同专项审计细则。请检索相应证据并据此复核')
        if self.task=='T2' and self.need:
            missing.append('上轮被暂缓的查询尚未补齐')
        if missing:
            return self.feedback(missing,'delivery')
        return None
