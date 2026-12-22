"""Read frozen evidence once and derive the chapter tables and chart series."""
from pathlib import Path
import csv
import hashlib
import io
import json

H=Path(__file__).resolve().parent
root=H.parents[2]
R='sim/results/result_key_v2_20261221/review/'
M='exp_motivation/review_20261222/evidence/'
C='docs/operations/exp3_formal_20261220_1553/tables/'
sources = {}


def snapshot(path):
    raw = (root / path).read_bytes()
    sources[path] = hashlib.sha256(raw).hexdigest()
    return raw.decode("utf-8-sig")


def read(path):
    return list(csv.DictReader(io.StringIO(snapshot(path))))


audit = json.loads(snapshot(M+"audit.json"))["risk"]
unknown, = [r for r in read(M+"subject.csv") if r["subset"]=="all" and r["subject"]=="unknown"]
m=[r for r in read(M+'risk.csv') if r['rule']!='instant']
profiles=[r for r in read(M+'costs.csv') if int(r['n'])==300]
for name in ('totals','capacity','updates'):
    read(M+name+'.csv')
c=[r for r in read(C+'deliveries.csv') if r['role']=='target']
g={(r['phase'],r['arm']):r for r in read(C+'groups.csv')}
e=[r for r in read(C+'event_medians.csv') if r['phase']=='controlled' and r['subset']=='all_runs' and r['baseline']=='DepGraph-Strong']
assert len(e)==18 and len(c)==640
arms=['Full-Reexec','DepGraph-Base','DepGraph-Strong','DARP']
names=['完整重执行','基本依赖图','增强依赖图','按需局部重执行']
aut=[r for r in c if r['phase']=='autonomous']
ok=[k for k in sorted(set(r['event'] for r in aut)) if all(r['dual']=='True' for r in aut if r['event']==k)]
assert len(ok)==13
def aggregate(arm):
    rows=[r for r in aut if r['arm']==arm and r['event'] in ok]
    assert len(rows)==52
    return {k:sum(float(r[k]) for r in rows) for k in ('calls','sql','rag','wall_ms','model_ms','backend_ms','other_ms')}
d=[aggregate(arm) for arm in arms]
assert [r['calls'] for r in d]==[360,200,172,140]
env=['normal','heavy']
lru='unified_lru_v5'
old='unified_gdsf_avoided'
new='unified_gdsf_combined'
fixed='fixed_gdsf_combined'
models={lru:'LRU','unified_gdsf_cover':'覆盖包 GDSF',old:'重算成本改进','unified_gdsf_shared':'仅增加共享分摊','unified_gdsf_selective':'仅增加选择性淘汰','priority':'无条件优先淘汰',fixed:'同估值固定分区',new:'组合改进'}
gates = {
    'v4_exact_only': '仅精确复用', 'v4_fixed_cosine': '固定余弦阈值',
    'v5_structure_only': '仅结构门控', 'v5_lightweight_feedback': '原反馈门控',
    'subject_only': '仅加对象校验', 'exposure_only': '仅加时效限制',
    'fixed60': '对象＋60 分钟', 'fixed120': '对象＋120 分钟', 'adaptive': '联合判定',
}


def val(r,k):return float(r[k])
def fmt(r,k):return f'{val(r,k):.2f}'
def table(cols,rows):
    return '\n'.join('| '+' | '.join(map(str,row))+' |' for row in [cols,['---']+['---:']*(len(cols)-1),*rows])
tables={}

sets={'original':'基准流','independent':'改写流'}
caps={'tight':432615,'original':1036217,'main':1081537,'wide':2163074}
a = {}
pairs = {}
for sample in sets:
    for row in read(R+sample+'_metrics.csv'):
        if row['sample']==sample and row['case'] in ('gate',*caps):
            assert int(row['n'])==45000
            index = sample, row['env'], row['case'], row['method']
            assert index not in a
            a[index] = row
    for row in read(R+sample+'_pairs.csv'):
        if row['sample']==sample and row['contrast']=='strategy':
            assert row['target']==new
            index = sample, row['env'], row['case'], row['reference']
            assert index not in pairs
            pairs[index] = row
assert len(a)==234
tables[1]=table(['测试流与策略','每百安全复用','每百误用','命中内误用 / %','均值 / ms','P95 / ms'],
 [[tag+'·'+label,*[fmt(a[sample,'normal','gate',k],f) for f in ('safe100','risk100','hit_risk_pct','mean_ms','p95_ms')]]
  for sample,tag in sets.items() for k,label in gates.items()])
def both(sample,k,f):
    return ' / '.join(format(val(a[sample,x,'main',k],f),'.2f' if f.endswith('ms') else '.0f') for x in env)
tables[2]=table(['测试流与策略','平均时延 / ms','P95 / ms','误用 / 次'],
 [[tag+'·'+label,*[both(sample,k,f) for f in ('mean_ms','p95_ms','unsafe_reuses')]]
  for sample,tag in sets.items() for k,label in models.items()])
tables[3]=table(['测试流与策略','规划','回答生成','SQL','检索','模型排队 / ms','调度 / ms'],
 [[tag+'·'+models[k],*[both(sample,k,f) for f in ('plan','resp','sql','rag','llm_wait_ms','management_ms')]]
  for sample,tag in sets.items() for k in (lru,old,new)])
def diff(sample,x,c,k):
    r=pairs[sample,x,c,k]
    return f"{val(r,'saved_pct'):+.2f}% / {int(r['bad_change']):+d}"
def interval(sample,x,c):
    r=pairs[sample,x,c,lru]
    return '[{:.2f}, {:.2f}]'.format(*(val(r,'saved_pct_500_'+end) for end in ('lo','hi')))
tables[4]=table(['测试流与预算 / B','成本','较 LRU','降幅区间 / %','较重算成本改进','较同估值固定分区'],
 [[f'{tag}·{size:,}',label,diff(sample,x,c,lru),interval(sample,x,c),diff(sample,x,c,old),diff(sample,x,c,fixed)]
  for sample,tag in sets.items() for c,size in caps.items() for x,label in zip(env,['常规','高'])])
tables[5]=table(['方法','受控 SQL','受控检索','受控合计','自主合计','自主交付 / s','自主执行合格'],
 [[label,*[g['controlled',k][f] for f in ('sql','rag','calls')],g['autonomous',k]['calls'],f"{val(g['autonomous',k],'wall_ms')/1000:.2f}",g['autonomous',k]['dual']+'/72'] for k,label in zip(arms,names)])
tables[6]=table(['方法','SQL','检索','合计','后端 / s','交付 / s'],[[label,*[int(r[k]) for k in ('sql','rag','calls')],*[f'{r[k]/1000:.2f}' for k in ('backend_ms','wall_ms')]] for r,label in zip(d,names)])
assert [r['model'] for r in profiles]==['qwen3.8-27b (xhigh)','gemma-4-26b-a4b']
cost_table=table(['模型配置','规划 / s','检索 / s','工具网关 / s','回答生成 / s','外部阶段占比'],
    [[name,*[f'{val(r,k)/1000:.2f}' for k in ('plan_ms','rag_ms','act_ms','resp_ms')],
      fmt(r,'external_pct')+'%'] for name,r in zip(['Qwen3.8-27B（xhigh）','Gemma-4-26B-A4B'],profiles)])
tables={"1":cost_table,**{str(k+1):v for k,v in tables.items()}}


# Rules are nested. Only the object check is attributed to unknown objects.
assert [r['rule'] for r in m] == ['similarity', 'subject_ok', 'visible']
assert [int(r['unsafe']) for r in m] == [1149, 218, 113]
assert audit['stale'] == int(m[-1]['stale'])
lost = int(unknown['good'])
assert lost == int(m[1]['lost']) == int(m[0]['safe']) - int(m[1]['safe'])
for r in m:
    assert int(r['total']) == 7199 and int(r['candidates']) == 5065
    overlap = int(r['both'])
    parts = [int(r[k]) - overlap for k in ('mismatch', 'stale')] + [overlap]
    assert min(parts) >= 0 and sum(parts) == int(r['unsafe'])
    r['exclusive'] = parts
    r['reduction'] = 1 - int(r['unsafe']) / int(m[0]['unsafe'])
m[-1]['lag'] = audit['lag']

strategies = [fixed, 'unified_gdsf_cover', old, 'unified_gdsf_shared',
              'unified_gdsf_selective', new, 'priority']
tradeoff, retention, stages = {}, {}, {}
for sample in sets:
    rows = {k: a[sample, 'normal', 'gate', k] for k in ('v5_lightweight_feedback','subject_only',
            'exposure_only','fixed60','fixed120','adaptive')}
    tradeoff[sample] = dict(
        points={k: [val(r, 'risk100'), val(r, 'safe100')] for k, r in rows.items()},
        requests=int(rows['adaptive']['n']),
        change=[int(rows['adaptive'][k]) - int(rows['v5_lightweight_feedback'][k])
                for k in ('safe', 'unsafe_reuses')])
    retention[sample], stages[sample] = {}, {}
    for cost in env:
        rows = {k: a[sample, cost, 'main', k] for k in models}
        ref = rows[lru]
        interval_row = pairs[sample, cost, 'main', lru]
        assert interval_row['contrast'] == 'strategy' and interval_row['target'] == new
        savings = [100 * (1 - val(rows[k], 'mean_ms') / val(ref, 'mean_ms'))
                   for k in strategies]
        bounds = [val(interval_row, 'saved_pct_500_' + side) for side in ('lo','hi')]
        assert bounds[0] <= savings[strategies.index(new)] <= bounds[1]
        retention[sample][cost] = dict(
            savings=savings, combined_ci=bounds,
            misuse=[int(rows[k]['unsafe_reuses']) - int(ref['unsafe_reuses'])
                    for k in strategies])
        # Total includes queueing and scheduling outside the four displayed stages.
        stages[sample][cost] = {
            k: {f: val(rows[k], f) - val(rows[new], f)
                for f in ('plan_ms', 'rag_ms', 'act_ms', 'resp_ms', 'mean_ms')}
            for k in (lru, old)}

event_names = dict(E01='月报增补说明', E04='无关包材通知', E10='单区库存变更',
                   E12='区域异常通告', E13='仓配新增通告', E16='四月发票更新')
assert len({r['event'] for r in e}) == 18
for r in e:
    assert r['method'] == 'DARP' and val(r,'calls') >= 0
    assert val(r,'calls') == val(r,'sql') + val(r,'rag')
    assert not (val(r,'sql') and val(r,'rag'))
events = sorted([dict(r, name=event_names[r['event']], passed=r['event'] in ok)
                 for r in e if val(r,'calls') > 0],
                key=lambda r: (-val(r,'calls'), r['event']))
assert {r['event'] for r in events} == set(event_names)
rounds, = {int(r['n']) for r in e}
saved = sum(val(r,'calls') for r in events)
total_saved = int(g['controlled',arms[2]]['calls']) - int(g['controlled',arms[3]]['calls'])
assert (len(events), len(e)-len(events), saved, rounds, total_saved) == (6,12,12,4,48)
assert saved * rounds == total_saved
# Verify the per-round assertion against actual deliveries, independently of medians.
for turn in {r['round'] for r in c if r['phase']=='controlled'}:
    controlled = [r for r in c if r['phase']=='controlled' and r['round']==turn]
    counts = [sum(int(r['calls']) for r in controlled if r['arm']==arm) for arm in arms[2:]]
    assert counts[0] - counts[1] == saved
assert {r['event'] for r in aut} == {r['event'] for r in e}
for event in {r['event'] for r in aut}:
    group = [r for r in aut if r['event'] == event]
    assert len(group) == 16 and {r['arm'] for r in group} == set(arms)
    assert all(len({r['round'] for r in group if r['arm']==arm}) == 4 for arm in arms)
for r in d:
    assert abs(sum(r[k] for k in ('model_ms','backend_ms','other_ms'))-r['wall_ms']) < 1e-6
    r['model_share'] = r['model_ms']/r['wall_ms']
reductions = {k: 1 - d[3][k]/d[2][k] for k in ('wall_ms','backend_ms','calls')}
