"""Re-read signed split-page records and window bodies. No update to any population.

Evidence is per page, not an assertion about historical completeness of the
public dumps. A time-only snapshot sees timestamps strictly below the boundary.
"""
import ctypes as ct
import hashlib
import json
import re
import socket
import sqlite3
import subprocess
import sys
from collections import Counter, defaultdict, namedtuple
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import datetime, timedelta
from itertools import groupby
from pathlib import Path

ROOT = Path('/data1/jgd/workplace/agent_trace_dataset/phase2_20261225')
START, OPEN, STOP = '2024-12-01', '2025-02-01', '2025-03-08'
Row = namedtuple('Row', 'rev ts parent size status digest kind block offset job')
FIELDS = 'rev,ts,parent,bytes,status,digest,kind,block,offset'


def file_sha(path):
    h = hashlib.sha256()
    with path.open('rb') as stream:
        for data in iter(lambda: stream.read(1 << 20), b''):
            h.update(data)
    return h.hexdigest()


def ordered(group):
    """Return the single linear path or None. Neither ID nor archive order breaks ties."""
    ids = {r.rev for r in group}
    if not group or len(ids) != len(group):
        return None
    roots = [r for r in group if r.parent not in ids]
    child = {r.parent:r for r in group}
    if len(roots) != 1 or len(child) != len(group):
        return None
    chain = roots
    while chain[-1].rev in child and len(chain) <= len(group):
        chain.append(child[chain[-1].rev])
    return chain if len(chain) == len(group) else None


def latest(rows, boundary):
    ts = max((r.ts for r in rows if r.ts < boundary), default=None)
    return [r for r in rows if r.ts == ts]


def after(ts):
    return str(datetime.fromisoformat(ts) + timedelta(seconds=1))


def boundary_evidence(seed, checked):
    path = ordered(seed)
    unique = len(seed)==1
    return dict(rows=[dict(rev=r.rev, ts=r.ts, parent=r.parent, job=r.job, kind=r.kind,
                          status=r.status, readback=checked[r.job,r.rev]) for r in seed],
                unique=unique, tie=len(seed)>1, ordered_head=path[-1].rev if path else None,
                unique_readable=unique and checked[seed[0].job,seed[0].rev]=='ok')


def window(rows, start, checked, conflict):
    seed = latest(rows, start)
    boundary = boundary_evidence(seed, checked)
    events = sorted((r for r in rows if start<=r.ts<STOP), key=lambda r:r.ts)
    previous = boundary['ordered_head']
    n_ties = n_unordered = ordered_ties = broken = 0
    issues, examples = Counter(), []
    current_ok = boundary['unique_readable']
    suffix = start+' 00:00:00' if current_ok else None
    last_end = None
    for ts, it in groupby(events, key=lambda r:r.ts):
        group = list(it)
        path = ordered(group)
        flags = []
        if len(group)>1:
            n_ties += 1
            ordered_ties += int(bool(path))
            flags.append('same_second')
        if not path:
            n_unordered += 1
            flags.append('ambiguous_parent_order')
        elif previous is None or path[0].parent != previous:
            broken += 1
            flags.append('discontinuous_parent')
        if any(checked[r.job,r.rev]!='ok' for r in group):
            flags.append('unreadable')
        if flags:
            issues.update(flags)
            last_end = ts
            if len(examples)<10:
                examples.append(dict(ts=ts, revs=[r.rev for r in group], prior=previous, flags=flags))
        # A new single, readable snapshot is a possible independent restart
        # after this second even if the previous transition was not usable.
        if len(group)!=1 or checked[group[0].job,group[0].rev]!='ok':
            suffix = None
        elif flags or suffix is None:
            suffix = after(ts)
        previous = path[-1].rev if path else None
    readback = Counter(checked[r.job,r.rev] for r in events)
    parent_ok = bool(boundary['ordered_head']) and not broken and not n_unordered
    all_bodies = readback['ok']==len(events)
    chain_readable = current_ok and all_bodies and parent_ok and not conflict
    return dict(start_exclusive_seed=boundary, event_count=len(events),
                statuses=dict(Counter(r.status for r in events)), body_checks=dict(readback),
                same_second_groups=n_ties, same_second_parent_ordered=ordered_ties,
                ambiguous_groups=n_unordered, discontinuities=broken, parent_continuous=parent_ok,
                conflict_hold=conflict, all_event_bodies_readable=all_bodies,
                ordered_replay=chain_readable, unique_timestamp_replay=chain_readable and not n_ties,
                unique_timestamp_suffix_from=None if conflict or not suffix or suffix>=STOP else suffix,
                issues=dict(issues), examples=examples, last_issue_ts=last_end)


def connect_index(base):
    db = sqlite3.connect((base/'index.sqlite').as_uri()+'?mode=ro&immutable=1',uri=True)
    db.execute('pragma query_only=on')
    db.execute('pragma temp_store=memory')
    return db


def unpack(z, packed, size):
    assert 0 <= size < (64<<20)
    buf = ct.create_string_buffer(max(size,1))
    n = z.ZSTD_decompress(buf,size,packed,len(packed))
    assert n == size
    return buf.raw[:size]


def verify_rows(db, stream, rows, decode):
    """Read physical blocks once per job and return only the per-revision outcome."""
    checked = {}
    for block, it in groupby(sorted(rows,key=lambda r:-1 if r.block is None else r.block),key=lambda r:r.block):
        raw = None
        if block is not None:
            addr, length, size, digest = db.execute(
                'select addr,compressed,raw,sha256 from block where id=?',(block,)).fetchone()
            stream.seek(addr)
            packed = stream.read(length)
            assert len(packed)==length
            raw = decode(packed,size)
            assert len(raw)==size and hashlib.sha256(raw).hexdigest()==digest
        for row in it:
            if row.status in ('ok','empty'):
                assert raw is not None and 0<=row.offset<=row.offset+row.size<=len(raw)
                data = raw[row.offset:row.offset+row.size]
                assert bool(data)==(row.status=='ok')
                ok = int(hashlib.sha1(data).hexdigest(),16)==int(row.digest,36)
                outcome = 'ok' if ok else 'digest_mismatch'
            else:
                assert row.status in ('missing','inconsistent') and row.block is None
                outcome = row.status
            checked[row.job,row.rev] = outcome
    assert len(checked)==len(rows)
    return checked


def page_check(item, root, decode):
    page, prior = item['page'],item['prior']
    earlier, stamps, data, dirs = Counter(), Counter(), [], {}
    seed, latest_bad = [], {}
    for src in prior['sources']:
        job = src['job']
        assert re.fullmatch(r'p06|tail29_\d{3}',job)
        dest = dirs[job] = root/'shards'/job
        assert set(src['hashes'])=={'index.sqlite','body.zst','stats.json','opening.tsv.gz'}
        for name,expected in src['hashes'].items():
            p = dest/name
            assert p.resolve()==p and file_sha(p)==expected
        spec = root/'inputs'/(job+'.json')
        assert spec.resolve()==spec and file_sha(spec)==src['spec_sha256']
        meta = json.loads(spec.read_bytes())
        assert meta['host']==prior['host'] and meta['job']==job and meta['file']==src['file']
        assert meta['sha256']==src['sha256'] and meta['lo']<=page<=meta['hi']
        with closing(connect_index(dest)) as db:
            local = 0
            q = 'select ts,status from revision where page=? and ts<?'
            for ts,status in db.execute(q,(page,START)):
                earlier[status] += 1
                if status not in ('ok','empty'):
                    latest_bad[status] = max(ts,latest_bad.get(status,''))
                stamps[ts] += 1
                local += 1
            q = 'select '+FIELDS+' from revision where page=? and ts=(select max(ts) from revision where page=? and ts<?)'
            seed.extend(Row(*r,job) for r in db.execute(q,(page,page,START)))
            q = 'select '+FIELDS+' from revision where page=? and ts>=?'
            for r in db.execute(q,(page,START)):
                row = Row(*r,job)
                assert row.ts<STOP
                stamps[row.ts]+=1
                data.append(row)
                local+=1
            assert local==src['rows']
    rows = latest(seed,START)+data
    assert sum(stamps.values())==prior['input_rows']
    assert sorted(r.rev for r in latest(rows,OPEN))==sorted(r['rev'] for r in prior['opening'])
    if prior['input_rows']==prior['unique_revisions']:
        assert earlier+Counter(r.status for r in data)==Counter(prior['statuses'])
    checked = {}
    for job, group in groupby(sorted(rows,key=lambda r:r.job), key=lambda r:r.job):
        with closing(connect_index(dirs[job])) as db, (dirs[job]/'body.zst').open('rb') as stream:
            checked.update(verify_rows(db,stream,list(group),decode))
    assert len(checked)==len(rows)
    conflict = bool(prior['foreign_count'] or prior['counts']['duplicate_revision']
                    or prior['counts']['conflicting_revision'])
    old = {k:prior[k] for k in ('status','reasons','counts','statuses','root_count','unique_revisions',
                               'foreign_count','input_rows','opening_tied')}
    old.update(same_second_groups=sum(n>1 for n in stamps.values()), before_window=dict(earlier),
               last_unreadable_before_window=latest_bad,
               last_before_start=max((ts for ts in stamps if ts<START), default=None))
    return dict(page=page,host=prior['host'],prior_sha256=item['prior_sha256'],history=old,
                candidate_revision=item['expected'],opening_projection=item['projection'],
                physical_checked=dict(Counter(checked.values())),
                window=window(rows,START,checked,conflict),experiment=window(rows,OPEN,checked,conflict))


def node(batch):
    assert __debug__ and all(socket.gethostname().split('.')[0]==x['prior']['host'] for x in batch)
    z = ct.CDLL('libzstd.so.1')
    z.ZSTD_decompress.argtypes = [ct.c_void_p,ct.c_size_t,ct.c_void_p,ct.c_size_t]
    z.ZSTD_decompress.restype = ct.c_size_t
    for item in batch:
        report = page_check(item,ROOT,lambda b,n:unpack(z,b,n))
        print(json.dumps(report,separators=(',',':')),flush=True)


def run_host(host,batch):
    from land import remote
    code = Path(__file__).read_text(encoding='utf8')
    payload = code+'\nnode('+repr(batch)+')\n'
    proc = remote(host,'nice -n 15 python3 -I -B -', input=payload.encode(),stdout=subprocess.PIPE,timeout=1200)
    result = [json.loads(line) for line in proc.stdout.splitlines()]
    assert [(r['page'],r['host'],r['prior_sha256']) for r in result]==[
        (i['page'],host,i['prior_sha256']) for i in batch]
    return result


def inputs():
    from base import R,P,D
    from tail_review import groups,targets,classify
    from tail_status import snapshot
    from tail_join import verify_local
    status = snapshot()
    assert status['verified']==status['reviewed']==status['all_sources']==339 and not status['failures']
    review = json.loads((R/'tail_review3108.json').read_bytes())
    placement = json.loads((R/'tail_placement3108.json').read_bytes())
    assert review['finished'] and len(review['split'])==61 and not review['integrated']
    pins = {p.relative_to(D).as_posix():file_sha(p) for p in
            (Path(__file__).resolve(),D/'test_tail_window_audit.py',R/'tail_review3108.json',R/'tail_placement3108.json',
             R/'tail_stage_progress.json',D/'tail_join.py',D/'tail_stage.py',D/'tail_status.py')}
    selected,_ = targets()
    by_host = defaultdict(list)
    for page,host,jobs in groups(placement['items']):
        item = review['split'][str(page)]
        path = R/'tail_split3108'/(str(page)+'.json')
        assert file_sha(path)==item['sha256']
        prior = json.loads(path.read_bytes())
        assert prior['page']==page and prior['host']==host and [x['job'] for x in prior['sources']]==jobs
        assert prior['stop_exclusive']==STOP and prior['opening_exclusive']==OPEN
        assert prior['reasons']==item['reasons'] and item['candidate']==(page in selected)
        specs = [dict(job=s['job'], file=s['file'], host=host,sha256=s['sha256']) for s in prior['sources']]
        verify_local(dict(sources=specs),prior,P)
        assert not prior['missing_local_proofs']
        expected = selected.get(page)
        projection = classify(expected,prior['opening']) if expected else None
        if expected:
            assert projection==item['opening']
        by_host[host].append(dict(page=page,prior=prior,prior_sha256=item['sha256'],
                                  expected=expected,projection=projection))
    assert set(by_host)=={'gpu04','gpu05'}
    for batch in by_host.values():
        batch.sort(key=lambda i:(not i['expected'],i['page']))
    return pins,by_host


def summary(rows,key):
    windows = [r[key] for r in rows]
    return dict(pages=len(rows),event_count=sum(w['event_count'] for w in windows),
        events_by_status=dict(sum((Counter(w['statuses']) for w in windows),Counter())),
        event_checks=dict(sum((Counter(w['body_checks']) for w in windows),Counter())),
        seed_unique_readable=sum(w['start_exclusive_seed']['unique_readable'] for w in windows),
        seed_ties=sum(w['start_exclusive_seed']['tie'] for w in windows),
        parent_continuous=sum(w['parent_continuous'] for w in windows),
        ordered_replay=sum(w['ordered_replay'] for w in windows),
        unique_timestamp_replay=sum(w['unique_timestamp_replay'] for w in windows),
        issues_by_page=dict(Counter(k for w in windows for k in w['issues'])),
        same_second_groups=sum(w['same_second_groups'] for w in windows),
        same_second_parent_ordered=sum(w['same_second_parent_ordered'] for w in windows),
        ambiguous_groups=sum(w['ambiguous_groups'] for w in windows))


def run():
    from base import R, D
    assert __debug__
    out = R/'tail_window3108.json'
    if out.exists():
        raise FileExistsError(out)
    pins,by_host = inputs()
    with ThreadPoolExecutor(max_workers=2) as pool:
        jobs = [pool.submit(run_host,host,batch) for host,batch in sorted(by_host.items())]
        rows = sorted([r for job in jobs for r in job.result()],key=lambda r:r['page'])
    assert all(file_sha(D/k)==v for k,v in pins.items())
    assert len({r['page'] for r in rows})==len(rows)==61
    candidates = [r['page'] for r in rows if r['candidate_revision']]
    assert candidates==[3434750,4848272,34075129]
    result = dict(pins=pins,start=START,opening=OPEN,stop_exclusive=STOP,timezone='UTC',
        candidate_pages=candidates,hosts=dict(Counter(r['host'] for r in rows)),
        distinct_scoped_body_checks=dict(sum((Counter(r['physical_checked']) for r in rows),Counter())),
        all_history=dict(states=dict(Counter(r['history']['status'] for r in rows)),
            reasons_by_page=dict(Counter(k for r in rows for k in r['history']['reasons'])),
            unique_revisions=sum(r['history']['unique_revisions'] for r in rows),
            same_second_groups=sum(r['history']['same_second_groups'] for r in rows)),
        window=summary(rows,'window'),experiment=summary(rows,'experiment'),
        scope='Signed retained sources only. Full-history counts retain prior decisions. '
              'Both windows include the latest second strictly before start plus events [start, stop). '
              'Block SHA-256, revision length and SHA-1 checked for readable window bodies. '
              'Empty is readable. Ordered replay allows within-second ties only if a single parent path exists. '
              'Time-only replay requires unique timestamps. Neither implies page eligibility or historical completeness.',
        pages={str(r['page']):r for r in rows},integrated=False,draw_allowed=False)
    raw = json.dumps(result,indent=2,sort_keys=True).encode()+b'\n'
    with out.open('xb') as f:
        f.write(raw)
    assert out.read_bytes()==raw
    print(result['all_history'],result['window'],result['experiment'])


if __name__=='__main__' and sys.argv[0]!='-':
    run()
