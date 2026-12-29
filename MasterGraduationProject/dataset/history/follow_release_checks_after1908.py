"""Read-only two-host review for the 1,909–2,484 queue. Append local evidence only."""
from follow_release_checks_after1044 import verified_checkpoint, distribution
from run_evidence import MONITORED_ENDS, QUEUE_WAIT_SECONDS
from collections import Counter
from datetime import datetime
import argparse
import hashlib
import json
import re
import subprocess
import time

from base import D, P, R, now, sha
from batch_elapsed import append_one
from dispute_trace_follow import run as follow_disputes
from follow_release_checks import ready
from release_space import detailed, load, verify_storage
from storage_budget import HOSTS

ENDS = range(1932, MONITORED_ENDS[1908] + 1, 24)
LOG = P / 'logs' / 'resume2484a28.out'
# Record the implementation in memory at startup, even if a later extension is edited.
SOURCES = {name: sha(D / name) for name in (
    'follow_release_checks_after1908.py', 'follow_release_checks_after1044.py', 'run_evidence.py',
    'audit_body_queue.py', 'audit_guarded.py', 'node_mergeaudit.py', 'node_refresh.py', 'tie_sources.py',
    'remote_merge.py', 'remote_merge_node.py',
    'follow_coverage.py', 'follow_opening_checks.py', 'batch_elapsed.py', 'extend_bodies.py',
    'follow_release_checks.py', 'dispute_trace_follow.py', 'storage_budget.py', 'release_space.py')}
SCRIPT = SOURCES['follow_release_checks_after1908.py']


def check_remote_merge(n):
    """Verify server output against both remote re-reads and the local signed metadata."""
    tag = f'xml{n}_months18'
    old, new = load(f'xml{n-24}_months18'), load(tag)
    merge = load(f'remote_merge{n}')
    reread = load(f'mergeaudit{n}')['report']
    inputs = reread['inputs']
    spec = merge['inputs']
    assert spec['end']==n and not (spec['shadow'] or merge['sample_drawn'] or merge['draw_allowed'])
    assert merge['binding']==hashlib.sha256(json.dumps(spec,sort_keys=True,separators=(',',':')).encode()).hexdigest()
    assert spec['queue']==sha(R/f'ranges_{n-23}_{n}.json')
    assert (spec['prior'],spec['anchor'])==(inputs['old'],inputs['frame'])
    assert [x[:4] for x in spec['inputs']]==inputs['pieces'] and len(spec['inputs'])==24
    assert merge['n'] == inputs['n'] == new['archive_count'] == n
    assert merge['opening_ids'] == new['opening_ids'] == reread['total']
    assert merge['opening_rows'] == new['counts']['opening_rows'] == reread['opening_rows']
    assert merge['opening_sha256'] == new['opening_sha256'] == inputs['new']
    assert inputs['new'] == load(f'refresh{n}')['report']['inputs']['current']
    assert old['opening_sha256'] == inputs['old']
    assert inputs['frame'] == load('prefix_018')['frame_sha256']
    assert merge['added'] == reread['added'] == new['opening_ids']-old['opening_ids']
    assert old['opening_ids'] == reread['preserved']
    assert merge['opening_groups'] == new['opening_groups']
    assert Counter(old['opening_groups']) + Counter(reread['outcomes']) == Counter(new['opening_groups'])
    parts = merge['checked']
    assert len(parts) == 4 and sum(row[0] for row in parts) == new['opening_ids']
    assert all(row[0]>=0 and row[1:]==[0,0,0] for row in parts)
    ack = json.loads((P/'logs'/f'gpu04_{tag}_evidence.json').read_bytes())
    assert merge['ack'] == ack and merge['bytes'] == ack['bytes'] > 0
    assert ack['host']=='gpu04' and ack['files']==1
    assert ack['hashes']=={f'phase2_20261225/population/{tag}.parquet':new['opening_sha256']}
    assert load(tag+'_storage')[-1]=={k:ack[k] for k in ('host','manifest','bytes','files')}
    ties = load(f'ties{n}_sources')
    assert ties['through']==n and not ties['extra']
    assert ties['rows']-ties['pages']==new['counts']['opening_rows']-new['opening_ids']
    assert not (new['sample_drawn'] or reread['sample_drawn'] or reread['draw_allowed'])


def batch_events(n, opening_rows, lines):
    """Count retries and preserve the actual first dispatch to last confirmed merge."""
    dispatch = re.compile(rf'(\S+) dispatch {n-23} {n} workers_per_host (\d+)')
    success = re.compile(rf'(\S+) verified all revisions(?: via ledger)? {opening_rows}')
    attempts, confirmations = [], []
    for line in lines:
        match = dispatch.fullmatch(line)
        if match:
            attempts.append((match[1], int(match[2]), line))
        match = success.fullmatch(line)
        if match:
            confirmations.append((match[1], line))
    if not attempts or not confirmations:
        raise ValueError(f'incomplete dispatch or verification log for {n}')
    for events in (attempts,confirmations):
        times = [datetime.fromisoformat(x[0]) for x in events]
        assert all(t.tzinfo is not None for t in times) and sorted(times)==times
    assert datetime.fromisoformat(attempts[-1][0]) < datetime.fromisoformat(confirmations[-1][0])
    details = dict(dispatch_attempts=[dict(utc=t,workers_per_host=w) for t,w,_ in attempts],
                   confirmation_times=[t for t,_ in confirmations])
    return [attempts[0][-1],confirmations[-1][-1]], details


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
    selected, details = batch_events(n,load(f'xml{n}_months18')['counts']['opening_rows'],lines)
    row, stamp = append_one(n, prior['signed'][str(n - 24)]['utc'], selected)
    row.update(details)
    # The new timestamp is after the remote merge and its checks. Keep the old
    # fields for continuity but identify the broader interval explicitly.
    row['verified_ids_scope'] = 'remote merge confirmed, including revision uniqueness checks'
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
    check_remote_merge(n)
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
    names += [f'xml{n}_months18', f'remote_merge{n}', f'refresh{n}', f'logowners{n}',
              f'ties{n}_sources', 'route_coverage1428', 'placement_1909_2484']
    pins = {name: sha(R / (name + '.json')) for name in names}
    result = dict(stats=stats, script=SCRIPT, sources=SOURCES, pins=pins, storage=observed)
    with dest.open('x', encoding='utf8') as f:
        json.dump(result, f, indent=2)
    return result


def main():
    if not __debug__:
        raise RuntimeError('run without -O')
    parser = argparse.ArgumentParser()
    parser.add_argument('--after1908', action='store_true', required=True)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--follow', action='store_true')
    mode.add_argument('--through', type=int, choices=ENDS)
    args = parser.parse_args()
    for n in ENDS if args.follow else [args.through]:
        deadline = time.monotonic() + QUEUE_WAIT_SECONDS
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
