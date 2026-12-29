"""Read-only worker. Never replace a Zstd frame or its signed SQLite index."""
import ctypes as ct
import hashlib
import os
import random
import socket
import sqlite3
import time
from pathlib import Path

MODES = ('existing', 'independent9', 'paired9')


def pair_starts(block_count, limit):
    """Equally spaced disjoint pairs, including terminal singleton if selected."""
    if block_count < 1 or limit < 1:
        raise ValueError('no frames to compare')
    groups = (block_count + 1) // 2
    k = min(groups, limit)
    if k == 1:
        return [0]
    return [2 * ((groups - 1) * i // (k - 1)) for i in range(k)]


def revision_slice(payload, offset, length, digest, status):
    if (status not in ('ok', 'empty') or (length == 0) != (status == 'empty')
            or min(offset, length) < 0 or offset + length > len(payload)):
        raise ValueError('invalid revision bounds or state')
    text = payload[offset:offset + length]
    if int(hashlib.sha1(text).hexdigest(), 16) != int(digest, 36):
        raise ValueError('revision checksum mismatch')
    return text


class Store:
    """Simulate a contiguous compressed stream plus a logical block directory in RAM."""
    def __init__(self):
        self.data = bytearray()
        self.directory = {}
        self.frames = 0

    def add(self, frame, items):
        addr, nraw, skip = len(self.data), sum(x[1] for x in items), 0
        for bid, size, sha in items:
            if bid in self.directory:
                raise ValueError('duplicate logical block')
            self.directory[bid] = (addr, len(frame), nraw, skip, size, sha)
            skip += size
        self.data.extend(frame)
        self.frames += 1

    def read(self, bid, decode):
        start, n, raw_size, skip, logical_size, digest = self.directory[bid]
        decoded = decode(bytes(self.data[start:start + n]), raw_size)
        raw = decoded[skip:skip + logical_size]
        if len(decoded) != raw_size or len(raw) != logical_size or hashlib.sha256(raw).hexdigest() != digest:
            raise ValueError('logical block mismatch')
        return raw


def encode(z, raw, level):
    cap = z.ZSTD_compressBound(len(raw))
    dst = ct.create_string_buffer(cap)
    n = z.ZSTD_compress(dst, cap, raw, len(raw), level)
    if z.ZSTD_isError(n):
        raise IOError('Zstd compression failed')
    return dst.raw[:n]


def timed_encode(z, raw, level, times, mode):
    t0 = time.process_time_ns()
    encoded = encode(z, raw, level)
    times[mode] += time.process_time_ns() - t0
    return encoded


def inspect_shard(root, pinned, limit, runs, decode, z, file_digest):
    job = pinned['job']
    directory = root/'shards'/job
    index = directory/'index.sqlite'
    body = directory/'body.zst'
    proof = root/pinned['receipt']
    assert directory.resolve() == directory and proof.parent == root
    assert file_digest(proof) == pinned['proof_sha256']
    digests = {name: h for h, name in (s.split('  ', 1) for s in proof.read_text().splitlines())}
    for p in (index, body):
        assert p.resolve() == p and file_digest(p) == digests[str(p.relative_to(root.parent))]
    assert body.stat().st_size == pinned['packed']
    db = sqlite3.connect(index.as_uri() + '?mode=ro&immutable=1', uri=True)
    db.execute('pragma query_only=on')
    db.execute('pragma temp_store=memory')
    assert db.execute('pragma quick_check').fetchone() == ('ok',)
    layout = db.execute('select id,addr,compressed,raw,sha256 from block order by id').fetchall()
    assert len(layout) == pinned['blocks'] and sum(row[3] for row in layout) == pinned['raw']
    addr = 0
    for j, (bid, pos, clen, length, _) in enumerate(layout):
        assert j == bid and pos == addr and clen > 0 and 0 <= length < 32 << 20
        addr += clen
    assert addr == body.stat().st_size
    starts = pair_starts(len(layout), limit)
    selected = {i: [] for k in starts for i in range(k, min(k + 2, len(layout)))}
    sql = 'select rev,block,offset,bytes,digest,status from revision'
    rows = 0
    for row in db.execute(sql):
        rows += 1
        if row[1] in selected:
            selected[row[1]].append(row)
        if row[5] in ('missing', 'inconsistent'):
            assert row[1] is None and row[2] is None
    assert rows == pinned['revisions']
    totals = {m: 0 for m in MODES}
    variants = {m: Store() for m in MODES}
    rebuilt = fallback = chosen_bytes = checked = empty = 0
    with body.open('rb') as source:
        for k in starts:
            items, raw_pair = [], []
            for bid, pos, clen, length, digest in layout[k:k + 2]:
                source.seek(pos)
                original = source.read(clen)
                raw = decode(original, length)
                assert hashlib.sha256(raw).hexdigest() == digest
                check = timed_encode(z, raw, 3, totals, 'existing')
                rebuilt += int(check == original)
                candidate = timed_encode(z, raw, 9, totals, 'independent9')
                if len(candidate) >= len(original):
                    fallback += 1
                    candidate = original
                items.append((bid, length, digest))
                raw_pair.append(raw)
                variants['existing'].add(original, items[-1:])
                variants['independent9'].add(candidate, items[-1:])
                chosen_bytes += length
            frame = timed_encode(z, b''.join(raw_pair), 9, totals, 'paired9')
            variants['paired9'].add(frame, items)
            for raw, (bid, length, digest) in zip(raw_pair, items):
                assert selected[bid]
                for store in variants.values():
                    assert store.read(bid, decode) == raw
                cursor = 0
                for rev, key, offset, size, sha, status in sorted(selected[bid], key=lambda r:(r[2], r[3], r[0])):
                    assert offset == cursor
                    revision_slice(raw, offset, size, sha, status)
                    cursor += size
                    checked += 1
                    empty += int(status == 'empty')
                assert cursor == length

    # Each layout sees the same probes. Rotate the order to reduce systematic warm-cache bias.
    rng = random.Random(732000 + int(job[1:]))
    probes = [rng.choice(selected[k]) for k in sorted(selected)]
    times = {m: [] for m in MODES}
    for rep in range(runs):
        rng.shuffle(probes)
        for j, row in enumerate(probes):
            first = (j + rep) % len(MODES)
            baseline = None
            for m in MODES[first:] + MODES[:first]:
                t0 = time.perf_counter_ns()
                record = db.execute(sql + ' where rev=?', (row[0],)).fetchone()
                _, bid, offset, size, sha, status = record
                payload = variants[m].read(bid, decode)
                text = revision_slice(payload, offset, size, sha, status)
                times[m].append(time.perf_counter_ns() - t0)
                assert record == row
                if baseline is None:
                    baseline = text
                assert text == baseline
    db.close()
    modes = {m:dict(encode_cpu_ns=totals[m], frames=v.frames, compressed=len(v.data),
                    decoded_per_pass=sum(d[2] for d in v.directory.values()),
                    stream_digest=hashlib.sha256(v.data).hexdigest(),
                    read_ns=times[m]) for m, v in variants.items()}
    return dict(job=job, original_sha256=digests[str(body.relative_to(root.parent))],
                index_sha256=digests[str(index.relative_to(root.parent))], selected_blocks=len(selected),
                all_blocks=len(layout), chosen_bytes=chosen_bytes, checked_revisions=checked, empty=empty,
                original_rebuilt=rebuilt, independent_fallback=fallback, original_index_unchanged=True,
                logical_blocks_equal=True, modes=modes)


def worker(config):
    import json
    from pack_history import ROOT, codec, z, digest
    assert __debug__ and os.nice(0) >= 10 and socket.gethostname().split('.')[0] == config['host']
    assert Path.cwd() == ROOT/'control'
    assert digest(ROOT/'control/pack_history.py') == config['pack_sha256']
    assert int(next(x.split()[1] for x in open('/proc/meminfo') if x.startswith('MemAvailable:'))) > 32 * 10**6
    z.ZSTD_versionNumber.restype = ct.c_uint
    for src in config['sources']:
        item = inspect_shard(ROOT, src, config['limit'], config['runs'], codec, z, digest)
        item.update(host=config['host'], zstd=z.ZSTD_versionNumber())
        print(json.dumps(item), flush=True)
