"""Read sealed inputs, write only under a new sibling of the source scripts."""
from pathlib import Path
import os, sys, json, gzip, csv
from collections import Counter, defaultdict
from sim.rekey.base import (ROOT,OUT,DATA,NEW,TEST_STREAMS,V12_DIR,PROFILE,source,requests,
    read,readcsv,lines,stamps,digest,dump,table,stem,fc)
from sim.rekey.run import CAP,V,val,replay,old
from sim.rekey.check import verify
from sim.rekey.runtime import bundle
from sim.contracts import parse_iso_ts as seconds
H=Path(__file__).resolve().parent
name=sys.argv[1] if len(sys.argv)>1 else 'evidence'
assert __debug__ and name.isidentifier() and os.environ.get('PYTHONHASHSEED')=='0'
assert OUT.name=='result_key_v2_20261221'
D=H/name
S=val.VAL
FIX=(S,'normal','main','fixed_gdsf_combined')
DRIVER=(S,'normal','gate','v4_exact_only')
REF=V/'smoke'/stem(FIX)
JOBS=[(s,e,'gate',m) for s in (*TEST_STREAMS,*NEW) for e,m in [
    ('normal','v4_exact_only'),('normal','adaptive'),('heavy','adaptive')]]
A=H.parent/'data'
R=H.parent/'results'
E=ROOT/'dataset/events'
def files():
    paths=[H/'protocol.md',OUT/'SHA256SUMS',OUT/'protocol.json',OUT/'preflight.json',V/'settings.json',
        PROFILE/'SHA256SUMS',ROOT/'dataset/costs/plan_slot_binding.py',ROOT/'dataset/tasks/tasks.jsonl',
        E/'request_context.jsonl',*E.glob('streams/seed4[2-6].jsonl'),*V12_DIR.rglob('*'),*DATA.rglob('*'),
        *ROOT.glob('sim/*.py'),*ROOT.glob('sim/rekey/*.py'),*ROOT.glob('sim/tool_costs/*.py'),
        *ROOT.glob('thesis/ch1/*改后初稿_第[五六]版.md'),*A.glob('*.csv'),*A.glob('*.json*'),
        *A.glob('external_benchmarks/*.json'),*R.glob('*.csv'),*H.parent.glob('scripts/*.py'),
        *V.glob('smoke/'+REF.name+'.*')]
    for job in JOBS: paths.extend(OUT.glob('runs/'+stem(job)+'.*'))
    return stamps(paths)
def lock():
    hashes=files()
    signed={str((OUT/f).relative_to(ROOT).as_posix()):h for h,f in
            (line.split('  ',1) for line in (OUT/'SHA256SUMS').read_text().splitlines())}
    for key,h in hashes.items():
        if key in signed: assert h==signed[key],key
        elif key.startswith(OUT.relative_to(ROOT).as_posix()+'/'): assert key.endswith('/SHA256SUMS'),key
    assert len(JOBS)==18 and S=='v1_val_2' and CAP['main']['budget_bytes']==1081537
    assert not list((OUT/'runs').glob('*__heavy__gate__v4_exact_only.json'))
    assert all(not k.startswith('thesis/') or '第' in k for k in hashes)
    D.mkdir(exist_ok=False)
    dump(D/'inputs.json',dict(start=fc.now(),files=hashes,matched=len(hashes.keys()&signed.keys()),
        jobs=JOBS,observer=FIX,driver=DRIVER,environment=sys.version))
    print(len(hashes),'inputs',len(hashes.keys()&signed.keys()),'archive digests')
if __name__=='__main__': lock()
