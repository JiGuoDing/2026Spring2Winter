"""Read-only two-host review for the 1,045–1,332 queue. Append local evidence only."""
from collections import Counter
from pathlib import PurePosixPath
import argparse
import json
import subprocess
import time

from base import D, P, R, now, sha
from batch_elapsed import append_one
from dispute_trace_follow import run as follow_disputes
from follow_release_checks import ready
from release_space import detailed, load, verify_storage
from storage_budget import HOSTS

ENDS = range(1068, 1333, 24)
LOG = P / 'logs' / 'resume1332d28.out'
# Record the implementation in memory at startup, even if a later extension is edited.
SOURCES = {name: sha(D / name) for name in (
    'follow_release_checks_after1044.py', 'batch_elapsed.py', 'extend_bodies.py',
    'follow_release_checks.py', 'dispute_trace_follow.py', 'storage_budget.py', 'release_space.py')}
SCRIPT = SOURCES['follow_release_checks_after1044.py']


def verified_checkpoint(n):
    obj = load(f'history_checkpoint{n}')
    assert obj['stats']['through'] == n and not obj['stats']['release']
    assert {f'{k}{n}' for k in ('review_status', 'lifecross', 'mergeaudit', 'sample_coverage',
                                'dispute_trace_follow', 'receipt_timing')} <= obj['pins'].keys()
    assert all(sha(R / (key + '.json')) == digest for key, digest in obj['pins'].items())
    return obj


def distribution(n):
    """A mirrored catalog alone is not evidence that both machines hold data."""
    plan = load(f'ranges_{n - 23}_{n}')
    routes = {PurePosixPath(row['directory']).name: row
              for row in load(f'catalog_xml{n}_months18')['routes'] if row['storage'] == 'sqlite+zstd'}
    assert len(plan) == 24 and len(routes) == n
    assert {x['job'] for x in plan} == {f'p{i}' for i in range(n - 23, n + 1)}
    assert {x['host'] for x in plan} == set(HOSTS)
    for row in plan:
        actual = routes[row['job']]
        assert (actual['host'], actual['file'], actual['source_sha256']) == (
            row['host'], row['file'], row['sha256'])
    return dict(Counter(x['host'] for x in plan))


def timing(n):
    """Extend the last signed time series, without restatting old receipt times."""
    assert n in ENDS
    previous = f'receipt_timing{n - 24}'
    prior = load(previous)
    assert prior['batches'][-1]['end'] == n - 24
    assert {int(i) for i in prior['signed']} == set(range(660, n, 24))
    for i, signature in prior['signed'].items():
        assert signature['sha256'] == sha(R / f'xml{i}_months18_storage.json')
    lines = LOG.read_text('utf8', errors='replace').splitlines()
    row, stamp = append_one(n, prior['signed'][str(n - 24)]['utc'], lines)
    row['revisions_per_dispatch_second'] = round(row['revisions'] / row['seconds_dispatch_proofs'], 2)
    row['revisions_per_interval_second'] = round(row['revisions'] / row['seconds_between_receipts'], 2)
    path = R / f'receipt_timing{n}.json'
    result = dict(prior, prior=sha(R / (previous + '.json')), script=SCRIPT, utc=now(),
                  batches=prior['batches'] + [row], signed={**prior['signed'], str(n): stamp})
    if path.exists():
        saved = load(path.stem)
        result['utc'] = saved['utc']
        assert result == saved
    else:
        with path.open('x', encoding='utf8') as f:
            json.dump(result, f, indent=2)
    return row


def summarize(n):
    assert n in ENDS and ready(n)
    dest = R / f'history_checkpoint{n}.json'
    if dest.exists():
        return verified_checkpoint(n)
    verified_checkpoint(n - 24)
    counts = distribution(n)
    rates = timing(n)
    follow_disputes(n)
    summary = load(f'review_status{n}')
    last = load(f'review_status{n - 24}')
    sample = load(f'sample_coverage{n}')
    changes = load(f'dispute_trace_follow{n}')
    assert changes['retained'] + changes['left'] == 1809
    assert summary['continuous'] == sample['checkpoint'] == n
    assert not any(x[field] for x in (summary, sample) for field in ('sample_drawn', 'draw_allowed'))
    assert sample['combined_sha256'] == summary['combined_sha256']
    assert summary['fixed_2348']['unresolved'] == changes['retained'] + changes['entered']
    assert summary['rows'] == sum(summary['bodies'].values())
    assert load(f'mergeaudit{n}')['report']['opening_rows'] == rates['opening_rows']
    observed, phase = detailed(historical=False)
    footprint = verify_storage(observed)
    for host in HOSTS:
        node = phase['hosts'][host]
        assert node['bytes'] == observed['hosts'][host]['parts']['phase2_20261225']
        assert node['parts']['shards/body.zst'] > 0 and node['parts']['shards/index.sqlite'] > 0
    fixed = observed['physical'] - sum(v for k, v in phase['parts'].items()
                                      if k.split('/')[0] in ('inputs', 'shards'))
    stats = dict(through=n, utc=now(), body_checked=summary['bodies']['text_checked'],
                 body_delta=summary['bodies']['text_checked'] - last['bodies']['text_checked'],
                 unresolved=summary['fixed_2348']['unresolved'], all_queues=summary['all_queues'],
                 left_since_732=changes['left'], entered_since_732=changes['entered'],
                 elapsed=rates['seconds_between_receipts'], pre_dispatch=rates['seconds_pre_dispatch'],
                 allocated=footprint['allocated'], host_bytes={h: x['bytes'] for h, x in observed['hosts'].items()},
                 batch_volumes=counts, within_balance=footprint['within_balance'], other_current=fixed,
                 preferred_next_host=footprint['preferred_next_host'], release=False)
    names = [f'{k}{n}' for k in ('review_status', 'lifecross', 'mergeaudit', 'sample_coverage',
                                 'dispute_trace_follow', 'receipt_timing')]
    names += [f'history_checkpoint{n - 24}', f'ranges_{n - 23}_{n}', f'catalog_xml{n}_months18',
              f'xml{n}_months18_storage', f'ranges_{n - 23}_{n}_progress']
    pins = {name: sha(R / (name + '.json')) for name in names}
    result = dict(stats=stats, script=SCRIPT, sources=SOURCES, pins=pins, storage=observed)
    with dest.open('x', encoding='utf8') as f:
        json.dump(result, f, indent=2)
    return result


def main():
    if not __debug__:
        raise RuntimeError('run without -O')
    parser = argparse.ArgumentParser()
    parser.add_argument('--after1044', action='store_true', required=True)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--follow', action='store_true')
    mode.add_argument('--through', type=int, choices=ENDS)
    args = parser.parse_args()
    for n in ENDS if args.follow else [args.through]:
        deadline = time.monotonic() + 24 * 3600
        while not ready(n) or not (R / f'history_checkpoint{n - 24}.json').is_file():
            if not args.follow or time.monotonic() > deadline:
                raise TimeoutError(n)
            time.sleep(30)
        for attempt in range(4):
            try:
                print(now(), json.dumps(summarize(n)['stats']), flush=True)
                break
            except (subprocess.SubprocessError, FileNotFoundError, json.JSONDecodeError):
                if attempt == 3:
                    raise
                time.sleep(45)


if __name__ == '__main__':
    main()
