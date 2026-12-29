"""Read-only source replay. Invoked over SSH with a pinned job specification."""
import ctypes as ct
import gzip
import hashlib
import json
import lzma
import resource
import socket
import sqlite3
import sys
import time
import xml.etree.ElementTree as ET
from collections import Counter
from pathlib import Path

ROOT = Path('/data1/jgd/workplace/agent_trace_dataset/phase2_20261225')
NS = '{http://www.mediawiki.org/xml/export-0.11/}'
OPENING = '2025-02-01'
STOP = '2025-03-08'


def digest(p):
    assert p.resolve() == p and ROOT in p.parents
    h = hashlib.sha256()
    with p.open('rb') as f:
        for data in iter(lambda: f.read(1 << 20), b''):
            h.update(data)
    return h.hexdigest()


def chunks(archive, spec):
    """One LZMA2 stream per ordinary archive. Do not assume all 7z use this layout."""
    coder = lzma.LZMADecompressor(format=lzma.FORMAT_RAW, filters=[
        dict(id=lzma.FILTER_LZMA2, dict_size=spec['dict_size'])])
    left = spec['packed']
    produced = 0
    with archive.open('rb') as f:
        assert f.read(6) == bytes.fromhex('377abcaf271c')
        f.seek(32)
        while not coder.eof:
            data = b''
            if coder.needs_input:
                data = f.read(min(left, 65536))
                assert data
                left -= len(data)
            buf = coder.decompress(data, max_length=1 << 18)
            produced += len(buf)
            assert produced <= spec['raw']
            if buf:
                yield buf
    assert not left and not coder.unused_data and produced == spec['raw']


def revisions(archive, spec, classify, counts):
    """No access to shards or their metadata. Return one XML revision at a time."""
    parser = ET.XMLPullParser(events=('start', 'end'))
    root = page = None
    for buf in chunks(archive, spec):
        parser.feed(buf)
        for event, node in parser.read_events():
            if event == 'start':
                if root is None:
                    assert node.tag == NS+'mediawiki'
                    root = node
                if node.tag == NS+'page':
                    page = node
                    counts['pages'] += 1
                continue
            if node.tag == NS+'page':
                root.remove(node)
                page = None
                continue
            if node.tag != NS+'revision':
                continue
            pid = int(page.findtext(NS+'id'))
            assert spec['lo'] <= pid <= spec['hi']
            ts = node.findtext(NS+'timestamp')[:19].replace('T', ' ')
            rid = int(node.findtext(NS+'id'))
            counts['total'] += 1
            if ts >= STOP:
                counts['future'] += 1
                yield rid, None, None
            else:
                parent = int(node.findtext(NS+'parentid') or 0)
                text = node.find(NS+'text')
                size = int(text.get('bytes', '-1')) if text is not None else None
                code = node.findtext(NS+'sha1')
                raw = target = fragment = sha = None
                status = kind = 'missing'
                if text is not None and 'deleted' not in text.attrib and code:
                    value = text.text or ''
                    data = value.encode('utf8')
                    if len(data) == size and int.from_bytes(hashlib.sha1(data).digest(), 'big') == int(code, 36):
                        raw, sha = data, code
                        status = 'ok' if raw else 'empty'
                        kind, target, fragment = classify(value)
                        counts['raw_text'] += len(raw)
                    else:
                        status = 'inconsistent'
                counts[status] += 1
                if ts >= '2024-12-01':
                    counts['window'] += 1
                else:
                    counts['earlier_'+status] += 1
                yield rid, (pid, rid, ts, parent, size, status, sha, kind, target, fragment), raw
            page.remove(node)
    parser.close()


def compare(spec, archive, reference, classify):
    z = ct.CDLL('libzstd.so.1')
    z.ZSTD_decompress.argtypes = [ct.c_void_p, ct.c_size_t, ct.c_void_p, ct.c_size_t]
    z.ZSTD_decompress.restype = ct.c_size_t
    db = sqlite3.connect((reference/'index.sqlite').as_uri()+'?mode=ro&immutable=1', uri=True)
    db.execute('pragma query_only=on')
    db.execute('pragma temp_store=memory')
    db.execute('pragma cache_size=-32768')
    query = ('select page,rev,ts,parent,bytes,status,digest,kind,target,fragment,block,offset '
             'from revision where rev=?')
    heads, ids = {}, set()
    counts = Counter()
    proof = hashlib.sha256()
    block_id, cursor = -1, 0
    block = b''
    comparisons = 0.
    before = time.perf_counter()
    with (reference/'body.zst').open('rb') as body:
        for rid, row, raw in revisions(archive, spec, classify, counts):
            tick = time.perf_counter()
            assert rid not in ids
            ids.add(rid)
            stored = db.execute(query, (rid,)).fetchone()
            if row is None:
                assert stored is None
                comparisons += time.perf_counter()-tick
                continue
            assert stored and row == stored[:10], ('revision mismatch', rid)
            bid, pos = stored[10:]
            if raw is None:
                assert bid is None and pos is None
            else:
                if bid != block_id:
                    assert bid == block_id+1 and len(block) == cursor
                    addr, length, size, checksum = db.execute(
                        'select addr,compressed,raw,sha256 from block where id=?', (bid,)).fetchone()
                    assert addr == body.tell() and 0 < size < 64 << 20
                    packed = body.read(length)
                    out = ct.create_string_buffer(size)
                    assert len(packed) == length
                    assert z.ZSTD_decompress(out, size, packed, length) == size
                    block = out.raw
                    assert hashlib.sha256(block).hexdigest() == checksum
                    block_id, cursor = bid, 0
                assert pos == cursor and block[pos:pos+len(raw)] == raw
                cursor += len(raw)
                counts['byte_equal'] += 1
            comparisons += time.perf_counter()-tick
            pid, rev, ts = row[:3]
            if ts < OPENING:
                if pid not in heads or ts > heads[pid][0][2]:
                    heads[pid] = [row[:8]]
                elif ts == heads[pid][0][2]:
                    heads[pid].append(row[:8])
        assert cursor == len(block) and not body.read(1)
    elapsed = time.perf_counter()-before
    counts['blocks'] = block_id+1
    counts['metadata_equal'] = counts['total']-counts['future']
    assert db.execute('select count(*) from block').fetchone()[0] == counts['blocks']
    assert db.execute('select count(*) from revision').fetchone()[0] == counts['metadata_equal']
    db.close()
    with gzip.open(reference/'opening.tsv.gz', 'rb') as exported:
        for pid in sorted(heads):
            if len(heads[pid]) > 1:
                counts['tied_pages'] += 1
                counts['tied_rows'] += len(heads[pid])
            for row in sorted(heads[pid]):
                line = ('\t'.join('' if v is None else str(v) for v in row)+'\n').encode()
                assert line == exported.readline()
                proof.update(line)
                counts['opening_rows'] += 1
        assert not exported.read(1)
    assert counts['byte_equal'] == counts['ok'] + counts['empty']
    assert counts['tied_pages'] and all(counts[k] for k in ('future','empty','missing','inconsistent'))
    return dict(counts=dict(counts), opening_sha256=proof.hexdigest(), opening_pages=len(heads),
                scan_and_comparison_s=round(elapsed,3), comparison_s=round(comparisons,3),
                scan_excluding_comparison_s=round(elapsed-comparisons,3))


def run(pins):
    assert __debug__ and Path.cwd() == ROOT and ROOT.resolve() == ROOT
    assert pins['host'] == socket.gethostname().split('.')[0]
    # Limit this process only. All remote inputs are immutable and opened read-only.
    soft, hard = resource.getrlimit(resource.RLIMIT_AS)
    resource.setrlimit(resource.RLIMIT_AS, (min(512 << 20,soft) if soft > 0 else 512 << 20,hard))
    started = time.perf_counter()
    for rel, expected in pins['hashes'].items():
        assert digest(ROOT.parent/rel) == expected
    job = pins['job']
    spec = json.loads((ROOT/'inputs'/(job+'.json')).read_bytes())
    assert spec['host'] == pins['host'] and spec['job'] == job
    archive = ROOT/'inputs'/spec['file']
    assert digest(archive) == spec['sha256'] and archive.stat().st_size == spec['bytes']
    assert spec['sha256'] == pins['source']
    assert digest(ROOT/'control/redirect_source.py') == pins['redirect_rule']
    sys.path.insert(0, str(ROOT/'control'))
    from redirect_source import classify
    check_s = time.perf_counter()-started
    report = compare(spec, archive, ROOT/'shards'/job, classify)
    for k,v in pins['counts'].items():
        if k not in ('packed_text','pre_cutoff_pages'):
            assert report['counts'][k] == v, k
    report.update(source_bytes=spec['bytes'], xml_bytes=spec['raw'], headers_and_files_s=round(check_s,3),
                  total_wall_s=round(time.perf_counter()-started,3), rss_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
                  started_at_utc_epoch=time.time()-(time.perf_counter()-started), pins=pins)
    print(json.dumps(report))
