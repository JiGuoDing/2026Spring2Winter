from .runtime import *
from concurrent.futures import ProcessPoolExecutor
V=OUT/'validation'
def one(job):
    e,k,p=job
    name=V/f'exp1_{e}_{k}'
    if Path(str(name)+'.events.gz').exists():return read(Path(str(name)+'.json'))['row']
    with active(val.VAL,True) as log:
        row=val.replay((PROFILE,V,e,val.FIRST,k,p,None))
        log.save(name)
        return row
def quota(b,peak):
    from fractions import Fraction
    raw={k:Fraction(b*v,sum(peak.values())) for k,v in peak.items()}
    out={k:int(v) for k,v in raw.items()}
    for k in sorted(raw,key=lambda k:(raw[k]-out[k],k),reverse=True)[:b-sum(out.values())]:
        out[k]+=1
    assert sum(out.values())==b
    return dict(budget_bytes=b,fixed_pool_quotas_bytes=out)
if __name__=='__main__':
    V.mkdir(exist_ok=True)
    grid={val.BASE:None,**{k:fc.GATES[k] for k in ('fixed60','fixed120')},**{f'grid_{b}':val.gate(b) for b in val.GRID}}
    with ProcessPoolExecutor(6) as pool:
        rows=list(pool.map(one,[(e,k,p) for e in ENV for k,p in grid.items()]))
    selected={e:{k:val.choose([r for r in rows if r['environment']==e],ref) for k,ref in val.REFERENCES.items()} for e in ENV}
    print(selected,flush=True)
    table(V/'grid.csv',rows)
    with active(val.VAL,False) as log:
        peak=val.capacity(PROFILE,val.gate(selected['normal']['adaptive']))
        log.save(V/'peak')
        a=np.asarray(log.space)[:,1:]
        assert int(a.sum(1).max())==peak['peak_live_total_bytes']
        assert list(map(int,a.max(0)))==[peak['peak_live_pool_bytes'][k] for k in ('resp','plan','act','rag')]
    caps={k:quota(round(f*peak['peak_live_total_bytes']),peak['peak_live_pool_bytes']) for k,f in [('main',.25),('tight',.10),('wide',.50)]}
    caps['original']=fc.SET['budget']
    assert all(caps['main'][k]==peak[k] for k in caps['main'])
    dump(V/'settings.json',dict(selected=selected,peak=peak,budgets=caps,daily=fc.DAILY,cut=val.CUT))
    print(peak,flush=True)
