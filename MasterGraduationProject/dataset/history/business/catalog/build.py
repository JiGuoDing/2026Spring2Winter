"""Derive the business catalog from reviewed SQL, source receipts and explicit intent notes."""
import argparse
import csv
from datetime import date, datetime
import json
from hashlib import sha256
import re
import sys

from probe import HERE, SCHEMA, SOURCES, SQL, RESULTS, files, receipt, tables

sys.path.append(str(SQL.parents[2] / "design/research/public_data_audit_20261224/.deps"))
import duckdb

CATALOG = HERE / 'catalog.json'
FIELDS = {
    'start': ('DATE', '统计窗口起日，含当天'),
    'split': ('DATE', '后半窗起日，两半窗等长'),
    'stop': ('DATE', '窗口终日，不含当天'),
    'prefix': ('VARCHAR', '按源字符串前缀匹配，区分大小写'),
    'k': ('INTEGER', '榜单深度，正整数'),
    'threshold': ('INTEGER', '显式引注高档的含端点下限，正整数'),
    'min_days': ('INTEGER', '满足条件的最少自然日数，正整数'),
    'min_edits': ('INTEGER', '近期修订次数下限，正整数'),
    'min_bytes': ('INTEGER', '正文长度分界，正整数字节数'),
    'min_members': ('INTEGER', '按该业务口径计算的最少成员数，正整数'),
    'tenant': ('VARCHAR', '由受信执行器绑定当前租户'),
    'clock': ('TIMESTAMP', '由受信执行器绑定到达时刻，UTC 无时区时间戳'),
    'report_day': ('DATE', '指定年报期末日'),
    'days': ('INTEGER', '向前回溯的整日数，正整数，左开右闭'),
}
FOLLOWS = {
    'rank_then_check': '榜单内按近期修订次数与可核显式引注判定，保留所有原榜页及顺序',
    'extended/leader_edits': '在榜单页上追加两期修订次数',
    'relations/leader_link_evidence': '查榜单页的显式链接及本地目标',
    'audience/leader_edit_lag': '在榜单页上追加访问峰值至编辑的天数',
    'audience/leader_impact': '在榜单页上对齐逐日增量',
    'audience/leader_peers': '从榜单页扩展到所有同分类成员，成员可在榜外',
    'audience/leader_sources': '查指向榜单页的来源，来源可在榜外',
    'revisions/attention_on_change': '对原排序页查询最大单次变动的修订及当日访问',
    'filings/ranked_evidence': '按榜单申报号补资产、负债和问题数，未检索原文',
}
PARENTS = {'revisions/attention_on_change': 'revisions/byte_turnover',
           'filings/ranked_evidence': 'filings/working_capital'}
PROFILES = {
    'opening': '固定 2025-02-01 00:00 UTC，统计日子集限 [2025-01-17, 2025-01-31)。',
    'daily': '2025 年 2 月每日 UTC 日初，按日初的最新状态读取，有窗口时按统一滚动规则。',
    'revision': '2025 年 2 月日初与按时序施加正文更新后的状态，有窗口时按统一滚动规则。',
    'filings': '2025-02-01 至 2025-03-07 的 35 个 UTC 日初及两次边界核验，按到达时刻筛选可读年报和更正。',
}
RULES = {
    'authorization': '执行前按当前租户、范围、到达时刻查有效授权 [valid_from, valid_until)，拒绝访问必须独立记录。Wiki 的 SQL 本身不验权。财报另含 SQL 内授权谓词。',
    'wiki': '仅限期初页段 57290653～57354113 的 12596 个候选。同号同名匹配，源文显式记号不展开模板或重定向。修订与统计日按 UTC 左闭右开。',
    'rolling': '到达日 D，对比 [D−15,D−1) 或 [D−7,D−1)，两半窗等长。只读当时可见版本和统计日起 48 小时已可读的日表。编辑统计与访问窗口一致。',
    'traffic': '每页每天最多一条，缺日不补零。完整观测指整个窗口每日均有同号同名记录。按日上榜仅看当日有记录的页面。',
    'sources': '显式 ref 起始标记计次。最新版本未知时保留 NULL 或未知档，不回填旧版本。未见显式标记不能推出无参考资料。',
    'pairs': '保留不可比的直接父子版本状态，未知差值不按零计。父版本允许在窗外，edit_size 的窗内比较除外。',
    'filings': '以 SEC 接收后首个 UTC 日初模拟可读。金额只取无维度、同报告期末的美元时点值。冲突、缺失或更正待核保持未知。申报号和期末日不可互换。',
    'empty': '权限拒绝、执行失败、成功返回零行、返回行中的 NULL 分别记录。空聚合按 SQL 原义保留，禁止统一补零。',
    'granularity': '每份 SQL 原样单独执行。可组合仅表示另一种有业务依据的候选路径，未隐式执行上游或物化内部表达式。',
}


def require(cond, detail):
    if not cond:
        raise ValueError(detail)


def walk(node):
    if isinstance(node, dict):
        yield node
        for value in node.values():
            yield from walk(value)
    elif isinstance(node, list):
        for value in node:
            yield from walk(value)


def outputs(cols):
    seen, result = set(), []
    for column, kind in cols:
        name = column
        if sum(x == column for x, _ in cols) > 1:
            require(column in ('period', 'held', 'assets'), column)
            name = ('prior_' if 'latest_' + column in seen else 'latest_') + column
        require(name not in seen, name)
        seen.add(name)
        result.append(dict(name=name, sql_name=column, type=kind))
    return result


def intents():
    with (HERE / 'intents.tsv').open(encoding='utf-8-sig', newline='') as stream:
        rows = list(csv.DictReader(stream, delimiter='\t'))
    require(len(rows) == 65 and all(set(r) == {'id', 'intent', 'grain'} and all(r.values()) for r in rows),
            'intents.tsv must have 65 complete rows')
    return {r['id']: (r['intent'], r['grain']) for r in rows}


def profile(key, group, text):
    name = SOURCES[group][0]
    source = receipt(name)
    require(not source['production'] and not source['sample_drawn'], name)
    if group == 'filings':
        require(source['remote_and_local_equal'] and len(source['daily']) == 35 and
                source['comparisons'] == 296 and source['denied_sql_checks'] == 24, name)
        return 'filings', [name]
    if group == 'rolling':
        require(source['checks'] == 448 and source['days'] == 28, name)
        return 'daily', [name]
    require(len(source['cases']) == 2, name)
    if not group:
        feb = receipt('febreplay540')
        if key in feb['summary'][0]:
            require(feb['inputs']['hashes'][key] == sha256(text.encode()).hexdigest() and
                    all(case[key]['errors'] == 0 and case[key]['events'] == 1233
                        for case in feb['summary']), key)
            return 'revision', [name, 'febreplay540']
    return 'opening', [name]


def examples(group, names):
    if group == 'filings':
        params = [dict(clock='2025-02-01T00:00:00Z', tenant='alpha', days=7, k=5, report_day='2024-12-31'),
                  dict(clock='2025-02-21T23:59:59Z', tenant='beta', days=1, k=10, report_day='2023-12-31')]
    else:
        params = [c['parameters'] for c in receipt('bizcheck420')['cases']]
    values = [{k: p[k] for k in names} for p in params]
    return values[:1] if values[0] == values[1] else values


def compile_entry(db, key, f, schema, intent):
    text = f.read_text(encoding='utf8')
    group = key.rpartition('/')[0]
    window, evidence = profile(key, group, text)
    names = sorted(set(re.findall(r'\$([a-z_]+)', text)))
    parsed = db.extract_statements(text)
    require(len(parsed) == 1 and parsed[0].type.name == 'SELECT' and
            parsed[0].named_parameters == set(names), key)
    ast = json.loads(db.execute('select json_serialize_sql(?)', [text]).fetchone()[0])
    require(not ast['error'], key)
    base = {n['table_name'] for n in walk(ast) if n.get('type') == 'BASE_TABLE'}
    deps = sorted(base & set(schema['inputs']))
    require(deps and ('policy' in deps) == (group == 'filings'), key)
    samples = examples(group, names)
    cols = schema['outputs'][key]
    for params in samples:
        bound = dict(params)
        for k in names:
            kind = FIELDS[k][0]
            if kind == 'DATE':
                bound[k] = date.fromisoformat(bound[k])
            elif kind == 'TIMESTAMP':
                bound[k] = datetime.fromisoformat(bound[k].removesuffix('Z'))
        got = [list(x[:2]) for x in db.execute('describe ' + text, bound).fetchall()]
        require(got == cols, (key, got, cols))
    if key == 'extended/link_prefix':
        order = None
    else:
        # Every reviewed statement except the scalar aggregate has a final ORDER BY.
        order = re.split(r'\bORDER\s+BY\s+', text, flags=re.I)[-1]
        order = ' '.join(re.split(r'\bLIMIT\b', order, flags=re.I)[0].split())
        require(any(m['type'] == 'ORDER_MODIFIER' for m in ast['statements'][0]['node']['modifiers']), key)
    follow = None
    if key in FOLLOWS:
        follow = dict(parent=PARENTS.get(key, 'growth_top'), reason=FOLLOWS[key],
                      condition='同一授权、业务范围、快照、筛选与榜单参数，保留完整有序标识。')
    physical = [schema['inputs'][table]['file'] for table in deps if table != 'policy']
    if window in ('daily','revision'):
        physical = [p for p in physical if p not in ('bizsource420/edits.parquet','bizsource420/traffic.parquet')]
        physical += [f'febdays540/{d}.parquet' for d in deps if d in ('edits', 'traffic')]
        if 'sources' in deps:
            physical += ['febversions540/versions.parquet', 'bizsource420/pages.parquet']
    return dict(sql_file=key + '.sql', sql_sha256=sha256(f.read_bytes()).hexdigest(),
                scope='filings' if group == 'filings' else 'wiki', intent=intent[0], grain=intent[1],
                execution='single_select', optional_followup=follow,
                time_profile=window, dependencies=deps, source_files=sorted(set(physical)),
                inputs={k: dict(type=FIELDS[k][0], meaning=FIELDS[k][1]) for k in names},
                examples=samples, outputs=outputs(cols), order_by=order,
                checks=['results/' + x + '.json' for x in evidence])


def build():
    schema = json.loads(SCHEMA.read_bytes())
    scripts = files()
    notes = intents()
    require(scripts.keys() == schema['outputs'].keys() == notes.keys(), 'Catalog ID drift')
    require({r['file']: r['sha256'] for r in schema['inputs'].values() if 'file' in r} == tables(),
            'Parquet receipt drift')
    entries = {}
    with duckdb.connect(':memory:', config={'threads': 1, 'memory_limit': '256MB'}) as db:
        for table, info in schema['inputs'].items():
            spec = ','.join('"' + k + '" ' + t for k, t in info['columns'])
            db.execute(f'create temp table "{table}" ({spec})')
        for key, f in scripts.items():
            entries[key] = compile_entry(db, key, f, schema, notes[key])
    for child, rule in FOLLOWS.items():
        parent = entries[child]['optional_followup']['parent']
        require(entries[parent]['inputs'].keys() <= entries[child]['inputs'].keys(), child)
    checks = {item for row in entries.values() for item in row['checks']}
    pins = tables()
    pins.update({'febdays540/' + k + '.parquet': v['sha256']
                 for k, v in receipt('febdays540')['tables'].items()})
    pins['febversions540/versions.parquet'] = receipt('febreplay540')['inputs']['versions']
    require(set(pins) == {p for row in entries.values() for p in row['source_files']},
            'Incomplete physical source mapping')
    return dict(version=1, sql_count=len(entries), rules=RULES, time_profiles=PROFILES,
                source_sha256=pins, bindings='DuckDB named parameters',
                policy_receipt='results/filing_business_v1.json#report.rules',
                schema_sha256=sha256(SCHEMA.read_bytes()).hexdigest(),
                receipt_sha256={p: sha256((RESULTS.parent / p).read_bytes()).hexdigest() for p in sorted(checks)},
                entries=entries)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--check', action='store_true', help='Read only. Compare with catalog.json.')
    args = parser.parse_args()
    result = build()
    if args.check:
        require(json.loads(CATALOG.read_bytes()) == result, 'catalog drift')
    else:
        with CATALOG.open('x', encoding='utf8', newline='\n') as f:
            f.write(json.dumps(result, indent=2, ensure_ascii=False) + '\n')
    print(f"{result['sql_count']} scripts, {len(FOLLOWS)} optional continuations. DuckDB {duckdb.__version__}.")


if __name__ == '__main__':
    main()
