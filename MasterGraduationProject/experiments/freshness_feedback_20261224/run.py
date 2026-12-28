"""Causal recency of observed document revisions as feedback for answer freshness."""
from contextlib import contextmanager, ExitStack
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from bisect import bisect_right
from unittest.mock import patch
from collections import defaultdict,Counter
import gzip,sys,json
from sim.rekey import run as r
from sim.rekey.review import collect
from sim.safe_reuse import DAY
from experiments.feedback_ablation_20261224.run import inputs,JOBS,CHAPTER,HERE as PREV

HERE=Path(__file__).resolve().parent
WINDOW=6*3600
FACTOR=0.5
VAL=r.val.VAL
GRID=list(r.val.GRID)
BASE=2
assert r.fc.settings()['arrival_compression']==1


@contextmanager
def condition(budget,doc,semantic,stats):
    """Adjust the stamp of newly created answers once. No request or notice lookahead."""
    queue=r.entry.DeterministicEventQueue
    entry=r.entry.RespCacheEntry
    history=defaultdict(list)
    starts={}
    class Queue(queue):
        def pop(self):
            event=super().pop()
            t,_,_,key,payload=event
            if payload[0]=='UPD':
                notice=payload[1]
                assert t==r.fc.parse_iso_ts(notice['timestamp'])
                history[notice['doc_id']].append(t)
                stats['notifications']+=1
            elif payload[0]=='REQ':
                starts[key]=t
            return event
    def store(**kw):
        t=starts[kw['req_id']]
        exposed=False
        for d in kw['doc_ids']:
            times=history.get(d,())
            j=bisect_right(times,t)
            if j and times[j-1]>t-WINDOW:
                exposed=True
                break
        stats['stores']+=1
        stats['recent']+=int(exposed)
        if doc and exposed:
            # Candidate passes when E <= FACTOR*B instead of E <= B.
            kw['reuse_stamp']-=2*DAY*budget*(1-FACTOR)
        return entry(**kw)
    with ExitStack() as stack:
        stack.enter_context(patch.object(r.entry,'DeterministicEventQueue',Queue))
        stack.enter_context(patch.object(r.entry,'RespCacheEntry',store))
        if not semantic:
            stack.enter_context(patch.object(r.entry.RiskGateC1,'record_feedback',lambda *args:None))
        yield


def validate_one(task):
    dest,env,b,doc=task
    name=('recent_' if doc else 'control_')+str(b)
    p=dest/f'exp1_{env}_{name}'
    stats=Counter()
    with r.active(VAL,True) as log,condition(b,doc,True,stats):
        row=r.val.replay((r.PROFILE,dest,env,r.val.FIRST,name,r.val.gate(b),None))
        log.save(p)
    if not doc:
        ref=r.V/f'exp1_{env}_grid_{b}'
        for ext in ('.csv.gz','.tools.gz','.events.gz'):
            with gzip.open(str(p)+ext) as a,gzip.open(str(ref)+ext) as old:
                assert a.read()==old.read(),(env,b,ext)
    assert stats['recent']>0 and row['n']==7199
    return dict(**row,doc=int(doc),**stats)


def validate(root,workers):
    lock=inputs()
    lock.update(script=r.digest(Path(__file__)),window_s=WINDOW,factor=FACTOR,grid=GRID,
                baseline=BASE,selection='For each cost, maximize validation safe reuses under the original grid_2 misuse count. Tie: fewer misuses then smaller B.',
                primary='B=2, with recent-document adjustment vs without, semantic history held on',
                contrasts=['recent/control','replace/control','replace/no_history','recent/replace','tuned/control','recent/tight'],
                tight='Uniform B=1.5, existing prior_150',semantic_off='No counter writes; keep prior',
                bootstrap_blocks=[500,50,1500],draws=10000,seed=42)
    root.mkdir()
    r.dump(root/'design.json',lock)
    dest=root/'validation'
    dest.mkdir()
    tasks=[(dest,e,b,flag) for e in r.ENV for flag in (False,True) for b in (GRID if flag else [BASE])]
    with ProcessPoolExecutor(workers) as pool:
        rows=list(pool.map(validate_one,tasks))
    r.table(root/'validation.csv',rows)
    chosen={}
    for env in r.ENV:
        group=[x for x in rows if x['environment']==env]
        cap=next(x['unsafe_reuses'] for x in group if not x['doc'])
        allowed=[x for x in group if x['doc'] and x['unsafe_reuses']<=cap]
        best=min(allowed,key=lambda x:(-x['safe'],x['unsafe_reuses'],x['budget']))
        chosen[env]=dict(cap=cap,B=best['budget'],safe=best['safe'],bad=best['unsafe_reuses'])
    r.dump(root/'locked.json',dict(selected=chosen,grid_hash=r.digest(root/'validation.csv'),
                                  design_hash=r.digest(root/'design.json'),time=r.fc.now()))
    print(chosen,flush=True)


def test_one(task):
    root,job,arm,b,doc,sem=task
    stream,env,_,_=job
    dest=root/arm
    p=dest/r.stem(job)
    policy=r.val.gate(b)
    stats=Counter()
    with condition(b,doc,sem,stats),patch.dict(r.fc.GATES,adaptive=policy):
        row=r.replay((dest,job))
    meta=r.read(p.with_suffix('.json'))
    fb=meta['simulator']['lightweight_feedback']
    assert meta['gate']['budget']==b and stats['notifications']==200 and stats['recent']>0
    if not sem:
        assert fb['total_flips']==0
    with patch.object(collect,'file',return_value=p),patch.object(collect,'D',dest):
        collect.read_one(job,False)
    print(arm,stream,env,b,row['safe'],row['unsafe_reuses'],flush=True)
    return dict(stream=stream,env=env,arm=arm,budget=b,doc=doc,semantic=sem,**stats)


def test(root,workers):
    lock=r.read(root/'locked.json')
    assert r.digest(root/'validation.csv')==lock['grid_hash'] and r.digest(root/'design.json')==lock['design_hash']
    assert r.digest(Path(__file__))==r.read(root/'design.json')['script']
    assert r.digest(CHAPTER)==r.read(root/'design.json')['chapter']
    tasks=[]
    for j in JOBS:
        b=lock['selected'][j[1]]['B']
        tasks.extend([(root,j,'recent',BASE,True,True),(root,j,'replace',BASE,True,False)])
        if b!=BASE:
            tasks.append((root,j,'tuned',b,True,True))
    for a in sorted({t[2] for t in tasks}):
        (root/a/'rows').mkdir(parents=True)
    with ProcessPoolExecutor(workers) as pool:
        results=list(pool.map(test_one,tasks))
    r.table(root/'test_runs.csv',results)


if __name__=='__main__':
    if not __debug__ or not sys.argv[2].isidentifier():
        raise ValueError('Use a new batch name, keep assertions enabled')
    {'validate':validate,'test':test}[sys.argv[1]](HERE/sys.argv[2],int(sys.argv[3]))
