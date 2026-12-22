"""Independent checks of saved records. No simulation or fitting."""
from .common import *
from sim.online_cluster import psb,extract_online_query_slots as slots
from sim.contracts import PERM_RANK
from sim.rekey.runtime import entry
import numpy as np
from functools import lru_cache

def check_capacity():
    a=readcsv(D/'capacity/admissions.csv')
    v=readcsv(D/'capacity/victims.csv')
    c=Counter(x['id'] for x in v)
    limits=CAP['main']['fixed_pool_quotas_bytes']
    day=[]
    for x in a:
        assert c[x['id']]==int(x['victims'])
        free={k:int(x['free_'+k]) for k in limits}
        assert all(0<=free[k]<=limits[k] for k in limits)
        assert int(x['total'])==sum(free.values()) and int(x['local'])==free[x['pool']]
        gap=int(x['increment'])-free.pop(x['pool'])
        assert int(x['cover'])==(0<gap<=sum(free.values()))
        if 86400<=float(x['t'])<172800:day.append(x)
    for x in v:
        o=a[int(x['id'])]
        assert o['pool']==x['pool'] and o['result']=='evict'
        assert not x['req'] or float(x['next_t'])>float(o['t'])
    for row in readcsv(D/'capacity.csv'):
        data=[x for x in day if row['pool'] in ('all',x['pool'])]
        expected=[x for x in data if int(x['cover'])]
        ids={r['id'] for r in expected}
        rec={x['id'] for x in v if x['id'] in ids and x['req']}
        assert len(expected)==int(row['cover'])
        assert sum(int(x['pressure']) for x in data)==int(row['pressure'])
        assert sum(x['id'] in ids and bool(x['req']) for x in v)==int(row['cover_requested'])
        print(row['pool'],'covered eviction transactions with redemand',len(rec))
    p=D/'capacity'/stem(FIX)
    old.identical(p,REF)
    for ext in ('.json','.csv.gz','.tools.gz','.events.gz','.space.npz'):
        if ext=='.events.gz':
            assert gzip.open(p.with_suffix(ext)).read()==gzip.open(REF.with_suffix(ext)).read()
        if ext=='.space.npz':
            assert np.array_equal(*(np.load(q.with_suffix(ext))['space'] for q in (p,REF)))
    return dict(admits=len(a),victims=len(v),day=len(day))
def check_counts():
    a=readcsv(D/'stages.csv')
    counts=Counter()
    for row in a:
        s=row['stream']
        m=row['method']
        e=row['env']
        ref=next(x for x in readcsv(OUT/'review'/(row['group']+'_metrics.csv'))
                 if (x['sample'],x['env'],x['method'],x['case'])==(s,e,m,'gate'))
        for k,j in [('requests','n'),('miss','resp'),('act_calls','sql'),('rag_calls','rag'),
                   ('plan_calls','plan'),('act','tool_hits'),('cross','cross_wording'),('unsafe_answer','unsafe_reuses')]:
            assert int(row[k])==int(ref[j]),(s,m,e,k)
        r=readcsv(D/'stages'/(stem((s,e,'gate',m))+'.csv'))
        assert len(r)==len({x['req'] for x in r})==15000
        hitsets=[{x['req'] for x in r if x[k]=='reuse'} for k in ('act','plan','rag')]
        assert len(set.union(*hitsets))==int(row['any'])
        assert sum(x['kind']!='miss' and any(x[k]!='skip' for k in ('act','plan','rag')) for x in r)==0
        counts['requests']+=len(r)
        counts['hits']+=len(hitsets[0])
    assert len(a)==18 and all('filters' in x for x in psb.PATTERN_REQUIRED_SLOTS.values())
    for r in lines(DATA/'paraphrases_2400.jsonl'):
        assert not r['slots']['filters']
    seen=set()
    for s in NEW:
        for r in requests(s):
            if 'plan' in r['obj_types'] and r['query_text'] not in seen:
                seen.add(r['query_text'])
                parsed=psb.extract_plan_slots({k:v for k,v in r.items() if k in
                        ('query_text','permission','snapshot','domain','req_id','plan_id','act_key','obj_types')})
                assert not parsed.filters
    return dict(**counts,unique_plan_texts=len(seen))
def check_risk():
    b=bundle(S)
    req={x['req_id']:x for x in requests(S)}
    writes=readcsv(D/'driver/writes.csv')
    assert len({x['req'] for x in writes})==len(writes)
    trace=readcsv((D/'driver'/stem(DRIVER)).with_suffix('.csv.gz'))
    actual={x['req_id']:x['kind'] for x in trace}
    index={x['req']:x for x in readcsv(D/'candidates.csv')}
    day={x['req']:x for x in readcsv(D/'risk_detail.csv')}
    assert len(index)==len(req)==len(actual)
    events=b.get_updates(S)
    truth=b.build_truth_timeline(events) if hasattr(b,'build_truth_timeline') else None
    def version(d,t):
        return b.truth_ver(d,t,updates_override=events,truth_timeline=truth)
    @lru_cache(None)
    def param(i):
        x=req[i]
        return slots(x['query_text'],x['domain'])
    # Rebuild the fixed recent pool with a list and a moving write pointer.
    pool=[]
    w=0
    prior=None
    counts=Counter()
    slices=defaultdict(Counter)
    for i,r in req.items():
        t=seconds(r['timestamp'])
        snap=r['snapshot']['index']
        def key(j):return req[j]['query_text'],req[j]['permission']
        while w<len(writes) and float(writes[w]['written'])<=t:
            j=writes[w]['req']
            pool=[p for p in pool if key(p)!=key(j)]+[j]
            pool=pool[-200:]
            w+=1
        if prior!=snap:pool=[]
        prior=snap
        z=index[i]
        if actual[i]=='exact':
            assert z['status']=='exact' and i not in day
            pool.sort(key=lambda j:key(i)==key(j))
            continue
        candidates=[j for j in pool if req[j]['domain']==r['domain'] and key(j)[0]!=key(i)[0]
            and PERM_RANK[key(j)[1]]<=PERM_RANK[key(i)[1]]]
        def sim(j):return float(b.emb_map[key(j)[0]]@b.emb_map[key(i)[0]])
        if not candidates or max(map(sim,candidates))<.88:
            assert z['status'] in ('below','empty') and i not in day
            continue
        j=max(candidates,key=sim)
        a=seconds(req[j]['timestamp'])
        assert z['source']==j and a<=float(z['written'])<=t and req[j]['snapshot']['index']==snap
        if t<86400:continue
        x=day[i]
        obs=set(req[j]['observed_doc_ids'])
        assert obs==set(x['docs'].split('|'))
        gold=set(req[j]['eval_only']['gold_doc_ids'])
        stale=any(version(d,t)!=version(d,a) for d in gold)
        known=any(u['doc_id'] in obs and a<seconds(u['timestamp'])<=t for u in events)
        ideal=any(version(d,t)!=version(d,a) for d in obs)
        mismatch=req[j]['eval_only']['task_id']!=r['eval_only']['task_id']
        left,right=param(i),param(j)
        subject=bool(left.subject_terms and left.subject_terms==right.subject_terms)
        allowed=subject and not known
        assert [stale,mismatch,allowed,subject and not ideal]==[int(x[k]) for k in ('stale','mismatch','visible','instant')]
        lag=[u for u in events if u['doc_id'] in gold&obs and a<seconds(u['eval_only']['effective_at'])<=t<seconds(u['timestamp'])]
        assert int(x['attributable'])==bool(allowed and ideal and stale and lag)
        if allowed and stale:
            counts['stale']+=1
            counts['lag']+=bool(lag)
            counts['missing']+=bool(x['missing_ids'])
            counts['overlap']+=bool(lag and x['missing_ids'])
        equal=r['permission']==req[j]['permission']
        hard=left.hard_param_key()==right.hard_param_key()
        for label,ok in [('all',True),('same_permission',equal),('hard_parameters',hard),('hard_and_092',hard and sim(j)>=.92)]:
            if not ok:continue
            for k in ('similarity','subject_ok','visible','instant'):
                y=slices[label,k]
                y['n']+=1
                y['accepted']+=int(x[k])
                y['safe']+=int(x[k])*(not(stale or mismatch))
                y['unsafe']+=int(x[k])*(stale or mismatch)
                y['lost']+=(1-int(x[k]))*(not(stale or mismatch))
    for x in readcsv(D/'risk.csv'):
        c=slices['all',x['rule']]
        assert c['n']==len(day)
        assert all(int(x[k])==c[k] for k in ('safe','unsafe','accepted','lost'))
    table(D/'slices.csv',[dict(subset=a,rule=k,**y) for (a,k),y in slices.items()])
    return dict(**counts,day_candidates=len(day),checked=len(req))
if __name__=='__main__':
    assert read(D/'inputs.json')['files']==files()
    results=dict(capacity=check_capacity(),counts=check_counts(),risk=check_risk())
    print(results)
    dump(D/'audit.json',results)
