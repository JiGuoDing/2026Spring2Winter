"""Evaluate each panel of six streams separately with the original lock."""
from .extract import *
from collections import Counter

def metrics(base,x,y,cut):
    h=x>=cut
    assert 0<y.sum()<len(y)
    r0=ev.summarize(base,x,y,h)
    if not h.any():r0['high_pct']=None
    if h.all():r0['low_pct']=None
    return r0

def load(root,seed,s,c):
    p=root/'features'/f'{seed}_{s}_{c}'
    m=f.read(p.with_suffix('.json'))
    assert m['features']==f.digest(p.with_suffix('.npz'))
    with np.load(p.with_suffix('.npz')) as z:return {k:z[k] for k in z.files}

def analyze(root,seed,c,cfg,work):
    out=root/'panels'/f'{c}_{seed}'
    streams=[];pooled=[];matched=[];cross=[];causes=[];sensitivity=[]
    for group,names in f.STYLES.items():
        sets=[load(root,seed,s,c) for s in names]
        cuts={**cfg['cuts'],'clock':cfg['cuts']['global_1h'],'previous_flag':1,
              **{k:.75 for k in sets[0] if k.startswith('rolling_')}}
        base=dict(seed=seed,condition=c,group=group)
        for s,d in zip(names,sets):
            y=d['y']
            for k,cut in cuts.items():
                streams.append(metrics(dict(**base,feature=k,sample=s),d[k],y,cut))
            for width in (5,15,30):
                strata=d['time']//(60*width)*100+np.unique(d['domain'],return_inverse=True)[1]
                for k in [*cfg['cuts'],'clock','previous_flag']:
                    m=within.score(d[k],y,strata)
                    assert m['pairs']>0
                    matched.append(dict(**base,sample=s,feature=k,minutes=width,**m))
        a={k:np.concatenate([d[k] for d in sets]) for k in sets[0]}
        y=a['y']
        pos=np.concatenate([d['idx']+15000*j for j,d in enumerate(sets)])
        assert np.array_equal(y,np.maximum(a['late'],a['omitted']))
        for k,cut in cuts.items():
            context=dict(**base,feature=k)
            r0=metrics(context,a[k],y,cut)
            rs=[v for v in streams if v['group']==group and v['feature']==k]
            r0.update(positive=sum(bool(v['gap_pp'] and v['gap_pp']>0) for v in rs),
                      auc_wins=sum(v['auc']>.5 for v in rs))
            for width,w in work.items():
                lo,hi=ev.interval(y,a[k]>=cut,pos,width,w)
                r0[f'lo{width}']=lo;r0[f'hi{width}']=hi
            pooled.append(r0)
            if k not in ['age_min','exposure','global_1h','since_domain','clock','with_recent','previous_flag']:continue
            for cause in ['late','omitted']:
                if a[cause].sum()>0:
                    causes.append(metrics(dict(**context,cause=cause),a[k],a[cause],cut))
            for mode in ['first_hit','drop_largest']:
                xs=[];ys=[]
                for d in sets:
                    if mode=='first_hit':idx=np.unique(d['source'],return_index=True)[1]
                    else:
                        counter=Counter(t for item in d['events'][d['y']==1] for t in item.split(','))
                        worst=counter.most_common(1)[0][0]
                        idx=np.array([worst not in v.split(',') for v in d['events']])
                    xs.append(d[k][idx]);ys.append(d['y'][idx])
                sensitivity.append(metrics(dict(**context,mode=mode),np.concatenate(xs),np.concatenate(ys),cut))
        for other in ['since_domain','clock']:
            for i in [0,1]:
                for j in [0,1]:
                    h=((a['global_1h']>=cuts['global_1h'])==i)&((a[other]>=cuts[other])==j)
                    cross.append(dict(**base,second=other,global_high=i,second_high=j,n=int(h.sum()),bad=int(y[h].sum())))
    if c=='primary' and seed==0:
        for dest,source in [(streams,'streams'),(pooled,'pooled')]:
            ref=csvread(BASE/(source+'.csv'))
            for row in dest:
                if row['feature'] in cfg['cuts']:
                    v=next(x for x in ref if x['condition']==c and x['group']==row['group'] and
                           x['sample']==row.get('sample','pooled') and x['feature']==row['feature'])
                    for key in ['auc','ap','high_n','high_bad','low_n','low_bad']+([] if source=='streams' else ['lo500','hi500','lo1500','hi1500']):
                        assert np.isclose(float(v[key]),row[key]),(key,row,v)
    out.mkdir()
    for key,records in dict(pooled=pooled,streams=streams,matched=matched,cross=cross,causes=causes,sensitivity=sensitivity).items():
        f.table(out/(key+'.csv'),records)
    print(c,seed,[(v['group'],v['stale'],round(v['auc'],3)) for v in pooled if v['feature']=='global_1h'],flush=True)

def main(root):
    cfg=f.read(BASE/'locked.json')
    assert f.digest(BASE/'locked.json')==f.read(root/'design.json')['lock']
    work={k:ev.weights(k,cfg) for k in cfg['blocks']}
    (root/'panels').mkdir(exist_ok=True)
    tasks=[(seed,'primary') for seed in [0,*SEEDS]]+[(SEEDS[0],c) for c in ['heavy','uncapped']]
    for seed,c in tasks:
        start=time.monotonic()
        while not all((root/'features'/f'{seed}_{s}_{c}.json').exists() for s in STREAMS):
            assert time.monotonic()-start<600
            time.sleep(3)
        if not (root/'panels'/f'{c}_{seed}').exists():analyze(root,seed,c,cfg,work)
if __name__=='__main__':
    assert __debug__ and sys.argv[1].isidentifier()
    main(HERE/sys.argv[1])
