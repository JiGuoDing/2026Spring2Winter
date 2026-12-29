"""Read-only audit of all archived pieces of one page, up to pack_history.STOP.

The caller provides the range job first.  Other jobs may be in any order.
Run the same file over stdin on the storage host.  No body leaves that host.
"""
from __future__ import annotations

import csv
import gzip
import hashlib
import json
from pathlib import Path
import re
import socket
import sqlite3
import subprocess
from collections import Counter, defaultdict
from contextlib import closing

ROOT = Path('/data1/jgd/workplace/agent_trace_dataset/phase2_20261225')
OPENING = '2025-02-01'
STOP = '2025-03-08'
FILES = ('body.zst', 'index.sqlite', 'opening.tsv.gz', 'stats.json')


def require(ok, message):
    if not ok:
        raise ValueError(message)


def sha(path):
    h = hashlib.sha256()
    with path.open('rb') as f:
        for data in iter(lambda: f.read(1 << 20), b''):
            h.update(data)
    return h.hexdigest()


def request(page, host, jobs):
    """Bind each job to the pinned 3108 complement, including the old p06."""
    from tail_acquire import pending, R
    require(type(page) is int and page > 0 and host in ('gpu04', 'gpu05'), 'page or host')
    require(isinstance(jobs, list) and len(jobs) >= 2 and len(set(jobs)) == len(jobs), 'job list')
    assigned = {r['file']: 'tail29_%03d' % i for i, r in enumerate(pending(), 1)}
    assigned['enwiki-2026-12-01-p4831233p4848917.xml.7z'] = 'p06'
    with (R/'annual_archive_routes.csv').open(encoding='utf-8-sig', newline='') as f:
        relevant = [r for r in csv.DictReader(f) if int(r['start_page']) <= page <= int(r['end_page'])]
    sources = {}
    for r in relevant:
        job = assigned[r['file']]
        require(job != 'p06' or host == 'gpu05', 'old range location')
        sources[job] = dict(job=job, host=host, file=r['file'], sha256=r['sha256'],
                            bytes=int(r['source_bytes']), lo=int(r['start_page']), hi=int(r['end_page']))
    require(len(sources) == len(relevant) and set(sources) == set(jobs), 'incomplete or unrelated pieces')
    require([r['kind'] for r in relevant if assigned[r['file']] == jobs[0]] == ['range']
            and sum(r['kind'] == 'revision_piece' for r in relevant) == len(jobs)-1, 'main range first')
    return dict(page=page, host=host, sources=[sources[j] for j in jobs])


def receipt(root, job):
    manifests = list(root.glob('UPLOAD_SHA256_????????_body_' + job + '.txt'))
    require(len(manifests) == 1 and manifests[0].resolve() == manifests[0], 'unique manifest ' + job)
    manifest = manifests[0]
    lines = manifest.read_text(encoding='utf8').splitlines()
    hashes = {}
    for name in FILES:
        path = root/'shards'/job/name
        require(path.resolve() == path and path.is_file(), 'unsafe or missing ' + name)
        hashes[name] = sha(path)
        require(hashes[name] + '  ' + path.relative_to(root.parent).as_posix() in lines, 'receipt ' + name)
    require(len(lines) == len(FILES), 'extra receipt entry')
    return dict(manifest=manifest.name, manifest_sha256=sha(manifest), hashes=hashes)


def connect(path):
    db = sqlite3.connect(path.as_uri()+'?mode=ro&immutable=1', uri=True)
    db.execute('pragma query_only=on')
    db.execute('pragma temp_store=memory')
    return db


def opening(rows):
    ts = max((r[2] for r in rows if r[2] < OPENING), default=None)
    return sorted((r for r in rows if r[2] == ts), key=lambda r: r[1])


def scan(root, spec, page, piece):
    job = spec['job']
    require(re.fullmatch(r'p06|tail29_[0-9]{3}', job), 'job')
    path = root/'inputs'/(job + '.json')
    require(path.resolve() == path, 'unsafe spec')
    meta = json.loads(path.read_bytes())
    require(all(meta.get(k) == v for k, v in spec.items()), 'source binding ' + job)
    archive = root/'inputs'/spec['file']
    require(archive.resolve() == archive and archive.stat().st_size == spec['bytes']
            and sha(archive) == spec['sha256'], 'source digest ' + job)
    signed = receipt(root, job)
    dest = root/'shards'/job
    stats = json.loads((dest/'stats.json').read_bytes())
    require(stats['source'] == spec['file'] and stats['sha256'] == spec['sha256'], 'stats binding ' + job)
    counts = stats['counts']
    total, future = counts.get('total', 0), counts.get('future', 0)
    require(0 <= future <= total and total > 0, 'empty archive ' + job)
    with closing(connect(dest/'index.sqlite')) as db:
        n, = db.execute('select count(*) from revision').fetchone()
        require(n == total-future, 'index total ' + job)
        rows = list(db.execute('select page,rev,ts,parent,bytes,status,digest,kind,target,fragment '
                               'from revision where page=? order by rev', (page,)))
        if piece:
            require(counts['pages'] == 1 and len(rows) == n and spec['lo'] == page == spec['hi'],
                    'piece ownership ' + job)
        require(all(r[0] == page and r[1] > 0 and r[3] >= 0 and r[2] < STOP and
                    re.fullmatch(r'\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}', r[2]) for r in rows),
                'unexpected version ' + job)
    expected = ['\t'.join('' if v is None else str(v) for v in r[:8])+'\n' for r in opening(rows)]
    with gzip.open(dest/'opening.tsv.gz', 'rt', encoding='utf8') as f:
        exported = [line for line in f if line.startswith(str(page)+'\t')]
    require(expected == exported, 'opening export ' + job)
    return dict(job=job, file=spec['file'], sha256=spec['sha256'], spec_sha256=sha(path), rows=len(rows),
                archive_future=future, opening_revs=[r[1] for r in opening(rows)], **signed), rows


def reconcile(page, main, data):
    """Evaluate unique revisions in the retained horizon, never by filename or job order."""
    seen = {}
    owners = defaultdict(set)
    conflicts, repeated = set(), set()
    for job, rows in data.items():
        for row in rows:
            rev = row[1]
            if rev in seen:
                (repeated if seen[rev] == row else conflicts).add(rev)
            else:
                seen[rev] = row
            owners[rev].add(job)
    missing, backwards, roots, children = [], [], [], Counter()
    cross = Counter()
    for rev, row in seen.items():
        parent = row[3]
        if not parent:
            roots.append(rev)
        elif parent not in seen:
            missing.append((rev, parent))
        else:
            children[parent] += 1
            if seen[parent][2] > row[2]:
                backwards.append((rev, parent))
            if owners[rev].isdisjoint(owners[parent]):
                cross[tuple(sorted(owners[parent])), tuple(sorted(owners[rev]))] += 1
    # A disconnected cycle can coexist with one valid root and one terminal revision.
    walked, cycles = set(), []
    for rev in seen:
        path = set()
        while rev in seen and rev not in walked:
            if rev in path:
                cycles.append(rev)
                break
            path.add(rev)
            rev = seen[rev][3]
        walked.update(path)
    forks = [r for r, n in children.items() if n > 1]
    heads = opening(seen.values())
    old = opening(data[main])
    problems = dict(duplicate_revision=sorted(repeated), conflicting_revision=sorted(conflicts),
                    missing_parent=sorted(missing), parent_later=sorted(backwards), cycle=sorted(cycles),
                    branching=sorted(forks), unreadable_body=sorted(r[1] for r in seen.values()
                    if r[5] not in ('ok', 'empty') or not r[6]), uncertain_opening=[r[1] for r in heads
                    if r[7] in ('missing', 'uncertain')])
    reasons = [k for k, v in problems.items() if v]
    if len(roots) != 1:
        reasons.append('root_count')
    if not heads:
        reasons.append('no_opening')
    if len(heads) > 1:
        reasons.append('opening_tie')
    if old and old != heads:
        reasons.append('existing_opening_changed')
    return dict(page=page, main=main, main_has_pre_stop_revision=bool(data[main]),
                main_opening=[r[1] for r in old], existing_opening_changed=bool(old and old != heads),
                adds_opening=bool(heads and not old), opening_tied=len(heads) > 1,
                opening=[dict(rev=r[1], ts=r[2], parent=r[3], size=r[4], status=r[5], digest=r[6],
                              kind=r[7], jobs=sorted(owners[r[1]])) for r in heads],
                input_rows=sum(map(len, data.values())), unique_revisions=len(seen),
                statuses=dict(Counter(r[5] for r in seen.values())), root_count=len(roots),
                roots=sorted(roots)[:20], cross_parent_edges=sum(cross.values()),
                transitions=[dict(parent=list(a), child=list(b), edges=n) for (a,b), n in sorted(cross.items())],
                counts={k:len(v) for k,v in problems.items()}, examples={k:v[:20] for k,v in problems.items() if v},
                reasons=reasons, stop_exclusive=STOP, opening_exclusive=OPENING, integrated=False)


def node(req, root=ROOT):
    require(socket.gethostname().split('.')[0] == req['host'], 'wrong host')
    page = req['page']
    summaries, data = [], {}
    for i, spec in enumerate(req['sources']):
        summary, rows = scan(root, spec, page, i != 0)
        summaries.append(summary)
        data[spec['job']] = rows
    main = summaries[0]['job']
    report = reconcile(page, main, data)
    # Main range may also contain a different page with a piece revision ID.
    ids = sorted({r[1] for job, rows in data.items() if job != main for r in rows})
    foreign = []
    with closing(connect(root/'shards'/main/'index.sqlite')) as db:
        for i in range(0, len(ids), 500):
            batch = ids[i:i+500]
            sql = 'select rev,page from revision where page<>? and rev in (' + ','.join('?'*len(batch)) + ')'
            foreign.extend(db.execute(sql, [page]+batch))
    if foreign:
        report['reasons'].append('foreign_revision')
    report.update(host=req['host'], sources=summaries, foreign_count=len(foreign), foreign_examples=foreign[:20],
                  status='blocked' if report['reasons'] else 'verified')
    return report


def verify_local(req, report, home):
    """Check the previously saved receipts independently of the live node."""
    missing = []
    for spec, result in zip(req['sources'], report['sources'], strict=True):
        job = spec['job']
        old = job == 'p06'
        directory = home/('expansion' if old else 'tail29')
        proof = directory/(job+'.proof')
        if not proof.is_file() or not (directory/(job+'.tsv.gz')).is_file():
            missing.append(job)
            continue
        if old:
            rec = json.loads(proof.read_bytes())
            require(all(rec.get(k) == v for k,v in spec.items()), 'p06 proof binding')
            hashes = json.loads((directory/'p06.done').read_bytes())['ack']['hashes']
            spec_hash = sha(directory/'p06.json')
        else:
            from tail_stage import verify_saved
            rec = verify_saved(spec)
            hashes = rec['hashes']
            spec_hash = rec['input_hashes']['phase2_20261225/inputs/'+job+'.json']
        require(rec['receipt'] == result['manifest'] and rec['proof_sha256'] == result['manifest_sha256']
                and spec_hash == result['spec_sha256'] and result['sha256'] == spec['sha256']
                and result['file'] == spec['file'], 'saved manifest or source changed ' + job)
        require(hashes == {'phase2_20261225/shards/'+job+'/'+k:v for k,v in result['hashes'].items()}
                and sha(directory/(job+'.tsv.gz')) == result['hashes']['opening.tsv.gz'],
                'saved output changed ' + job)
    report['missing_local_proofs'] = missing
    if missing:
        report['reasons'].append('missing_local_proof')
        report['status'] = 'blocked'


def audit(page: int, host: str, jobs: list[str]) -> dict:
    from land import remote
    req = request(page, host, jobs)
    payload = Path(__file__).read_text(encoding='utf8') + '\nprint(json.dumps(node(' + repr(req) + ')))\n'
    result = remote(host, 'nice -n 15 python3 -I -B -', input=payload.encode(), stdout=subprocess.PIPE,
                    timeout=360)
    report = json.loads(result.stdout)
    require(report['host'] == host and report['page'] == page and
            [x['job'] for x in report['sources']] == jobs and not report['integrated'], 'response binding')
    verify_local(req, report, Path(__file__).parent/'private')
    return report
