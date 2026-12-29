"""Append the 26 remote-merge checkpoints after the closed 2,484 queue."""
import argparse
import hashlib
import json
import re
import subprocess
import time

from base import D, P, R, now, sha
from follow_release_checks_after1908 import (
    SOURCES as PREVIOUS_SOURCES, append_one, batch_events, check_remote_merge,
    detailed, distribution, follow_disputes, load, ready, verified_checkpoint, verify_storage,
)
from remote_merge import save
from run_evidence import MONITORED_ENDS, QUEUE_WAIT_SECONDS
from storage_budget import HOSTS

ENDS = range(2508, MONITORED_ENDS[2484] + 1, 24)
LOG = P / 'logs' / 'resume3108a28.out'
BATCH_VOLUMES = {'gpu04': 8, 'gpu05': 16}
SCRIPT = sha(D / 'follow_release_checks_after2484.py')
SOURCES = {**PREVIOUS_SOURCES, 'follow_release_checks_after2484.py': SCRIPT}


def validate_handover():
    """The parent's verification is independent of subsequently changing live summaries."""
    last = verified_checkpoint(2484)
    check_remote_merge(2484)
    queue = load('body_queue2484')
    assert queue['integrated_through'] == queue['verified'] == last['stats']['through']
    assert not queue['awaiting_review'] and not queue['additional']
    assert all(x['stored'] and not x['open_errors'] for x in queue['batches'].values())
    assert queue['counts'] == load('xml2484_months18')['counts']
    assert queue['bodies']['text_checked'] == last['stats']['body_checked']
    return last


def verify_node_program(n, spec):
    from remote_merge import node_source
    assert n == spec['end']
    assert spec['node_sha256'] == hashlib.sha256(node_source(n)).hexdigest()


def check_binding(n):
    """Check the actual node program and host routes, not just the catalogue mirrors."""
    assert n in ENDS
    check_remote_merge(n)
    spec = load(f'remote_merge{n}')['inputs']
    verify_node_program(n, spec)
    prior = load(f'xml{n - 24}_months18')
    assert spec['prior_counts'] == [prior['opening_ids'], prior['counts']['opening_rows']]
    assert spec['prior_manifest'] == load(f'xml{n - 24}_months18_storage')[-1]['manifest']
    counts = distribution(n)
    assert counts == BATCH_VOLUMES
    placement = load('placement_2485_3108')
    assert placement['routes_sha256'] == sha(R / 'route_coverage2484.json')
    assert placement['scan_sha256'] == sha(R / 'storage_before3108.json')
    for row in load(f'ranges_{n-23}_{n}'):
        job = row['job']
        assert row == dict(job=job, **placement['jobs'][job])
    return counts


def log_paths(extra):
    """Manual restarts preserve the original stdout. Specify subsequent logs in order."""
    paths = [LOG]
    for name in extra:
        if not re.fullmatch(r'resume3108[A-Za-z0-9_-]+\.out', name):
            raise ValueError('expected a resume3108*.out filename')
        path = LOG.parent / name
        if path in paths:
            raise ValueError('duplicated log')
        paths.append(path)
    return paths


def timing(n, logs):
    assert n in ENDS
    prefix = f'receipt_timing{n-24}'
    prior = load(prefix)
    assert prior['batches'][-1]['end'] == n - 24
    assert {int(i) for i in prior['signed']} == set(range(660, n, 24))
    for i, sig in prior['signed'].items():
        assert sig['sha256'] == sha(R / f'xml{i}_months18_storage.json')
    lines = [s for path in logs for s in path.read_text('utf8', errors='replace').splitlines()]
    selected, details = batch_events(n, load(f'xml{n}_months18')['counts']['opening_rows'], lines)
    row, stamp = append_one(n, prior['signed'][str(n-24)]['utc'], selected)
    row.update(details)
    # remote_merge.prepare emits this before run_node. A ledger miss uses
    # the full local TSV comparison and prints the shorter message.
    row['verified_ids_scope'] = ('local revision uniqueness check via ledger before remote merge'
                                 if ' via ledger ' in selected[-1] else
                                 'local full revision uniqueness check before remote merge')
    row['seconds_unique_to_receipt_scope'] = 'remote merge, local ledger commit and dual-host receipts'
    row['revisions_per_dispatch_second'] = round(row['revisions']/row['seconds_dispatch_proofs'], 2)
    row['revisions_per_interval_second'] = round(row['revisions']/row['seconds_between_receipts'], 2)
    name = f'receipt_timing{n}'
    dest = R / (name+'.json')
    utc = load(name)['utc'] if dest.exists() else now()
    result = dict(prior, prior=sha(R / (prefix+'.json')), script=SCRIPT, utc=utc,
                  batches=prior['batches']+[row], signed={**prior['signed'],str(n):stamp})
    save(dest, result)
    return row


def summarize(n, logs=None):
    assert n in ENDS and ready(n)
    dest = R / f'history_checkpoint{n}.json'
    if dest.exists():
        return verified_checkpoint(n)
    verified_checkpoint(n - 24)
    counts = check_binding(n)
    rates = timing(n, logs or [LOG])
    follow_disputes(n)
    summary = load(f'review_status{n}')
    sample = load(f'sample_coverage{n}')
    changes = load(f'dispute_trace_follow{n}')
    assert changes['retained'] + changes['left'] == 1809
    assert summary['continuous'] == sample['checkpoint'] == n
    assert not any(x[k] for x in (summary, sample) for k in ('sample_drawn', 'draw_allowed'))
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
    fixed = observed['physical'] - sum(v for k,v in phase['parts'].items()
                                       if k.split('/')[0] in ('inputs','shards'))
    checked = summary['bodies']['text_checked']
    stats = dict(through=n, utc=now(), body_checked=checked,
                 body_delta=checked-load(f'review_status{n-24}')['bodies']['text_checked'],
                 unresolved=summary['fixed_2348']['unresolved'], all_queues=summary['all_queues'],
                 left_since_732=changes['left'], entered_since_732=changes['entered'],
                 elapsed=rates['seconds_between_receipts'], pre_dispatch=rates['seconds_pre_dispatch'],
                 allocated=footprint['allocated'], host_bytes={h: x['bytes'] for h, x in observed['hosts'].items()},
                 batch_volumes=counts, within_balance=footprint['within_balance'], other_current=fixed,
                 preferred_next_host=footprint['preferred_next_host'], release=False)
    names = [f'{k}{n}' for k in ('review_status','lifecross','mergeaudit','sample_coverage',
                                 'dispute_trace_follow','receipt_timing','remote_merge','refresh','logowners')]
    names += [f'history_checkpoint{n-24}', f'ranges_{n-23}_{n}', f'catalog_xml{n}_months18',
              f'xml{n}_months18_storage', f'ranges_{n-23}_{n}_progress', f'xml{n}_months18',
              f'ties{n}_sources', 'body_queue2484', 'route_coverage2484', 'placement_2485_3108',
              'storage_before3108', 'independent_after3108']
    pins = {name: sha(R / (name+'.json')) for name in names}
    save(dest, dict(stats=stats, script=SCRIPT, sources=SOURCES, pins=pins, storage=observed))
    return verified_checkpoint(n)


def main():
    if not __debug__:
        raise RuntimeError('run without -O')
    parser = argparse.ArgumentParser()
    parser.add_argument('--after2484', action='store_true', required=True)
    parser.add_argument('--resume-log', action='append', default=[])
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--follow', action='store_true')
    mode.add_argument('--through', type=int, choices=ENDS)
    args = parser.parse_args()
    logs = log_paths(args.resume_log)
    validate_handover()
    for n in ENDS if args.follow else [args.through]:
        deadline = time.monotonic() + QUEUE_WAIT_SECONDS
        while not ready(n) or not (R / f'history_checkpoint{n-24}.json').is_file():
            if not args.follow or time.monotonic() > deadline:
                raise TimeoutError(n)
            time.sleep(30)
        for attempt in range(4):
            try:
                print(now(), json.dumps(summarize(n,logs)['stats']), flush=True)
                break
            except (subprocess.SubprocessError, FileNotFoundError, json.JSONDecodeError):
                if attempt == 3:
                    raise
                time.sleep(45)


if __name__ == '__main__':
    main()
