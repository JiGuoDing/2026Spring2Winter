"""Supplementary comparison selected after main results, using validation safe counts only."""
import sys
from concurrent.futures import ProcessPoolExecutor
from unittest.mock import patch
from .run import HERE, JOBS, r, collect, CHAPTER

def one(args):
    d,j,b=args
    p=d/r.stem(j)
    with patch.dict(r.fc.GATES,adaptive=r.val.gate(b)):
        r.replay((d,j))
    assert r.read(p.with_suffix('.json'))['gate']['budget']==b
    with patch.object(collect,'D',d), patch.object(collect,'file',return_value=p):
        collect.read_one(j,False)
    print(j[:2],b,flush=True)
    return r.read((d/'rows'/p.name).with_suffix('.json'))['safe']

def main(root,d,workers):
    original=r.readcsv(r.V/'grid.csv')
    selected={}
    for e in r.ENV:
        target=next(row for row in r.readcsv(root/'validation.csv') if row['environment']==e and row['strategy']=='recent_2')
        candidates=[x for x in original if x['environment']==e and x['strategy'].startswith('grid_')]
        best=min(candidates,key=lambda x:(abs(int(x['safe'])-int(target['safe'])),float(x['budget'])))
        selected[e]=dict(b=float(best['budget']),target=target,matched=best)
    assert r.digest(CHAPTER)==r.read(root/'design.json')['chapter']
    (d/'rows').mkdir(parents=True)
    r.dump(d/'locked.json',dict(script=r.digest(HERE/'matched.py'),date=r.fc.now(),
        selection='Supplement after initial results. Closest safe count on validation sequence; tie smaller B.',
        selected=selected,primary=r.digest(root/'SHA256SUMS'),validation_grid=r.digest(r.V/'grid.csv')))
    with ProcessPoolExecutor(workers) as pool:
        safe=list(pool.map(one,[(d,j,selected[j[1]]['b']) for j in JOBS]))
    r.dump(d/'complete.json',safe)

if __name__=='__main__':
    if not __debug__ or not all(x.isidentifier() for x in sys.argv[1:3]):raise ValueError()
    main(HERE/sys.argv[1],HERE/sys.argv[2],int(sys.argv[3]))
