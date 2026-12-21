"""Second pass over raw traces and paired intervals, with no simulator execution."""
from pathlib import Path
import argparse,csv,gzip,math
from collections import Counter
import numpy as np
from .review_combined import (EXP,REPORT,ENV,BUDGETS,TEST_STREAMS,LRU,COMBINED,FULL,FIXED,SHARED,
    SELECTIVE,NEW,PRIORITY,METHODS,ag,rv,verify_files,read,manifest,sources,pairs,digest,jobs,stem)

def verify(dest,out):
    assert __debug__
    verify_files(dest,out)
    stats=out/'stats'
    assert manifest(stats)==(stats/'SHA256SUMS').read_text(encoding='utf8')
    meta=read(stats/'audit.json')
    assert meta['status']=='PASS' and meta['sources']==sources()
    assert meta['batch']==digest(dest/'SHA256SUMS')
    expected={stem(j)+ext for j in jobs() for ext in
              (['.json','.tools.gz','.csv.gz']+(['.evictions.gz'] if j[-1] in (*NEW,PRIORITY) else []))}
    assert expected=={f.name for f in (dest/'runs').iterdir()}
    index={(r['env'],r['case'],r['method'],r['stream']):r for r in ag.table(stats/'metrics.csv')}
    assert len(index)==288
    times={}
    totals=Counter()
    for e in ENV:
        for b in BUDGETS:
            for m in METHODS:
                parts=[]
                for s in TEST_STREAMS:
                    key=stem((s,e,b,m))
                    with gzip.open(dest/'runs'/(key+'.csv.gz'),'rt',encoding='utf8') as f:
                        raw=csv.reader(f)
                        fields=next(raw)
                        assert fields[:10]==['req_id','kind','source','unsafe','stale','accurate','fg_ms','plan','rag','act']
                        values=np.array([(float(x[6]),int(x[1]!='miss')-int(x[3]),int(x[3]),int(x[9]),int(x[8]))
                                         for x in raw])
                    assert values.shape==(15000,5)
                    with np.load(out/s/(key+'.npz'),allow_pickle=False) as z:
                        assert np.array_equal(values[:,0],z['times'])
                        ix=[rv.FIELDS.index(k) for k in ('ms','safe','unsafe','sql','rag')]
                        assert np.allclose(values.reshape(300,50,5).sum(axis=1),z['blocks'][:,ix],rtol=0,atol=1e-6)
                    parts.append(values)
                times[e,b,m]=np.stack(parts).reshape(3,30,500,5).sum(axis=2)
                for s,a in zip((*TEST_STREAMS,'all'),[*parts,np.vstack(parts)]):
                    r=index[e,b,m,s]
                    assert len(a)==int(r['n'])
                    assert abs(math.fsum(a[:,0])/len(a)-float(r['mean_ms']))<1e-6
                    for quantile in (95,99):
                        assert np.sort(a[:,0])[round(quantile/100*(len(a)-1))]==float(r[f'p{quantile}_ms'])
                    for col,k in enumerate(('safe','unsafe','sql','rag'),1):
                        assert a[:,col].sum()==int(r[k])
                    assert int(r['known_stale'])==0
                    if s=='all':
                        totals.update({k:int(r[k]) for k in ['n','sql','rag','known_stale','semantic_mismatch']})
            print('raw',e,flush=True)
    assert totals['n']==3240000
    intervals=ag.table(stats/'intervals.csv')
    assert len(intervals)==len(list(pairs()))*3*17
    ix={(x['target'],x['reference'],x['length'],x['metric']):x for x in intervals}
    assert len(ix)==len(intervals)
    contrasts=ag.table(stats/'contrasts.csv')
    assert len(contrasts)==len(list(pairs()))*4
    for r in contrasts:
        left,right=[index[(*r[k].split('__'),r['stream'])] for k in ['target','reference']]
        for field in ('safe','unsafe','mean_ms','p95_ms','plan','rag','resp','sql'):
            assert abs(float(r[field])-float(left[field])+float(right[field]))<1e-6
        assert abs(100*(1-float(left['mean_ms'])/float(right['mean_ms']))-float(r['reduction_pct']))<1e-8
    # Resample the raw paired deltas directly instead of the original matrix of block weights.
    rng=np.random.default_rng(42)
    draws=rng.integers(30,size=(3,10000,30))
    checked=0
    for kind,k,b in pairs():
        if kind!='combined':
            continue
        delta=times[k]-times[b]
        totals_by_draw=sum(delta[j][draws[j]].sum(axis=1) for j in range(3))
        result=np.percentile(totals_by_draw/[45000,450,450,450,450],[2.5,97.5],axis=0)
        for j,name in enumerate(['ms','safe','unsafe','sql','rag']):
            r=ix[stem(k),stem(b),'500',name]
            assert np.allclose(result[:,j],[float(r['lo']),float(r['hi'])],rtol=0,atol=1e-7)
            checked+=1
    assert checked==330
    if (out/'SHA256SUMS').exists():
        assert manifest(out)==(out/'SHA256SUMS').read_text(encoding='utf8')
    print('PASS',dict(totals),'intervals',checked,'pooled',len(times),'contrasts',len(contrasts),flush=True)
    return dict(**totals,intervals=checked,pooled=len(times),contrasts=len(contrasts))

if __name__=='__main__':
    ap=argparse.ArgumentParser()
    ap.add_argument('--batch',type=Path,default=EXP)
    ap.add_argument('--out',type=Path,default=REPORT)
    opt=ap.parse_args()
    verify(opt.batch,opt.out)
