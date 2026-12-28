"""Post hoc robustness diagnostic. Keep the primary run sealed and unchanged."""
from .evaluate import *
from .calibrate import rank, run_one
from .analyze import main as summarize

def run(source,root,n):
    original=check_sources(source)
    root.mkdir()
    dest=root/'validation'
    dest.mkdir()
    cap=4*BUDGET//5
    r.dump(root/'protocol.json',dict(chapter=r.digest(CHAPTER),script=r.digest(HERE/'calibrate.py'),
        supplemental_script=r.digest(Path(__file__)),primary_sha=r.digest(source/'SHA256SUMS'),
        validation_cap=cap,started=r.fc.now(),source=source.name,
        scope='Exploratory after primary test. Reuse all normal validation candidates and impose 80% of original cap. Check heavy until feasible. No test-based threshold search.'))
    rows=[r.read(p)['row'] for p in (source/'validation').glob('exp1_normal_static*.json')]
    assert len(rows)==original['validation_count']
    for x in rows:
        _,b,m,u=x['strategy'].split('_')
        x.update(match=int(m)/10000,unknown=int(u)/10000)
        assert int(b)/10000==x['budget']
    selected=sorted((x for x in rows if x['unsafe_reuses']<=cap),key=rank)
    with ProcessPoolExecutor(n) as pool:
        for x in selected:
            params=params_of(x)
            h=pool.submit(run_one,(dest,'heavy',params)).result()
            if h['unsafe_reuses']<=cap:break
        assert h['unsafe_reuses']<=cap
        r.dump(root/'selection.json',dict(params=params,normal=x,heavy=h,locked=r.fc.now(),
               inputs={'protocol.json':r.digest(root/'protocol.json')}))
        print('secondary',params,x['safe'],x['unsafe_reuses'],h['safe'],h['unsafe_reuses'],flush=True)
    import shutil
    (root/'prior').mkdir()
    shutil.copyfile(source/'prior/verified.csv',root/'prior/verified.csv')
    main(root,n)
    summarize(root)
if __name__=='__main__':run(HERE/sys.argv[1],HERE/sys.argv[2],int(sys.argv[3]))
