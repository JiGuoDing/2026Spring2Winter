"""Paired fresh-cache replays of the v6 response gate. No writes to the reference batch."""
import gzip
import os
import sys
import json
from pathlib import Path
from concurrent.futures import ProcessPoolExecutor
from unittest.mock import patch
from sim.rekey import run as r
from sim.rekey.review import collect

HERE = Path(__file__).resolve().parent
REF = r.OUT
JOBS = [(s, e, 'gate', 'adaptive') for s in (*r.TEST_STREAMS, *r.NEW) for e in r.ENV]
CHAPTER = r.ROOT/'thesis/ch1/第一章_改后初稿_第六版.md'
LOCK = '269395731095ed17df84d4742deb67e6eeba11861823b854f905c8349dde07ad'


def inputs():
    assert __debug__ and os.environ['PYTHONHASHSEED'] == '0'
    assert REF.name == 'result_key_v2_20261221' and r.digest(REF/'protocol.json') == LOCK
    protocol = r.read(REF/'protocol.json')
    assert r.files() == protocol['inputs']
    assert all(list(j) in protocol['jobs'] for j in JOBS)
    assert r.digest(r.PROFILE/'SHA256SUMS') == r.fc.LOCK
    r.fc.verify(r.PROFILE)
    hist = r.read(REF/'historical.json')
    def matches(p, h):
        if r.digest(p) == h:
            return True
        import hashlib
        return hashlib.sha256(p.read_bytes().replace(b'\r\n',b'\n')).hexdigest() == h
    used = {k: h for k,h in hist.items() if k.startswith('dataset/')}
    for k,h in used.items():
        assert matches(r.ROOT/k,h), k
    hashes = {p:h for h,p in (line.split('  ',1) for line in (REF/'SHA256SUMS').read_text(encoding='utf8').splitlines())}
    for j in JOBS:
        for ext in ['.csv.gz','.tools.gz','.events.gz','.json']:
            k='runs/'+r.stem(j)+ext
            assert matches(REF/k,hashes[k]),k
    return dict(reference_protocol=LOCK, inputs=len(protocol['inputs']), dataset=len(used),
                chapter=r.digest(CHAPTER), python=sys.version, numpy=r.np.__version__,
                script=r.digest(Path(__file__)), jobs=JOBS, created=r.fc.now(),
                off='Suppress record_feedback writes only; keep clustering and prior scoring.',
                contrast='on minus off; savings = 100 * (1 - on/off)',
                bootstrap=dict(blocks=protocol['blocks'],draws=protocol['draws'],seed=protocol['seed']))


def worker(args):
    dest,job=args
    cls=r.entry.RiskGateC1
    original=cls.record_feedback
    paths={}
    for arm in ['on','off']:
        d=dest/arm
        p=d/r.stem(job)
        calls=0
        def record(self, domain, online_cid, sys_epoch, is_safe):
            nonlocal calls
            calls+=1
            if arm=='on':
                original(self, domain, online_cid, sys_epoch, is_safe)
        with patch.object(cls, 'record_feedback',record):
            r.replay((d,job))
        meta=r.read(p.with_suffix('.json'))
        fb=meta['simulator']['lightweight_feedback']
        assert calls==fb['judgable_count']>0 and fb['inconsistent_count']==0
        assert fb['flips_allow_to_reject']==0
        if arm=='on':
            ref=REF/'runs'/p.name
            r.old.identical(p,ref)
            with gzip.open(p.with_suffix('.events.gz')) as a, gzip.open(ref.with_suffix('.events.gz')) as b:
                assert a.read()==b.read()
            assert fb==r.read(ref.with_suffix('.json'))['simulator']['lightweight_feedback']
            baseline=meta
        else:
            assert fb['total_flips']==0
            assert all(meta[k]==baseline[k] for k in ('config','gate','job'))
        # Recheck timestamps, task labels, truth versions, service draws and SQL provenance.
        with patch.object(collect,'file',return_value=p),patch.object(collect,'D',d):
            collect.read_one(job,False)
        paths[arm]=dict(eligible=calls, recorded=calls if arm=='on' else 0,
                        flips=fb['total_flips'],mean=meta['row']['mean_ms'])
    return dict(job=job,arms=paths,reference_traces_identical=True)


def main():
    name=sys.argv[1]
    if not name.isidentifier() or not __debug__:
        raise ValueError("Use a new simple directory name and keep assertions enabled")
    dest=HERE/name
    lock=inputs()
    dest.mkdir()
    r.dump(dest/'protocol.json',lock)
    for arm in ('on','off'):
        (dest/arm/'rows').mkdir(parents=True)
    results=[]
    with ProcessPoolExecutor(int(sys.argv[2]) if len(sys.argv)>2 else 5) as pool:
        for result in pool.map(worker,[(dest,j) for j in JOBS]):
            results.append(result)
            print(json.dumps(result),flush=True)
    assert r.digest(CHAPTER)==lock['chapter']
    r.dump(dest/'verified.json',results)


if __name__=='__main__':
    main()
