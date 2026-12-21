"""Post-freeze cross-check. Distinguish actual wording drift from extraction drift."""
import re,unicodedata
from dataclasses import asdict
from .collect import *
from sim.online_cluster import extract_online_query_slots as parse
from ..holdout import norm

def invariant(x):
    # Words that carry factual operands, quantities, operators and subject matter.
    words=['作废行','人民币','状态码','同时','比例','比率','按月','平均','高于','最高','窗口函数','名次',
           '环比','月份','全部','前 ','业务单号','最多返回','小数','样本量','去重','分组','记录','极差','相邻',
           '分母','渠道类型编码','所属大区编码','门店维','客户维','渠道维','日期维','加权','增减额','保留']
    x=x.replace('逐月','按月')
    return {w:x.count(w) for w in words}
def main():
    tasks={x['task_id']:x for x in lines(ROOT/'dataset/tasks/tasks.jsonl')}
    canonical={r['task_id']:r['query_text'] for r in lines(V12_DIR/'paraphrases_2400.jsonl') if not r['style_id']}
    new=lines(DATA/'paraphrases_2400.jsonl')
    old={norm(r['query_text']) for r in lines(V12_DIR/'paraphrases_2400.jsonl')}
    assert not old & {norm(r['query_text']) for r in new}
    changes=Counter()
    rows=[]
    for r in new:
        q=r['task_id']
        x=r['query_text']
        t=tasks[q]
        assert t['permission']==r['permission']
        a,b=[parse(v,r['domain']) for v in [canonical[q],x]]
        differences=[k for k in asdict(a) if getattr(a,k)!=getattr(b,k)]
        changes.update(differences)
        assert invariant(canonical[q])==invariant(x),(q,x)
        # Rephrase back only for semantic inspection. Never feed this control to the simulator.
        normalized=x.replace(' 起到 ',' 至 ').replace('记录条数','记录数').replace('记录总数','记录数').replace('逐月','按月')
        normalized=normalized.replace('联接','关联').replace('连接','关联')
        corrected=parse(normalized,r['domain'])
        assert a.hard_param_key()==corrected.hard_param_key(),(q,a,corrected)
        rows.append(dict(task=q,style=r['style_id'],plan_delta=','.join(r['parser_diff']),gate_delta=','.join(differences),
           hard_key=int(a.hard_param_key()!=b.hard_param_key()),subject=int(a.subject_terms!=b.subject_terms)))
    print(changes,Counter((x['hard_key'],x['subject']) for x in rows))
    table(D/'wording.csv',rows)
    costs=[]
    for e in ENV:
        svc=fc.Service.load(PROFILE,e)
        for q,sql in SQL.items():
            costs.append(dict(query=q,env=e,source=svc.sql[q]['source'],median=float(np.median(svc.sql[q]['samples'])),sql=sql))
    table(D/'sql_costs.csv',costs)
if __name__=='__main__':main()
