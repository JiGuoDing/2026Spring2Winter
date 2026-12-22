"""Verify saved artifacts without re-running either simulation. Seal only once."""
from .common import *
import numpy as np

def checks():
    groups=[{r['req_id'] for r in readcsv(A/f)} for f in
            ('real_calibration_300.csv','real_calibration_300_gemma-4-26b-a4b.csv','fast_calibration_50.csv')]
    assert groups[0]==groups[1] and len(groups[0])==300 and groups[2]<groups[1] and len(groups[2])==50
    h=read(D/'inputs.json')
    assert h['files']==files()
    assert sum(k.startswith('thesis/') for k in h['files'])==2
    assert len(h['jobs'])==18 and len(readcsv(D/'totals.csv'))==6
    assert read(D/'audit.json')['counts']['requests']==270000
    for job in (FIX,DRIVER):
        p=D/('capacity' if job==FIX else 'driver')/stem(job)
        verify(p,S,'normal',CAP['main'] if job==FIX else None)
    p=D/'capacity'/stem(FIX)
    old.identical(p,REF)
    assert np.array_equal(*(np.load(q.with_suffix('.space.npz'))['space'] for q in (p,REF)))
    assert gzip.open(p.with_suffix('.events.gz')).read()==gzip.open(REF.with_suffix('.events.gz')).read()
    trace={r['req_id']:r for r in readcsv(p.with_suffix('.csv.gz'))}
    events=readcsv(D/'capacity/admissions.csv')
    later=Counter()
    for v in readcsv(D/'capacity/victims.csv'):
        x=events[int(v['id'])]
        if v['req'] and x['cover']=='1' and 86400<=float(x['t'])<172800 and x['pool'] in ('rag','act'):
            r=trace[v['req']]
            assert r['kind']=='miss'
            later[(x['pool'],r[x['pool']])]+=1
    assert later=={('act','1'):748,('rag','1'):465,('rag','0'):91}
    print('Later requests by victim pool and call flag',later)
    for x in readcsv(D/'risk.csv'):
        assert int(x['mismatch'])+int(x['stale'])-int(x['both'])==int(x['unsafe'])
        assert int(x['safe'])+int(x['lost'])==3916
    assert len(readcsv(D/'pairs.csv'))==2791
    assert len({r['req'] for r in readcsv(D/'pairs.csv')})==1795
    assert sum(int(x['eligible']) for x in readcsv(D/'legacy.csv'))==10168
    extra=[OUT/'review'/(g+'_metrics.csv') for g in ('original','independent')]
    sealed={f:s for s,f in (row.split('  ',1) for row in (OUT/'SHA256SUMS').read_text().splitlines())}
    for f in extra:
        assert digest(f)==sealed[f.relative_to(OUT).as_posix()]
    return stamps([*extra,*H.glob('*.py'),*H.glob('*.md'),*(p for p in D.rglob('*') if p.name!='manifest.json')])

if __name__=='__main__':
    paths=checks()
    out=D/'manifest.json'
    if out.exists():
        assert read(out)['hashes']==paths
    else:
        dump(out,dict(checked=fc.now(),numpy=np.__version__,hashes=paths))
    print('PASS',len(paths),'hashes and archived inputs intact')
