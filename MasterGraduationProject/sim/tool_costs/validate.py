"""Validation only. No test stream, formal runner, or production model endpoint."""
from concurrent.futures import ProcessPoolExecutor
from functools import lru_cache
from pathlib import Path
from dataclasses import asdict
from collections import Counter
from collections import defaultdict
from bisect import bisect_right
import math
import argparse
import csv
import gzip
import json
import os
import statistics as stats

from sim import c4_queue_and_runner as entry, unified_byte_scheduler as byte
from sim.contracts import parse_iso_ts
from sim.run_safe_reuse import (settings, history, choose, BASE, MODE, LEGACY, GRID, REFERENCES,
    ReusePolicy, VAL, V12_DIR, write_json, write_rows)
from sim.run_adaptive_gdsf import write_trace,POLICIES,DEFAULT,FORMAL
from sim.audit_safe_reuse import inputs,check_trace,timestamp
from sim.audit_adaptive_gdsf import FULL, manifest
from .profile import Service, digest, read, verify,enabled
from .engine import measured
import numpy as np

HERE=Path(__file__).resolve().parent
FIRST='exp1'; SECOND='exp2'
PRIORITY='priority'
CUT,DAILY=history()


@lru_cache(maxsize=1)
def bundle():
    return entry.DatasetBundle(V12_DIR)


@lru_cache(maxsize=2)
def services(folder,env):
    return Service.load(folder,env)


def gate(budget):
    return ReusePolicy(True,budget=budget,daily_counts=DAILY)


def baseline_check():
    """Reproduce historical validation, including every staged byte-budget decision."""
    bundle0=bundle()
    trace=[]
    budget=byte.calibrate_v5_byte_budget(bundle0,reuse_policy=gate(1.5),calibration_trace=trace)
    assert budget==read(DEFAULT/'validation_adaptive.json')
    with gzip.open(DEFAULT/'validation_adaptive.csv.gz','rt',encoding='utf8') as f:
        old=list(csv.DictReader(f))
    assert {x[0]:x[1:] for x in trace}=={x['req_id']:(x['kind'],x['source'],int(x['unsafe']),
             int(x['stale']),int(x['accurate']),float(x['fg_ms'])) for x in old}
    clip=[q for q in bundle0.get_stream(VAL) if parse_iso_ts(q['timestamp'])>=CUT]
    one=[]
    cfg=entry.SimConfig(stream_name=VAL,c1_mode=MODE,**settings())
    entry.run_simulation(bundle0,cfg,raws_override=clip,reuse_policy=gate(1.5),outcomes=one)
    path=DEFAULT.parent/'v5_safe_reuse/runs'/f'{VAL}__grid_150.csv.gz'
    with gzip.open(path,'rt',encoding='utf8') as f:
        old1=list(csv.DictReader(f))
    assert {x[0]:x[1:] for x in one}=={x['req_id']:(x['kind'],x['source'],int(x['unsafe']),
             int(x['stale']),int(x['accurate']),float(x['fg_ms'])) for x in old1}
    return dict(exp1=len(one),exp2=len(trace),budget_bytes=budget['budget_bytes'])


def score(trace,ref):
    times=sorted(z[-1] for z in trace)
    n=len(trace)
    hits=sum(z[1]!='miss' for z in trace)
    unsafe=sum(z[3] for z in trace)
    good=[z for z in trace if z[5] and not z[3]]
    return dict(n=n,safe=hits-unsafe,unsafe_reuses=unsafe,stale=sum(z[4] for z in trace),
                mean_ms=stats.fmean(times),p95_ms=times[round(.95*(n-1))],
                correct=len(good),original_pass=sum(z[-1]<=6738.67 for z in good),
                profile_slo=ref,profile_pass=sum(z[-1]<=ref for z in good))


def replay(job):
    profile,out,env,section,label,policy,budget=job
    svc=services(profile,env)
    b=bundle()
    rows=b.get_stream(VAL)
    trace=[]
    stages=None
    byte_gate=None if section==FIRST else policy
    horizon=None
    if section==FIRST:
        rows=[q for q in rows if parse_iso_ts(q['timestamp'])>=CUT]
    elif section==SECOND:
        start=parse_iso_ts(rows[0]['timestamp'])
        horizon=(start,start+172800.)
    else:
        raise ValueError(section)
    requests={q['req_id']:q for q in rows}
    with measured(b,svc,byte_gate=byte_gate,priority=label==PRIORITY,horizon=horizon) as meter:
        if section==FIRST:
            cfg=entry.SimConfig(stream_name=VAL,c1_mode=LEGACY.get(label,MODE),**settings())
            r=entry.run_simulation(b,cfg,cost=svc.cost,raws_override=rows,reuse_policy=policy,outcomes=trace)
            assert r['raw_counts']['known_stale_hits']==0
        else:
            stages={}
            r=byte.run_v5_byte_simulation(b,stream_name=VAL,policy=FULL if label==PRIORITY else label,
                 budget_lock=budget,seed=42,reuse_policy=policy,outcomes=trace,call_trace=stages,
                 d_slo_ms=6738.67,enable_shadow_audit=False)
            assert r['known_stale_hit_rate_pct']==0 and r['peak_total_bytes']<=budget['budget_bytes']
            if label.startswith('fixed_'):
                assert all(v<=budget['fixed_pool_quotas_bytes'][k] for k,v in r['peak_pool_bytes'].items())
            assert meter.cache.cost==svc.cost
            if hasattr(meter.cache,'means'):
                assert meter.cache.means==svc.cost.act_exec_by_diff_mean
        stats0=meter.verify(trace,requests,stages)
    if stages is not None:
        for t,k in [('sql','act_calls'),('rag','rag_calls')]:
            assert r['calls'][k]==stats0['calls'].get(t,0)
        assert r['calls']['resp_llm_calls']==len(stages)
    row=dict(environment=env,section=section,strategy=label,budget=policy.budget if policy else None,
             **score(trace,svc.cost.default_d_slo_ms()),sql=stats0['calls'].get('sql',0),
             rag=stats0['calls'].get('rag',0),long_sql=stats0['long_sql'])
    assert round(row['mean_ms'],2)==r['fg_mean_ms'] and len(trace)==len(rows)
    stem=out/f'{section}_{env}_{label}'
    write_trace(Path(str(stem)+'.csv.gz'),trace,list(requests),stages)
    with gzip.open(str(stem)+'.tools.gz','xt',encoding='utf8') as f:
        for x in meter.calls.values():
            print(json.dumps(x),file=f)
    write_json(Path(str(stem)+'.json'),dict(row=row,policy=asdict(policy) if policy else None,
               diagnostics=stats0,simulator={k:r[k] for k in ['peak_total_bytes','peak_pool_bytes',
                    'calls','scheduler_mgmt','gdsf_checks'] if k in r}))
    return row


def capacity(profile,policy):
    b=bundle()
    svc=services(profile,'normal')
    trace=[]
    with measured(b,svc,byte_gate=policy) as meter:
        result=byte.calibrate_v5_byte_budget(b,reuse_policy=policy,calibration_trace=trace)
        meter.verify(trace,{q['req_id']:q for q in b.get_stream(VAL)})
        assert meter.cache.committed_eviction_steps_total==0
        assert meter.cache.peak_total_bytes==result['peak_live_total_bytes']
    peak=result['peak_live_pool_bytes']
    total=sum(peak.values())
    budget=round(result['peak_live_total_bytes']/4)
    quotas={k:budget*v//total for k,v in peak.items()}
    for k in sorted(peak,key=lambda k:(budget*peak[k]%total,k),reverse=True)[:budget-sum(quotas.values())]:
        quotas[k]+=1
    assert result['budget_bytes']==budget and result['fixed_pool_quotas_bytes']==quotas
    return result


def previous_batches():
    hashes={}
    for batch in [DEFAULT,DEFAULT.parent/'v5_safe_reuse']:
        path=batch/'SHA256SUMS'
        assert manifest(batch)==path.read_text(encoding='utf8')
        hashes[batch.name]=digest(path)
    return hashes


def full_history():
    # The historical audit accepts only the second validation day. Here experiment
    # two needs both days; compute notice and document histories independently.
    load=lambda p:map(json.loads,(V12_DIR/p).read_bytes().splitlines())
    domains,docs,versions=(defaultdict(list) for _ in range(3))
    for u in sorted(load(f'updates/{VAL}_updates.jsonl'),key=lambda u:timestamp(u['timestamp'])):
        t=timestamp(u['timestamp'])
        domains[u['domain']].append(t)
        docs[u['doc_id']].append(t)
        versions[u['doc_id']].append((timestamp(u['eval_only']['effective_at']),u['new_ver']))
    def version(d,t):
        return max([1]+[v for start,v in versions[d] if start<=t])
    data={}
    for q in load(f'streams/{VAL}.jsonl'):
        t=timestamp(q['timestamp'])
        ids=set(q['observed_doc_ids'])
        assert ids and ids=={x.split('#')[0] for x in q['observed_rag_chunks']}
        q.update(ts=t,notices=bisect_right(domains[q['domain']],t),
                 versions={d:version(d,t) for d in q['eval_only']['gold_doc_ids']},
                 invalid_at=min((s for d in ids for s in docs[d] if s>t),default=math.inf))
        data[q['req_id']]=q
    assert len(data)==15000
    return data,version


def audit(profile,out,rows):
    history_by_stream={}
    with np.load(V12_DIR/'query_embeddings_v1.npz',allow_pickle=False) as z:
        emb=dict(zip(z['query_texts'].tolist(),z['embeddings'].astype(np.float32)))
    cross={}
    counts=Counter()
    for v in rows:
        env=v['environment']
        section=v['section']
        stem=f"{section}_{env}_{v['strategy']}"
        job=read(out/(stem+'.json'))
        assert job['row']==v
        if section not in history_by_stream:
            start=timestamp("2024-05-15T00:00:00Z")
            history_by_stream[section]=inputs(VAL,start+CUT) if section==FIRST else full_history()
        data,version=history_by_stream[section]
        path=out/(stem+'.csv.gz')
        with gzip.open(path,'rt',encoding='utf8') as f:
            trace=list(csv.DictReader(f))
        assert [t['req_id'] for t in trace]==list(data)
        p=job['policy'] or {}
        row=dict(n_requests=v['n'],good_requests=v['correct'],accuracy_pct_exact=100*v['correct']/v['n'],
                 known_stale_hits=0,silent_stale_hits=v['stale'],unsafe_reuses=v['unsafe_reuses'],safe=v['safe'],
                 fg_mean_ms_exact=v['mean_ms'],fg_p95_ms_exact=v['p95_ms'],budget=v['budget'],
                 subject=p.get('subject',False),ttl_minutes=p.get('ttl_minutes'),
                 c1_mode=LEGACY.get(v['strategy'],MODE),resp_exact_hits=sum(t['kind']=='exact' for t in trace),
                 resp_sem_hits=sum(t['kind']=='semantic' for t in trace),
                 resp_sem_tp=sum(t['kind']=='semantic' and t['unsafe']=='0' for t in trace))
        _,_,mismatch=check_trace(path,row,data,version,dict(DAILY),emb)
        counts['subject_mismatch' if p.get('subject') else 'prior_mismatch']+=mismatch
        finish={t['req_id']:data[t['req_id']]['ts']+float(t['fg_ms'])/1000 for t in trace}
        for t in trace:
            if t['source']:
                assert finish[t['source']]<=data[t['req_id']]['ts']+1e-6
        counts['requests']+=len(data)
        counts['hits']+=row['resp_exact_hits']+row['resp_sem_hits']
        svc=services(profile,env)
        with gzip.open(out/(stem+'.tools.gz'),'rt',encoding='utf8') as f:
            tools=list(map(json.loads,f))
        for x in tools:
            q=data[x['req_id']]
            assert (x['ms'],x['source'])==svc.sample(q,x['tool'])
            k=(env if x['tool']=='sql' else 'common',x['req_id'],x['tool'])
            assert cross.setdefault(k,x['ms'])==x['ms']
        assert len(tools)==v['sql']+v['rag']
        assert len({(x['req_id'],x['tool']) for x in tools})==len(tools)
        assert all(x['wait_ms']>=0 for x in tools)
        assert sum(x['tool']=='sql' and x['ms']>=5000 for x in tools)==v['long_sql']
        assert all(sum(x['tool']==k for x in tools)==v[k] for k in ('sql','rag'))
        for label,threshold in [('original_pass',6738.67),('profile_pass',v['profile_slo'])]:
            assert v[label]==sum(t['unsafe']=='0' and t['accurate']=='1' and float(t['fg_ms'])<=threshold
                                for t in trace)
        counts['tool_charges']+=len(tools)
    return dict(counts,unique_cost_slots=len(cross),runs=len(rows))


def main(profile,out,workers):
    enabled()
    assert os.environ.get('PYTHONHASHSEED')=='0'
    verify(profile)
    protected=previous_batches()
    out.mkdir(parents=True,exist_ok=False)
    previous=baseline_check()
    print('HISTORICAL VALIDATION',previous,flush=True)
    legacy=read(FORMAL/'v5_budget_lock.json')
    old=read(DEFAULT/'validation_adaptive.json')
    envs=('normal','heavy')
    grid={BASE:None,**{f'fixed{m}':ReusePolicy(True,ttl_minutes=m) for m in [60,120]},
          **{f'grid_{b}':gate(b) for b in GRID}}
    with ProcessPoolExecutor(workers) as pool:
        first=list(pool.map(replay,[(profile,out,e,FIRST,k,p,None) for e in envs for k,p in grid.items()]))
        selected={e:{k:choose([r for r in first if r['environment']==e],ref)
                     for k,ref in REFERENCES.items()} for e in envs}
        policy=gate(selected['normal']['adaptive'])
        budget=capacity(profile,policy)
        print('VALIDATION ONLY',selected,budget['budget_bytes'],flush=True)
        write_json(out/'settings.json',dict(profile=digest(profile/'SHA256SUMS'),validation=VAL,
                   seeds=[42],daily=DAILY,selected=selected,shared=asdict(policy),budget=budget,
                   other_budgets=[{k:x[k] for k in ('budget_bytes','fixed_pool_quotas_bytes')}
                                  for x in [old,legacy]],model=settings()['model_slot'],
                   profile_slo={e:services(profile,e).cost.default_d_slo_ms() for e in envs},
                   original_slo=6738.67,formal_runs=0))
        second=list(pool.map(replay,[(profile,out,e,SECOND,k,policy,budget)
                              for e in envs for k in (*POLICIES,PRIORITY)]))
        repeat=out/'repeat'
        repeat.mkdir()
        for env in envs:
            for part,label,p in [(FIRST,'grid_1.5',gate(1.5)),(SECOND,FULL,policy)]:
                new=replay((profile,repeat,env,part,label,p,budget))
                assert new in first+second
                for suffix in ['.csv.gz','.tools.gz']:
                    fn=f'{part}_{env}_{label}{suffix}'
                    assert gzip.decompress((repeat/fn).read_bytes())==gzip.decompress((out/fn).read_bytes())
    write_rows(out/'validation.csv',first+second)
    result=audit(profile,out,first+second)
    verify(profile)
    assert protected==previous_batches()
    code={p.name:digest(p) for p in HERE.glob('*.py')}
    write_json(out/'acceptance.json',dict(status='PASS',scope='validation-only',formal=0,
               historical_validation=previous,protected=protected,repeat_pairs=4,code=code,**result))
    with (out/'SHA256SUMS').open('x',encoding='utf8',newline='\n') as f:
        for p in sorted(out.rglob('*')):
            if p.is_file() and p.name!='SHA256SUMS':
                f.write(f'{digest(p)}  {p.relative_to(out).as_posix()}\n')
    print('PASS',result)


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('profile',type=Path)
    parser.add_argument('output',type=Path)
    parser.add_argument('--workers',type=int,default=3,choices=range(1,5))
    args=parser.parse_args()
    main(args.profile,args.output,args.workers)
