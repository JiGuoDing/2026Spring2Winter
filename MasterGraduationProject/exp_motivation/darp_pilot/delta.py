"""Fixed-point evidence patch; compare against full evidence refresh."""
import argparse
from collections import defaultdict
from contextlib import closing
from statistics import median
from time import perf_counter_ns

from journal import commit, schema, source
from monthly import aggregate, answers, cases, deps, executor, result
from run import dump, read, score


def contribution(c, dates, row):
    if row is None:
        return None
    day, deleted, currency, status, val = row
    _, _, start, end, cny, wanted = c
    if (not start <= day <= end or deleted != 0 or day not in dates or
            (cny and currency != 'CNY') or (wanted and status != wanted)):
        return None
    cents = 0 if val is None else round(100 * val)
    if val is not None and (abs(val) >= 1e8 or abs(val - cents / 100) > 1e-10):
        raise ValueError('outside the fixed-point contract')
    return dates[day], int(val is not None), cents


def apply(c, state, dates, changes):
    nxt = state.copy()
    for before, after in changes:
        for sign, row in ((-1, before), (1, after)):
            hit = contribution(c, dates, row)
            if hit is None:
                continue
            month, nonnull, cents = hit
            n, k, total = nxt.get(month, (0, 0, 0))
            nxt[month] = n + sign, k + sign * nonnull, total + sign * cents
    for m, (n, k, cents) in list(nxt.items()):
        if not 0 <= k <= n < 100_000 or abs(cents) >= 10**15 or (not k and cents):
            raise ValueError('invalid aggregate state')
        if n == 0:
            del nxt[m]
    return nxt


def initial(con, c):
    table, field, start, end, cny, status = c
    sql = (f'SELECT substr(d.name,1,7), COUNT(*), COUNT(f.{field}), '
           f'SUM(CAST(ROUND(100*f.{field}) AS INTEGER)), '
           f'MAX(CASE WHEN abs(f.{field}) >= 1e8 OR '
           f'abs(f.{field} - ROUND(100*f.{field})/100.0) > 1e-10 THEN 1 ELSE 0 END) '
           f'FROM {table} f JOIN dim_date d ON f.date_key=d.date_key '
           'WHERE f.date_key BETWEEN ? AND ? AND f.is_deleted=0')
    args = [start, end]
    if cny:
        sql += ' AND f.currency_code=?'
        args.append('CNY')
    if status:
        sql += ' AND f.status_code=?'
        args.append(status)
    state = {}
    for month, n, k, cents, bad in con.execute(sql + ' GROUP BY 1', args):
        if bad or not month or n >= 100_000 or abs(cents or 0) >= 10**15:
            raise ValueError('outside the fixed-point contract')
        state[month] = n, k, cents or 0
    return state


def totals(state):
    return {m: s / 100 if k else None for m, (_, k, s) in state.items()}


def fixtures():
    c = ('fact_orders', 'gross_amount', 20240201, 20240401, True, 'paid')
    dates = {20240201: 'a', 20240301: 'b', 20240401: 'c'}
    a = (20240201, 0, 'CNY', 'paid', 12.34)
    b = (20240301, 0, 'CNY', 'paid', 12.34)
    z = (20240401, 0, 'CNY', 'paid', None)
    assert apply(c, {'a': (1, 1, 1234)}, dates, [(a, b), (None, z)]) == {'b': (1, 1, 1234), 'c': (1, 0, 0)}
    assert apply(c, {'a': (1, 1, 1234)}, dates, [(a, (*a[:2], 'USD', *a[3:]))]) == {}
    try:
        apply(c, {}, dates, [(None, (*a[:-1], 1.234))])
    except ValueError:
        pass
    else:
        raise AssertionError('accepted subcent input')
    return ['month_move', 'all_null_group', 'filter_exit', 'subcent_rejection']


def replay(table, field, v0, v1, c, refs, repeats):
    query = 'SELECT date_key, substr(name,1,7) FROM dim_date ORDER BY date_id'
    with closing(executor.open_readonly(v0)) as a, closing(executor.open_readonly(v1)) as b:
        dates = a.execute(query).fetchall()
        if dates != b.execute(query).fetchall() or len(dates) != len(dict(dates)) or any(not m for _, m in dates):
            return dict(source=[table, field, v0, v1], skipped='incompatible dimension')
        old, new = source(a, table, field), source(b, table, field)
    batch = [(i, new.get(i)) for i in sorted(old.keys() | new.keys()) if old.get(i) != new.get(i)]
    date_map = dict(dates)
    times = defaultdict(list)
    routes = defaultdict(int)
    for i in range(repeats):
        for arm in (('equal', 'delta') if i % 2 == 0 else ('delta', 'equal')):
            with closing(executor.sqlite3.connect(':memory:')) as con:
                schema(con, table, field, old, dates)
                patch = arm == 'delta'
                t0 = perf_counter_ns()
                state = initial(con, c) if patch else None
                cached = totals(state) if patch else aggregate(con, c)
                rows, _ = answers(con, cached)
                binding = deps(cached) if patch else None
                t1 = perf_counter_ns()
                changes = commit(con, table, field, batch, patch)
                t2 = perf_counter_ns()
                try:
                    fresh = totals(apply(c, state, date_map, changes)) if patch else aggregate(con, c)
                except ValueError:
                    fresh, binding = aggregate(con, c), None
                    routes['fallback'] += 1
                final = rows if fresh == cached else answers(con, fresh, binding, rows)[0]
                t3 = perf_counter_ns()
                assert score(refs[0], result(c, rows), True) is True, (c, v0, arm)
                assert score(refs[1], result(c, final), True) is True, (c, v1, arm)
                times[arm].append([(b - a) / 1000 for a, b in
                                   ((t0,t1), (t1,t2), (t2,t3), (t1,t3), (t0,t3))])
    return dict(source=[table, field, v0, v1], batch_rows=len(batch),
                changed=not score(*refs, True), gold_both=True, fallback=routes['fallback'],
                us={arm: dict(zip(('cold', 'write', 'refresh', 'maintenance', 'total'), map(median, zip(*t))))
                    for arm, t in times.items()})


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--output', required=True)
    p.add_argument('--repeats', type=int, default=41)
    args = p.parse_args()
    checks = fixtures()
    tasks = {x['task_id']: x['gold_sql'] for x in read('tasks/tasks.jsonl')}
    contracts = {}
    for (c, old, _, _), (_, tid) in cases().items():
        prior = contracts.setdefault((c, old), tid)
        assert prior == tid
    records = []
    for (c, v0), tid in sorted(contracts.items()):
        v1 = f'v{int(v0[1:]) + 1}'
        refs = [executor.execute(v, tasks[tid]) for v in (v0, v1)]
        records.append(replay(*c[:2], v0, v1, c, refs, args.repeats))
    with open(args.output, 'x', encoding='utf8') as f:
        f.write(dump(dict(fixtures=checks, repeats=args.repeats, pairs=records)) + '\n')
    for r in records:
        print(r)


if __name__ == '__main__':
    main()
