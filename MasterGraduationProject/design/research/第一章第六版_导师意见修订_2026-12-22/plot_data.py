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
names=['完整重执行','按原依赖图重新读取','按分支选择读取步骤','按需局部重执行']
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
models={lru:'统一池 LRU','unified_gdsf_cover':'基础 GDSF',old:'修正重算开销的 GDSF','unified_gdsf_shared':'分摊共享空间的 GDSF','unified_gdsf_selective':'选择性淘汰 GDSF','priority':'不限写入类型的 GDSF',fixed:'固定分区 GDSF',new:'分摊与选择性淘汰 GDSF'}
gates = {
    'v4_exact_only': '精确匹配复用', 'v4_fixed_cosine': '固定相似度阈值',
    'v5_structure_only': '静态参数校验', 'v5_lightweight_feedback': '语义与反馈评分',
    'subject_only': '评分＋对象校验', 'exposure_only': '评分＋时效限制',
    'fixed60': '对象校验＋固定时效（60 分钟）', 'fixed120': '对象校验＋固定时效（120 分钟）', 'adaptive': '语义与时效联合判定',
}


def val(r,k):return float(r[k])
def fmt(r,k):return f'{val(r,k):.2f}'
def table(cols,rows):
    return '\n'.join('| '+' | '.join(map(str,row))+' |' for row in [cols,['---']+['---:']*(len(cols)-1),*rows])
tables={}

sets={'original':'标准表达','independent':'多样表达'}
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
tables[1]=table(['请求负载与策略','安全复用次数（每百次请求）','误用次数（每百次请求）','直接复用中的误用占比 / %','平均时延 / ms','P95 / ms'],
 [[tag+'·'+label,*[fmt(a[sample,'normal','gate',k],f) for f in ('safe100','risk100','hit_risk_pct','mean_ms','p95_ms')]]
  for sample,tag in sets.items() for k,label in gates.items()])
def both(sample,k,f):
    return ' / '.join(format(val(a[sample,x,'main',k],f),'.2f' if f.endswith('ms') else '.0f') for x in env)
tables[2]=table(['请求负载与策略','平均时延 / ms','P95 / ms','误用 / 次'],
 [[tag+'·'+label,*[both(sample,k,f) for f in ('mean_ms','p95_ms','unsafe_reuses')]]
  for sample,tag in sets.items() for k,label in models.items()])
tables[3]=table(['请求负载与策略','规划','回答生成','SQL','检索','模型排队 / ms','调度 / ms'],
 [[tag+'·'+models[k],*[both(sample,k,f) for f in ('plan','resp','sql','rag','llm_wait_ms','management_ms')]]
  for sample,tag in sets.items() for k in (lru,old,new)])
def diff(sample,x,c,k):
    r=pairs[sample,x,c,k]
    return f"{val(r,'saved_pct'):+.2f}% / {int(r['bad_change']):+d}"
def interval(sample,x,c):
    r=pairs[sample,x,c,lru]
    return '[{:.2f}, {:.2f}]'.format(*(val(r,'saved_pct_500_'+end) for end in ('lo','hi')))
tables[4]=table(['请求负载与容量 / B','成本','较统一池 LRU','降幅区间 / %','较修正重算开销的 GDSF','较固定分区 GDSF'],
 [[f'{tag}·{size:,}',label,diff(sample,x,c,lru),interval(sample,x,c),diff(sample,x,c,old),diff(sample,x,c,fixed)]
  for sample,tag in sets.items() for c,size in caps.items() for x,label in zip(env,['常规','高'])])
tables[5]=table(['方法','受控 SQL','受控检索','受控调用合计','自主调用合计','自主执行交付时间 / s','合格次数 / 自主执行次数'],
 [[label,*[g['controlled',k][f] for f in ('sql','rag','calls')],g['autonomous',k]['calls'],f"{val(g['autonomous',k],'wall_ms')/1000:.2f}",g['autonomous',k]['dual']+'/72'] for k,label in zip(arms,names)])
tables[6]=table(['方法','SQL','检索','合计','后端访问时间 / s','交付时间 / s'],[[label,*[int(r[k]) for k in ('sql','rag','calls')],*[f'{r[k]/1000:.2f}' for k in ('backend_ms','wall_ms')]] for r,label in zip(d,names)])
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

# Derived multi-baseline datasets for lab-style Figures 1-4..1-8 (zero source changes)
exp1_methods = [
    ('v4_exact_only', '精确匹配复用'),
    ('v4_fixed_cosine', '固定相似度阈值'),
    ('v5_lightweight_feedback', '语义与反馈评分'),
    ('fixed60', '对象校验＋固定时效（60 分钟）'),
    ('fixed120', '对象校验＋固定时效（120 分钟）'),
    ('adaptive', '语义与时效联合判定（本文）'),
]
exp1_multi = {
    sample: {
        k: dict(
            safe100=val(a[sample, 'normal', 'gate', k], 'safe100'),
            risk100=val(a[sample, 'normal', 'gate', k], 'risk100'),
        )
        for k, _ in exp1_methods
    }
    for sample in sets
}

exp2_main_methods = [
    (lru, '统一池 LRU'),
    (fixed, '固定分区 GDSF'),
    ('unified_gdsf_cover', '基础 GDSF'),
    (old, '修正重算开销的 GDSF'),
    ('priority', '不限写入类型的 GDSF'),
    (new, '分摊与选择性淘汰 GDSF（本文）'),
]
exp2_conditions = [
    ('original', 'normal', '标准\n常规'),
    ('original', 'heavy', '标准\n高成本'),
    ('independent', 'normal', '多样\n常规'),
    ('independent', 'heavy', '多样\n高成本'),
]
exp2_main = {
    f'{sample}_{cost}': {
        k: dict(
            mean_ms=val(a[sample, cost, 'main', k], 'mean_ms'),
            unsafe_reuses=int(a[sample, cost, 'main', k]['unsafe_reuses']),
        )
        for k, _ in exp2_main_methods
    }
    for sample, cost, _ in exp2_conditions
}

exp2_budget_keys = ['tight', 'original', 'main', 'wide']
exp2_budget_labels = [f'{caps[c]/1e6:.3f}' for c in exp2_budget_keys]
exp2_budget_methods = [
    (lru, '统一池 LRU'),
    (fixed, '固定分区 GDSF'),
    (old, '修正重算开销的 GDSF'),
    (new, '分摊与选择性淘汰 GDSF（本文）'),
]
exp2_budgets = {
    sample: {
        k: [val(a[sample, 'normal', c, k], 'mean_ms') for c in exp2_budget_keys]
        for k, _ in exp2_budget_methods
    }
    for sample in sets
}

# Proportional 3-tier capacity sensitivity (10%, 25%, 50% of 4,326,147 B peak) for Fig 1-6
exp2_budget_ratio_keys = ['tight', 'main', 'wide']
exp2_budget_ratios = [10, 25, 50]
exp2_budget_line_methods = [
    (lru, '统一池 LRU'),
    (fixed, '固定分区 GDSF'),
    ('unified_gdsf_cover', '基础 GDSF'),
    (old, '修正重算开销的 GDSF'),
    (new, '分摊与选择性淘汰 GDSF（本文）'),
]
exp2_budgets_ratio = {
    sample: {
        'ratios': exp2_budget_ratios,
        'methods': {
            mk: [val(a[sample, 'normal', bk, mk], 'mean_ms') for bk in exp2_budget_ratio_keys]
            for mk, _ in exp2_budget_line_methods
        },
    }
    for sample in sets
}
assert abs(exp2_budgets_ratio['original']['methods'][lru][0] - 6025.34) < 0.01
assert abs(exp2_budgets_ratio['original']['methods'][new][0] - 3265.24) < 0.01
assert abs(exp2_budgets_ratio['original']['methods'][lru][-1] - 1656.22) < 0.01
assert abs(exp2_budgets_ratio['original']['methods'][new][-1] - 1661.33) < 0.01

# Derived relative-to-LRU series retained for audit/table cross-check
exp2_rel_methods = [
    (fixed, '固定分区 GDSF'),
    ('unified_gdsf_cover', '基础 GDSF'),
    (old, '修正重算开销的 GDSF'),
    ('priority', '不限写入类型的 GDSF'),
    (new, '分摊与选择性淘汰 GDSF（本文）'),
]
exp2_rel_main = {}
for _s, _c, _ in exp2_conditions:
    _ref_ms = val(a[_s, _c, 'main', lru], 'mean_ms')
    _ref_bad = int(a[_s, _c, 'main', lru]['unsafe_reuses'])
    _pr = pairs[_s, _c, 'main', lru]
    exp2_rel_main[f'{_s}_{_c}'] = {
        'methods': {
            mk: dict(
                saved_pct=100.0 * (_ref_ms - val(a[_s, _c, 'main', mk], 'mean_ms')) / _ref_ms,
                bad_delta=int(a[_s, _c, 'main', mk]['unsafe_reuses']) - _ref_bad,
            )
            for mk, _ in exp2_rel_methods
        },
        'combined_ci': [
            float(_pr['saved_pct_500_lo']),
            float(_pr['saved_pct_500_hi']),
        ],
    }

exp2_budget_rel_methods = [
    (fixed, '固定分区 GDSF'),
    ('unified_gdsf_cover', '基础 GDSF'),
    (old, '修正重算开销的 GDSF'),
    (new, '分摊与选择性淘汰 GDSF（本文）'),
]
exp2_budgets_rel = {}
for _s in sets:
    _lru_vals = [val(a[_s, 'normal', _bk, lru], 'mean_ms') for _bk in exp2_budget_keys]
    exp2_budgets_rel[_s] = {
        'methods': {
            mk: [
                100.0 * (_r - val(a[_s, 'normal', _bk, mk], 'mean_ms')) / _r
                for _r, _bk in zip(_lru_vals, exp2_budget_keys)
            ]
            for mk, _ in exp2_budget_rel_methods
        },
        'combined_ci': [
            [
                float(pairs[_s, 'normal', _bk, lru]['saved_pct_500_lo']),
                float(pairs[_s, 'normal', _bk, lru]['saved_pct_500_hi']),
            ]
            for _bk in exp2_budget_keys
        ],
    }

assert abs(exp2_rel_main['original_normal']['methods'][new]['saved_pct'] - 9.84) < 0.01
assert exp2_rel_main['original_normal']['methods'][new]['bad_delta'] == 34
assert abs(exp2_rel_main['independent_normal']['methods'][new]['saved_pct'] - 7.52) < 0.01
assert exp2_rel_main['independent_normal']['methods'][new]['bad_delta'] == 170
assert abs(exp2_budgets_rel['original']['methods'][new][0] - 45.81) < 0.01
assert abs(exp2_budgets_rel['independent']['methods'][new][0] - 23.08) < 0.01
assert abs(exp2_budgets_rel['original']['methods'][new][-1] - (-0.31)) < 0.01
assert abs(exp2_budgets_rel['independent']['methods'][new][-1] - (-0.49)) < 0.01

exp3_arm_labels = ['完整重执行', '按原依赖图重新读取', '按分支选择读取步骤', '按需局部重执行（本文）']
exp3_calls = {
    'controlled': [
        {k: int(g['controlled', arm][k]) for k in ('sql', 'rag', 'calls')}
        for arm in arms
    ],
    'autonomous_common13': [
        {k: int(r[k]) for k in ('sql', 'rag', 'calls')}
        for r in d
    ],
}
assert [x['calls'] for x in exp3_calls['controlled']] == [548, 268, 216, 168]
assert [x['calls'] for x in exp3_calls['autonomous_common13']] == [360, 200, 172, 140]
exp3_delivery = [
    dict(
        name=n,
        backend_ms=r['backend_ms'],
        model_ms=r['model_ms'],
        other_ms=r['other_ms'],
        wall_ms=r['wall_ms'],
        model_share=r['model_share'],
        calls=int(r['calls']),
    )
    for n, r in zip(names, d)
]
