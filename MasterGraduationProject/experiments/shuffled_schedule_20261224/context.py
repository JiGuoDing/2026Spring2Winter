"""Post-hoc diagnostic: compare hits with and without a same-domain notice."""
from .summary import *

def overlap(d,code):
    # Compare only strata with both flags. Each stratum receives weight
    # n0*n1/(n0+n1), downweighting strata with very little overlap.
    g=np.unique(code,return_inverse=True)[1]
    h=d['since_domain']>=1;y=d['y']
    a=np.bincount(g,weights=h);b=np.bincount(g,weights=~h)
    u=np.bincount(g,weights=y*h);v=np.bincount(g,weights=y*(~h))
    i=(a*b)>0
    w=(a*b/(a+b)).sum()
    return dict(n=int(sum((a+b)[i])),bad=int(sum((u+v)[i])),weight=float(w),
                high_num=float(sum(u*b/(a+b))),low_num=float(sum(v*a/(a+b))))

def summary(rows):
    w=sum(x['weight'] for x in rows)
    high=100*sum(x['high_num'] for x in rows)/w
    low=100*sum(x['low_num'] for x in rows)/w
    return dict(high=high,low=low,gap_pp=high-low,positive=sum(v['high_num']>v['low_num'] for v in rows),
                hits=totals(rows,'n'),bad=totals(rows,'bad'),total_hits=totals(rows,'N'),total_bad=totals(rows,'total_bad'))
def main(root):
    rows=[]
    for seed in [0,*SEEDS]:
        start=time.monotonic()
        while not (root/'panels'/f'primary_{seed}'/'sensitivity.csv').exists():
            assert time.monotonic()-start<600
            time.sleep(3)
        for g,ss in f.STYLES.items():
            for s in ss:
                d=load(root,seed,s,'primary')
                dom=np.unique(d['domain'],return_inverse=True)[1]
                age=(d['age_min']//5).astype(int)
                timebin=d['time']//900
                for k,code in [('global_below14',d['global_1h']<14),('global_ge14',d['global_1h']>=14),
                               ('domain_age',age*10+dom),('domain_time',timebin*10+dom),
                               ('domain_age_time',(timebin*1000+age)*10+dom)]:
                    if k.startswith('global_'):
                        x={j:d[j][code] for j in ['y','since_domain']}
                        v=overlap(x,np.zeros(len(x['y'])))
                    else:v=overlap(d,code)
                    rows.append(dict(group=g,sample=s,seed=seed,control=k,N=len(d['y']),
                                     total_bad=int(d['y'].sum()),**v))
    f.table(root/'context_streams.csv',rows)
    results=[]
    for mode in ['reference','shifted']:
        sub=[v for v in rows if (v['seed']==0)==(mode=='reference')]
        for (g,k),ss in by(sub,'group','control').items():
            results.append(dict(group=g,mode=mode,control=k,**summary(ss)))
    f.table(root/'context.csv',results)
if __name__=='__main__':
    assert __debug__ and sys.argv[1].isidentifier()
    main(HERE/sys.argv[1])
