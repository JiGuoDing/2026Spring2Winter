"""Rebuild causal signals and audit each new label against true version histories."""
from .run import *
from experiments.staleness_predictability_20261224 import train,rolling,within,evaluate as ev
from functools import lru_cache
import time
import numpy as np

def export(root):
    dest=root/'updates'
    dest.mkdir()
    for seed in SEEDS:
        folder=dest/str(seed);folder.mkdir()
        for s in STREAMS:
            new=f.read(locate(root,s,seed,'primary')[1])
            ref=f.lines(f.paths(s,'primary')[1])
            assert new==shuffle(ref,seed,s)
            # The replay bundle indexes the effective hour in two unused metadata
            # fields. For the public-format export use receipt hour as in v1_long.
            for v in new:
                sec=notice(v)
                v['eval_only'].update(hour_idx=sec//3600,day_idx=sec//86400)
            validate(ref,new)
            with (folder/(s+'_updates.jsonl')).open('x',encoding='utf8',newline='\n') as fp:
                for v in new:fp.write(json.dumps(v,ensure_ascii=False,separators=(',',':'))+'\n')
    print('Exported 60 schedules',flush=True)

def csvread(p):
    with p.open(encoding='utf-8-sig') as h:return list(f.csv.DictReader(h))

def extract(root,s,seed,c,cfg,clock):
    _,path,p=locate(root,s,seed,c)
    counts=f.read(p.with_suffix('.pass'))
    q,old,arch=f.paths(s,c);trace=p.with_suffix('.csv.gz')
    u=root/'updates'/str(seed)/(s+'_updates.jsonl') if seed else old
    raw=f.lines(old);updates=f.lines(u)
    validate(raw,updates)
    for a,b in zip(updates,f.read(path)):
        assert stable(a)==stable(b) and eff(a)==eff(b) and notice(a)==notice(b)
    if seed==0:
        f.verify(arch)
        with gzip.open(arch) as a,gzip.open(trace) as b:assert a.read()==b.read()
    f.verify(q);f.verify(old)
    fp={x:f.digest(x) for x in [q,u,trace]}
    verify0=f.verify
    def verify(x):
        if x in fp:assert f.digest(x)==fp[x]
        else:verify0(x)
    timestamps=[]
    read0=f.lines
    def grab(x):
        rows=read0(x)
        if x==q:timestamps.extend(secs(v['timestamp']) for v in rows)
        return rows
    with patch.object(f,'paths',return_value=(q,u,trace)),patch.object(f,'verify',verify),patch.object(f,'lines',grab):
        d=f.dataset(s,c,cfg['rates'])
    t=np.array(timestamps)
    assert len(t)==15000 and counts['unsafe_reuses']==d['y'].sum() and counts['safe']+counts['unsafe_reuses']==len(d['y'])
    def recent(events,t):
        return np.searchsorted(events,t,'right')-np.searchsorted(events,t-3600,'right')
    actual=recent(sorted(map(notice,updates)),t)
    scheduled=recent(clock,t)
    assert np.array_equal(d['global_1h'],actual[d['idx']])
    cut=cfg['cuts']['global_1h']
    h=actual>=cut;ref=scheduled>=cut
    d['time']=t[d['idx']]
    d['clock']=scheduled[d['idx']]
    d['previous_flag']=(d['doc_6h']>0).astype(int)
    for k,m in cfg['models'].items():d[k]=train.predict(d,m)
    if c=='primary':
        for width in [5,15,30]:
            for k in ['age_min','exposure','since_domain']:
                d[f'rolling_{k}_{width}']=rolling.percentile(d['time'],d['domain'],d[k],width)[0]
    prefix=root/'features'/f'{seed}_{s}_{c}'
    with prefix.with_suffix('.npz').open('xb') as hfile:np.savez_compressed(hfile,**d)
    return dict(seed=seed,sample=s,condition=c,hits=len(d['idx']),stale=int(d['y'].sum()),late=int(d['late'].sum()),
        omitted=int(d['omitted'].sum()),sources=len(set(d['source'])),bad_sources=len(set(d['source'][d['y']==1])),
        requests_high=int(h.sum()),clock_high=int(ref.sum()),both_high=int(sum(h&ref)),
        trace=fp[trace],updates=f.digest(path),export=fp[u],requests=fp[q],features=f.digest(prefix.with_suffix('.npz')))

def main(root):
    design=f.read(root/'design.json')
    assert design['script']==f.digest(HERE/'run.py') and design['lock']==f.digest(BASE/'locked.json')
    cfg=f.read(BASE/'locked.json')
    assert all(f.digest(f.HERE/k)==v for k,v in cfg['sources'].items())
    assert f.digest(f.HERE/'evaluate.py')==f.read(BASE/'audit.json')['evaluation']
    assert f.digest(f.HERE/'rolling.py')==f.read(BASE/'rolling_audit.json')['script']
    assert f.digest(f.HERE/'within.py')==f.read(BASE/'within_audit.json')['script']
    if not (root/'updates').exists():export(root)
    (root/'features').mkdir(exist_ok=True)
    clock=sorted(map(notice,f.lines(f.paths(f.VAL,'primary')[1])))
    tasks=[(seed,s,'primary') for seed in [0,*SEEDS] for s in STREAMS]
    tasks.extend((SEEDS[0],s,c) for c in ['heavy','uncapped'] for s in STREAMS)
    for i,(seed,s,c) in enumerate(tasks):
        _,_,p=locate(root,s,seed,c)
        start=time.monotonic()
        while not p.with_suffix('.pass').exists():
            assert not p.with_suffix('.failure').exists() and time.monotonic()-start<600
            time.sleep(2)
        out=root/'features'/f'{seed}_{s}_{c}.json'
        if not out.exists():
            stats=extract(root,s,seed,c,cfg,clock)
            f.save(out,stats)
        if i%6==5:print('verified',i+1,flush=True)
if __name__=='__main__':
    assert __debug__ and sys.argv[1].isidentifier()
    main(HERE/sys.argv[1])
