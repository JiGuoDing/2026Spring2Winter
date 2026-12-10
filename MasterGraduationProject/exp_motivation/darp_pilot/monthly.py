"""Paired monthly aggregation replay; no task labels enter the repair path."""
import argparse
import re
from contextlib import closing
from functools import lru_cache
from statistics import median
from time import perf_counter_ns

from run import dump, executor, read, score
from costs.plan_slot_binding import extract_plan_slots

TABLE = {'\u65e5\u9500\u552e': 'fact_sales_daily', '\u8ba2\u5355': 'fact_orders',
         '\u8ba2\u9605': 'fact_subscriptions', '\u7528\u91cf': 'fact_usage',
         '\u5e93\u5b58\u79fb\u52a8': 'fact_stock_move'}
FIELD = {'\u51c0\u91d1\u989d': 'net_amount', '\u6bdb\u91d1\u989d': 'gross_amount',
         '\u6210\u672c\u989d': 'cost_amount', '\u7a0e\u989d': 'tax_amount'}
ARMS = ('full', 'equal', 'patch')
REPEATS = 31


def bind(req):
    s = extract_plan_slots(req)
    m = re.search(r'\u7edf\u8ba1(.+?)\u7684(.+?)\u5408\u8ba1', req['query_text'])
    if (s.query_pattern == 'window_monthly_mom' and m and m[1] in TABLE and m[2] in FIELD
            and s.start_date and s.end_date and s.exclude_deleted):
        return (TABLE[m[1]], FIELD[m[2]], int(s.start_date.replace('-', '')),
                int(s.end_date.replace('-', '')), s.currency_cny, s.status_code)


def aggregate(con, c, months=None):
    if months == set():
        return {}
    table, field, start, end, cny, status = c
    where = ['f.date_key BETWEEN ? AND ?', 'f.is_deleted = 0']
    args = [start, end]
    if cny:
        where.append('f.currency_code = ?')
        args.append('CNY')
    if status:
        where.append('f.status_code = ?')
        args.append(status)
    if months is not None:
        where.append('substr(d.name, 1, 7) IN (' + ','.join('?' for _ in months) + ')')
        args.extend(sorted(months))
    return dict(con.execute(f'SELECT substr(d.name, 1, 7) AS month, ROUND(SUM(f.{field}), 2) '
                            f'FROM {table} f JOIN dim_date d ON f.date_key = d.date_key '
                            f'WHERE {" AND ".join(where)} GROUP BY month ORDER BY month', args))


def deps(totals):
    months = sorted(totals)
    return {b: (a, totals[a], totals[b]) for a, b in zip(months, months[1:]) if totals[a] is not None}


def answers(con, totals, binding=None, cached=None):
    rows, count = {}, 0
    for b, node in deps(totals).items():
        _, prev, val = node
        if binding is not None and binding.get(b) == node:
            rows[b] = cached[b]
        else:
            delta, = con.execute('SELECT ROUND(? - ?, 2)', (val, prev)).fetchone()
            rows[b] = [b, val, prev, delta]
            count += 1
    return rows, count


def manifest(a, b, table, field, versions):
    date_sql = 'SELECT date_key, substr(name, 1, 7) FROM dim_date ORDER BY date_id'
    dates = a.execute(date_sql).fetchall()
    if dates != b.execute(date_sql).fetchall() or len(dict(dates)) != len(dates) or any(not m for _, m in dates):
        return None
    pk = [x[1] for x in a.execute(f'PRAGMA table_info({table})') if x[5]]
    if len(pk) != 1:
        return None
    query = f'SELECT {pk[0]}, date_key, is_deleted, currency_code, status_code, {field} FROM {table}'
    old, new = ({r[0]: r[1:] for r in con.execute(query)} for con in (a, b))
    changes = tuple((old.get(i), new.get(i)) for i in old.keys() | new.keys() if old.get(i) != new.get(i))
    return versions, (table, field), dict(dates), changes


def dirty(c, certificate, versions):
    if certificate is None or certificate[:2] != (versions, c[:2]):
        return None
    _, _, dates, changes = certificate
    _, _, start, end, cny, wanted = c
    return {dates[d] for pair in changes for row in pair if row is not None
            for d, deleted, currency, status, _ in [row]
            if start <= d <= end and deleted == 0 and (not cny or currency == 'CNY')
            and (not wanted or status == wanted) and d in dates}


def update(con, arm, c, old, old_rows, binding, certificate, versions):
    months = dirty(c, certificate, versions) if arm == 'patch' else None
    q = perf_counter_ns()
    try:
        computed = aggregate(con, c, months)
    except executor.sqlite3.Error:
        if months is None:
            raise
        computed, months = aggregate(con, c), None
    fresh = computed if months is None else {**{m: v for m, v in old.items() if m not in months}, **computed}
    q_us = (perf_counter_ns() - q) / 1000
    n = len(computed) if months is None else len(months)
    if arm != 'full' and fresh == old:
        return old_rows, n, 0, q_us
    rows, k = answers(con, fresh, binding, old_rows) if months is not None else answers(con, fresh)
    return rows, n, k, q_us


def result(c, rows):
    return dict(columns=['month_label', c[1] + '_total', 'prev_total', 'mom_diff'],
                rows=list(rows.values()), error=None, truncated=False)


def cases():
    ctx = {r['req_id']: r for r in read('events/request_context.jsonl')}
    seen = {}
    for req in read('events/request_stream.jsonl'):
        x = ctx[req['req_id']]
        old = x['snapshot']
        if x['permission_negative'] or old not in ('v0', 'v1'):
            continue
        c = bind(req)
        if c is not None:
            key = c, old, x['permission'], x['tenant']
            first, task = seen.setdefault(key, (req['req_id'], x['task_id']))
            assert task == x['task_id'], (first, req['req_id'])
    return seen


@lru_cache(maxsize=None)
def capture(table, field, versions):
    t = perf_counter_ns()
    with closing(executor.open_readonly(versions[0])) as a, closing(executor.open_readonly(versions[1])) as b:
        certificate = manifest(a, b, table, field, versions)
    return certificate, (perf_counter_ns() - t) / 1000


def fixtures():
    c = ('fact_orders', 'gross_amount', 20240201, 20240531, True, 'paid')
    v = ('v0', 'v1')
    dates = {20240203: '2024-02', 20240301: '2024-03'}
    changes = (((20240203, 0, 'CNY', 'paid', 10), (20240301, 0, 'CNY', 'paid', 10)),)
    token = v, c[:2], dates, changes
    assert dirty(c, token, v) == set(dates.values())
    assert dirty(c, None, v) is None and dirty(c, token, ('v1', 'v2')) is None
    with closing(executor.sqlite3.connect(':memory:')) as con:
        before, after = dict(a=10, c=30, d=50, e=80), dict(a=10, b=20, d=50, e=80)
        rebuilt, k = answers(con, after)
        repaired, m = answers(con, after, deps(before), answers(con, before)[0])
        assert rebuilt == repaired and k == 3 and m == 2
    return ['moved_date', 'missing_certificate', 'version_gap', 'deleted_and_inserted_groups']


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--output', required=True)
    args = p.parse_args()
    checks = fixtures()
    tasks = {x['task_id']: x['gold_sql'] for x in read('tasks/tasks.jsonl')}
    records = []
    for (c, v0, permission, tenant), (req, task) in cases().items():
        versions = v0, f'v{int(v0[1:]) + 1}'
        certificate, capture_us = capture(*c[:2], versions)
        with closing(executor.open_readonly(v0)) as old_con, closing(executor.open_readonly(versions[1])) as new_con:
            old = aggregate(old_con, c)
            old_rows, _ = answers(old_con, old)
            bind_us, timing, query = [], {a: [] for a in ARMS}, {a: [] for a in ARMS}
            arms = {}
            for i in range(REPEATS):
                t = perf_counter_ns()
                binding = deps(old)
                bind_us.append((perf_counter_ns() - t) / 1000)
                rot = i % 3
                for a in ARMS[rot:] + ARMS[:rot]:
                    t = perf_counter_ns()
                    rows, n, k, q_us = update(new_con, a, c, old, old_rows, binding, certificate, versions)
                    timing[a].append((perf_counter_ns() - t) / 1000)
                    query[a].append(q_us)
                    arms[a] = dict(result=result(c, rows), months=n, outputs=k)
        ref0, ref1 = [executor.execute(v, tasks[task]) for v in versions]
        for a in ARMS:
            arms[a].update(us=median(timing[a]), query_us=median(query[a]), gold=score(ref1, arms[a]['result'], True))
        equal = score(ref0, ref1, True)
        affected = dirty(c, certificate, versions)
        records.append(dict(req=req, task=task, contract=c, scope=[permission, tenant], versions=versions,
                            changed=None if equal is None else not equal, old_gold=score(ref0, result(c, old_rows), True),
                            exact=all(arms[a]['result'] == arms['full']['result'] for a in ARMS),
                            affected=None if affected is None else sorted(affected), capture_us=capture_us,
                            binding_us=median(bind_us), old=result(c, old_rows), references=[ref0, ref1], arms=arms))
    with open(args.output, 'x', encoding='utf8') as stream:
        stream.write(dump(dict(fixtures=checks, repeats=REPEATS, pairs=records)) + '\n')
    for name, group in [('all', records), ('changed', [r for r in records if r['changed'] is True])]:
        print(name, 'pairs', len(group), 'boundaries', len({r['versions'] for r in group}),
              'exact', sum(r['exact'] for r in group),
              'gold', sum(r['old_gold'] is True and r['arms']['patch']['gold'] is True for r in group))
        for a in ARMS:
            print(a, {k: round(sum(r['arms'][a][k] for r in group), 2)
                      for k in ('months', 'outputs', 'us', 'query_us')})
        print('bind_us', round(sum(r['binding_us'] for r in group), 2), 'shared_capture_us', round(sum(
            {(tuple(r['contract'][:2]), r['versions']): r['capture_us'] for r in group}.values()), 2))


if __name__ == '__main__':
    main()
