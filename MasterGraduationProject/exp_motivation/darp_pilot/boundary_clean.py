"""Paired crossover: lean baseline, identical writes, optional atomic journal."""
import argparse
import json
import random
import tempfile
from collections import defaultdict
from contextlib import closing
from pathlib import Path
from statistics import median
from time import perf_counter_ns

from boundary import CONTRACT, DATES, FIELD, TABLE, reference
from delta import apply, initial, totals
from journal import schema
from monthly import answers, deps, executor
from run import dump

SIZES = (100, 1000)
COUNTS = (4, 32, 96, 288)
WIDTHS = (1, 4, 12)
SEEDS = {'train': (71, 72, 73), 'heldout': (193, 194, 195, 196)}


def workload(size, seed, n, width):
    rng = random.Random(seed)
    old = {m*size+j: (d, 0, 'CNY', 'paid', rng.randrange(100, 100000) / 100)
           for m, d in enumerate(DATES) for j in range(size)}
    months = rng.sample(range(len(DATES)), width)
    initial_ids = [m * size + rng.randrange(size) for m in months]
    sample = [m * size + j for m in months for j in range(size) if m * size + j not in initial_ids]
    ids = initial_ids + rng.sample(sample, n-width)
    return old, [((round(old[i][-1]*100) + rng.randint(1,5000))/100, i) for i in sorted(ids)]


def lean(con):
    return dict(con.execute(f'''SELECT d.name, SUM(CAST(ROUND(100*f.{FIELD}) AS INTEGER))/100.0
        FROM {TABLE} f JOIN dim_date d USING(date_key)
        WHERE f.status_code='paid' AND f.is_deleted=0 AND f.currency_code='CNY' GROUP BY 1'''))


def stages(db, old, batch, mode, durable):
    with closing(executor.sqlite3.connect(db)) as con:
        if durable:
            assert con.execute('PRAGMA journal_mode=DELETE').fetchone()[0] == 'delete'
            con.execute('PRAGMA synchronous=FULL')
        for table in (TABLE, 'dim_date', 'darp_log', 'darp_version'):
            con.execute(f'DROP TABLE IF EXISTS {table}')
        schema(con, TABLE, FIELD, old, DATES.items())
        con.executescript(f'''CREATE TABLE darp_version (v INTEGER NOT NULL);
          INSERT INTO darp_version VALUES (0);
          CREATE TABLE darp_log (target_v, row_id, day, deleted, currency, status, before_amt, after_amt);
          {'CREATE TRIGGER darp_capture AFTER UPDATE ON ' + TABLE + ' BEGIN INSERT INTO darp_log SELECT v+1, OLD.id, OLD.date_key, OLD.is_deleted, OLD.currency_code, OLD.status_code, OLD.' + FIELD + ', NEW.' + FIELD + ' FROM darp_version; END;' if mode != 'equal' else ''}''')
        start = perf_counter_ns()
        state = initial(con, CONTRACT) if mode == 'patch' else None
        before = totals(state) if mode == 'patch' else lean(con)
        cached, _ = answers(con, before)
        bind = deps(before) if mode == 'patch' else None
        cold = perf_counter_ns()
        with con:
            con.execute('BEGIN')
            con.executemany(f'UPDATE {TABLE} SET {FIELD}=? WHERE id=?', batch)
            con.execute('UPDATE darp_version SET v=1 WHERE v=0')
        written = perf_counter_ns()
        if mode == 'patch':
            with con:
                con.execute('BEGIN')
                valid_version = con.execute('SELECT v FROM darp_version').fetchone() == (1,)
                log = con.execute('SELECT row_id,day,deleted,currency,status,before_amt,after_amt '
                                  'FROM darp_log WHERE target_v=1 ORDER BY row_id').fetchall()
                assert valid_version and len(log) == len(batch) and len({row[0] for row in log}) == len(batch)
                changes = [(tuple(row[1:-1]), (*row[1:-2], row[-1])) for row in log]
                after = totals(apply(CONTRACT, state, DATES, changes))
        else:
            after = lean(con)
        result, count = (cached, 0) if after == before else answers(con, after, bind, cached)
        end = perf_counter_ns()
        assert after != before and [(m, *(round(x*100) for x in xs)) for m,*xs in result.values()] == reference(con)
        return dict(cold=(cold-start)/1000, write=(written-cold)/1000, refresh=(end-written)/1000,
                    total=(end-start)/1000, rows=count)


def report(rows):
    def gain(row, base):
        return row[base]['total'] - row['patch']['total']

    splits = {label: [r for r in rows if r['split'] == label] for label in SEEDS}
    train, test = splits['train'], splits['heldout']
    # Only pre-write information is allowed. Keep the policy deliberately simple.
    # One cutoff in write/scan ratio for both table sizes; conservatively demand
    # positive cell-median gains in the admitted calibration cells.
    out = {}
    for baseline in ('equal', 'logged_equal'):
        cells = defaultdict(list)
        for r in train:
            cells[r['size'], r['n'], r['width']].append(gain(r, baseline))
        grid = sorted({0, *(n/(size*len(DATES)) for size,n,_ in cells)})
        acceptable = [x for x in grid if all(median(z) > 0 for (size,n,_),z in cells.items()
                                             if n / (size*len(DATES)) <= x)]
        cut = max(acceptable)
        chosen = [r for r in test if r['n'] / (r['size']*len(DATES)) <= cut]
        wc = defaultdict(list)
        for r in test:
            wc[r['size'],r['n'],r['width']].append(gain(r, baseline))
        out[baseline] = dict(cutoff=cut, chosen=len(chosen), heldout=len(test),
                             chosen_pair_wins=sum(gain(r,baseline)>0 for r in chosen),
                             selected_gain_us=sum(gain(r,baseline) for r in chosen),
                             all_gain_us=sum(gain(r,baseline) for r in test),
                             chosen_baseline_us=sum(r[baseline]['total'] for r in chosen),
                             heldout_baseline_us=sum(r[baseline]['total'] for r in test),
                             cells=[(*k,round(median(v),2)) for k,v in wc.items()])
    return out


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--output', type=Path, required=True)
    p.add_argument('--memory', action='store_true')
    args = p.parse_args()
    rows = []
    with tempfile.NamedTemporaryFile(prefix='darp_crossover_',suffix='.sqlite',delete_on_close=False) as scratch:
        db = ':memory:' if args.memory else scratch.name
        for label, seeds in SEEDS.items():
            for size in SIZES:
                for n in COUNTS:
                    for width in WIDTHS:
                        if not width <= n <= width*size:
                            continue
                        for j, seed in enumerate(seeds):
                            old, batch = workload(size, seed, n, width)
                            order = ['equal', 'logged_equal', 'patch']
                            random.Random(j+size+n+width).shuffle(order)
                            arms = {a: stages(db, old, batch, a, not args.memory) for a in order}
                            rows.append(dict(split=label,size=size,n=n,width=width,seed=seed,order=order,**arms))
    summary = report(rows)
    with args.output.open('x',encoding='utf8') as f:
        f.write(dump(dict(mode='memory' if args.memory else 'local file FULL',summary=summary,rows=rows))+'\n')
    print(json.dumps({key: {k: v for k,v in s.items() if k != 'cells'} for key,s in summary.items()},indent=2))


if __name__ == '__main__':
    main()
