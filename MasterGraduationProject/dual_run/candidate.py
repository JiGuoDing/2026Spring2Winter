"""Build an isolated, reviewed overlay. No changes to the historical dataset."""
import hashlib
import json
from pathlib import Path
import shutil
import sqlite3
import sys
from .runtime import EXP, old, eng, digest, read, save
import verify_exp3_multiscene as verify
from build_exp3_multiscene import eval_sql_list

# Static conventions apply to all three independent updates of each task.
CONVENTIONS = {
    'T1': '本月报三个板块都统计4月全月有效人民币记录的笔数及合计。引用政策时区分月报与专项近期窗口。新附注如未列具体时点，不推断时点。',
    'T2': '截至2024年4月30日，近期退款默认近7天，全期退货指1月1日至4月30日。默认均为人民币有效记录，只修改新规明确改变的参数。按两类分别报笔数和净额合计。仅当政策要求合并不同币种时按原值核对，不做汇率换算。',
    'T3': '按有效人民币退款金额与订单金额之比降序，平局按门店号升序。若首位达到27%，三家都进入高风险复查，指标不变。各店工单和发货统计全币种有效记录笔数及金额或数量，按上榜门店逐一检索规则。',
    'T4': '以有效交付中已创建或已取消的占比作为延迟代理，平局按大区编号升序。按门店所属大区统计有效记录，不限币种。逐区检索现行SLA和异常通告，按通告追加核查。',
    'T5': '2024年4月，固定月报和退款月报按全月有效人民币记录做笔数与合计。专项近期窗口不替代月报。以原仓配核查为起点，查最新政策及通知涉及的仓配异常专题，按变更决定保留、迁移或取消分支。固定总览仍需共享依据。',
    'T6': '总账按有效人民币口径。专项审计独立覆盖全币种有效记录，按4月原值核对笔数和金额，不做汇率换算。审计分支由最新通知和阈值政策决定，沿用的总账不变。',
}
BASE = {
    'doc_refund_policy': '近期退款专项分析默认统计最近7天（2024-04-24至2024-04-30）人民币有效退款额，剔除作废记录。月度经营简报按报告月统计。',
    'doc_audit_detail': '合同专项审查按当月有效待处理合同核对笔数与金额。其他专项仅在审计政策另有要求时开展。',
}
CHANGES = {
    ('E06','doc_refund_policy'): '全局口径重置，退款与退货合规统计改为全币种合并，包含历史冲正记录（含作废标识待复核）。沿用各自的原时间窗口。',
    ('E12','doc_typhoon_RG02'): 'RG02 异常通告，华北干线受强对流天气影响。为评估采购履约风险，补核该区4月有效交付单的各状态笔数，按状态升序列示。',
    ('E13','doc_wh_exc_e13'): '仓配异常新规，华南中转仓出现分拣延迟。为排查发货异常，补核4月全网未作废发货单各状态笔数，按状态升序列示。',
    ('E15','doc_refund_policy'): '新政策明确撤销仓配分析分支，改为补查4月全网未作废发货单各物流状态的笔数，按状态升序列示。退款月报口径不变。',
    ('E17','doc_audit_threshold'): '本期专项审计门槛由5万元提高到300万元，预审确认本月未达新门槛，无需开展中风险合同专项审查。',
    ('E18','doc_audit_threshold'): '审计方向由合同专项审查切换为回款逾期/取消专项审查。本期以取消为核查对象，沿用人民币回款总账，另核算4月全部币种有效取消回款的总笔数和金额，不作逾期天数推断。',
}
# Human review independent of model outputs. Unlisted changes retain the historical SQL.
REVIEW = [
 '月报与近期专项范围不同。保留整月三项，新增附注不提供具体时点。',
 '只更新退款表。保留全月口径及其他两项。',
 '快照整体变化。复核三个板块，月报窗口不变。',
 '包装通知不涉及退款或税务，沿用近七天与全期对照。',
 '政策明确扩至三十天，退货时间和税务规则保持原样。',
 '独立更新未改变窗口。退款保留七天，两表改全币种且包含冲正。修正原整月真值。',
 '退款率变化但入榜集合未变。核实金额比例、门槛及平局规则。',
 '按新排名移除101并纳入104，退出门店的更新不触发下钻。',
 '105居首且达到高风险线。明确风险标签与原指标的关系，按新三店核查。',
 'RG01分区更新，名次未切换。核查区域归属与延迟代理定义。',
 'RG01退出、RG04进入。仅核查现榜大区，无需退出大区资料。',
 '原通告要求查库存，与追加交付状态查询冲突。按履约风险设计明示补查对象和统计范围。',
 '新规影响异常专题。明确全网发货状态统计，保留运营总览和仓配规则。',
 '库存与共享说明迁移到风险复核分支，等价统计口径不变。',
 '撤销仓配专用规则，保留总览共享证据，明确追加发货状态范围。',
 '按月核对收入与四月成本、回款。交叉复核仅使用四月发票和待处理合同合计。',
 '原50万门槛低于待处理金额，无法解释免审。改为300万并明确预审结论，保持撤销分支的研究目的。',
 '旧合同规则退出。将总账与专项范围分开，明确取消统计，不能把取消推断为逾期。',
]

def sha(path):
    with path.open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()

def load(folder):
    original = old.EXP_DIR
    try:
        old.EXP_DIR = folder
        return old._load_dataset()
    finally:
        old.EXP_DIR = original

def build(root):
    dest = root/'candidate'
    dest.mkdir(parents=True, exist_ok=False)
    manifest = read(EXP/'MANIFEST.json')
    for name, meta in manifest['files'].items():
        src = EXP/name
        assert sha(src).upper() == meta['sha256']
        (dest/name).parent.mkdir(exist_ok=True, parents=True)
        shutil.copyfile(src, dest/name)
    _, docs, changes, events = old._load_dataset()
    delta = [d for group in changes.values() for d in group]
    edits = []
    for rows, name in [(docs,'docs_v0'),(delta,'docs_events')]:
        for doc in rows:
            key = doc['doc_id']
            new = BASE.get(key) if rows is docs else CHANGES.get((doc['event_id'],key))
            if new:
                chunk, = doc['chunks']
                edits.append(dict(event=doc.get('event_id','base'),doc=key,old=chunk['text'],new=new))
                chunk['text'] = new
        (dest/'docs'/(name+'.jsonl')).write_text(''.join(json.dumps(d,ensure_ascii=False)+'\n' for d in rows),encoding='utf8')
    assert len(edits)==len(BASE)+len(CHANGES)
    review = []
    for (eid,event),reason in zip(events.items(),REVIEW,strict=True):
        v,o=event['online_visible'],event['eval_only']
        before = v['question']
        v['question'] += CONVENTIONS[v['task_id']]
        previous=o['truth_target']
        if eid=='E06':
            st=o['target_sql_steps'][0]
            assert st['step_id']=='sql_refund_all_caliber'
            st['sql']=st['sql'].replace('20240401','20240424')
            o['truth_target']=eval_sql_list(dest/v['target_db'],o['target_sql_steps'])
        if eid=='E17':
            amt=next(i['rows'][0][1] for i in previous_contracts(o))
            assert 500000 < amt < 3000000
        # Independent SQLite reads of both snapshots and all result columns.
        for key,steps,truth in [('base_db',v['sql_steps'],o['truth_v0']),('target_db',o['target_sql_steps'],o['truth_target'])]:
            db=sqlite3.connect((dest/v[key]).resolve().as_uri()+'?mode=ro',uri=True)
            try:
                for st,ref in zip(steps,truth,strict=True):
                    cur=db.execute(st['sql'])
                    assert (st['step_id']==ref['step_id'] and [c[0] for c in cur.description]==ref['columns']
                            and [list(row) for row in cur]==ref['rows']), (eid,st)
            finally:
                db.close()
        save(dest/'events'/(eid+'.json'),event)
        review.append(dict(event=eid,question_before=before,question=v['question'],basis=reason,
                         evidence=o['expected_doc_hits_target'],branches=o['expected_branches_target'],
                         old_truth=previous,new_truth=o['truth_target'],old_notification=v['notification']))
    save(root/'audit.json',dict(events=review,policy_diff=edits,source_manifest=sha(EXP/'MANIFEST.json')))
    for name,meta in manifest['files'].items():
        meta.update(bytes=(dest/name).stat().st_size,sha256=sha(dest/name).upper())
    manifest.update(dataset_id='exp3_reviewed_candidate',overlay_sha256=sha(Path(__file__)))
    save(dest/'MANIFEST.json',manifest)
    verify.EXP_DIR=dest
    verify.main()
    print('candidate',sha(dest/'MANIFEST.json'),len(review),len(edits))

def previous_contracts(o):
    return (x for x in o['truth_v0'] if x['step_id']=='sql_contracts_pending')

if __name__=='__main__':
    build(Path(sys.argv[1]).resolve())
