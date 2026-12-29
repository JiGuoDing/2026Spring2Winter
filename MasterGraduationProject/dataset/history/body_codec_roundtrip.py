"""Rehearse a complete two-shard conversion in RAM using the real SQLite schema."""
import inspect
import json
import math
import statistics
import subprocess
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

import body_codec as audit

RESULT = audit.R / 'body_codec_roundtrip732.json'
METHODS = ('existing', 'independent9')
KINDS = ('revision', 'opening')


def rehearse(config):
    # Sent together with the read-only worker definitions. No local imports on the host.
    import json
    import itertools
    from pack_history import ROOT, digest, codec, z
    assert __debug__ and os.nice(0) >= 10 and Path.cwd() == ROOT/'control'
    assert socket.gethostname().split('.')[0] == config['host']
    assert digest(ROOT/'control/pack_history.py') == config['pack_sha256']
    assert int(next(x.split()[1] for x in open('/proc/meminfo') if x.startswith('MemAvailable:'))) > 32 * 10**6
    z.ZSTD_versionNumber.restype = ct.c_uint
    src = config['source']
    folder = ROOT/'shards'/src['job']
    assert folder.resolve() == folder
    body, index = folder/'body.zst', folder/'index.sqlite'
    proof = ROOT/src['receipt']
    assert proof.parent == ROOT and digest(proof) == src['proof_sha256']
    pins = {s.split('  ', 1)[1]:s.split('  ', 1)[0] for s in proof.read_text().splitlines()}
    for p in (body, index):
        assert p.resolve() == p and digest(p) == pins[str(p.relative_to(ROOT.parent))]
    assert body.stat().st_size == src['packed'] < 256 << 20 and index.stat().st_size < 128 << 20
    orig = sqlite3.connect(index.as_uri() + '?mode=ro&immutable=1', uri=True)
    orig.execute('pragma query_only=on')
    dbs = {k:sqlite3.connect(':memory:') for k in config['methods']}
    for db in dbs.values():
        db.execute('pragma temp_store=memory')
        orig.backup(db)
        assert db.execute('pragma quick_check').fetchone() == ('ok',)
    orig.close()
    old, new = dbs.values()
    source = body.read_bytes()
    candidate = bytearray()
    cpu = {'independent9':0}
    fallback = seen = 0
    for bid, addr, size, length, sha in old.execute('select * from block order by id'):
        assert bid == seen and 0 <= length < 32 << 20
        before = source[addr:addr+size]
        raw = codec(before, length)
        assert hashlib.sha256(raw).hexdigest() == sha
        after = timed_encode(z, raw, 9, cpu, 'independent9')
        if len(after) >= size:
            fallback += 1
            after = before
        new.execute('update block set addr=?,compressed=? where id=?', (len(candidate), len(after), bid))
        candidate.extend(after)
        seen += 1
    new.commit()
    assert new.execute('pragma integrity_check').fetchall() == [('ok',)]
    assert seen == src['blocks']
    sql = 'select * from revision order by rev'
    rows = absent = 0
    for left, right in itertools.zip_longest(old.execute(sql), new.execute(sql)):
        assert left == right
        rows += 1
        if left[5] in ('missing','inconsistent'):
            assert left[10:] == (None, None)
            absent += 1
    assert rows == src['revisions']
    # Read in the actual new address order, then reproduce the complete original stream.
    revision_rows = new.execute('select block, offset, bytes, digest, status, rev from revision '
        'where block is not null order by block, offset, bytes, rev')
    row = next(revision_rows, None)
    restored = hashlib.sha256()
    pos = original_pos = count = checked = empty = 0
    probes = []
    for bid, addr, size, length, sha in new.execute('select * from block order by id'):
        assert pos == addr and row is not None and row[0] == bid
        raw = codec(bytes(candidate[addr:addr+size]), length)
        assert len(raw) == length and hashlib.sha256(raw).hexdigest() == sha
        original = codec(raw)
        assert original == source[original_pos:original_pos+len(original)]
        assert old.execute('select * from block where id=?',(bid,)).fetchone() == (
            bid, original_pos, len(original), length, sha)
        restored.update(original)
        pos += size
        original_pos += len(original)
        count += length
        offset = 0
        probes.append(row[5])
        while row is not None and row[0] == bid:
            _, start, n, rhash, status, _ = row
            assert start == offset
            revision_slice(raw, start, n, rhash, status)
            offset += n
            checked += 1
            empty += int(status == 'empty')
            row = next(revision_rows, None)
        assert offset == length
    assert row is None and checked + absent == rows and count == src['raw']
    assert pos == len(candidate) and original_pos == len(source)
    assert restored.hexdigest() == pins[str(body.relative_to(ROOT.parent))]
    rng = random.Random(732000 + int(src['job'][1:]))
    pages = [x[0] for x in new.execute("select distinct page from revision where ts<'2025-02-01' order by page")]
    sql = ('select r.rev,r.page,r.ts,r.status,r.digest,r.block,r.offset,r.bytes,b.raw,b.sha256,b.addr,b.compressed '
           'from revision r left join block b on b.id=r.block where ')
    lookups = dict(revision=sql+'r.rev=?',
        opening=sql+"r.page=? and r.ts=(select max(ts) from revision where page=r.page and ts<'2025-02-01') order by r.rev")
    streams = dict(existing=memoryview(source), independent9=memoryview(candidate))
    times = {k:{m:[] for m in dbs} for k in lookups}
    batch = [('revision',v) for v in rng.sample(probes,128)] + [('opening',p) for p in rng.sample(pages,128)]
    ties = no_body = 0
    for rep in range(3):
        rng.shuffle(batch)
        for i,(k, key) in enumerate(batch):
            expected = None
            for m in list(dbs)[::(-1 if (i+rep)%2 else 1)]:
                t0 = time.perf_counter_ns()
                actual = []
                for r in dbs[m].execute(lookups[k],(key,)):
                    text = None
                    if r[5] is not None:
                        length, sha, addr, size = r[-4:]
                        raw = codec(bytes(streams[m][addr:addr+size]),length)
                        assert hashlib.sha256(raw).hexdigest() == sha
                        text = revision_slice(raw,r[6],r[7],r[4],r[3])
                    actual.append((r[:-2],text))
                times[k][m].append(time.perf_counter_ns()-t0)
                assert actual and (expected is None or expected == actual)
                expected = actual
            if rep == 0:
                ties += int(len(expected)>1)
                no_body += int(all(t is None for _,t in expected))
    for db in dbs.values():
        db.close()
    print(json.dumps(dict(host=config['host'],job=src['job'],source=src,zstd=z.ZSTD_versionNumber(),
        old_bytes=len(source),new_bytes=len(candidate),fallback=fallback,rows=rows,checked=checked,
        absent=absent,empty=empty,raw=count,blocks=seen,encode_ns=cpu['independent9'],
        restored_sha256=restored.hexdigest(),candidate_sha256=hashlib.sha256(candidate).hexdigest(),
        index_bytes=index.stat().st_size,revision_table_identical=True,integrity_check='ok',
        query_results_equal=True,read_ns=times,queries_with_ties=ties,queries_without_body=no_body)))


def run(host, sample):
    source = next(s for s in sample['sources'][host] if s['percentile'] == 50)
    config = dict(host=host, source=source, methods=METHODS,
                  pack_sha256=sample['audit_scripts']['pack_history.py'])
    code = (audit.D/'body_codec_worker.py').read_text(encoding='utf-8')
    code += '\n' + inspect.getsource(rehearse) + f'\nrehearse({config!r})\n'
    cmd = ['ssh','-T','-o','BatchMode=yes','-o','ConnectTimeout=15','-o','ServerAliveInterval=15',
           host,f'cd {audit.ROOT}/control && nice -n 18 python3 -B -']
    return json.loads(subprocess.run(cmd, input=code.encode(), stdout=subprocess.PIPE,
                                     timeout=540, check=True).stdout)


def summary(cases):
    total = {k:sum(r[k] for r in cases) for k in ('old_bytes','new_bytes','raw','fallback',
        'rows','checked','absent','empty','blocks','encode_ns','queries_with_ties','queries_without_body')}
    total['read'] = {}
    for kind in KINDS:
        total['read'][kind] = {}
        for m in METHODS:
            series = sorted(t for c in cases for t in c['read_ns'][kind][m])
            assert len(series) == 128*3*len(cases)
            total['read'][kind][m] = dict(n=len(series),median_ms=round(statistics.median(series)/1e6,4),
                p95_ms=round(series[math.ceil(.95*len(series))-1]/1e6,4))
    return total


def verify(obj,sample):
    assert obj['sample_sha256'] == audit.sha(audit.RESULT) and obj['script_sha256'] == audit.sha(audit.D/'body_codec_roundtrip.py')
    assert obj['summary'] == summary(obj['cases'])
    assert [r['host'] for r in obj['cases']] == list(audit.HOSTS)
    for item in obj['cases']:
        pinned = next(s for s in sample['sources'][item['host']] if s['percentile'] == 50)
        ref = next(c for c in sample['cases'] if c['job'] == pinned['job'])
        assert item['job'] == pinned['job'] and item['source'] == pinned
        assert item['new_bytes'] <= item['old_bytes'] == pinned['packed']
        assert item['rows'] == pinned['revisions'] == item['checked'] + item['absent']
        assert item['raw'] == pinned['raw'] and item['blocks'] == pinned['blocks']
        assert item['restored_sha256'] == ref['original_sha256']
        assert item['query_results_equal'] and item['revision_table_identical'] and item['integrity_check'] == 'ok'


def main():
    if not __debug__:
        raise RuntimeError('assertions must remain enabled')
    sample = json.loads(audit.RESULT.read_bytes())
    audit.verify(sample)
    if not RESULT.exists():
        started = datetime.now(timezone.utc).isoformat()
        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [pool.submit(run,h,sample) for h in audit.HOSTS]
            cases = [f.result() for f in futures]
        obj = dict(started=started, finished=datetime.now(timezone.utc).isoformat(),
                   script_sha256=audit.sha(audit.D/'body_codec_roundtrip.py'), sample_sha256=audit.sha(audit.RESULT),
                   candidate_data_on_disk=False, changed_dataset=False, summary=summary(cases), cases=cases)
        verify(obj,sample)
        with RESULT.open('x',encoding='utf8') as f:
            json.dump(obj,f,separators=(',',':'))
    obj = json.loads(RESULT.read_bytes())
    verify(obj,sample)
    print(json.dumps(obj['summary'],indent=2))


if __name__ == '__main__':
    main()
