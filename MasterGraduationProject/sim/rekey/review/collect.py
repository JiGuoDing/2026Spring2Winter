"""Separate evidence reader. Recompute response validity, billed draws, timing and occupancy."""
from ..base import *
from ..check import provenance
from sim import audit_safe_reuse as reference
from unittest.mock import patch
from functools import lru_cache
from bisect import bisect_right
import numpy as np
import time,math
D=OUT/'review'
PROTOCOL=read(OUT/'protocol.json')
JOBS=[tuple(j) for j in PROTOCOL['jobs']]
TARGET=old.COMBINED
AVOID='unified_gdsf_avoided'
LRU=old.LRU
F=old.FIXED
G='adaptive'
BASE=val.BASE
def file(job,legacy=False):
    s,e,c,m=job
    if legacy:
        return (old.OLD if c=='gate' else old.EXP)/'runs'/stem((s,e,'gate' if c=='gate' else 'main',m))
    return OUT/'runs'/stem(job)
def output(job,legacy=False):
    return D/'rows'/(('legacy__' if legacy else '')+stem(job))
@lru_cache(maxsize=1)
def evidence(s):
    with patch.object(reference,'V12_DIR',source(s)):
        data,version=reference.inputs(s,0)
    aliases={x['query_text']:x['task_id'] for x in lines(source(s)/'paraphrases_2400.jsonl')}
    cat={r['task_id']:r['gold_sql'] for r in lines(ROOT/'dataset/tasks/tasks.jsonl')}
    calls={}
    truth={}
    samples={}
    for e in ENV:
        svc=fc.Service(read(PROFILE/'profile.json'),e,s,aliases)
        for i,r in data.items():
            q=aliases[r['query_text']]
            assert q==r['eval_only']['task_id']
            truth[i]=(q,r['eval_only']['truth_value_hash'])
            samples[e,i,'rag']=svc.sample(r,'rag')
            if 'act' in r['obj_types']:
                calls[i]=(cat[q],r['permission'],r['snapshot']['index'])
                samples[e,i,'sql']=svc.sample(r,'sql')
    return data,version,calls,truth,samples
def read_one(job,legacy):
    s,e,c,m=job
    dest=output(job,legacy)
    if dest.with_suffix('.json').is_file():return
    data,version,calls,truth,samples=evidence(s)
    p=file(job,legacy)
    meta=read(p.with_suffix('.json'))
    sim=meta['simulator']
    gate=meta['gate'] or {}
    diag=meta['diagnostics']
    assert sim['known_stale_hit_rate_pct']==0
    a=readcsv(p.with_suffix('.csv.gz'))
    assert list(data)==[x['req_id'] for x in a] and len(a)==15000
    counters=Counter(dict(mismatch=0,both=0,stale=0,semantic=0,exact=0,tool_hits=0,cross_wording=0))
    if not legacy:
        with gzip.open(p.with_suffix('.events.gz'),'rt') as f:
            def replay(f):
                for event in map(json.loads,f):
                    if event[0]=='hit':
                        counters['cross_wording']+=data[event[2]]['query_text']!=data[event[3]]['query_text']
                    yield event
            visits,events=provenance(replay(f),calls,truth)
    bill={}
    with gzip.open(p.with_suffix('.tools.gz'),'rt') as f:
        for r in map(json.loads,f):
            i,k=r['req_id'],r['tool']
            assert (r['ms'],r['source'])==samples[e,i,k] and (i,k) not in bill
            bill[i,k]=r['ms']
    weights=dict(fc.DAILY)
    for x in a:
        i=x['req_id']
        r=data[i]
        hit=x['kind']!='miss'
        counters[x['kind']]+=1
        bad=stale=False
        if hit:
            src=data[x['source']]
            age=r['ts']-src['ts']
            assert 0<=age and r['ts']<src['invalid_at'] and r['snapshot']==src['snapshot']
            assert reference.PERMISSIONS[r['permission']]>=reference.PERMISSIONS[src['permission']]
            if gate.get('budget'):
                assert age*weights[r['domain']]/86400+(r['notices']-src['notices'])<=2*gate['budget']+1e-9
            if gate.get('ttl_minutes'):assert age<=60*gate['ttl_minutes']
            mismatch=truth[i][0]!=truth[x['source']][0]
            stale=any(version(d,r['ts'])!=v for d,v in src['versions'].items())
            bad=mismatch or stale
            counters['mismatch']+=mismatch
            counters['both']+=mismatch and stale
            counters['stale']+=stale
            assert x['act']==x['rag']==x['plan']=='0'
        assert int(x['unsafe'])==int(bad) and int(x['stale'])==int(stale)
        for col,tool in (('act','sql'),('rag','rag')):
            assert int(x[col])==int((i,tool) in bill)
        if not hit and i in calls:
            counters['tool_hits']+=x['act']=='0'
            if not legacy:assert visits[i]==('hit' if x['act']=='0' else 'miss')
    assert len(bill)==sum(int(r['act'])+int(r['rag']) for r in a)
    if not legacy:assert counters['tool_hits']==events['hit'] and events['miss']==diag['calls'].get('sql',0)
    values=np.array([[r['kind']=='miss',r['unsafe'],r['fg_ms'],r['act'],r['rag'],r['plan'],
         r['plan_ms'],r['rag_ms'],r['act_ms'],r['resp_ms'],r['llm_wait_ms'],r['act_wait_ms']] for r in a],dtype=float)
    assert np.allclose(values[values[:,0]==1,6:10].sum(1),values[values[:,0]==1,2],rtol=0,atol=1e-4)
    sums=values.sum(axis=0)
    stats=dict(stream=s,env=e,case=c,method=m,legacy=int(legacy),n=len(a),
        safe=int(len(a)-sums[0]-sums[1]),unsafe_reuses=int(sums[1]),mean_ms=float(values[:,2].mean()),
        p95_ms=float(np.sort(values[:,2])[round(.95*(len(a)-1))]),sql=int(sums[3]),rag=int(sums[4]),plan=int(sums[5]),resp=int(sums[0]),
        **counters)
    for k in ('n','safe','unsafe_reuses','stale','mean_ms','p95_ms','sql','rag','plan','resp'):
        assert abs(stats[k]-meta['row'][k])<1e-6,(job,k)
    for k,num in zip(['plan_ms','rag_ms','act_ms','resp_ms','llm_wait_ms','act_wait_ms'],sums[6:]):
        stats[k]=float(num/len(a))
    stats.update({k+'_service_ms':v/len(a) for k,v in diag['total_ms'].items()})
    if c!='gate':
        assert gate==fc.SET['shared']
        if m in old.NEW:
            checks=sim['gdsf_checks']
            assert checks['fixed_partition']==(m==F) and checks['shared_enabled']==(m!=old.SELECTIVE)
            assert checks['notifications']==200 and checks['selective_enabled']==(m in (TARGET,old.SELECTIVE))
            assert checks.get('temporary_promotions',0)==checks.get('restored',0)+diag['age_victims']
        if m in old.NEW or m==fc.PRIORITY:
            with gzip.open(p.with_suffix('.evictions.gz'),'rt') as f:
                count=0
                for t,i,domain,n,size,k in map(json.loads,f):
                    start=fc.parse_iso_ts(data[i]['timestamp'])
                    h=weights[domain]
                    assert start*h+86400*data[i]['notices'] < t*h+86400*(n-4)
                    if m in old.NEW:assert k in ('act','plan','rag')
                    count+=1
                assert count==diag['age_victims']
        stats.update({k+'_bytes':v for k,v in diag['residency'].items() if k!='non_expired_fraction'})
        stats.update(peak=sim['peak_total_bytes'],capacity=sim['budget_bytes'],
          management_ms=sim['scheduler_mgmt']['mgmt_overhead_ms_total']/15000,age_victims=diag['age_victims'])
        if not legacy:
            space=np.load(p.with_suffix('.space.npz'))['space']
            dt=np.diff(np.minimum(space[:,0],172800),append=172800)
            actual=dt@space[:,1:]/172800
            assert np.allclose(actual,[stats[k+'_bytes'] for k in ('resp','plan','act','rag')],atol=1e-4,rtol=0)
            assert space[:,1:].sum(1).max()<=stats['peak']<=stats['capacity']
    elif sim.get('lightweight_feedback'):
        for k,v in sim['lightweight_feedback'].items():
            if k!='coverage_pct':stats['feedback_'+k]=v
    with dest.with_suffix('.npy').open('xb') as f:np.save(f,values[:,:6])
    dump(dest.with_suffix('.json'),stats)

if __name__=='__main__':
    (D/'rows').mkdir(parents=True,exist_ok=True)
    for idx,j in enumerate(JOBS,1):
        if j[0] in TEST_STREAMS and j[2] in ('gate','original'):read_one(j,True)
        while not file(j).with_suffix('.pass').exists():
            if file(j).with_suffix('.failure').exists():raise RuntimeError(j)
            if 'ready' in sys.argv:break
            time.sleep(5)
        else:read_one(j,False)
        if idx%117==0:print(idx,j[0],flush=True)
