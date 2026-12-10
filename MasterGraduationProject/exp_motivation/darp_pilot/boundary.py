"""Controlled fixed-point repair crossover with a file-backed SQLite journal."""
import argparse
import json
import random
from collections import defaultdict
from contextlib import closing
from pathlib import Path
from statistics import median
from time import perf_counter_ns

from delta import apply, initial, totals
from journal import commit, schema
from monthly import aggregate, answers, deps, executor
from run import dump

TABLE, FIELD = 'fact_sales_daily', 'net_amount'
MONTHS = 12
DATES = {20240001 + 100*m: f'2024-{m:02}' for m in range(1, MONTHS + 1)}
CONTRACT = TABLE, FIELD, min(DATES), max(DATES), True, 'paid'
ROWS_PER_MONTH = 100
COUNTS = (4, 12, 32, 96, 288)
WIDTHS = (1, 4, 12)
TRAIN = (100, 101, 102, 103, 104)
CHECK = (200, 201, 202, 203, 204)


def workload(seed, n, width):
    rng = random.Random(seed)
    old = {m * ROWS_PER_MONTH + j: (d, 0, 'CNY', 'paid', rng.randrange(100, 100000) / 100)
           for m, d in enumerate(DATES) for j in range(ROWS_PER_MONTH)}
    months = sorted(rng.sample(range(MONTHS), width))
    # Total write volume and number of affected months are controlled separately.
    # Every affected month gets a write, so exclude impossible cells instead of relabeling them.
    targets = [m * ROWS_PER_MONTH + rng.randrange(ROWS_PER_MONTH) for m in months]
    available = [i for i in old if i // ROWS_PER_MONTH in months and i not in targets]
    targets += rng.sample(available, n - width)
    batch = [(i, (*old[i][:-1], (round(100 * old[i][-1]) + rng.randint(1, 5000)) / 100))
             for i in sorted(targets)]
    return old, batch


def reference(con):
    return con.execute(f'''WITH m AS (
        SELECT d.name AS month, SUM(CAST(ROUND(100*f.{FIELD}) AS INTEGER)) AS current
        FROM {TABLE} f JOIN dim_date d USING(date_key)
        WHERE f.status_code='paid' AND f.is_deleted=0 AND f.currency_code='CNY' GROUP BY 1
      ), w AS (SELECT *, LAG(current) OVER (ORDER BY month) AS prev FROM m)
      SELECT month, current, prev, current-prev FROM w WHERE prev IS NOT NULL ORDER BY month''').fetchall()


def fixed(con):
    return totals(initial(con, CONTRACT))


def prepare(db, old):
    con = executor.sqlite3.connect(db)
    try:
        con.execute('PRAGMA journal_mode=DELETE')
        con.execute('PRAGMA synchronous=FULL')
        for table in (TABLE, 'dim_date', 'change_batch'):
            con.execute(f'DROP TABLE IF EXISTS {table}')
        schema(con, TABLE, FIELD, old, DATES.items())
        con.execute('CREATE TABLE change_batch (from_v INT, to_v INT, payload TEXT, PRIMARY KEY(from_v,to_v))')
        con.commit()
    except BaseException:
        con.close()
        raise
    return con


def refresh(db, old, batch, use_patch):
    with closing(prepare(db, old)) as con:
        t0 = perf_counter_ns()
        state = initial(con, CONTRACT) if use_patch else None
        # B and C use identical fixed-point SUM semantics. B needs only the totals.
        before = totals(state) if use_patch else fixed(con)
        cached = answers(con, before)[0]
        binding = deps(before) if use_patch else None
        t1 = perf_counter_ns()
        if use_patch:
            # One transaction for source rows and the durable batch; no separate fsync.
            with con:
                con.execute('BEGIN')
                changes = []
                for i, after in batch:
                    pre = con.execute(f'SELECT date_key,is_deleted,currency_code,status_code,{FIELD} '
                                      f'FROM {TABLE} WHERE id=?', (i,)).fetchone()
                    con.execute(f'UPDATE {TABLE} SET {FIELD}=? WHERE id=?', (after[-1], i))
                    changes.append((pre, after))
                con.execute('INSERT INTO change_batch VALUES (0,1,?)', (dump(changes),))
        else:
            with con:
                con.execute('BEGIN')
                con.executemany(f'UPDATE {TABLE} SET {FIELD}=? WHERE id=?', ((r[-1], i) for i, r in batch))
        t2 = perf_counter_ns()
        if use_patch:
            changes = json.loads(con.execute('SELECT payload FROM change_batch WHERE from_v=0 AND to_v=1').fetchone()[0])
            fresh = totals(apply(CONTRACT, state, DATES, changes))
        else:
            fresh = fixed(con)
        reply, recomputed = (cached, 0) if fresh == before else answers(con, fresh, binding, cached)
        t3 = perf_counter_ns()
        assert [(m, *(round(v * 100) for v in values)) for m, *values in reply.values()] == reference(con)
        assert fresh != before
        scale = 1000
        return dict(cold=(t1-t0)/scale, write=(t2-t1)/scale, read_apply=(t3-t2)/scale,
                    total=(t3-t0)/scale, recomputed=recomputed)


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--output', type=Path, required=True)
    args = p.parse_args()
    args.output.mkdir(exist_ok=False)
    db = args.output / 'bench.sqlite'
    rows = []
    for label, seeds in [('calibration', TRAIN), ('heldout', CHECK)]:
        for n in COUNTS:
            for width in WIDTHS:
                if not width <= n <= width * ROWS_PER_MONTH:
                    continue
                for index, seed in enumerate(seeds):
                    old, batch = workload(seed, n, width)
                    results = {}
                    for arm in ('patch','equal') if index % 2 else ('equal','patch'):
                        results[arm] = refresh(db, old, batch, arm == 'patch')
                    rows.append(dict(split=label, n=n, width=width, seed=seed, **results))
    # A single cutoff uses the transaction write count known before journaling.
    # Closure is not fed to the pre-journal decision: it would be future data.
    train = [r for r in rows if r['split'] == 'calibration']
    def savings(group, cutoff):
        return sum(r['equal']['total'] - r['patch']['total'] for r in group if r['n'] <= cutoff)
    cuts = (0, *COUNTS)
    cutoff = max(cuts, key=lambda k: (savings(train, k), -k))
    test = [r for r in rows if r['split'] == 'heldout']
    cells = defaultdict(list)
    for r in test:
        cells[r['n'], r['width']].append(r)
    summary = [dict(n=n, width=k, median_equal_us=round(median(x['equal']['total'] for x in group), 2),
                    median_patch_us=round(median(x['patch']['total'] for x in group), 2),
                    median_diff_us=round(median(x['equal']['total'] - x['patch']['total'] for x in group), 2),
                    patched_rows=int(median(x['patch']['recomputed'] for x in group)))
               for (n, k), group in cells.items()]
    output = dict(heldout_cutoff=cutoff, heldout_count=len(test),
                  heldout_saved_us=savings(test, cutoff), always_saved_us=savings(test, max(COUNTS)),
                  heldout_baseline_us=sum(r['equal']['total'] for r in test), cells=summary, rows=rows)
    (args.output / 'results.json').write_text(dump(output)+'\n', encoding='utf8')
    print({k:v for k,v in output.items() if k not in ('rows','cells')})
    print(*summary, sep='\n')


if __name__ == '__main__':
    main()
