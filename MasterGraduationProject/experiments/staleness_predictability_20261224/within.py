"""Supplementary ranking of hits within each stream, clock window and domain."""
from .controls import matched
from .features import *
from .train import predict
import sys

def score(x,y,g):
    # Calculate rank sums with half credit for ties, independently for each stratum.
    order=np.lexsort((x,g))
    a,b,t=g[order],x[order],y[order]
    start=np.flatnonzero(np.r_[True,(np.diff(a)!=0)|(np.diff(b)!=0)])
    sizes=np.diff(np.r_[start,len(a)])
    pos=np.add.reduceat(t,start);neg=sizes-pos
    groups=np.flatnonzero(np.r_[True,np.diff(a[start])!=0])
    negatives=np.add.reduceat(neg,groups);positives=np.add.reduceat(pos,groups)
    n=np.repeat(np.cumsum(negatives)-negatives,np.diff(np.r_[groups,len(start)]))
    wins=np.sum(pos*(np.cumsum(neg)-n-neg*.5))
    pairs=positives@negatives
    return dict(comparable_cases=int(positives[negatives>0].sum()),pairs=int(pairs),
                wins=float(wins),within_auc=wins/pairs)

def run(root):
    cfg=read(root/'locked.json');audit=read(root/'control_audit.json')
    assert audit['script']==digest(HERE/'controls.py')
    assert all(digest(HERE/k)==v for k,v in cfg['sources'].items())
    rows=[];summary=[]
    for g,streams in STYLES.items():
        for s in streams:
            d=dataset(s,'primary',cfg['rates'])
            for k,m in cfg['models'].items():d[k]=predict(d,m)
            q=lines(paths(s,'primary')[0])
            t=np.array([ts(v['timestamp']) for v in q])[d['idx']]-ts(q[0]['timestamp'])
            for width in [5,15,30]:
                strata=(t//(width*60))*100+np.unique(d['domain'],return_inverse=True)[1]
                for k in cfg['cuts']:
                    z=score(d[k],d['y'],strata)
                    if k in ['global_1h','since_domain'] and width==15:
                        check=matched(d[k],d['y'],strata)
                        assert z['pairs']==check['pairs'] and abs(z['within_auc']-check['within_auc'])<1e-10
                    rows.append(dict(group=g,sample=s,minutes=width,feature=k,**z))
        for width in [5,15,30]:
            for k in cfg['cuts']:
                r=[a for a in rows if a['group']==g and a['minutes']==width and a['feature']==k]
                assert len(r)==3
                summary.append(dict(group=g,minutes=width,feature=k,
                    comparable_cases=sum(v['comparable_cases'] for v in r),
                    pairs=sum(v['pairs'] for v in r),wins=sum(v['wins'] for v in r),
                    within_auc=sum(v['wins'] for v in r)/sum(v['pairs'] for v in r),
                    positive=sum(v['within_auc']>.5 for v in r)))
    table(root/'within_streams.csv',rows)
    table(root/'within_summary.csv',summary)
    save(root/'within_audit.json',dict(script=digest(Path(__file__)),controls=digest(root/'control_audit.json'),
                                 outputs={p.name:digest(p) for p in root.glob('within*.csv')}))
if __name__=='__main__':
    if not __debug__ or not sys.argv[1].isidentifier():raise ValueError()
    run(HERE/sys.argv[1])
