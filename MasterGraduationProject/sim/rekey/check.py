"""Rebuild live generations from saved events and raw workload, without using the key constructor."""
from .base import *
from functools import lru_cache
import numpy as np

@lru_cache(maxsize=1)
def inputs(s):
    aliases={r['query_text']:r['task_id'] for r in lines(source(s)/'paraphrases_2400.jsonl')}
    tasks={t['task_id']:t['gold_sql'].strip() for t in lines(ROOT/'dataset/tasks/tasks.jsonl')}
    assert all(v.strip()==tasks[q] for q,v in SQL.items())
    result={}
    calls={}
    truth={}
    for r in map(json.loads,(source(s)/'streams'/f'{s}.jsonl').open(encoding='utf8')):
        rid=r['req_id']
        q=aliases[r['query_text']]
        assert q==r['eval_only']['task_id']
        truth[rid]=(q,r['eval_only']['truth_value_hash'])
        result[rid]=dict(obj_types=r['obj_types'])
        if 'act' in r['obj_types']:
            calls[rid]=(tasks[q],r['permission'],r['snapshot']['index'])
    return result,calls,truth

def provenance(events,calls,truth):
    live={}
    pending=set()
    visits={}
    c=Counter()
    prev=-1
    generation=0
    for op,t,rid,*args in events:
        assert t>=prev and rid in calls
        prev=t
        c[op]+=1
        k=calls[rid]
        if op in ('hit','miss'):
            assert rid not in visits and (op=='hit')==(k in live)
            visits[rid]=op
            if op=='hit':
                src,ts,g,token,permission,snap=args
                assert ts<=t and live[k]==(src,ts,g,token)
                assert calls[src]==k and k[1:]==(permission,snap) and truth[rid][1]==truth[src][1]
            else:pending.add(rid)
        elif op=='drop':
            ts,g,why=args
            assert live.pop(k)[:3]==(rid,ts,g)
            c[why]+=1
        else:
            pending.remove(rid)
            if op in ('write','refresh'):
                generation+=1
                g,token,permission,snap=args
                assert k[1:]==(permission,snap) and g==generation and (k in live)==(op=='refresh')
                live[k]=(rid,t,g,token)
            else:assert op in ('invalidated','reject')
    assert not pending
    return visits,c

def verify(p,s,e,cap=None):
    raw,calls,truth=inputs(s)
    meta=read(Path(str(p)+'.json'))
    row=meta['row']
    data=readcsv(Path(str(p)+'.csv.gz'))
    assert len(data)==len({x['req_id'] for x in data})==row['n']
    with gzip.open(str(p)+'.events.gz','rt') as f:
        visits,c=provenance(map(json.loads,f),calls,truth)
    with gzip.open(str(p)+'.tools.gz','rt') as f:
        bills=list(map(json.loads,f))
    bill={(x['req_id'],x['tool']):x for x in bills}
    assert len(bill)==len(bills)==row['sql']+row['rag']
    assert {rid for rid,k in bill if k=='sql'}=={rid for rid,v in visits.items() if v=='miss'}
    assert set(visits)=={x['req_id'] for x in data if x['kind']=='miss' and x['req_id'] in calls}
    totals=Counter()
    for x in data:
        rid=x['req_id']
        for col,k in [('act','sql'),('rag','rag')]:
            v=bill.get((rid,k))
            if col in x:assert int(x[col])==int(bool(v))
            if v:
                assert x['kind']=='miss' and col in raw[rid]['obj_types']
                totals[k]+=1
                assert v['ms']>0 and v['wait_ms']>=0
        if x['kind']!='miss':
            mismatch=truth[rid][0]!=truth[x['source']][0]
            stale=int(x['stale'])
            assert int(x['unsafe'])==int(mismatch or stale),(rid,x)
            totals['mismatch']+=int(mismatch)
            totals['both']+=int(mismatch and stale)
    assert totals['sql']==row['sql'] and totals['rag']==row['rag']
    if cap:
        a=np.load(str(p)+'.space.npz')['space']
        assert np.all(np.diff(a[:,0])>=0) and a[:,1:].min()>=0
        assert a[:,1:].sum(1).max()<=cap['budget_bytes']
        if row['method'].startswith('fixed_'):
            assert np.all(a[:,1:].max(0)<=[cap['fixed_pool_quotas_bytes'][k] for k in ('resp','plan','act','rag')])
        assert meta['simulator']['peak_total_bytes']<=cap['budget_bytes']
    return dict(c|totals)
