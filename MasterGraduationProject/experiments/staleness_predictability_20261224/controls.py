"""Post-hoc controls for shared schedule, and overlap between the two signals."""
from .evaluate import auc,summarize
from .features import *
import sys

def matched(x,y,strata):
    # Compare only a positive and a negative hit in the same time stratum.
    order=np.argsort(strata)
    blocks=np.split(order,np.flatnonzero(np.diff(strata[order]))+1)
    score=pairs=cases=n=0
    for i in blocks:
        m=int(y[i].sum());w=m*(len(i)-m)
        if w==0:continue
        score+=w*auc(x[i],y[i]);pairs+=w;cases+=m;n+=1
    return dict(strata=n,comparable_cases=cases,pairs=pairs,within_auc=score/pairs if pairs else None)

def analyze(root):
    cfg=read(root/'locked.json');audit=read(root/'audit.json')
    assert digest(root/'locked.json')==audit['lock']
    assert all(digest(HERE/k)==v for k,v in cfg['sources'].items())
    assert digest(HERE/'evaluate.py')==audit['evaluation']
    assert all(digest(ROOT/k)==v for k,v in audit['inputs'].items())
    p,u,_=paths(VAL,'primary')
    start=ts(json.loads(p.open(encoding='utf8').readline())['timestamp'])
    clock=sorted(ts(v['timestamp'])-start for v in lines(u))
    measures=[];cells=[];within=[]
    for g,streams in STYLES.items():
        stack=[]
        for s in [*streams,'pooled']:
            if s=='pooled':
                d={k:np.concatenate([v[k] for v in stack]) for k in stack[0]}
            else:
                d=dataset(s,'primary',cfg['rates'])
                t=np.array([ts(q['timestamp'])-start for q in lines(paths(s,'primary')[0])])
                assert t[0]==0 and t[-1]<172800
                t=t[d['idx']]
                d['time']=t
                d['clock']=np.searchsorted(clock,t,'right')-np.searchsorted(clock,t-3600,'right')
                stack.append(d)
            y=d['y'];context=dict(group=g,sample=s)
            flags={k:d[k]>=cfg['cuts']['global_1h' if k=='clock' else k] for k in ['global_1h','clock','since_domain']}
            for k,h in flags.items():
                measures.append(summarize(dict(**context,feature=k),d[k],y,h))
                for width in (5,15,30):
                    for same_domain in [False,True]:
                        strata=d['time']//(60*width)
                        if same_domain:strata=strata*100+np.unique(d['domain'],return_inverse=True)[1]
                        within.append(dict(**context,feature=k,minutes=width,same_domain=same_domain,
                                           **matched(d[k],y,strata)))
            for k in ['clock','since_domain']:
                for i in (0,1):
                    for j in (0,1):
                        mask=(flags['global_1h']==i)&(flags[k]==j)
                        n=int(mask.sum());bad=int(y[mask].sum())
                        cells.append(dict(**context,second=k,global_high=i,second_high=j,
                                          hits=n,stale=bad,pct=100*bad/n if n else None))
    table(root/'clock.csv',measures)
    table(root/'cross.csv',cells)
    table(root/'matched.csv',within)
    save(root/'control_audit.json',dict(script=digest(Path(__file__)),audit=digest(root/'audit.json'),
                                      outputs={p.name:digest(p) for p in root.glob('*.csv')}))
if __name__=='__main__':
    if not __debug__ or not sys.argv[1].isidentifier():raise ValueError()
    analyze(HERE/sys.argv[1])
