"""Audit the frozen gate and all three variants without replaying any policy."""
from bisect import bisect_right
import sys,math,gzip
import numpy as np
from unittest.mock import patch
from pathlib import Path
from sim import review_costs as rv,aggregate_costs as ag,attribute_costs as at
from sim.tool_costs.validate import full_history
from sim.contracts import parse_iso_ts
from .trial import (fc,BASE,NEW,LRU,FULL,OLD,REVIEW,HERE,VAL,ENV,TEST_STREAMS,DAILY,PRIORITY,guard,
                    stem,read,digest,seal,manifest,now,write_json,write_rows,tasks)

def views(s):
    if s!=VAL:
        return rv.load_stream(s)
    data,version=full_history()
    with np.load(rv.V12_DIR/'query_embeddings_v1.npz',allow_pickle=False) as z:
        emb=dict(zip(z['query_texts'].tolist(),z['embeddings'].astype(np.float32)))
    updates=rv.defaultdict(list)
    for u in rv.loads(rv.V12_DIR/f'updates/{s}_updates.jsonl'):
        updates[u['domain']].append(parse_iso_ts(u['timestamp']))
    for t in updates.values():
        t.sort()
    return data,version,emb,rv.potential(s,data),updates

def inspect(path,job,state,correct):
    s,e,case,m=job
    with patch.object(rv,'PRIORITY',m if m in NEW else PRIORITY):
        a,mismatch,_=rv.inspect(path,job,*state)
    assert not mismatch and np.array_equal(a[:,4],correct & (a[:,2]==0))
    assert np.array_equal(a[:,2],a[:,3])
    meta=read(path.with_suffix('.json'))
    r,d=meta['simulator'],meta['diagnostics']
    if m in NEW:
        checks=r['gdsf_checks']
        counts=rv.Counter()
        for t,i,domain,n,size,pool in rv.lines(path.with_suffix('.evictions.gz')):
            assert pool in ('rag','act','plan') and m!='shared'
            q=state[0][i]
            h=dict(DAILY)[domain]
            assert parse_iso_ts(q['timestamp'])*h+86400*q['notices'] < t*h+86400*(n-4)
            counts[pool]+=1
        assert all(counts[k]==checks.get('age_to_'+k,0) for k in ('rag','act','plan'))
        assert sum(counts.values())==d['age_victims']
        assert checks.get('temporary_promotions',0)==checks.get('restored',0)+sum(counts.values())
        if m!='selective':
            assert abs(checks['end_apportioned_rag_bytes']-r['final_pool_bytes']['rag'])<1e-6
    return a,meta

def report(key,s,items):
    e,case,m=key
    n=15000*len(items)
    a=np.concatenate([t[0] for t in items])
    vals=dict(zip(rv.FIELDS,a.sum(axis=0)))
    row=dict(env=e,case=case,method=m,stream=s,n=n)
    for k,v in vals.items():
        if k=='ms':row['mean_ms']=v/n
        elif k.endswith('_ms'):row[k]=v/n
        else:row[k]=int(v)
    res=[t[1]['diagnostics']['residency'] for t in items]
    for k in ('used','expired','suspended','resp','rag','act','plan'):
        row[k+'_bytes']=sum(x[k] for x in res)/len(res)
    row.update(p95_ms=sorted(a[:,0])[round(.95*(n-1))],safe_per100=100*row['safe']/n,
               unsafe_per100=100*row['unsafe']/n,tools=row['sql']+row['rag'],
               mgmt_ms=sum(t[1]['simulator']['scheduler_mgmt']['mgmt_overhead_ms_total'] for t in items)/n,
               age_evicted=sum(t[1]['diagnostics']['age_victims'] for t in items),
               known_stale=0)
    return row

def main(dest,out):
    assert __debug__ and manifest(dest)==(dest/'SHA256SUMS').read_text(encoding='utf8')
    lock=read(dest/'protocol.json')
    assert all(lock[k]==v for k,v in guard().items())
    assert read(dest/'selection.json')['selected']==2 and read(dest/'done.json')['selected']==2
    assert lock['jobs']==list(map(list,tasks(TEST_STREAMS,NEW)))
    assert len(list((dest/'primary').glob('*.json')))==18
    for f in (dest/'repeat').glob('*.gz'):
        assert gzip.decompress(f.read_bytes())==gzip.decompress((dest/'primary'/f.name).read_bytes())
    assert len(list((dest/'repeat').glob('*.gz')))==6
    out.mkdir(exist_ok=False)
    data={}
    rows=[]; risk=[]
    for s in (VAL,*TEST_STREAMS):
        state=views(s)
        base=fc.service(s,'normal').cost.repair_gold_acc_full
        correct=np.array([at.modeled_accuracy(q,base) for q in state[0].values()])
        for e in ENV:
            for m in (['combined'] if s==VAL else [*BASE,*NEW]):
                key=e,'main',m
                job=(s,*key)
                folder=OLD/'runs' if m in BASE else dest/('val_2' if s==VAL else 'primary')
                a,meta=inspect(folder/stem(job),job,state,correct)
                if s==VAL:
                    assert meta['row']['unsafe_reuses']<=lock['validation_limits'][e]
                    continue
                data.setdefault(key,[]).append((a,meta))
                rows.append(report(key,s,[(a,meta)]))
        del state
        print(s,'PASS',flush=True)
    blocks={}
    for key,items in data.items():
        rows.append(report(key,'all',items))
        blocks[key]=np.stack([t[0].reshape(300,50,-1).sum(axis=1) for t in items])
    historical={(t['env'],t['method'],t['stream']):t for t in ag.table(REVIEW/'stats/metrics.csv') if t['case']=='main'}
    for r in rows:
        if r['method'] in BASE:
            ref=historical[r['env'],r['method'],r['stream']]
            assert all(abs(r[k]-float(ref[k]))<1e-5 for k in ('mean_ms','p95_ms','unsafe','safe','sql','rag','plan','resp','stale','correct'))
    pairs=[('pilot',(e,'main',t),(e,'main',r)) for e in ENV for t in NEW
           for r in (*BASE,*(NEW[:2] if t=='combined' else ()))]
    for _,left,right in pairs:
        for s,(x,_),(y,_) in zip(TEST_STREAMS,data[left],data[right]):
            risk.append(dict(env=left[0],target=left[2],reference=right[2],stream=s,
                             new=int(((x[:,2]==1)&(y[:,2]==0)).sum()),avoided=int(((x[:,2]==0)&(y[:,2]==1)).sum())))
    write_rows(out/'metrics.csv',rows)
    write_rows(out/'risk.csv',risk)
    write_rows(out/'contrasts.csv',list(ag.differences(rows,pairs)))
    write_rows(out/'intervals.csv',list(ag.ci(blocks,pairs)))
    assert all(lock[k]==v for k,v in guard().items())
    write_json(out/'audit.json',dict(status='PASS',time=now(),audit=digest(Path(__file__)),batch=digest(dest/'SHA256SUMS'),
           prior=lock['old'],new_tests=18,old_tests=18,validation=2,repeat=2,gate=2,
           totals={k:sum(r[k] for r in rows if r['stream']=='all' and r['method'] in NEW)
                   for k in ['n','sql','rag','known_stale','age_evicted']}))
    seal(out)

if __name__=='__main__':
    main(HERE/sys.argv[1],HERE/sys.argv[2])
