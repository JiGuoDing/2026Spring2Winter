"""Independent check of changed-version labels, time counts, cutoffs and AUC."""
from .summary import *
from bisect import bisect_right

def independent_auc(x,y):
    pos,neg=np.sort(x[y]),np.sort(x[~y])
    return (np.searchsorted(neg,pos,'left')+np.searchsorted(neg,pos,'right')).sum()/(2*len(pos)*len(neg))

def check(root,s,c,seed,q,cfg):
    _,path,p=locate(root,s,seed,c)
    events=f.read(path)
    changed=defaultdict(list);domain=defaultdict(list);idx=defaultdict(list)
    for e in events:
        changed[e['doc_id']].append(eff(e))
        domain[e['domain']].append(notice(e))
        idx[e['doc_id']].append(notice(e))
    with gzip.open(p.with_suffix('.csv.gz'),'rt',encoding='utf8') as h:
        log=[x for x in f.csv.DictReader(h) if x['kind']!='miss']
    now=[];start=[];target=[];prev=[];nd=[];freq=[]
    for row in log:
        t,d,_a,_b=q[row['req_id']]
        old,g,gold,seen=q[row['source']]
        assert g==d and old<=t
        y=any(old<u<=t for doc in gold for u in changed[doc])
        assert y==int(row['stale'])==int(row['unsafe'])
        target.append(y);now.append(t);start.append(old)
        prev.append(int(any(old-21600<u<=old for doc in seen for u in idx[doc])))
        nd.append(bisect_right(domain[d],t)-bisect_right(domain[d],old));freq.append(cfg['rates'][d])
    now=np.array(now);age=now-np.array(start);nd=np.array(nd)
    y=np.array(target,dtype=bool)
    global_count=sum(((now>=notice(v))&(now<notice(v)+3600)).astype(int) for v in events)
    x=dict(global_1h=global_count,age_min=age/60,exposure=(age*np.asarray(freq)/86400+nd)/2,
           previous_flag=np.array(prev),since_domain=nd)
    panel=root/'panels'/f'{c}_{seed}'/'streams.csv'
    ref={v['feature']:v for v in csvread(panel) if v['sample']==s}
    with np.load(root/'features'/f'{seed}_{s}_{c}.npz') as z:
        assert np.array_equal(y,z['y'])
        for k,v in x.items():
            assert np.array_equal(v,z[k])
            pick=v>=cfg['cuts'].get(k,1)
            assert int(ref[k]['high_n'])==pick.sum() and int(ref[k]['high_bad'])==y[pick].sum()
            assert int(ref[k]['low_n'])==(~pick).sum() and int(ref[k]['low_bad'])==y[~pick].sum()
            assert abs(float(ref[k]['auc'])-independent_auc(v,y))<1e-10
    return dict(seed=seed,condition=c,sample=s,hits=len(y),bad=int(y.sum()))

def verify(root):
    cfg=f.read(BASE/'locked.json')
    rows=[]
    for seed,c in [(i,'primary') for i in [0,*SEEDS]]+[(SEEDS[0],v) for v in ['heavy','uncapped']]:
        started=time.monotonic()
        while not (root/'panels'/f'{c}_{seed}'/'sensitivity.csv').exists():
            assert time.monotonic()-started<600
            time.sleep(3)
        for s in STREAMS:
            q=short[s] if s in short else None
            if q is None:
                q={}
                for v in f.lines(f.paths(s,c)[0]):
                    q[v['req_id']]=(secs(v['timestamp']),v['domain'],tuple(v['eval_only']['gold_doc_ids']),tuple(v['observed_doc_ids']))
                short[s]=q
            rows.append(check(root,s,c,seed,q,cfg))
        print('Audited',seed,c,flush=True)
    assert len(rows)==78
    f.table(root/'verified.csv',rows)
    print('Total hits checked',totals(rows,'hits'))

short={}
if __name__=='__main__':
    assert __debug__ and sys.argv[1].isidentifier()
    verify(HERE/sys.argv[1])
