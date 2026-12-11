"""Paired, single-request answer-layer pilot; no production cache changes."""

import argparse
import hashlib
import json
import os
import shutil
import sqlite3
import statistics
import tempfile
import time
import urllib.error
import urllib.request
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path


DATASET = Path(__file__).resolve().parents[2]
BASE = DATASET / 'db' / 'snapshots' / 'v0.sqlite'
MODEL = 'gemma-4-e2b'
SECTIONS = {
    'sales': 'fact_sales_daily', 'refunds': 'fact_refunds',
    'inventory': 'fact_inventory_snapshot', 'orders': 'fact_orders',
    'payments': 'fact_payments', 'shipments': 'fact_shipments',
    'subscriptions': 'fact_subscriptions', 'returns': 'fact_returns',
}
FILTER = "date_key BETWEEN 20240201 AND 20240229 AND is_deleted=0 AND currency_code='CNY'"
SCALE = 1000  # Display monetary KPIs in whole thousands of CNY.
PROMPT = ('Render a business snapshot as a JSON object. For each input key, use exactly '
          'that key in the output. When its value is an object, join its three fields '
          'value, basis, state in this order with spaces. Do not calculate or change any field. '
          'When the input value is already a string, copy it unchanged. '
          'Return only the JSON object.\n'
          'Example input: {"orders":{"value":12,"basis":"net","state":"alert"},'
          '"returns":{"value":40,"basis":"gross","state":"normal"},"summary":"1"}\n'
          'Example output: {"orders":"12 net alert","returns":"40 gross normal","summary":"1"}\n'
          'Actual input: ')


@dataclass(frozen=True)
class Case:
    name: str
    db: Path
    version: tuple[str, str]
    touched: tuple[str, ...] = ()
    sales_floor: int = 0
    sales_basis: str = 'net'

    @property
    def native(self):
        return self.name in ('q151', 'q177')

    @property
    def keys(self):
        return (self.name,) if self.native else (*SECTIONS, 'summary')


def connect(path):
    return closing(sqlite3.connect(path.resolve().as_uri() + '?mode=ro&immutable=1', uri=True))


def section(c, case, key):
    basis = case.sales_basis if key == 'sales' else ('quantity' if key == 'inventory' else 'net')
    field, scale = ('quantity', 1) if basis == 'quantity' else (basis + '_amount', SCALE)
    value, = c.execute(f'SELECT CAST(ROUND(SUM({field}) / ?, 0) AS INTEGER) '
                       f'FROM {SECTIONS[key]} WHERE {FILTER}', (scale,)).fetchone()
    return [value, basis, case.sales_floor if key == 'sales' else 0]


def native_evidence(c, key):
    if key == 'q151':
        return c.execute("""SELECT substr(d.name,1,7), ROUND(SUM(f.gross_amount),2)
            FROM fact_subscriptions f JOIN dim_date d ON f.date_key=d.date_key
            WHERE f.date_key BETWEEN 20240101 AND 20240331 AND f.is_deleted=0
            AND f.currency_code='CNY' AND f.status_code='active' GROUP BY 1 ORDER BY 1""").fetchall()
    return c.execute("""SELECT d.region_code, ROUND(SUM(f.amount),2)
        FROM fact_promotion_apply f JOIN dim_customer d ON f.customer_key=d.customer_id
        WHERE f.date_key BETWEEN 20240201 AND 20240229 AND f.is_deleted=0
        AND f.currency_code='CNY' GROUP BY 1 ORDER BY 1""").fetchall()


def fixtures(directory):
    directory.mkdir(parents=True, exist_ok=True)
    with connect(BASE) as c:
        v, _, _ = section(c, Case('old', BASE, ('d0', 's0')), 'sales')
    old = Case('old', BASE, ('d0', 's0'), sales_floor=v - 100)

    def edit(name, statement, params=()):
        path = directory / (name + '.sqlite')
        shutil.copyfile(BASE, path)
        with closing(sqlite3.connect(path)) as c, c:
            if c.execute(statement, params).rowcount != 1:
                raise ValueError('fixture must change one row: ' + name)
        return path

    def change_refund(name, field, expression):
        return edit(name, f'UPDATE fact_refunds SET {field}={expression} WHERE refunds_id='
                          f'(SELECT MIN(refunds_id) FROM fact_refunds WHERE {FILTER})')

    fact = change_refund('fact', 'net_amount', 'net_amount+25000')
    noop = change_refund('no_change', 'updated_at', "'2024-04-01T00:00:00Z'")
    month = edit('q151', """UPDATE fact_subscriptions SET gross_amount=gross_amount+600000
        WHERE subscriptions_id=(SELECT MIN(subscriptions_id) FROM fact_subscriptions
        WHERE date_key BETWEEN 20240301 AND 20240331 AND currency_code='CNY'
        AND is_deleted=0 AND status_code='active')""")
    region = edit('q177', 'UPDATE fact_promotion_apply SET amount=amount-240000 WHERE promotion_apply_id=8')
    cases = [Case('threshold', BASE, ('d1-threshold', 's0'), ('sales',), v + 100),
             Case('rebind', BASE, ('d1-rebind', 's0'), ('sales',), v - 100, 'gross'),
             Case('fact', fact, ('d0', 's1-fact'), ('refunds',), v - 100),
             Case('no_change', noop, ('d0', 's1-no-change'), ('refunds',), v - 100),
             Case('q151', month, ('d0', 's1-q151')), Case('q177', region, ('d0', 's1-q177'))]
    return old, cases


def collect(case, cached=None):
    with connect(case.db) as c:
        if case.native:
            return {case.name: native_evidence(c, case.name)}
        inputs = dict(cached or {})
        for key in case.touched if cached else SECTIONS:
            if cached and case.name == 'threshold' and key == 'sales':
                value, basis, _ = cached[key]
                inputs[key] = [value, basis, case.sales_floor]
            else:
                inputs[key] = section(c, case, key)
    inputs['summary'] = sum(inputs[k][0] < inputs[k][2] for k in SECTIONS)
    return inputs


def runtime_expected(key, evidence):
    if key == 'summary':
        return str(evidence)
    if key == 'q151':
        deltas = [(b[0], round(b[1]-a[1], 2)) for a, b in zip(evidence, evidence[1:])]
        month, delta = max(deltas, key=lambda row: abs(row[1]))
        return f'{month}:{delta:.2f}'
    if key == 'q177':
        avg = sum(x[1] for x in evidence) / len(evidence)
        return ','.join(f'{r}:{total:.2f}' for r, total in sorted(evidence, key=lambda x: -x[1]) if total > avg)
    value, basis, floor = evidence
    return f'{value} {basis} {"alert" if value < floor else "normal"}'


def input_for_model(inputs):
    result = {}
    for k, v in inputs.items():
        if k in ('summary', 'q151', 'q177'):
            result[k] = runtime_expected(k, v)
        else:
            value, basis, floor = v
            result[k] = dict(value=value, basis=basis, state='alert' if value < floor else 'normal')
    return result


def oracle(case):
    """Independent full recompute: no cached evidence, candidates, or gate."""
    with connect(case.db) as c:
        if case.native:
            with (DATASET / 'tasks' / 'tasks.jsonl').open(encoding='utf8') as src:
                tasks = (json.loads(line) for line in src)
                sql = next(t['gold_sql'] for t in tasks if t['task_id'] == case.name)
            rows = c.execute(sql).fetchall()
            if case.name == 'q151':
                first = sorted(rows, key=lambda x: abs(x[3]), reverse=True)[0]
                outcome = '{}:{:.2f}'.format(first[0], first[3])
            else:
                outcome = ','.join('{}:{:.2f}'.format(region, amount) for region, amount in rows)
            return {case.name: outcome}
        result = {}
        alerts = 0
        for name, table in SECTIONS.items():
            col, label = ('quantity', 'quantity') if name == 'inventory' else (
                ('gross_amount', 'gross') if name == 'sales' and case.sales_basis == 'gross' else ('net_amount', 'net'))
            raw, = c.execute(f'SELECT SUM({col}) FROM {table} WHERE currency_code=? AND is_deleted=? '
                             'AND date_key >= ? AND date_key < ?', ('CNY', 0, 20240201, 20240301)).fetchone()
            value = round(raw if name == 'inventory' else raw / 1000)
            alarm = name == 'sales' and value < case.sales_floor or name != 'sales' and value < 0
            alerts += alarm
            result[name] = '{} {} {}'.format(value, label, 'alert' if alarm else 'normal')
        return dict(result, summary=str(alerts))


def parse_answer(raw, case):
    if not raw:
        return {}
    text = raw.strip()
    if text.startswith('```') and text.endswith('```'):
        text = text.split('\n', 1)[-1].removesuffix('```').strip()
    try:
        data = json.loads(text)
    except (ValueError, TypeError):
        return {}
    if not isinstance(data, dict) or not all(isinstance(k, str) and isinstance(v, str) for k, v in data.items()):
        return {}
    return data


def render_for_test(inputs, case):
    return json.dumps({k: runtime_expected(k, v) for k, v in inputs.items()}), 20, 10, 0


def generate(call, inputs, case, calls):
    start = time.perf_counter()
    try:
        raw, prompt, completion, cached = call(inputs, case)
    except (OSError, ValueError, KeyError) as exc:
        calls.append(dict(error=type(exc).__name__, ms=(time.perf_counter()-start)*1000,
                          prompt_tokens=None, completion_tokens=None, cached_prompt_tokens=None))
        return {}
    calls.append(dict(ms=(time.perf_counter()-start)*1000, prompt_tokens=prompt, raw=raw,
                      completion_tokens=completion, cached_prompt_tokens=cached))
    result = parse_answer(raw, case)
    return result if result == {k: runtime_expected(k, v) for k, v in inputs.items()} else {}


def seed(old, call):
    start = time.perf_counter()
    inputs = collect(old)
    evidence_ms = (time.perf_counter()-start)*1000
    calls = []
    answer = generate(call, inputs, old, calls)
    dep_start = time.perf_counter()
    dep = {k: (k, 'summary') for k in SECTIONS}
    dep_ms = (time.perf_counter()-dep_start)*1000
    return dict(inputs=inputs, answer=answer, dependencies=dep, calls=calls,
                old_version=old.version, evidence_ms=evidence_ms, dependencies_ms=dep_ms,
                seed_bytes=len(json.dumps([answer, dep]).encode('utf8')),
                total_ms=(time.perf_counter()-start)*1000)


def run_arm(case, cold, call, *, repair, interval_complete=True, advance=False):
    start = time.perf_counter()
    calls, candidates, changed = [], [], []
    fallback = None
    current = collect(case, cold['inputs'] if interval_complete else None)
    evidence_ms = (time.perf_counter()-start)*1000
    if repair:
        if not interval_complete:
            fallback = 'unknown_interval'
        elif case.native:
            fallback = 'unsupported_topology'
        elif not cold['answer']:
            fallback = 'no_legal_seed'
        else:
            candidates = sorted({k for item in case.touched for k in cold['dependencies'][item]})
            changed = [k for k in candidates if current[k] != cold['inputs'][k]]
            patch = generate(call, {k: current[k] for k in changed}, case, calls) if changed else {}
            answer = dict(cold['answer'], **patch)
            if (changed and not patch) or answer != {k: runtime_expected(k, v) for k, v in current.items()}:
                fallback = 'invalid_repair'
    if not repair or fallback:
        answer = generate(call, current, case, calls)
    observed = ('d-advanced', case.version[1]) if advance else case.version
    status = 'published' if answer and observed == case.version else 'not_published'
    serialized = json.dumps(answer, sort_keys=True) if status == 'published' else None
    return dict(arm='repair' if repair else 'baseline', status=status, answer=serialized, ms=(time.perf_counter()-start)*1000,
                evidence_ms=evidence_ms, fallback=fallback, candidates=candidates, changed=changed,
                calls=calls, version=case.version,
                reject_reason=None if status == 'published' else ('version_advanced' if advance else 'invalid_output'))


def evaluate(case, arm, cold):
    expected = oracle(case)
    actual = parse_answer(arm['answer'], case)
    old = cold['answer']
    should_change = {k for k, v in expected.items() if old.get(k) != v} if not case.native else set()
    return dict(correct=sum(actual.get(k) == v for k, v in expected.items()), required=len(expected),
                passed=actual == expected, should_change=sorted(should_change),
                missed=sorted(should_change - set(arm['candidates'])) if arm['arm'] == 'repair' and arm['fallback'] is None else None,
                drift=sorted(k for k in set(expected).intersection(old) - should_change if k in actual and actual[k] != old[k]))


def client(url, key):
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    headers = {'Authorization': 'Bearer '+key, 'Content-Type': 'application/json'}

    def request(route, payload=None):
        data = json.dumps(payload).encode() if payload is not None else None
        with opener.open(urllib.request.Request(url.rstrip('/') + route, headers=headers, data=data), timeout=30) as res:
            return json.load(res)

    available = request('/models')
    if MODEL not in [x['id'] for x in available['data']]:
        raise ValueError('required model not served')

    def call(inputs, case):
        response = request('/chat/completions', dict(model=MODEL, temperature=0, max_tokens=384,
                           seed=1211, chat_template_kwargs={'enable_thinking': False},
                           messages=[{'role':'user','content':PROMPT+json.dumps(input_for_model(inputs))}]))
        usage = response['usage']
        return (response['choices'][0]['message']['content'] or '', usage['prompt_tokens'],
                usage['completion_tokens'], (usage.get('prompt_tokens_details') or {}).get('cached_tokens'))
    return call


def summarize(pairs):
    results = {}
    for key in dict.fromkeys(x['case'] for x in pairs):
        xs = [x for x in pairs if x['case'] == key]
        med = statistics.median
        data = dict(n=len(xs), baseline_ms=med(x['baseline']['ms'] for x in xs),
                    repair_ms=med(x['repair']['ms'] for x in xs),
                    paired_delta_ms=med(x['repair']['ms']-x['baseline']['ms'] for x in xs))
        for label in ('baseline', 'repair'):
            data[label + '_passes'] = sum(x[label]['eval']['passed'] for x in xs)
            for field in ('prompt_tokens', 'completion_tokens'):
                values = [[y[field] for y in x[label]['calls']] for x in xs]
                data[label + '_' + field] = None if any(None in v for v in values) else med(sum(v) for v in values)
        results[key] = data
    return results


def run(args):
    call = client(args.base_url, os.environ.get('DARP_API_KEY', '')) if args.live else render_for_test
    args.out.mkdir(parents=True, exist_ok=False)
    with tempfile.TemporaryDirectory() as tmp:
        old, cases = fixtures(Path(tmp))
        native_before = {x.name: oracle(Case(x.name, BASE, old.version)) for x in cases if x.native}
        expected = {x.name: oracle(x) for x in cases}
        if any(native_before[k] == expected[k] for k in native_before):
            raise ValueError('native event did not change target claim')
        warmup = []
        if args.live:
            generate(call, {'sales': [123, 'net', 130]}, old, warmup)
        cold = seed(old, call)
        manifest = dict(model=MODEL if args.live else None, prompt=PROMPT if args.live else None,
                        warmup=warmup, base_sha256=hashlib.sha256(BASE.read_bytes()).hexdigest(),
                        native_before=native_before, cold=cold, cases=[dict(name=x.name, version=x.version,
                        snapshot_sha256=hashlib.sha256(x.db.read_bytes()).hexdigest(), touched=x.touched,
                        sales_floor=x.sales_floor, sales_basis=x.sales_basis, expected=expected[x.name]) for x in cases])
        (args.out/'manifest.json').write_text(json.dumps(manifest, indent=2)+'\n', encoding='utf8')
        pairs = []
        with (args.out/'pairs.jsonl').open('x', encoding='utf8') as out:
            for repeat in range(3 if args.live else 1):
                for index, case in enumerate(cases):
                    order = ['baseline', 'repair'] if (repeat + index) % 2 == 0 else ['repair', 'baseline']
                    row = dict(case=case.name, repeat=repeat, order=order)
                    for arm in order:
                        row[arm] = run_arm(case, cold, call, repair=arm == 'repair')
                    for arm in order:
                        row[arm]['eval'] = evaluate(case, row[arm], cold)
                    pairs.append(row)
                    out.write(json.dumps(row) + '\n')
                    out.flush()
                    print(case.name, repeat+1, *(f"{a}={row[a]['ms']:.0f}ms/{row[a]['status']}" for a in order), flush=True)
        summary = summarize(pairs)
        (args.out/'summary.json').write_text(json.dumps(summary, indent=2)+'\n', encoding='utf8')
        return summary


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--live', action='store_true', help='otherwise use a test double; not measured evidence')
    parser.add_argument('--base-url', default='http://127.0.0.1:8002/v1')
    parser.add_argument('--out', type=Path, required=True, help='new directory for results')
    run(parser.parse_args())
