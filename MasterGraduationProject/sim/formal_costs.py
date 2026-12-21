"""Locked measured-cost experiment one and two. Only new runs, never overwrite outputs."""
import argparse
from concurrent.futures import ProcessPoolExecutor
from collections import Counter
from dataclasses import asdict
from datetime import datetime,timezone
from functools import lru_cache
import gzip,json,os,sys,platform,time
from pathlib import Path
from unittest.mock import patch

import numpy as np
from .tool_costs.profile import read,digest,Service,verify,enabled
from .tool_costs.validate import HERE,previous_batches,score,PRIORITY,FULL
from .tool_costs.engine import measured
from .run_safe_reuse import (TEST_STREAMS,ROOT,V12_DIR,history,settings,LEGACY,MODE,BASE,
                             ReusePolicy,write_json,write_rows)
from .run_adaptive_gdsf import POLICIES,write_trace,inventory
from . import c4_queue_and_runner as entry,unified_byte_scheduler as byte
from .contracts import parse_iso_ts

PROFILE=HERE/'calibration/a1'
VALDIR=HERE/'acceptance/v1'
SET=read(VALDIR/'settings.json')
ENV=('normal','heavy')
LOCK='8a7f1f0f75e38b3ca9042b337071faa8ae96ececfec4a48a5b2ce3489ece5845'
ACCEPT='656022e938c516e98b2d12d89b829365937eed4892eb7f3260081a6afbbfdfab'
BUDGETS=dict(zip(['main','prior','historic'],[SET['budget'],*SET['other_budgets']]))
DAILY=tuple(map(tuple,SET['daily']))
GATES={k:None for k in LEGACY}
GATES.update(subject_only=ReusePolicy(True),age60=ReusePolicy(ttl_minutes=60),
             age120=ReusePolicy(ttl_minutes=120),fixed60=ReusePolicy(True,ttl_minutes=60),
             fixed120=ReusePolicy(True,ttl_minutes=120))
GATES.update({k:ReusePolicy(True,budget=b,daily_counts=DAILY) for k,b in SET['selected']['normal'].items()})
GATES.update(exposure_only=ReusePolicy(budget=2,daily_counts=DAILY),
             prior_150=ReusePolicy(True,budget=1.5,daily_counts=DAILY))
HEAVY=[BASE,'fixed60','fixed120','adaptive','prior_150']
METHODS=[*POLICIES,PRIORITY]
DESIGN=ROOT/'design/research/第五版第一章_实验一二工具调用成本标定与接入_2026-12-21.md'
DRAFT=ROOT/'thesis/ch1/第一章_改后初稿_第五版.md'

def now():
    return datetime.now(timezone.utc).isoformat()

def guard():
    enabled()
    assert os.environ['PYTHONHASHSEED']=='0'
    verify(PROFILE)
    assert digest(PROFILE/'SHA256SUMS')==SET['profile']==LOCK and digest(VALDIR/'SHA256SUMS')==ACCEPT
    for line in (VALDIR/'SHA256SUMS').read_text(encoding='utf8').splitlines():
        sha,name=line.split('  ',1)
        assert digest(VALDIR/name)==sha
    accept=read(VALDIR/'acceptance.json')
    assert accept['status']=='PASS' and previous_batches()==accept['protected']
    assert accept['code']=={p.name:digest(p) for p in HERE.glob('*.py')}
    assert DAILY==history()[1] and SET['selected']['normal']==SET['selected']['heavy']
    assert json.loads(json.dumps(asdict(GATES['adaptive'])))==SET['shared']
    assert [x['budget_bytes'] for x in BUDGETS.values()]==[1036217,1082860,1064695]
    assert len(GATES)==16 and len(METHODS)==8
    assert SET['seeds']==[42] and SET['original_slo']==settings()['d_slo_ms']==6738.67
    assert read(PROFILE/'profile.json')['heavy_source']=='window'
    stamps=inventory()
    for p in [Path(__file__),DESIGN,DRAFT,PROFILE/'SHA256SUMS',VALDIR/'SHA256SUMS']:
        stamps[p.relative_to(ROOT).as_posix()]=digest(p)
    return dict(inputs=stamps,protected=accept['protected'],profile=LOCK,acceptance=ACCEPT)

def jobs():
    return [(s,e,b,m) for s in TEST_STREAMS for e in ENV for b in ['gate',*BUDGETS]
             for m in ((list(GATES) if e=='normal' else HEAVY) if b=='gate' else METHODS)]

def stem(job):
    return '__'.join(job)

def write_zip(path,items):
    with gzip.open(path,'xt',encoding='utf8') as f:
        for x in items:
            f.write(json.dumps(x,separators=(',',':'))+'\n')

@lru_cache(maxsize=1)
def dataset(s):
    return entry.DatasetBundle(V12_DIR)

@lru_cache(maxsize=2)
def service(s,e):
    return Service.load(PROFILE,e,s)

def first_trace(meter,b,cfg,svc,gate,trace):
    # Passive observer only. Retain the stage timings that experiment two already exposes.
    stages={}
    class Observer(entry.DeterministicEventQueue):
        def push(self,event_time_s,priority,round_id,entry_id,payload):
            if payload[0]=='REQ_FINISH' and payload[4] is not None:
                ctx=meter.active
                assert meter.stage=='resp'
                rid=ctx['req_onl']['req_id']
                marks=meter.stages[rid]
                t=[ctx['start_sim_t_s'],marks['rag'],marks['act'],marks['resp'],event_time_s]
                stages[rid]=(int(ctx['plan_admit_req'] is not None),int((rid,'rag') in meter.calls),
                             int((rid,'sql') in meter.calls),payload[3],payload[2],
                             *(1000*(y-x) for x,y in zip(t,t[1:])))
            return super().push(event_time_s,priority,round_id,entry_id,payload)
    with patch.object(entry,'DeterministicEventQueue',Observer):
        result=entry.run_simulation(b,cfg,cost=svc.cost,reuse_policy=gate,outcomes=trace)
    return result,stages

def run(args):
    out,job=args
    s,e,case,m=job
    started=now()
    b=dataset(s)
    svc=service(s,e)
    rows=b.get_stream(s)
    req={x['req_id']:x for x in rows}
    assert len(rows)==len(req)==15000 and len(b.get_updates(s))==200
    start=parse_iso_ts(rows[0]['timestamp'])
    assert start==0 and svc.cost.default_d_slo_ms()==SET['profile_slo'][e]
    is_gate=case=='gate'
    policy=GATES[m if is_gate else 'adaptive']
    cfg=entry.SimConfig(stream_name=s,c1_mode=LEGACY.get(m,MODE),**settings()) if is_gate else None
    trace,stages=[],{}
    with measured(b,svc,byte_gate=None if is_gate else policy,priority=m==PRIORITY,
                  horizon=None if is_gate else (start,start+172800)) as meter:
        if is_gate:
            r,stages=first_trace(meter,b,cfg,svc,policy,trace)
            assert r['raw_counts']['known_stale_hits']==0
        else:
            budget=BUDGETS[case]
            r=byte.run_v5_byte_simulation(b,stream_name=s,policy=FULL if m==PRIORITY else m,
                 budget_lock=budget,seed=42,reuse_policy=policy,outcomes=trace,call_trace=stages,
                 d_slo_ms=SET['original_slo'],enable_shadow_audit=False)
            assert r['known_stale_hit_rate_pct']==0 and r['peak_total_bytes']<=budget['budget_bytes']
            if m.startswith('fixed_'):
                assert all(v<=budget['fixed_pool_quotas_bytes'][k] for k,v in r['peak_pool_bytes'].items())
            assert meter.cache.cost==svc.cost
            if hasattr(meter.cache,'means'):
                assert meter.cache.means==svc.cost.act_exec_by_diff_mean
        d=meter.verify(trace,req,stages)
    metrics=score(trace,svc.cost.default_d_slo_ms())
    assert len(trace)==15000 and round(metrics['mean_ms'],2)==r['fg_mean_ms']
    counts=[sum(x[j] for x in stages.values()) for j in range(3)]+[len(stages)]
    assert counts[1:3]==[d['calls'].get(k,0) for k in ['rag','sql']]
    if not is_gate:
        assert counts==[r['calls'][k] for k in ('plan_llm_calls','rag_calls','act_calls','resp_llm_calls')]
    row=dict(stream=s,env=e,case=case,method=m,**metrics,plan=counts[0],rag=counts[1],
             sql=counts[2],resp=counts[3],long_sql=d['long_sql'])
    path=out/stem(job)
    write_trace(path.with_suffix('.csv.gz'),trace,list(req),stages)
    write_zip(path.with_suffix('.tools.gz'),meter.calls.values())
    if m==PRIORITY:
        write_zip(path.with_suffix('.evictions.gz'),meter.victims)
    write_json(path.with_suffix('.json'),dict(start=started,end=now(),job=job,row=row,
               gate=asdict(policy) if policy else None,config=asdict(cfg) if cfg else None,
               diagnostics=d,simulator=r))
    return row

def manifest(dest):
    return ''.join(f'{digest(f)}  {f.relative_to(dest).as_posix()}\n' for f in sorted(dest.rglob('*'))
                   if f.is_file() and f!=dest/'SHA256SUMS')

def seal(dest):
    with (dest/'SHA256SUMS').open('x',encoding='utf8',newline='\n') as f:
        f.write(manifest(dest))

def main(dest,workers):
    stamp=guard()
    dest.mkdir(exist_ok=False,parents=True)
    out=dest/'runs'
    rep=dest/'repeat'
    out.mkdir()
    rep.mkdir()
    tests=jobs()
    repeats=[(TEST_STREAMS[0],env,case,m) for env in ENV for case,m in
             [('gate','adaptive'),('main',FULL),('main',PRIORITY)]]
    lock=dict(**stamp,time=now(),python=sys.version,numpy=np.__version__,system=platform.platform(),
              workers=workers,settings=settings(),validation=SET,
              gates={k:asdict(g) if g else None for k,g in GATES.items()},jobs=tests,
              repeats=repeats,seed=42,block_lengths=[500,50,1500],draws=10000,
              comparisons=['adaptive vs other gates','fixed vs pooled','full vs all','priority vs full',
                           'normal vs heavy','other bytes vs main'],sensitivity='prior_150, prior, historic')
    write_json(dest/'protocol.json',lock)
    print('LOCK',now(),len(tests),len(repeats),flush=True)
    summary=[]
    for path,group in [(out,tests),(rep,repeats)]:
        with ProcessPoolExecutor(workers) as pool:
            for i,row in enumerate(pool.map(run,[(path,t) for t in group]),1):
                if path==out:
                    summary.append(row)
                if i%10==0 or i==len(group):
                    print(now(),path.name,i,len(group),flush=True)
    for f in rep.glob('*.gz'):
        assert gzip.decompress(f.read_bytes())==gzip.decompress((out/f.name).read_bytes()),f
    assert guard()==stamp
    write_rows(dest/'summary.csv',summary)
    write_json(dest/'complete.json',dict(time=now(),runs=len(summary),requests=sum(r['n'] for r in summary),
               repeats=len(repeats),code=digest(Path(__file__))))
    seal(dest)
    print('COMPLETE',now(),flush=True)

if __name__=='__main__':
    ap=argparse.ArgumentParser()
    ap.add_argument('dest',type=Path)
    ap.add_argument('--workers',type=int,default=2,choices=[1,2,3])
    args=ap.parse_args()
    main(args.dest,args.workers)
