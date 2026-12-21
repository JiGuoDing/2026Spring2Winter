"""Reconstruct decisions, clocks, costs and charges using raw streams and per-request logs."""
from bisect import bisect_right
from collections import Counter,defaultdict
import csv,gzip,hashlib,json,math,statistics,sys
from pathlib import Path
import numpy as np

from .formal_costs import (TEST_STREAMS,PROFILE,SET,BUDGETS,DAILY,V12_DIR,LEGACY,MODE,
    PRIORITY,GATES,jobs,guard,now,stem,manifest,seal,write_rows,write_json,read,digest,service)
from .audit_safe_reuse import check_trace,inputs,timestamp
from .run_adaptive_gdsf import EVENT_COLUMNS,CALLS
from .contracts import parse_iso_ts

FIELDS=['ms','safe','unsafe','stale','correct','original_pass','profile_pass','exact','semantic',
        'plan','rag','sql','resp','long_sql','fallback','plan_ms','rag_ms','act_ms','resp_ms',
        'direct_ms','llm_wait_ms','act_wait_ms','rag_wait_ms','sql_service_ms','rag_service_ms']
POOLS=['resp','plan','act','rag']
def lines(p):
    with gzip.open(p,'rt',encoding='utf8') as f:
        yield from map(json.loads,f)

def loads(p):
    return map(json.loads,p.read_bytes().splitlines())

def potential(stream,data):
    profile=read(PROFILE/'profile.json')
    ids={q['query_text']:q['task_id'] for q in loads(V12_DIR/'paraphrases_2400.jsonl')}
    rag=defaultdict(list)
    for k in profile['rag'].values():
        rag[k['domain'],k['permission']].extend(k['samples'])
    slots={}
    for i,q in data.items():
        for kind in ('sql','rag'):
            if ('act' if kind=='sql' else 'rag') not in q['obj_types']:
                continue
            token=f"42|{stream}|{i}|{kind}".encode()
            pick=int(hashlib.blake2b(token,digest_size=8).hexdigest(),16)
            if kind=='rag':
                values=rag[q['domain'],q['permission']]
                slots['common',i,kind]=(values[pick%len(values)],'domain_permission')
            else:
                for e,pool in profile['sql'].items():
                    row=pool[ids[q['query_text']]]
                    values=row['samples']
                    slots[e,i,kind]=(values[pick%len(values)],row['source'])
    return slots

def check_capacity(case,method,r,diag,path,data,updates):
    b=BUDGETS[case]
    cap=b['budget_bytes']
    assert r['budget_bytes']==cap and sum(b['fixed_pool_quotas_bytes'].values())==cap
    assert 0<=r['final_total_bytes']==sum(r['final_pool_bytes'].values())<=r['peak_total_bytes']<=cap
    assert diag['end_dedup']['end_bytes']==r['final_pool_bytes']
    resident=diag['residency']
    assert abs(sum(resident[k] for k in POOLS)-resident['used'])<1e-5
    assert 0<=resident['expired']+resident['suspended']<=resident['resp']+1e-6
    for k in POOLS:
        assert 0<=resident[k]<=r['peak_pool_bytes'][k]+1e-6
        if method.startswith('fixed_'):
            assert r['peak_pool_bytes'][k]<=b['fixed_pool_quotas_bytes'][k]
    n=0
    if method==PRIORITY:
        seen=set()
        for t,i,d,count,size,pool in lines(path.with_suffix('.evictions.gz')):
            q=data[i]
            assert q['domain']==d and size>0 and pool in POOLS and i not in seen
            seen.add(i)
            assert count==bisect_right(updates[d],t)
            age=t-parse_iso_ts(q['timestamp'])
            assert (age*dict(DAILY)[d]/86400+count-q['notices'])/2>2-1e-10
            n+=1
        assert n==r['gdsf_checks']['age_evicted']
    assert n==diag['age_victims']

def inspect(path,job,data,version,emb,slots,updates):
    s,e,case,m=job
    meta=read(path.with_suffix('.json'))
    assert tuple(meta['job'])==job
    v,r,d=meta['row'],meta['simulator'],meta['diagnostics']
    p=meta['gate'] or {}
    expected=GATES[m if case=='gate' else 'adaptive']
    assert meta['gate']==(json.loads(json.dumps(vars(expected))) if expected else None)
    trace=path.with_suffix('.csv.gz')
    with gzip.open(trace,'rt',encoding='utf8') as f:
        rows=list(csv.DictReader(f))
    assert [x['req_id'] for x in rows]==list(data) and len(rows)==15000
    index={k:j for j,k in enumerate(data)}
    times=[float(x['fg_ms']) for x in rows]
    kinds=Counter(x['kind'] for x in rows)
    good=sum(int(x['accurate']) for x in rows)
    sem=sum(x['kind']=='semantic' and x['unsafe']=='0' for x in rows)
    assert r['known_stale_hit_rate_pct']==0 and all(math.isfinite(x) and x>=0 for x in times)
    raw=dict(n_requests=15000,good_requests=good,known_stale_hits=0,unsafe_reuses=v['unsafe_reuses'],
             silent_stale_hits=v['stale'],resp_exact_hits=kinds['exact'],resp_sem_hits=kinds['semantic'],
             resp_sem_tp=sem,resp_sem_fp=kinds['semantic']-sem)
    if case=='gate':
        assert r['raw_counts']==raw and meta['config']['c1_mode']==LEGACY.get(m,MODE)
    else:
        check_capacity(case,m,r,d,path,data,updates)
    check=dict(**raw,subject=p.get('subject',False),c1_mode=LEGACY.get(m,MODE),
               budget=p.get('budget'),ttl_minutes=p.get('ttl_minutes'),safe=v['safe'],
               accuracy_pct_exact=good/150,fg_mean_ms_exact=v['mean_ms'],fg_p95_ms_exact=v['p95_ms'])
    hits,groups,mismatch=check_trace(trace,check,data,version,dict(DAILY),emb)
    assert good==v['correct'] and round(statistics.fmean(times),2)==r['fg_mean_ms']
    for x in rows:
        if x['source']:
            origin=x['source']
            assert data[origin]['ts']+times[index[origin]]/1000<=data[x['req_id']]['ts']+1e-6
    t=np.asarray(times)
    marks=np.asarray([[float(x[k]) for k in EVENT_COLUMNS] for x in rows])
    exact=np.array([x['kind']=='exact' for x in rows])
    semantic=np.array([x['kind']=='semantic' for x in rows])
    miss=~(exact|semantic)
    assert np.all(marks>=-1e-6) and np.all(marks[~miss]==0) and np.isin(marks[:,:3],[0,1]).all()
    assert np.allclose(marks[miss,5:].sum(axis=1),t[miss],atol=1e-5,rtol=0)
    counts=[int(z) for z in marks[:,:3].sum(axis=0)]+[int(miss.sum())]
    assert counts==[v[k] for k in ['plan','rag','sql','resp']]
    if case!='gate':
        assert r['calls']==dict(zip(CALLS,counts))
        if 'gdsf_checks' in r:
            assert r['gdsf_checks']['hits_resp']==15000-counts[-1]
    for possible,key in enumerate(['llm_queue_wait_mean_ms','act_queue_wait_mean_ms']):
        assert round(float(marks[:,possible+3].mean()),2)==r[key]
    svc=service(s,e).cost
    sql,rag,sw,rw,fallback=np.zeros((5,15000))
    keys=set()
    origins=Counter()
    for z in lines(path.with_suffix('.tools.gz')):
        i,k=z['req_id'],z['tool']
        idx=index[i]
        assert (i,k) not in keys and z['ms']>0 and z['wait_ms']>=0
        keys.add((i,k))
        assert slots['common' if k=='rag' else e,i,k]==(z['ms'],z['source'])
        origins[z['source']]+=1
        if k=='sql':
            sql[idx]=z['ms']
            sw[idx]=z['wait_ms']
            fallback[idx]='fallback' in z['source']
        else:
            rag[idx]=z['ms']
            rw[idx]=z['wait_ms']
    assert origins==Counter(d['source']) and int(fallback.sum())==sum(d['fallback_sql'].values())
    assert np.array_equal(sql>0,marks[:,2]) and np.array_equal(rag>0,marks[:,1])
    assert np.allclose(sw,marks[:,4],rtol=0,atol=1e-6) and abs((rw+sw).sum()-d['wait_ms'])<1e-5
    for name,values,wait,hit,extra,col in [
        ('act',sql,sw,svc.act_reuse_hit_ms,svc.act_stale_fallback_ms,7),
        ('rag',rag,rw,svc.rag_reuse_hit_ms,svc.rag_stale_fallback_ms,6)]:
        owned=np.array([name in q['obj_types'] for q in data.values()])
        expected_ms=np.where(values>0,values+wait+extra,np.where(owned&miss,hit,0))
        assert np.allclose(expected_ms,marks[:,col],atol=1e-5,rtol=0)
        assert abs(float(values.sum())-d['total_ms']['sql' if name=='act' else 'rag'])<1e-5
    assert int((sql>=5000).sum())==v['long_sql']==d['long_sql']
    correct=np.asarray([int(x['accurate']) for x in rows])
    ok=correct.astype(bool)&(hits[:,1]==0)
    pass1=ok&(t<=SET['original_slo'])
    pass2=ok&(t<=SET['profile_slo'][e])
    assert pass1.sum()==v['original_pass'] and pass2.sum()==v['profile_pass']
    a=np.column_stack((t,hits,[int(x['stale']) for x in rows],correct,pass1,pass2,exact,semantic,
                       marks[:,:3],miss,sql>=5000,fallback,marks[:,5:],t*~miss,
                       marks[:,3:5],rw,sql,rag))
    assert a.shape==(15000,len(FIELDS))
    assert abs(a[:,15:20].sum()-t.sum())<1e-4
    return a,mismatch,groups

def load_stream(s):
    data,version=inputs(s,0)
    with np.load(V12_DIR/'query_embeddings_v1.npz',allow_pickle=False) as z:
        emb=dict(zip(z['query_texts'].tolist(),z['embeddings'].astype(np.float32)))
    updates=defaultdict(list)
    for u in loads(V12_DIR/f'updates/{s}_updates.jsonl'):
        updates[u['domain']].append(parse_iso_ts(u['timestamp']))
    for t in updates.values():
        t.sort()
    return data,version,emb,potential(s,data),updates

def stream_review(dest,out,s):
    assert __debug__ and s in TEST_STREAMS
    protocol=read(dest/'protocol.json')
    assert protocol['jobs']==list(map(list,jobs()))
    assert all(protocol[k]==v for k,v in guard().items())
    folder=out/s
    folder.mkdir(parents=True,exist_ok=False)
    views=load_stream(s)
    report=[]
    strata=[]
    for job in jobs():
        if job[0]!=s:
            continue
        f=dest/'runs'/stem(job)
        a,bad,groups=inspect(f,job,*views)
        with (folder/(stem(job)+'.npz')).open('xb') as fp:
            np.savez_compressed(fp,blocks=a.reshape(300,50,-1).sum(axis=1),times=a[:,0])
        report.append(dict(job=stem(job),mismatch=bad,**dict(zip(FIELDS,a.sum(axis=0)))))
        for (kind,key),g in groups.items():
            strata.append(dict(job=stem(job),kind=kind,key=key,n=g['requests'],safe=g['safe'],unsafe=g['unsafe'],stale=g['stale']))
        if len(report)%20==0:
            print(now(),s,len(report),flush=True)
    write_rows(folder/'audit.csv',report)
    write_rows(folder/'strata.csv',strata)
    write_json(folder/'checked.json',dict(time=now(),review=digest(Path(__file__)),fields=FIELDS,
               sources={f.name:digest(f) for f in sorted((dest/'runs').glob(s+'__*'))}))
    seal(folder)
    print(now(),s,'PASS',len(report),flush=True)

if __name__=='__main__':
    stream_review(Path(sys.argv[1]),Path(sys.argv[2]),sys.argv[3])
