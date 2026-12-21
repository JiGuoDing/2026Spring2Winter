"""Read sealed files, verify each decision against event history, and compare matched requests."""
from bisect import bisect_right
from collections import Counter,defaultdict
import csv,gzip,sys
from pathlib import Path
from unittest.mock import patch
import numpy as np
from sim import aggregate_costs as ag, review_costs as rv, attribute_costs as at
from sim.contracts import parse_iso_ts
from .trial import (locked,old,check,HERE,TEST_STREAMS,ENV,C,H,G,A,R,FULL,BASE,METHODS,DAILY,
                    now,manifest,seal,read,write_rows,write_json,stem,digest)

def location(batch,s,e,m):
    if m in BASE:
        parent=old.HERE/'v1/primary' if m in (C,H) else old.OLD/'runs'
    else:
        parent=batch/('primary' if m==G else 'diagnostics')
    return parent/stem((s,e,'main',m))

def audit_decisions(path,state,meta):
    data,_,_,_,updates=state
    s,e,case,m=meta['job']
    count=Counter()
    mentions=defaultdict(list)
    for a in rv.lines(path.with_suffix('.decisions.gz')):
        t=a['t']
        risk=False
        assert a['need']>0 and a['kind'] in ['rag','act','plan']
        for v in a['ordinary']:
            assert v['score']<=a['score']
            if v['pool']!='resp':
                continue
            q=data[v['req']]
            d=q['domain']
            assert d==v['domain'] and bisect_right(updates[d],t)==v['n']
            age=t-parse_iso_ts(q['timestamp'])
            x=(age*dict(DAILY)[d]/86400+v['n']-q['notices'])/2
            assert abs(x-v['exposure'])<1e-8 and age>=0
            status='suspended' if v['score']<0 else 'expired' if x>2 else 'risk' if x>=1 else 'low'
            assert status==v['state']
            if status=='risk':
                risk=True
            mentions[v['req']].append((t,status,a['ordinary_ok'],a['rule']))
        ok=a['ordinary_ok']
        expected='reject' if not ok and m in (G,A) else 'risk' if ok and risk and m in (G,R) else 'combined'
        assert expected==a['rule']
        if expected=='risk':
            assert [v['gen'] for v in a['ordinary']]==[v[0] for v in a['removed']]
            assert a['accepted'] and not any(v[2] for v in a['removed'])
        if m in (G,A):
            assert ok==a['accepted']
        if not a['accepted']:
            assert not a['removed']
        count[expected]+=1
        count['priority_removals']+=sum(v[2] for v in a['removed'])
        count['multi_risk']+=int(expected=='risk' and len(a['ordinary'])>1)
        count['refusal_overridden']+=int(not ok and a['accepted'])
    assert count['priority_removals']==meta['diagnostics']['age_victims']
    keys=['combined','reject','risk','multi_risk','priority_removals','refusal_overridden']
    return dict(stream=s,env=e,method=m,**{k:count[k] for k in keys}),mentions

def inspect_changes(batch,s,e,state,mentions):
    raw={}
    for m in [C,G,FULL]:
        with gzip.open(location(batch,s,e,m).with_suffix('.csv.gz'),'rt') as f:
            raw[m]={r['req_id']:r for r in csv.DictReader(f)}
    for i,q in state[0].items():
        c,g,f=[raw[m][i] for m in [C,G,FULL]]
        if c['unsafe']==g['unsafe']==f['unsafe']:
            continue
        src=g['source'] if int(g['unsafe']) else c['source'] if int(c['unsafe']) else f['source']
        srcq=state[0][src]
        exposure=((q['ts']-srcq['ts'])*dict(DAILY)[q['domain']]/86400+q['notices']-srcq['notices'])/2
        seen=[x for x in mentions.get(src,[]) if x[0]<parse_iso_ts(q['timestamp'])]
        yield dict(env=e,stream=s,request=i,full=f['unsafe'],combined=c['unsafe'],guard=g['unsafe'],
                   full_source=f['source'],combined_source=c['source'],guard_source=g['source'],guard_kind=g['kind'],
                   tracked_source=src,guard_origin_kind=raw[G][src]['kind'],exposure_at_request=exposure,
                   ordinary_mentions=len(seen),risk_mentions=sum(x[1]=='risk' for x in seen),
                   risk_actions=sum(x[3]=='risk' for x in seen))

def main(batch,out):
    protocol=read(batch/'protocol.json')
    assert manifest(batch)==(batch/'SHA256SUMS').read_text(encoding='utf8') and protocol['lock']==locked()
    assert len(list((batch/'repeat').glob('*.gz')))==8
    for f in (batch/'repeat').glob('*.gz'):
        assert gzip.decompress(f.read_bytes())==gzip.decompress((batch/'primary'/f.name).read_bytes())
    out.mkdir(exist_ok=False)
    rows=[]; decisions=[]; changes=[]; risk=[]; checks=[]
    store=defaultdict(list)
    with patch.object(check,'NEW',(*old.NEW,*METHODS)):
        for s in TEST_STREAMS:
            state=check.views(s)
            accuracy=rv.service(s,'normal').cost.repair_gold_acc_full
            correct=np.array([at.modeled_accuracy(q,accuracy) for q in state[0].values()])
            for e in ENV:
                for m in (*BASE,*METHODS):
                    path=location(batch,s,e,m)
                    k=e,'main',m
                    item=check.inspect(path,(s,*k),state,correct)
                    store[k].append(item)
                    rows.append(check.report(k,s,[item]))
                    if m in METHODS:
                        detail,mentions=audit_decisions(path,state,item[1])
                        decisions.append(detail)
                        if m==G:
                            changes.extend(inspect_changes(batch,s,e,state,mentions))
            del state
            print('verified',s,flush=True)
    blocks={}
    for k,v in store.items():
        rows.append(check.report(k,'all',v))
        blocks[k]=np.stack([x[0].reshape(300,50,-1).sum(axis=1) for x in v])
    prior={(x['env'],x['stream'],x['method']):x for x in ag.table(old.HERE/'review/metrics.csv')}
    for row in rows:
        if row['method'] in BASE:
            original=prior[row['env'],row['stream'],row['method']]
            assert all(abs(float(original[k])-v)<1e-5 for k,v in row.items() if isinstance(v,(float,int,np.number)))
    pairs=[('pilot',(e,'main',m),(e,'main',b)) for e in ENV for m,b in
           [(G,b) for b in (*BASE,A,R)]+[(A,C),(R,C)]]
    for _,k,b in pairs:
        for s,x,y in zip(TEST_STREAMS,store[k],store[b]):
            a=x[0][:,2]; z=y[0][:,2]
            risk.append(dict(env=k[0],stream=s,target=k[2],reference=b[2],
                             new=int(((a==1)&(z==0)).sum()),avoided=int(((a==0)&(z==1)).sum())))
    contrasts=list(ag.differences(rows,pairs))
    for j,e in enumerate(ENV):
        limits=protocol['limits']
        z={r['method']:r for r in rows if r['env']==e and r['stream']=='all'}
        assert limits['unsafe'][j]==z[FULL]['unsafe']
        g=z[G]; l=z[old.LRU]
        gain=100*(1-g['mean_ms']/l['mean_ms'])
        checks.append(dict(env=e,unsafe_ok=g['unsafe']<=z[FULL]['unsafe'],net_extra=g['unsafe']-z[FULL]['unsafe'],
            speed_ok=gain>=limits['vs_lru_reduction_pct'][j],tail_ok=g['p95_ms']<=l['p95_ms'],
            per_stream_ok=all(r['mean_ms']<0 for r in contrasts if r['target']==stem((e,'main',G))
                and r['reference'].split('__')[-1] in (old.LRU,FULL) and r['stream']!='all'),
            known_stale_ok=g['known_stale']==0))
    for name,table in [('metrics',rows),('contrasts',contrasts),('decisions',decisions),('changes',changes),
                       ('risk',risk),('criteria',checks),('intervals',ag.ci(blocks,pairs))]:
        write_rows(out/(name+'.csv'),list(table))
    assert protocol['lock']==locked()
    write_json(out/'audit.json',dict(status='PASS',time=now(),source=digest(Path(__file__)),
        batch=digest(batch/'SHA256SUMS'),primary=6,diagnostic=12,old=24,repeats=2))
    seal(out)
    print('audit passed',checks,flush=True)

if __name__=='__main__':
    assert __debug__ and all(s.isalnum() for s in sys.argv[1:])
    main(HERE/sys.argv[1],HERE/sys.argv[2])
