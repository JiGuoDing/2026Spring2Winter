"""Apply locked scores to three sets of historical traces. No simulator writes."""
from .train import predict
from .features import *
import sys
from scipy.stats import rankdata

def auc(x,y):
    n=y.sum()
    return float((rankdata(x)[y==1].sum()-n*(n+1)/2)/(n*(len(y)-n)))
def ap(x,y):
    i=np.argsort(-x);a=x[i]
    end=np.r_[a[1:]!=a[:-1],True]
    tp=y[i].cumsum()[end]
    return float(np.sum(np.diff(np.r_[0,tp])*tp/np.arange(1,len(y)+1)[end])/tp[-1])

def summarize(context,x,y,high):
    a,b=int(high.sum()),int(y[high].sum())
    c,h=len(y)-a,int(y[~high].sum())
    assert h+b==y.sum()
    return dict(**context,N=a+c,stale=b+h,auc=auc(x,y),ap=ap(x,y),high_n=a,high_bad=b,low_n=c,low_bad=h,
                high_pct=100*b/max(a,1),low_pct=100*h/max(c,1),gap_pp=100*(b/a-h/c) if a*c else None,
                rr=(b/a)/(h/c) if a*c*h else None,coverage_pct=100*a/(a+c),recall_pct=100*b/(b+h))

def weights(size,lock):
    n=15000//size; draws=lock['draws']
    rng=np.random.default_rng(lock['seed'])
    w=np.zeros((draws,3*n))
    for i in range(3):
        j=rng.integers(n,size=(draws,n))
        np.add.at(w,(np.arange(draws)[:,None],i*n+j),1)
    return w

def interval(y,h,pos,size,w):
    stats=np.zeros((45000//size,4))
    np.add.at(stats,pos//size,np.column_stack([h,h*y,~h,(~h)*y]))
    a,b,c,d=(w@stats).T
    usable=(a>0)&(c>0)
    return np.quantile(100*(b[usable]/a[usable]-d[usable]/c[usable]),[.025,.975])

def analyze(root):
    config=read(root/'locked.json')
    assert digest(CHAPTER)==config['chapter']
    assert all(digest(HERE/k)==v for k,v in config['sources'].items())
    assert daily()==config['rates']
    work={size:weights(size,config) for size in config['blocks']}
    names=list(config['cuts'])
    metrics=[]; totals=[]; stable=[]; inputs={}; causes=[]; sensitivity=[]
    for condition in CONDITIONS:
        for group,streams in STYLES.items():
            sample=[]
            for s in streams:
                d=dataset(s,condition,config['rates'])
                for p in paths(s,condition):inputs[p.relative_to(ROOT).as_posix()]=digest(p)
                for k,m in config['models'].items():d[k]=predict(d,m)
                y=d['y'];ix=y==1
                counts=Counter(t for item in d['events'][ix] for t in item.split(','))
                totals.append(dict(condition=condition,group=group,sample=s,hits=len(y),stale=int(y.sum()),
                    sources=len(set(d['source'])),stale_sources=len(set(d['source'][ix])),events=len(counts),
                    largest_event=max(counts.values()),late_only=int(sum(d['late']*(1-d['omitted']))),
                    omitted_only=int(sum((1-d['late'])*d['omitted'])),both=int(sum(d['late']*d['omitted']))))
                assert np.array_equal(y,np.maximum(d['late'],d['omitted']))
                for k in names:
                    cut=config['cuts'][k]
                    metrics.append(summarize(dict(condition=condition,group=group,sample=s,feature=k,cut=cut),
                                               d[k],y,d[k]>=cut))
                sample.append(d)
            z={k:np.concatenate([a[k] for a in sample]) for k in sample[0]}
            pos=np.concatenate([a['idx']+15000*i for i,a in enumerate(sample)])
            y=z['y']
            for k in names:
                cut=config['cuts'][k];x=z[k];h=x>=cut
                out=summarize(dict(condition=condition,group=group,sample='pooled',feature=k,cut=cut),x,y,h)
                for size,w in work.items():
                    lo,hi=interval(y,h,pos,size,w)
                    out[f'lo{size}']=lo;out[f'hi{size}']=hi
                streamrows=[row for row in metrics if row['feature']==k and row['group']==group and row['condition']==condition and row['sample'] in streams]
                out['positive']=sum(1 for row in streamrows if row['gap_pp'] is not None and row['gap_pp']>0)
                out['auc_wins']=sum(1 for row in streamrows if row['auc']>.5)
                out['mean_stream_auc']=np.mean([row['auc'] for row in streamrows])
                metrics.append(out)
                if condition=='primary':
                    for cause in ['late','omitted']:
                        label=z[cause]
                        causes.append(summarize(dict(group=group,feature=k,mode=cause),x,label,h))
                    # One observation per cached origin (its first accepted reuse), or drop
                    # the most frequent changed-version event in each stream.
                    first=[];drop=[]
                    for a in sample:
                        first.append(np.unique(a['source'],return_index=True)[1])
                        counts=Counter(t for item in a['events'][a['y']==1] for t in item.split(','))
                        worst=counts.most_common(1)[0][0]
                        drop.append(np.array([worst not in t.split(',') for t in a['events']]))
                    for mode,subset in [('first_hit',first),('drop_largest',drop)]:
                        xs=np.concatenate([a[k][pick] for a,pick in zip(sample,subset)])
                        ys=np.concatenate([a['y'][pick] for a,pick in zip(sample,subset)])
                        sensitivity.append(summarize(dict(group=group,feature=k,mode=mode),xs,ys,xs>=cut))
            print(condition,group,len(y),sum(y),flush=True)
        for k in names:
            a,b=[v for v in metrics if v['feature']==k and v['sample']=='pooled' and v['condition']==condition]
            pos=a['positive']+b['positive']
            stable.append(dict(condition=condition,feature=k,name=FEATURES.get(k,k),cut=config['cuts'][k],
                positive=pos,auc_wins=a['auc_wins']+b['auc_wins'],stable=pos==6 and min(a['lo500'],b['lo500'])>0,
                longer=pos==6 and min(a['lo1500'],b['lo1500'])>0,
                original_auc=a['auc'],independent_auc=b['auc'],original_gap=a['gap_pp'],independent_gap=b['gap_pp']))
    table(root/'streams.csv',[x for x in metrics if x['sample']!='pooled'])
    table(root/'pooled.csv',[x for x in metrics if x['sample']=='pooled'])
    for name,items in [('stability',stable),('cohorts',totals),('causes',causes),('sensitivity',sensitivity)]:
        table(root/(name+'.csv'),items)
    for p in [*paths(VAL,'primary'),DATA/'docs_v1_long.jsonl',REF/'validation/settings.json']:
        inputs[p.relative_to(ROOT).as_posix()]=digest(p)
    save(root/'audit.json',dict(inputs=inputs,evaluation=digest(Path(__file__)),lock=digest(root/'locked.json'),
                                 completed=datetime.now().astimezone().isoformat()))
if __name__=='__main__':
    if not __debug__ or not sys.argv[1].isidentifier():raise ValueError()
    analyze(HERE/sys.argv[1])
