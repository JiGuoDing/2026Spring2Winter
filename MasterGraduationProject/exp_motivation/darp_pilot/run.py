import argparse
import json
import re
import statistics
import sys
from collections import Counter
from pathlib import Path
from time import perf_counter_ns

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / 'dataset'
sys.path.insert(0, str(DATA))
from db import compare, executor

ARMS = ('rebuild', 'equivalence', 'patch')
REPEATS = 61


def read(path):
    return [json.loads(line) for line in (DATA / path).read_text(encoding='utf8').splitlines()]


def dump(value):
    return json.dumps(value, ensure_ascii=False, separators=(',', ':'), allow_nan=False)


def valid(result):
    return not (result['error'] or result['truncated'])


def assemble(columns, blocks):
    return '{"columns":' + dump(columns) + ',"rows":[' + ','.join(blocks) + ']}'


def key(row):
    return tuple((type(cell), cell.hex() if type(cell) is float else cell) for cell in row)


def bind(result):
    return {key(row): block for row, block in zip(result['rows'], result['blocks'])}


def baseline(result):
    blocks = [dump(row) for row in result['rows']]
    return {**result, 'blocks': blocks, 'text': assemble(result['columns'], blocks)}


def publishable(read_version, commit_version):
    return read_version == commit_version


def repair(arm, old, new, index, same_scope, read_version, commit_version):
    if not same_scope:
        return None, 0, 'incompatible_scope'
    if not valid(new):
        return None, 0, 'incomplete_new'
    if not publishable(read_version, commit_version):
        return None, 0, 'stale_read'
    compatible = valid(old) and old['columns'] == new['columns']
    if arm != 'rebuild' and compatible and old['rows'] == new['rows']:
        # Python's equality aliases integers and floats; the text does not.
        if all(key(a) == key(b) for a, b in zip(old['rows'], new['rows'])):
            return old['text'], 0, 'unchanged'
    if arm == 'patch' and compatible and index is not None:
        blocks, renders = [], 0
        for row in new['rows']:
            block = index.get(key(row))
            if block is None:
                renders += 1
                block = dump(row)
            blocks.append(block)
        return assemble(new['columns'], blocks), renders, 'patch' if renders < len(blocks) else 'no_reuse'
    return baseline(new)['text'], len(new['rows']), 'rebuild'


def ordered(sql):
    words = re.findall(r'[()]|[A-Za-z_][A-Za-z_0-9]*|[^\s]', executor._mask(sql).upper())
    depth = 0
    for i, token in enumerate(words):
        depth += (token == '(') - (token == ')')
        if depth == 0 and words[i:i + 2] == ['ORDER', 'BY']:
            return True
    return False


def score(ref, actual, is_ordered, positional=False):
    if not valid(ref) or actual is None or not valid(actual):
        return None
    if positional:
        if len(ref['columns']) != len(actual['columns']):
            return False
        actual = {**actual, 'columns': ref['columns']}
    return compare.compare(ref, actual, ordered=is_ordered)['equal']


def evaluate(case, sql, gold):
    versions = case['old_version'], case['new_version']
    old, new = [executor.execute(v, sql) for v in versions]
    reference_old, reference_new = [executor.execute(v, gold) for v in versions]
    order = ordered(gold)
    gold_equal = score(reference_old, reference_new, order)
    out = {**case, 'candidate_sql': sql, 'gold_ordered': order,
           'gold_changed': None if gold_equal is None else not gold_equal,
           'old': old, 'new': new, 'reference_old': reference_old, 'reference_new': reference_new}
    times = {arm: [] for arm in ARMS}
    answers = {}
    if not valid(old):
        out.update(status='cold_exec_failed', arms={}, bind_us=None, cold_us=None)
        return out
    cold_times, bind_times = [], []
    for rep in range(REPEATS):
        start = perf_counter_ns()
        cached = baseline(old)
        after = perf_counter_ns()
        index = bind(cached)
        end = perf_counter_ns()
        cold_times.append((after - start) / 1000)
        bind_times.append((end - after) / 1000)
        rotation = rep % len(ARMS)
        for arm in ARMS[rotation:] + ARMS[:rotation]:
            start = perf_counter_ns()
            answers[arm] = repair(arm, cached, new, index, True, versions[1], versions[1])
            times[arm].append((perf_counter_ns() - start) / 1000)
    cold_us, bind_us = map(statistics.median, (cold_times, bind_times))
    out.update(status='measured' if valid(new) else 'new_exec_failed', cold_us=cold_us, bind_us=bind_us)
    out['candidate_old_gold'] = score(reference_old, old, order)
    out['candidate_new_gold'] = score(reference_new, new, order)
    out['candidate_old_positional'] = score(reference_old, old, order, positional=True)
    out['candidate_new_positional'] = score(reference_new, new, order, positional=True)
    out['arms'] = {}
    for arm, (text, renders, route) in answers.items():
        decoded = None if text is None else {**json.loads(text), 'error': None, 'truncated': False}
        faithful = decoded is not None and decoded['columns'] == new['columns'] and all(
            key(a) == key(b) for a, b in zip(decoded['rows'], new['rows'], strict=True))
        wall_us = statistics.median(times[arm])
        out['arms'][arm] = dict(route=route, renders=renders, answer=text, faithful=faithful,
                                equals_rebuild=text is not None and text == answers['rebuild'][0],
                                gold=score(reference_new, decoded, order), wall_us=wall_us,
                                one_update_us=cold_us + wall_us + (bind_us if arm == 'patch' else 0)
                                + 1000 * (old['elapsed_ms'] + new['elapsed_ms']))
    return out


def fixture_checks():
    def result(rows, truncated=False):
        return dict(columns=['x'], rows=[[x] for x in rows], error=None, truncated=truncated)

    old = baseline(result(range(20)))
    ctx = bind(old), True, 'v1', 'v1'
    target = result([19, 0, 19, *range(2, 16), 21])
    patch = repair('patch', old, target, *ctx)
    checks = {
        'membership_order_duplicates': patch[0] == baseline(target)['text'] and patch[1] == 1,
        'missing_binding': repair('patch', old, target, None, *ctx[1:])[2] == 'rebuild',
        'truncated_prefix': repair('patch', old, result(range(15), True), *ctx)[2] == 'incomplete_new',
        'hidden_change': repair('patch', old, result([*range(19), 21]), *ctx)[2] == 'patch',
        'scope_mismatch': repair('patch', old, target, ctx[0], False, 'v1', 'v1')[2] == 'incompatible_scope',
        'commit_advanced': repair('patch', old, target, ctx[0], True, 'v1', 'v2')[2] == 'stale_read',
        'type_change': repair('patch', baseline(result([1])), result([1.0]), {}, *ctx[1:])[0] == baseline(result([1.0]))['text'],
        'signed_zero': repair('patch', baseline(result([0.0])), result([-0.0]), bind(baseline(result([0.0]))), *ctx[1:])[0] == baseline(result([-0.0]))['text'],
    }
    assert all(checks.values()), checks
    return checks


def cohorts():
    contexts = {r['req_id']: r for r in read('events/request_context.jsonl')}
    candidates = {(r['req_id'], r['task_id'], r['snapshot']): r['pred_sql'] for r in
                  read('costs/plan_e2e_quality_30.jsonl') if r['arm'] == 'slot_bind'}
    tasks = {r['task_id']: r['gold_sql'] for r in read('tasks/tasks.jsonl')}
    event = [dict(id=r['pair_id'], req_id=r['req_id'], task_id=r['task_id'],
                  cluster=r['event_id'], old_version=r['snapshot'], new_version=f"v{r['new_ver'] - 1}",
                  change_type=r['change_type']) for r in read('events/repair_calibration_sample.jsonl')]
    coverage = [dict(id=req, req_id=req, task_id=task, cluster=f'{old}->{new}',
                     old_version=old, new_version=new, change_type='fixed_contract')
                for req, task, old in sorted(candidates) for new in [f'v{int(old[1:]) + 1}']]
    for name, samples in [('event', event), ('coverage', coverage)]:
        for c in samples:
            c['cohort'] = name
            sql = candidates.get((c['req_id'], c['task_id'], c['old_version']))
            if c['old_version'] >= c['new_version'] or c['new_version'] not in {'v1', 'v2'}:
                reason = 'no_forward_snapshot'
            elif not sql:
                reason = 'missing_candidate_sql'
            elif contexts[c['req_id']]['permission_negative']:
                reason = 'permission_negative'
            elif name == 'event' and c['change_type'] != 'data_row_change':
                reason = 'query_contract_not_established'
            else:
                reason = None
            yield c, sql, tasks[c['task_id']], reason


def summarize(rows):
    result = {}
    for cohort in ('event', 'coverage'):
        items = [r for r in rows if r['cohort'] == cohort]
        admitted = [r for r in items if not r.get('excluded')]
        changed = [r for r in admitted if r['gold_changed'] is True]
        stats = dict(candidates=len(items), exclusions=Counter(r['excluded'] for r in items if r.get('excluded')),
                     statuses=Counter(r['status'] for r in admitted))
        for name, group in [('all', admitted), ('reference_changed', changed),
                            ('changed_both_strict_correct', [r for r in changed if r.get('candidate_old_gold') and r.get('candidate_new_gold')]),
                            ('changed_both_positional_correct', [r for r in changed if r.get('candidate_old_positional') and r.get('candidate_new_positional')])]:
            measured = [r for r in group if r['status'] == 'measured']
            stats[name] = dict(pairs=len(group), measured=len(measured), clusters=len({r['cluster'] for r in group}),
                               arms={arm: dict(renders=sum(r['arms'][arm]['renders'] for r in measured),
                                               faithful=sum(r['arms'][arm]['faithful'] for r in measured),
                                               equals_rebuild=sum(r['arms'][arm]['equals_rebuild'] for r in measured),
                                               gold=sum(r['arms'][arm]['gold'] is True for r in measured),
                                               routes=Counter(r['arms'][arm]['route'] for r in measured),
                                               wall_us=round(sum(r['arms'][arm]['wall_us'] for r in measured), 2),
                                               one_update_us=round(sum(r['arms'][arm]['one_update_us'] for r in measured), 2))
                                     for arm in ARMS})
        result[cohort] = stats
    return result


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    checks = fixture_checks()
    args.output.mkdir(parents=False, exist_ok=False)
    rows = []
    with (args.output / 'pairs.jsonl').open('x', encoding='utf8') as stream:
        for case, sql, gold, reason in cohorts():
            row = {**case, 'excluded': reason} if reason else evaluate(case, sql, gold)
            rows.append(row)
            stream.write(dump(row) + '\n')
            stream.flush()
    summary = {'fixtures': checks, 'timing_repeats': REPEATS, 'cohorts': summarize(rows)}
    with (args.output / 'summary.json').open('x', encoding='utf8') as stream:
        json.dump(summary, stream, indent=2)
    print(json.dumps(summary, indent=2))


if __name__ == '__main__':
    main()
