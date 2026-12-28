"""Verify exposure thresholds from request/notice histories and compare paired full replays."""
from collections import defaultdict,Counter
from pathlib import Path
import sys,json,hashlib
import numpy as np
from sim.rekey.review import pairs
from .run import r,HERE,PREV,WINDOW,FACTOR,CHAPTER,DAY

def manifest(root):
    return {p:h for h,p in (x.split('  ',1) for x in (root/'SHA256SUMS').read_text(encoding='utf8').splitlines())}

def check(root,hashes,p):
    h=hashes[p.relative_to(root).as_posix()]
    assert r.digest(p)==h or hashlib.sha256(p.read_bytes().replace(b'\r\n',b'\n')).hexdigest()==h,p


def main(root):
    protocol=r.read(root/'design.json')
    lock=r.read(root/'locked.json')
    assert r.digest(root/'design.json')==lock['design_hash'] and r.digest(CHAPTER)==protocol['chapter']
    assert r.digest(HERE/'run.py')==protocol['script']
    assert r.digest(root/'validation.csv')==lock['grid_hash']
    ref=r.OUT
    prior=PREV/'batch'
    refs={ref:manifest(ref),prior:manifest(prior)}
    runs={(x['arm'],x['stream'],x['env']):x for x in r.readcsv(root/'test_runs.csv')}
    metrics,paired,intervals,diagnostic=[],[],[],[]
    for label,streams in [('original',r.TEST_STREAMS),('independent',r.NEW)]:
        for env in ('normal','heavy'):
            best=lock['selected'][env]['B']
            arms=['control','recent','no_history','replace','tight']+(['tuned'] if best!=2 else [])
            contrasts=[('recent','control'),('replace','control'),('replace','no_history'),('recent','replace'),('recent','tight'),('tight','control')]
            if best!=2:contrasts.append(('tuned','control'))
            def key(a):return (env,'gate',a)
            keys=list(map(key,arms))
            rows=defaultdict(list)
            arrays=defaultdict(list)
            audit=Counter()
            for s in streams:
                q,versions,_,truth,_=pairs.evidence(s)
                times=defaultdict(list)
                for u in r.lines(r.source(s)/'updates'/f'{s}_updates.jsonl'):
                    times[u['doc_id']].append(pairs.reference.timestamp(u['timestamp']))
                hot={rid:any(x['ts']-WINDOW<t<=x['ts'] for d in x['observed_doc_ids'] for t in times.get(d,())) for rid,x in q.items()}
                for arm in arms:
                    k=key(arm)
                    name=r.stem((s,env,'gate','prior_150' if arm=='tight' else 'adaptive'))
                    if arm=='tight':
                        folder=ref/'runs'
                        out=ref/'review/rows'
                        origin=ref
                    else:
                        origin=prior if arm in ('control','no_history') else root
                        folder=origin/{'control':'on','no_history':'off'}.get(arm,arm)
                        out=folder/'rows'
                    csvp=folder/(name+'.csv.gz')
                    rowp=out/(name+'.json')
                    if origin in refs:
                        for p in [csvp,rowp]:check(origin,refs[origin],p)
                    m=r.read(rowp)
                    trace=r.readcsv(csvp)
                    assert list(q)==[x['req_id'] for x in trace] and len(trace)==15000
                    b={'tight':1.5,'tuned':best}.get(arm,2)
                    targeted=arm in ('recent','replace','tuned')
                    if targeted:
                        log=runs[arm,s,env]
                        assert float(log['budget'])==b and log['doc']=='True'
                        assert (log['semantic']=='True')==(arm!='replace')
                    a=np.array([[x['kind']=='miss',x['unsafe'],x['fg_ms'],x['act'],x['rag'],x['plan']] for x in trace],float)
                    assert len(a)-a[:,:2].sum()==m['safe'] and a[:,1].sum()==m['unsafe_reuses']
                    assert abs(a[:,2].mean()-m['mean_ms'])<1e-6
                    for x in trace:
                        if x['kind']=='miss':continue
                        i,j=x['req_id'],x['source']
                        t,old=q[i],q[j]
                        assert t['domain']==old['domain'] and old['ts']<=t['ts']<old['invalid_at']
                        exposure=((t['ts']-old['ts'])*dict(r.fc.DAILY)[t['domain']]/DAY+t['notices']-old['notices'])/2
                        assert exposure<=b*(FACTOR if targeted and hot[j] else 1)+1e-10,(s,arm,i,j,exposure)
                        stale=any(versions(d,t['ts'])!=v for d,v in old['versions'].items())
                        assert int(x['stale'])==stale and int(x['unsafe'])==(stale or truth[i][0]!=truth[j][0])
                        if arm=='control':
                            binname='above_one' if exposure>1 else 'at_most_one'
                            audit[binname,hot[j],'hits']+=1
                            audit[binname,hot[j],'stale']+=int(stale)
                    rows[k].append(m)
                    arrays[k].append(a)
                    metrics.append(pairs.metric(s,k,[m],a))
                for x,y in contrasts:
                    paired.append(pairs.pair(s,'freshness',key(x),key(y),arrays[key(x)][-1],arrays[key(y)][-1]))
            for binname in ['at_most_one','above_one']:
                for hot0 in [True,False]:
                    n=audit[binname,hot0,'hits']
                    bad=audit[binname,hot0,'stale']
                    diagnostic.append(dict(sample=label,env=env,exposure=binname,recent=hot0,hits=n,stale=bad,stale_pct=100*bad/n if n else None))
            dense={k:np.concatenate(arrays[k]) for k in keys}
            for k in keys:metrics.append(pairs.metric(label,k,rows[k],dense[k]))
            cs=[('freshness',key(x),key(y)) for x,y in contrasts]
            totals=[pairs.pair(label,kind,x,y,dense[x],dense[y]) for kind,x,y in cs]
            paired.extend(x.copy() for x in totals)
            pairs.bootstrap(keys,dense,cs,totals)
            for item in totals:
                for size in protocol['bootstrap_blocks']:
                    row={q:item[q] for q in ['sample','env','target','reference']}
                    row['block']=size
                    for q in ['delta_ms','safe100','risk100','saved_pct']:
                        for end in ['lo','hi']:row[q+'_'+end]=item[f'{q}_{size}_{end}']
                    intervals.append(row)
            print(label,env,'verified',len(arms)*45000,flush=True)
    for name,items in [('metrics',metrics),('paired',paired),('intervals',intervals),('diagnostic',diagnostic)]:
        r.table(root/(name+'.csv'),items)
    r.dump(root/'audit.json',dict(analysis=r.digest(Path(__file__)),reference=r.digest(ref/'SHA256SUMS'),
           ablation=r.digest(prior/'SHA256SUMS'),tested=len(runs),date=r.fc.now()))
    r.fc.seal(root)


if __name__=='__main__':
    if not __debug__ or not sys.argv[1].isidentifier():raise ValueError()
    main(HERE/sys.argv[1])
