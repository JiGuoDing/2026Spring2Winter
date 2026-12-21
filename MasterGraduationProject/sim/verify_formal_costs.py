"""Read-only verification of formal artifacts, with independent paired bootstrap checks."""
from pathlib import Path
import sys
import numpy as np
from . import aggregate_costs,attribute_costs
from .formal_costs import (read,digest,manifest,TEST_STREAMS,PROFILE,BASE,FULL,PRIORITY,ENV,stem)
from .review_costs import FIELDS
from .audit_adaptive_gdsf import COVER,FIXED
from .aggregate_costs import check,table

def verify(dest,review):
    assert __debug__
    check(dest,review)
    stats=review/'stats'
    work=review/'work'
    for folder,code in [(stats,aggregate_costs),(work,attribute_costs)]:
        assert manifest(folder)==(folder/'SHA256SUMS').read_text(encoding='utf8')
        record=read(folder/'audit.json')
        assert record['status']=='PASS' and record['runner']==digest(Path(code.__file__))
    assert record['batch']==digest(dest/'SHA256SUMS') and record['metrics']==digest(stats/'SHA256SUMS')
    metrics={(x['env'],x['case'],x['method'],x['stream']):x for x in table(stats/'metrics.csv')}
    assert len(metrics)==276
    allrows={(e,b,m):x for (e,b,m,s),x in metrics.items() if s=='all'}
    for key,row in allrows.items():
        parts=[metrics[(*key,s)] for s in TEST_STREAMS]
        for k in ('safe','unsafe','correct','sql','rag','resp','plan','long_sql','stale','fallback'):
            assert int(row[k])==sum(int(x[k]) for x in parts)
        for k in ('mean_ms','plan_ms','rag_ms','act_ms','resp_ms','direct_ms'):
            assert abs(float(row[k])-sum(float(x[k]) for x in parts)/3)<1e-6
        times=[]
        for s in TEST_STREAMS:
            with np.load(review/s/(stem((s,*key))+'.npz')) as f:
                times.extend(f['times'])
        assert sorted(times)[round(.95*(len(times)-1))]==float(row['p95_ms'])
    for t in table(work/'transitions.csv'):
        e,b,s=t['env'],t['case'],t['stream']
        a=metrics[e,b,t['target'],s]
        r=metrics[e,b,t['reference'],s]
        categories=['both_hit','both_miss','target_only_hit','reference_only_hit']
        assert sum(int(t[c]) for c in categories)==int(a['n'])
        for k in ['sql','rag','long_sql','plan','unsafe']:
            assert sum(int(t[c+'_'+k]) for c in categories)==int(a[k])-int(r[k])
        for k in ['safe','unsafe','correct','stale']:
            assert int(t[k+'_new'])-int(t[k+'_lost'])==int(a[k])-int(r[k])
        assert abs(sum(float(t[c+'_latency']) for c in categories)/int(a['n'])
                   -float(a['mean_ms'])+float(r['mean_ms']))<1e-6
    intervals=table(stats/'intervals.csv')
    assert len(intervals)==124*17*3
    fields=['ms','safe','unsafe','sql','rag']
    idx=[FIELDS.index(k) for k in fields]
    checked=0
    for env in ENV:
        for b,a,r in [('gate','adaptive',BASE),('main',FULL,COVER),('main',FULL,FIXED),('main',PRIORITY,FULL)]:
            rng=np.random.default_rng(42)
            draws=np.zeros((10000,len(fields)))
            for s in TEST_STREAMS:
                def blocks(m):
                    with np.load(review/s/(stem((s,env,b,m))+'.npz')) as f:
                        return f['blocks'][:,idx].reshape(30,10,-1).sum(axis=1)
                x=blocks(a)-blocks(r)
                for i in range(0,10000,500):
                    draws[i:i+500]+=x[rng.integers(30,size=(500,30))].sum(axis=1)
            q=np.percentile(draws/[45000,450,450,450,450],[2.5,97.5],axis=0)
            rows={t['metric']:t for t in intervals if t['length']=='500' and
                  t['target']==stem((env,b,a)) and t['reference']==stem((env,b,r))}
            for j,k in enumerate(fields):
                assert np.allclose(q[:,j],[float(rows[k]['lo']),float(rows[k]['hi'])],atol=1e-7,rtol=0)
                checked+=1
    if (review/'SHA256SUMS').exists():
        assert manifest(review)==(review/'SHA256SUMS').read_text(encoding='utf8')
    print('PASS',len(allrows),'pooled groups',checked,'intervals independently recomputed')

if __name__=='__main__':
    verify(*map(Path,sys.argv[1:]))
