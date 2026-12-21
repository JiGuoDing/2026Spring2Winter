"""Paired resampling within each fixed trace. Delta = target minus baseline."""
from .collect import *
from itertools import groupby
from collections import OrderedDict

def key(j,legacy=False):
    return (j[1],'old_gate' if legacy and j[2]=='gate' else 'old_main' if legacy else j[2],j[3])
def load(streams):
    groups=defaultdict(list)
    for j in JOBS:
        if j[0] not in streams:continue
        groups[key(j)].append(output(j))
        if j[0] in TEST_STREAMS and j[2] in ('gate','original'):
            groups[key(j,True)].append(output(j,True))
    return groups

def metric(label,k,rows,a):
    n=len(a)
    assert n==sum(r['n'] for r in rows)
    mean=['mean_ms','management_ms','capacity']+[k for k in rows[0] if k.endswith('_bytes') or k.endswith('_ms')]
    stats=dict(sample=label,env=k[0],case=k[1],method=k[2])
    for name in rows[0]:
        if name in ('stream','env','case','method','legacy'):continue
        col=[r[name] for r in rows]
        if name=='p95_ms':v=sorted(a[:,2])[round(.95*(n-1))]
        elif name=='peak':v=max(col)
        elif name in mean:v=sum(col)/len(col)
        else:v=sum(col)
        stats[name]=v
    safe=stats['safe']
    bad=stats['unsafe_reuses']
    stats.update(safe100=100*safe/n,risk100=100*bad/n,hit_risk_pct=100*bad/(safe+bad) if safe+bad else None,
          known_stale=0,model_calls=stats['plan']+stats['resp'])
    return stats
def contrasts(keys):
    for k in keys:
        e,c,m=k
        if c.startswith('old_'):continue
        if c=='gate':
            if m!=G:yield 'gate',(e,c,G),k
            if m in ('fixed60','fixed120') and (e,c,'adaptive_'+m[5:]+'_cap') in keys:
                yield 'validation_cap',(e,c,'adaptive_'+m[5:]+'_cap'),k
            if m in ('exposure_only','subject_only'):yield 'component',k,(e,c,BASE)
        else:
            if m!=TARGET:yield 'strategy',(e,c,TARGET),k
            if m in (old.SHARED,old.SELECTIVE):yield 'component',k,(e,c,AVOID)
            if m==old.SHARED:yield 'pool',k,(e,c,F)
            if m==F:yield 'fixed_share',k,(e,c,'fixed_gdsf_avoided')
            if c!='main':yield 'capacity',(e,'main',m),k
        if c in ('gate','original'):
            oldk=(e,'old_gate' if c=='gate' else 'old_main',m)
            if oldk in keys:yield 'key_change',k,oldk

def pair(label,kind,k,l,a,b):
    x,y=a[:,2],b[:,2]
    n=len(x)
    u=a[:,1].astype(bool)
    v=b[:,1].astype(bool)
    both=~(u|v)
    miss=(a[:,0]*b[:,0]).astype(bool)
    dl=a-b
    return dict(sample=label,env=k[0],case=k[1],contrast=kind,target=k[2],ref_case=l[1],reference=l[2],
        n=n,saved_pct=100*(1-x.mean()/y.mean()),delta_ms=x.mean()-y.mean(),
        p95_delta_ms=np.quantile(x,.95,method='nearest')-np.quantile(y,.95,method='nearest'),
        safe_change=int(-dl[:,0:2].sum()),bad_change=int(dl[:,1].sum()),new_bad=int(sum(u&~v)),removed_bad=int(sum(v&~u)),
        common_valid=int(both.sum()),filtered_saved_pct=100*(1-x[both].mean()/y[both].mean()),both_miss=int(miss.sum()),
        common_rag_delta=int(dl[miss,4].sum()),common_sql_delta=int(dl[miss,3].sum()),
        sql_change=int(dl[:,3].sum()),rag_change=int(dl[:,4].sum()),plan_change=int(dl[:,5].sum()),resp_change=int(dl[:,0].sum()))
def bootstrap(keys,arrays,contrasts0,pairs):
    # One common set of resampled positions for all paired methods, no pooling across streams.
    for size in PROTOCOL['blocks']:
        blocks=15000//size
        rng=np.random.default_rng(PROTOCOL['seed'])
        draws=PROTOCOL['draws']
        w=np.zeros((draws,3*blocks))
        for i in range(3):
            idx=rng.integers(blocks,size=(draws,blocks))
            np.add.at(w,(np.arange(draws)[:,None],i*blocks+idx),1.)
        stats=[]
        for k in keys:
            a=arrays[k].reshape(-1,size,6).sum(1)
            stats.append(np.column_stack([a[:,2],100*(size-a[:,0]-a[:,1]),100*a[:,1],a[:,3],a[:,4]]))
        sample=(w@np.hstack(stats)).reshape(draws,len(keys),5)/45000
        del w
        index={k:i for i,k in enumerate(keys)}
        for (_,k,l),row in zip(contrasts0,pairs):
            x=sample[:,index[k],:]
            y=sample[:,index[l],:]
            difference=np.column_stack([x-y,100*(1-x[:,0]/y[:,0])])
            lo,hi=np.quantile(difference,[.025,.975],axis=0)
            for col,a,b in zip(['delta_ms','safe100','risk100','sql_per_req','rag_per_req','saved_pct'],lo,hi):
                row[f'{col}_{size}_lo']=a
                row[f'{col}_{size}_hi']=b

def process(label,streams):
    groups=load(streams)
    metrics=[]
    pairs=[]
    contrasts0=list(contrasts(groups))
    for i,s in enumerate(streams):
        arrays={k:np.load(v[i].with_suffix('.npy')) for k,v in groups.items()}
        for k,v in groups.items():metrics.append(metric(s,k,[read(v[i].with_suffix('.json'))],arrays[k]))
        pairs.extend(pair(s,kind,k,l,arrays[k],arrays[l]) for kind,k,l in contrasts0)
    del arrays
    arrays={k:np.concatenate([np.load(p.with_suffix('.npy')) for p in v]) for k,v in groups.items()}
    for k,v in groups.items():metrics.append(metric(label,k,[read(p.with_suffix('.json')) for p in v],arrays[k]))
    merged=[pair(label,kind,k,l,arrays[k],arrays[l]) for kind,k,l in contrasts0]
    bootstrap(groups,arrays,contrasts0,merged)
    table(D/f'{label}_metrics.csv',metrics)
    table(D/f'{label}_pairs.csv',pairs+merged)
    print(label,len(metrics),len(pairs)+len(merged),flush=True)
if __name__=='__main__':
    for label in sys.argv[1:]:
        process(label,dict(original=TEST_STREAMS,independent=NEW)[label])
