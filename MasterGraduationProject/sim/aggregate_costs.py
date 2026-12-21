"""Read-only inputs, separate new analysis directory. Aggregate by request, resample within streams."""
from collections import Counter
from pathlib import Path
import csv,gzip,json,statistics,sys
import numpy as np

from .review_costs import FIELDS,POOLS
from .formal_costs import (BASE,FULL,PRIORITY,ENV,TEST_STREAMS,ROOT,SET,BUDGETS,guard,
                           read,digest,manifest,seal,jobs,stem,write_rows,write_json,now)
from .audit_adaptive_gdsf import COVER,FIXED
from . import review_costs

def table(p):
    with p.open(encoding='utf-8-sig',newline='') as f:
        return list(csv.DictReader(f))

def check(dest,review):
    assert __debug__ and manifest(dest)==(dest/'SHA256SUMS').read_text(encoding='utf8')
    p=read(dest/'protocol.json')
    assert all(p[k]==v for k,v in guard().items())
    assert p['jobs']==list(map(list,jobs())) and p['validation']==SET
    assert len(jobs())==len(set(jobs()))==207 and read(dest/'complete.json')['requests']==3105000
    for job,row in zip(jobs(),table(dest/'summary.csv'),strict=True):
        assert row=={k:str(v) for k,v in read(dest/'runs'/(stem(job)+'.json'))['row'].items()}
    for j in p['repeats']:
        for ext in (['csv.gz','tools.gz']+(['evictions.gz'] if j[-1]==PRIORITY else [])):
            f=stem(j)+'.'+ext
            assert gzip.decompress((dest/'repeat'/f).read_bytes())==gzip.decompress((dest/'runs'/f).read_bytes())
    for s in TEST_STREAMS:
        folder=review/s
        assert manifest(folder)==(folder/'SHA256SUMS').read_text(encoding='utf8')
        c=read(folder/'checked.json')
        assert c['fields']==FIELDS and c['review']==digest(Path(review_costs.__file__))
        assert c['sources']=={f.name:digest(f) for f in (dest/'runs').glob(s+'__*')}

def aggregate(dest,review):
    bad={x['job']:int(x['mismatch']) for s in TEST_STREAMS for x in table(review/s/'audit.csv')}
    assert len(bad)==len(jobs())
    sums,space,blocks=[],[],{}
    for env,case,m in [j[1:] for j in jobs() if j[0]==TEST_STREAMS[0]]:
        sources=[]
        for s in TEST_STREAMS:
            key=stem((s,env,case,m))
            meta=read(dest/'runs'/(key+'.json'))
            with np.load(review/s/(key+'.npz'),allow_pickle=False) as z:
                a,t=z['blocks'],z['times']
            sources.append((s,a,t,meta,bad[key]))
        blocks[env,case,m]=np.stack([x[1] for x in sources])
        for parts in [[x] for x in sources]+[sources]:
            idx=dict(env=env,case=case,method=m,stream='all' if len(parts)>1 else parts[0][0])
            t=np.sort(np.concatenate([x[2] for x in parts]))
            n=len(t)
            vals=np.stack([x[1] for x in parts]).sum(axis=(0,1))
            row=dict(**idx,n=n)
            for k,x in zip(FIELDS,vals):
                if k=='ms':
                    row['mean_ms']=x/n
                elif k.endswith('_ms'):
                    row[k]=x/n
                else:
                    assert x==round(x)
                    row[k]=int(x)
            assert abs(row['mean_ms']-t.mean())<1e-6
            hits=row['safe']+row['unsafe']
            assert hits+row['resp']==n and hits==row['exact']+row['semantic']
            mismatches=sum(x[-1] for x in parts)
            row.update(p95_ms=t[round(.95*(n-1))],p99_ms=t[round(.99*(n-1))],
                       safe_per100=100*row['safe']/n,unsafe_per100=100*row['unsafe']/n,
                       unsafe_pct_hits=100*row['unsafe']/hits,accuracy_pct=100*row['correct']/n,
                       original_pass_pct=100*row['original_pass']/n,profile_pass_pct=100*row['profile_pass']/n,
                       semantic_mismatch=mismatches,both_stale_and_mismatch=mismatches+row['stale']-row['unsafe'],
                       known_stale=0,tools=row['sql']+row['rag'],llms=row['plan']+row['resp'])
            assert 0<=row['both_stale_and_mismatch']<=min(mismatches,row['stale'])
            row.update(mgmt_ms=None,capacity=None)
            if case!='gate':
                a=[x[3]['simulator'] for x in parts]
                diag=[x[3]['diagnostics'] for x in parts]
                mean=statistics.fmean
                cap=BUDGETS[case]['budget_bytes']
                row.update(mgmt_ms=sum(i['scheduler_mgmt']['mgmt_overhead_ms_total'] for i in a)/n,capacity=cap)
                res={k:mean(d['residency'][k] for d in diag) for k in [*POOLS,'used','expired','suspended']}
                res.update(non_expired_bytes=res['used']-res['expired']-res['suspended'],
                           expired_pct_budget=100*res['expired']/cap,
                           expired_pct_answers=100*res['expired']/res['resp'])
                space.append(dict(**idx,capacity=cap,**res,peak=max(i['peak_total_bytes'] for i in a),
                    **{'peak_'+k:max(i['peak_pool_bytes'][k] for i in a) for k in POOLS},
                    **{'end_'+k:mean(i['final_pool_bytes'][k] for i in a) for k in POOLS},
                    end_shared_saved=mean(d['end_dedup']['shared_savings'] for d in diag),
                    age_evictions=sum(x['age_victims'] for x in diag),
                    evictions=sum(x['scheduler_mgmt']['committed_eviction_steps'] for x in a)))
            sums.append(row)
    return sums,space,blocks

def comparisons(keys):
    for e,b,m in keys:
        if b=='gate':
            if m!='adaptive':
                yield 'reuse',(e,b,'adaptive'),(e,b,m)
            if m in ['adaptive_60_cap','adaptive_120_cap']:
                yield 'matched_validation_cap',(e,b,m),(e,b,'fixed'+m.split('_')[1])
        else:
            if m not in [FULL,PRIORITY]:
                yield 'retention',(e,b,FULL),(e,b,m)
            if m==PRIORITY:
                yield 'candidate',(e,b,m),(e,b,FULL)
            if b!='main':
                yield 'capacity',(e,b,m),(e,'main',m)
        if e=='heavy':
            yield 'environment',(e,b,m),('normal',b,m)

def weights(length):
    k=15000//length
    rng=np.random.default_rng(42)
    out=np.zeros((10000,3*k))
    for q in range(3):
        for a in range(0,10000,500):
            ix=rng.integers(k,size=(500,k))
            ix+=np.arange(500)[:,None]*k
            out[a:a+500,q*k:(q+1)*k]=np.bincount(ix.ravel(),minlength=500*k).reshape(500,k)
    assert np.all(out.sum(axis=1)==3*k)
    return out

def ci(blocks,pairs):
    # Same draw indices for all methods. Latency is target minus reference in ms.
    keep=['ms','safe','unsafe','stale','correct','original_pass','profile_pass','sql','rag',
          'resp','long_sql','sql_service_ms','rag_service_ms','plan_ms','act_ms','rag_ms','resp_ms']
    ix=[FIELDS.index(k) for k in keep]
    scale=np.array([1 if k=='ms' or k.endswith('_ms') else 100 for k in keep])/45000
    for L in (500,50,1500):
        w=weights(L)
        totals={k:np.ascontiguousarray(x.reshape(3,15000//L,L//50,-1).sum(axis=2)
                  .reshape(-1,len(FIELDS))[:,ix]) for k,x in blocks.items()}
        for kind,a,b in pairs:
            delta=totals[a]-totals[b]
            point=delta.sum(axis=0)*scale
            lo,hi=np.quantile((w@delta)*scale,[.025,.975],axis=0)
            for j,k in enumerate(keep):
                yield dict(kind=kind,target=stem(a),reference=stem(b),length=L,
                           metric=k,unit='ms/request' if scale[j]<.0001 else 'per100',
                           delta=point[j],lo=lo[j],hi=hi[j])
        del w
        print('intervals',L,now(),flush=True)

def differences(sums,pairs):
    lookup={(r['env'],r['case'],r['method'],r['stream']):r for r in sums}
    for kind,a,b in pairs:
        for s in ('all',*TEST_STREAMS):
            x,y=lookup[(*a,s)],lookup[(*b,s)]
            d={k:x[k]-y[k] for k in x if k not in ['env','method','case','stream','n'] and x[k] is not None}
            d['reduction_pct']=-100*d['mean_ms']/y['mean_ms']
            d['mgmt_ms']=d.get('mgmt_ms')
            d['capacity']=d.get('capacity')
            assert abs(sum(d[k] for k in ['plan_ms','rag_ms','act_ms','resp_ms','direct_ms'])-d['mean_ms'])<1e-5
            yield dict(kind=kind,target=stem(a),reference=stem(b),stream=s,**d)

def historical(sums):
    old=ROOT/'sim/results'
    entries=table(old/'v5_safe_reuse/test.csv')
    for tag,name in [('prior_150','adaptive'),('v5_lightweight_feedback',BASE),('fixed60','fixed60'),
                     ('fixed120','fixed120'),('adaptive_60_cap','adaptive_60_cap'),('adaptive_120_cap','adaptive_120_cap')]:
        for s in [*TEST_STREAMS,'all']:
            t=[r for r in entries if r['strategy']==name and s in ['all',r['stream']]]
            n=sum(int(r['n_requests']) for r in t)
            assert n==(45000 if s=='all' else 15000)
            vals=dict(safe=sum(int(r['safe']) for r in t),unsafe=sum(int(r['unsafe_reuses']) for r in t),
                      mean_ms=statistics.fmean(float(r['fg_mean_ms_exact']) for r in t))
            row=next(x for x in sums if x['stream']==s and x['method']==tag and x['env']=='normal')
            yield dict(method=tag,stream=s,**{'old_'+k:v for k,v in vals.items()},
                       **{'new_'+k:row[k] for k in vals},**{'delta_'+k:row[k]-v for k,v in vals.items()})

def main(dest,review,out):
    check(dest,review)
    out.mkdir(parents=True,exist_ok=False)
    sums,space,blocks=aggregate(dest,review)
    pairs=list(comparisons(blocks))
    write_rows(out/'metrics.csv',sums)
    write_rows(out/'capacity.csv',space)
    write_rows(out/'contrasts.csv',list(differences(sums,pairs)))
    write_rows(out/'historical.csv',list(historical(sums)))
    print('METRICS',len(blocks),len(pairs),now(),flush=True)
    write_rows(out/'intervals.csv',list(ci(blocks,pairs)))
    check(dest,review)
    combined=[r for r in sums if r['stream']=='all']
    write_json(out/'audit.json',dict(status='PASS',end=now(),runner=digest(Path(__file__)),
        inputs={str(p.name):digest(p/'SHA256SUMS') for p in [dest,*[review/s for s in TEST_STREAMS]]},
        repeats=6,configurations=len(blocks),runs=len(jobs()),pairs=len(pairs),
        totals={k:sum(x[k] for x in combined) for k in ['n','tools','sql','rag','long_sql','fallback','known_stale']},
        protected=guard()['protected']))
    seal(out)
    print('PASS',now())

if __name__=='__main__':
    main(*map(Path,sys.argv[1:]))
