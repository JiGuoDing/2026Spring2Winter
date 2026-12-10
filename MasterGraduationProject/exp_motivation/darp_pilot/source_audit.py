"""Audit historical writer markers; they are not an online CDC contract."""
import argparse
from contextlib import closing
from hashlib import file_digest
from pathlib import Path
from statistics import median
from time import perf_counter_ns

from delta import apply, initial, totals
from monthly import aggregate, answers, cases, deps, executor, result
from run import DATA, dump, read, score

ROOT = DATA / 'v1_long_v12' / 'snapshots'
VERSIONS = ('s0', 's1', 's2')
DATES = 'SELECT date_key, substr(name,1,7) FROM dim_date ORDER BY date_id'
REPEATS = 51


def catalog(con):
    return {n: con.execute('SELECT * FROM pragma_table_info(?)', (n,)).fetchall()
            for n, in con.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")}


def ident(s):
    return '"' + s.replace('"', '""') + '"'


def audit(left, right, marker):
    a, b = catalog(left), catalog(right)
    rows = []
    for table in sorted(a.keys() | b.keys()):
        if a.get(table) != b.get(table):
            rows.append(dict(table=table, blocked='schema_changed'))
            continue
        q = ident(table)
        columns = [r[1] for r in a[table]]
        pks = [i for i, r in enumerate(a[table]) if r[5]]
        if not pks:
            rows.append(dict(table=table, blocked='no primary key'))
            continue
        old, new = ({tuple(rec[i] for i in pks): rec for rec in c.execute(f'SELECT * FROM {q}')}
                    for c in (left, right))
        changed = {pk for pk in old.keys() & new.keys() if old[pk] != new[pk]}
        tagged = {pk for pk, row in new.items() if 'etl_batch_id' in columns
                  and row[columns.index('etl_batch_id')] == marker}
        rows.append(dict(table=table, updated=len(changed), inserted=len(new.keys()-old.keys()),
                         deleted=len(old.keys()-new.keys()), tagged=len(tagged),
                         missed=len((changed | (new.keys()-old.keys())) - tagged),
                         extra=len(tagged - changed - (new.keys()-old.keys()))))
    return rows


def marker_sql(left, c):
    table, field, *_ = c
    pk, = [r[1] for r in left.execute('SELECT * FROM pragma_table_info(?)', (table,)) if r[5]]
    q = ident(table)
    cols = f'{ident(pk)}, date_key, is_deleted, currency_code, status_code, {ident(field)}'
    return (f'SELECT {cols} FROM {q} WHERE etl_batch_id = ?',
            f'SELECT {cols} FROM {q} WHERE {ident(pk)} IN')


def before_images(left, prefix, changed):
    found = {}
    for i in range(0, len(changed), 500):
        keys = [r[0] for r in changed[i:i+500]]
        sql = prefix + ' (' + ','.join('?' for _ in keys) + ')'
        found.update((r[0], r[1:]) for r in left.execute(sql, keys))
    if len(found) != len(changed):
        raise ValueError('only audited update-only writer supported')
    return [(found[r[0]], r[1:]) for r in changed]


def compare_paths(left, right, c, tid, gold, versions, marker):
    dates = left.execute(DATES).fetchall()
    if dates != right.execute(DATES).fetchall() or len(dict(dates)) != len(dates):
        return dict(contract=c, versions=versions, blocked='dimension_changed')
    date_map = dict(dates)
    after_sql, before_sql = marker_sql(left, c)
    plan = [r[3] for r in right.execute('EXPLAIN QUERY PLAN ' + after_sql, (marker,))]
    refs = [executor.execute(ROOT/f'{v}.sqlite', gold) for v in versions]
    timings = {a: [] for a in ('equal', 'marker_patch')}
    needs = {}
    for i in range(REPEATS):
        for arm in tuple(timings)[::(-1 if i%2 else 1)]:
            cold = perf_counter_ns()
            if arm == 'equal':
                before = aggregate(left, c)
                binding = None
            else:
                state = initial(left, c)
                before = totals(state)
                binding = deps(before)
            old_reply, _ = answers(left, before)
            start = perf_counter_ns()
            if arm == 'equal':
                fresh = aggregate(right, c)
                found = None
            else:
                changed = right.execute(after_sql, (marker,)).fetchall()
                fresh = totals(apply(c, state, date_map, before_images(left, before_sql, changed)))
                found = len(changed)
            reply = old_reply if fresh == before else answers(right, fresh, binding if arm == 'marker_patch' else None, old_reply)[0]
            stop = perf_counter_ns()
            timings[arm].append(((start-cold)/1000, (stop-start)/1000, (stop-cold)/1000))
            needs[arm] = dict(old_gold=score(refs[0], result(c, old_reply), True),
                              gold=score(refs[1], result(c, reply), True), found=found, reply=reply)
    ref_eq = score(*refs, True)
    assert all(x['old_gold'] and x['gold'] for x in needs.values()) and needs['equal']['reply'] == needs['marker_patch']['reply'], (c, versions, needs)
    return dict(task=tid, contract=c, versions=versions, reference_changed=None if ref_eq is None else not ref_eq,
                gold_both=True, same_reply=True, scan_plan=plan, tagged=needs['marker_patch']['found'],
                timing_us={a: dict(zip(('cold','maintenance','total'), map(median, zip(*ts))))
                           for a, ts in timings.items()})


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--output', type=Path, required=True)
    args = p.parse_args()
    hashes = {}
    for v in VERSIONS:
        with (ROOT/f'{v}.sqlite').open('rb') as f:
            hashes[v] = file_digest(f, 'sha256').hexdigest()
    gold = {x['task_id']: x['gold_sql'] for x in read('tasks/tasks.jsonl')}
    contracts = {c: tid for (c, _, _, _), (_, tid) in cases().items()}
    checks, pairs = [], []
    for start, end in zip(VERSIONS, VERSIONS[1:]):
        marker = 'batch_v1_long_' + end
        with closing(executor.open_readonly(ROOT/f'{start}.sqlite')) as a, closing(executor.open_readonly(ROOT/f'{end}.sqlite')) as b:
            tables = audit(a, b, marker)
            summary = {k: sum(r.get(k, 0) for r in tables) for k in ('updated', 'inserted', 'deleted', 'tagged', 'missed', 'extra')}
            checks.append(dict(versions=(start,end), marker=marker, tables=tables, summary=summary))
            print(start, end, len(tables), summary)
            status = {r['table']: r for r in tables}
            for c, tid in sorted(contracts.items()):
                row = status[c[0]]
                if row.get('blocked') or any(row.get(k) for k in ('inserted', 'deleted', 'missed', 'extra')):
                    pairs.append(dict(contract=c, versions=(start,end), blocked='marker incomplete'))
                    continue
                pairs.append(compare_paths(a, b, c, tid, gold[tid], (start,end), marker))
    with args.output.open('x', encoding='utf8') as f:
        f.write(dump(dict(snapshot_sha256=hashes, repeats=REPEATS, checks=checks, pairs=pairs))+'\n')
    for r in pairs:
        print(r.get('task'), r['versions'], r.get('reference_changed'), r.get('tagged'), r.get('timing_us'), r.get('scan_plan'))


if __name__ == '__main__':
    main()
