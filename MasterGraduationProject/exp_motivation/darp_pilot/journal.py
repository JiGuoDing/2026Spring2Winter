"""Replay canonical snapshot net mutations through a local in-memory writer.

Snapshot extraction is workload construction, not a production CDC path. The
same mutation batch is applied by both arms, and only the patch arm pays to
look up before images, collect the journal and consume it. No full-snapshot
diff is free in a deployment where the original mutations are unavailable.
"""
import argparse
from collections import defaultdict
from contextlib import closing
from statistics import median
from time import perf_counter_ns

from monthly import aggregate, answers, cases, deps, dirty, executor, update
from run import dump

REPEATS = 21
COLS = 'date_key, is_deleted, currency_code, status_code, {}'


def source(con, table, field):
    pk, = [r[1] for r in con.execute(f'PRAGMA table_info({table})') if r[5]]
    return dict((r[0], r[1:]) for r in con.execute(f'SELECT {pk}, {COLS.format(field)} FROM {table}'))


def schema(con, table, field, old, dates):
    con.execute(f'CREATE TABLE {table}(id INTEGER PRIMARY KEY, date_key INTEGER, is_deleted INTEGER, '
                f'currency_code TEXT, status_code TEXT, {field} REAL)')
    con.execute('CREATE TABLE dim_date(date_key INTEGER, name TEXT)')
    con.executemany(f'INSERT INTO {table} VALUES (?,?,?,?,?,?)', ((i, *r) for i, r in old.items()))
    con.executemany('INSERT INTO dim_date VALUES (?,?)', dates)
    con.commit()


def commit(con, table, field, batch, journal):
    changes = []
    with con:
        con.execute('BEGIN')
        for key, after in batch:
            before = (con.execute(f'SELECT {COLS.format(field)} FROM {table} WHERE id=?', (key,)).fetchone()
                      if journal else None)
            if after is None:
                con.execute(f'DELETE FROM {table} WHERE id=?', (key,))
            else:
                con.execute(f'INSERT OR REPLACE INTO {table} VALUES (?,?,?,?,?,?)', (key, *after))
            if journal:
                changes.append((before, after))
    return tuple(changes)


def replay(table, field, v0, v1, contracts):
    dates_sql = 'SELECT date_key, substr(name,1,7) FROM dim_date ORDER BY date_id'
    with closing(executor.open_readonly(v0)) as a, closing(executor.open_readonly(v1)) as b:
        dates = a.execute(dates_sql).fetchall()
        if dates != b.execute(dates_sql).fetchall() or len(dates) != len(dict(dates)):
            return dict(source=[table, field, v0, v1], skipped='date_dimension_changed')
        old, new = source(a, table, field), source(b, table, field)
        expected = {c: answers(b, aggregate(b, c))[0] for c in contracts}
    batch = [(i, new.get(i)) for i in sorted(old.keys() | new.keys()) if old.get(i) != new.get(i)]
    date_map = dict(dates)
    versions = v0, v1
    timings = defaultdict(list)
    for rep in range(REPEATS):
        for arm in (('equal', 'patch') if rep % 2 == 0 else ('patch', 'equal')):
            with closing(executor.sqlite3.connect(':memory:')) as con:
                schema(con, table, field, old, dates)
                cache = {c: (totals, answers(con, totals)[0]) for c in contracts
                         for totals in [aggregate(con, c)]}
                t0 = perf_counter_ns()
                meta = {c: deps(x[0]) for c, x in cache.items()} if arm == 'patch' else {}
                t1 = perf_counter_ns()
                changes = commit(con, table, field, batch, arm == 'patch')
                token = (versions, (table, field), date_map, changes) if arm == 'patch' else None
                t2 = perf_counter_ns()
                outcomes = {c: update(con, arm, c, totals, rows, meta.get(c), token, versions)[0]
                            for c, (totals, rows) in cache.items()}
                t3 = perf_counter_ns()
                assert outcomes == expected, (table, versions, arm)
                assert dict((r[0], r[1:]) for r in con.execute(f'SELECT * FROM {table}')) == new
                timings[arm].append(tuple((u - v) / 1000 for u, v in ((t1,t0), (t2,t1), (t3,t2), (t3,t0))))
    return dict(source=[table, field, v0, v1], contracts=len(contracts), batch_rows=len(batch),
                changed=sum(bool(dirty(c, (versions, (table, field), date_map,
                                             tuple((old.get(i), val) for i, val in batch)), versions)) for c in contracts),
                us={arm: dict(zip(('bind', 'write', 'refresh', 'total'), map(median, zip(*times))))
                    for arm, times in timings.items()})


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--output', required=True)
    args = p.parse_args()
    groups = defaultdict(set)
    for c, old, _, _ in cases():
        groups[(*c[:2], old, f'v{int(old[1:]) + 1}')].add(c)
    records = [replay(*source_key, sorted(contracts)) for source_key, contracts in sorted(groups.items())]
    with open(args.output, 'x', encoding='utf8') as f:
        f.write(dump(dict(repeats=REPEATS, groups=records)) + '\n')
    for row in records:
        print(row)


if __name__ == '__main__':
    main()
