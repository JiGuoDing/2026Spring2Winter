"""Post-hoc online check. No future hits are included in the reference distribution."""
from .features import *
from .evaluate import summarize,interval,weights
import sys

def percentile(t,domain,x,width):
    result=np.empty(len(t));depth=np.zeros(len(t),dtype=int)
    for d in np.unique(domain):
        ix=np.flatnonzero(domain==d)
        times=t[ix];a=x[ix]
        lo=np.searchsorted(times,times-60*width,'left')
        hi=np.searchsorted(times,times,'left')
        for i,j in enumerate(ix):
            prev=a[lo[i]:hi[i]]
            depth[j]=len(prev)
            result[j]=(.5+(prev<a[i]).sum()+.5*(prev==a[i]).sum())/(1+len(prev))
    return result,depth

def analyze(root):
    cfg=read(root/'locked.json')
    assert digest(HERE/'within.py')==read(root/'within_audit.json')['script']
    assert all(digest(HERE/k)==v for k,v in cfg['sources'].items())
    draws={k:weights(k,cfg) for k in cfg['blocks']}
    rows=[];pool=[];cross=[]
    for g,streams in STYLES.items():
        samples=[]
        for s in streams:
            d=dataset(s,'primary',cfg['rates'])
            t=np.array([ts(q['timestamp']) for q in lines(paths(s,'primary')[0])])[d['idx']]
            samples.append((t,d))
        y=np.concatenate([d['y'] for t,d in samples])
        pos=np.concatenate([d['idx']+15000*i for i,(t,d) in enumerate(samples)])
        busy=np.concatenate([d['global_1h']>=cfg['cuts']['global_1h'] for t,d in samples])
        for width in [5,15,30]:
            for k in ['age_min','exposure','since_domain']:
                scores=[];depths=[];positive=0
                for s,(t,d) in zip(streams,samples):
                    x,n=percentile(t,d['domain'],d[k],width)
                    scores.append(x);depths.append(n)
                    row=summarize(dict(group=g,sample=s,feature=k,minutes=width,no_prior=int(sum(n==0))),
                                  x,d['y'],x>=.75)
                    rows.append(row)
                    positive+=int(row['gap_pp']>0)
                x=np.concatenate(scores);n=np.concatenate(depths)
                h=x>=.75
                out=summarize(dict(group=g,feature=k,minutes=width,positive=positive,no_prior=int(sum(n==0)),
                                   median_prior=float(np.median(n))),x,y,h)
                for size,w in draws.items():
                    out[f'lo{size}'],out[f'hi{size}']=interval(y,h,pos,size,w)
                pool.append(out)
                for b in [False,True]:
                    ix=busy==b
                    cross.append(summarize(dict(group=g,feature=k,minutes=width,busy=b),x[ix],y[ix],h[ix]))
    table(root/'rolling_summary.csv',pool)
    table(root/'rolling_streams.csv',rows)
    table(root/'rolling_cross.csv',cross)
    save(root/'rolling_audit.json',dict(script=digest(Path(__file__)),within=digest(root/'within_audit.json'),
                                 outputs={p.name:digest(p) for p in root.glob('rolling*.csv')}))
if __name__=='__main__':
    if not __debug__ or not sys.argv[1].isidentifier():raise ValueError()
    t=np.array([3,4,4,4,63,125])
    x,n=percentile(t,np.array(list('aaabaa')),np.array([1,2,2,5,2,3]),1)
    assert np.array_equal(n,[0,1,1,0,3,0]) and np.allclose(x,[.5,.75,.75,.5,.625,.5])
    analyze(HERE/sys.argv[1])
