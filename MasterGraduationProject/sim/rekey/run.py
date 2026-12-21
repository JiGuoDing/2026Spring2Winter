"""python -m sim.rekey.run validate | lock | original | independent | repeat"""
import traceback,platform,time,gc
from concurrent.futures import ProcessPoolExecutor
from .runtime import *
from .check import verify
V=OUT/'validation'
PARAM=read(V/'settings.json')
CAP=PARAM['budgets']
RULES=PARAM['selected']['normal']
assert RULES==fc.SET['selected']['normal']==PARAM['selected']['heavy']
JOBS=[(s,e,c,m) for s in (*TEST_STREAMS,*NEW) for c in ['gate',*CAP] for e in ENV for m in
      ((list(fc.GATES) if e=='normal' else fc.HEAVY) if c=='gate' else old.METHODS)]
REPEAT=[(s,e,c,m) for s in (TEST_STREAMS[0],NEW[0]) for e in ENV for c,m in
          [('gate','adaptive'),('main',old.COMBINED),('main',old.FIXED),('main',old.LRU)]]
def replay(args):
    d,job=args
    s,e,c,m=job
    p=d/stem(job)
    if p.with_suffix('.pass').exists():
        return read(p.with_suffix('.pass'))
    assert not list(d.glob(p.name+'.*')),p
    try:
        with active(s,c=='gate') as log,patch.object(fc,'BUDGETS',CAP),old.algo.bind(m):
            row=fc.run((d,job))
            log.save(p)
        checks=verify(p,s,e,CAP.get(c))
        if d.name=='repeat':
            ref=OUT/'runs'/p.name
            old.identical(p,ref)
            assert gzip.open(str(p)+'.events.gz').read()==gzip.open(str(ref)+'.events.gz').read()
            if c!='gate':
                assert np.array_equal(np.load(str(p)+'.space.npz')['space'],np.load(str(ref)+'.space.npz')['space'])
        result=dict(**row,**{f'audit_{k}':v for k,v in checks.items()})
        dump(p.with_suffix('.pass'),result)
        return result
    except Exception:
        dump(d/(p.name+'.failure'),traceback.format_exc())
        raise
def files():
    return stamps([*(ROOT/'sim/rekey').glob('*.py'),*(ROOT/'sim').glob('*.py'),*(ROOT/'sim/tool_costs').glob('*.py'),
        *DATA.rglob('*'),*V.rglob('*'),OUT/'historical.json',OUT/'historical.csv',PROFILE/'SHA256SUMS',
        ROOT/'dataset/v1_long/build_v1_long.py',ROOT/'dataset/tools/build_embeddings.py',ROOT/'dataset/costs/plan_slot_binding.py',
        OUT/'preflight.json',OUT/'patch.diff',OUT/'calls.json'])
def main(mode,n):
    assert os.environ['PYTHONHASHSEED']=='0' and __debug__
    if mode=='lock':
        assert len(JOBS)==len(set(JOBS))==702
        assert (OUT/'preflight.json').exists() and read(OUT/'preflight.json')['passed']
        assert check_history()==read(OUT/'historical.json')
        dump(OUT/'protocol.json',dict(inputs=files(),time=fc.now(),python=sys.version,host=platform.platform(),
            numpy=np.__version__,settings=fc.settings(),jobs=JOBS,repeats=REPEAT,validation=PARAM,profile=fc.LOCK,
            comparisons=['adaptive vs each gate','combined vs every method','shared vs fixed','shared/selective vs avoided',
            'same old capacity vs historical main','same new version main vs original'],blocks=[500,50,1500],draws=10000,seed=42))
        return
    if mode=='validate':
        jobs=[(val.VAL,e,c,m) for e in ENV for c,m in [('gate','adaptive'),('main',old.LRU),('main',old.COMBINED),('main',old.FIXED)]]
        d=V/'smoke'
    else:
        assert read(OUT/'protocol.json')['inputs']==files()
        d=OUT/('repeat' if mode=='repeat' else 'runs')
        assert mode in ('original','independent','repeat')
        if mode!='original':assert (OUT/'original.csv').exists()
        if mode=='repeat':assert (OUT/'independent.csv').exists()
        jobs=REPEAT if mode=='repeat' else [j for j in JOBS if (j[0] in NEW)==(mode=='independent')]
    d.mkdir(exist_ok=True)
    started=time.monotonic()
    rows=[]
    with ProcessPoolExecutor(n) as pool:
        for i,row in enumerate(pool.map(replay,[(d,j) for j in jobs]),1):
            rows.append(row)
            if i%12==0 or i==len(jobs):print(mode,i,len(jobs),round(time.monotonic()-started,1),flush=True)
    table(OUT/(mode+'.csv'),rows)
if __name__=='__main__':
    main(sys.argv[1],int(sys.argv[2]) if len(sys.argv)>2 else 8)
