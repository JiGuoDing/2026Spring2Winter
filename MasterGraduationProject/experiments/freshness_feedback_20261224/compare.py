from .run import HERE, r, CHAPTER, JOBS
from sim.rekey.review import pairs
import numpy as np
import sys


def main(root,d):
    lock=r.read(d/'locked.json')
    assert r.digest(root/'SHA256SUMS')==lock['primary'] and r.digest(r.V/'grid.csv')==lock['validation_grid']
    assert r.digest(CHAPTER)==r.read(root/'design.json')['chapter']
    assert len(r.read(d/'complete.json'))==len(JOBS)
    metrics,contrasts,intervals=[],[],[]
    for label,streams in [('original',r.TEST_STREAMS),('independent',r.NEW)]:
        for e in r.ENV:
            keys=[(e,'gate',arm) for arm in ('recent','uniform')]
            full={}
            for k,folder in zip(keys,[root/'recent',d]):
                paths=[folder/'rows'/r.stem((s,e,'gate','adaptive')) for s in streams]
                rec=[r.read(p.with_suffix('.json')) for p in paths]
                full[k]=np.concatenate([np.load(p.with_suffix('.npy')) for p in paths])
                metrics.append(pairs.metric(label,k,rec,full[k]))
            row=pairs.pair(label,'matched',*keys,*full.values())
            contrasts.append(row.copy())
            pairs.bootstrap(keys,full,[('matched',*keys)],[row])
            intervals.append(row)
            print(label,e,row['safe_change'],row['bad_change'],row['delta_ms'],row['risk100_500_lo'],row['risk100_500_hi'])
    r.table(d/'metrics.csv',metrics)
    r.table(d/'paired.csv',contrasts)
    r.table(d/'intervals.csv',intervals)
    r.dump(d/'audit.json',dict(script=r.digest(HERE/'compare.py'),date=r.fc.now()))
    r.fc.seal(d)


if __name__=='__main__':
    if not __debug__ or not all(x.isidentifier() for x in sys.argv[1:3]):raise ValueError()
    main(HERE/sys.argv[1],HERE/sys.argv[2])
