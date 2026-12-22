"""Freeze candidates from online observations. Open offline labels only in score()."""
from .common import *
from sim.contracts import PERM_RANK
from sim.online_cluster import verify_lightweight_subject_consistency as subjects
from collections import OrderedDict
import numpy as np

def freeze():
    dest=D/'driver'
    param=read(dest/'parameters.json')
    trace=readcsv((dest/stem(DRIVER)).with_suffix('.csv.gz'))
    observed={r['req_id']:r['kind'] for r in trace}
    assert set(observed.values())=={'exact','miss'}
    b=bundle(S)
    q={r['req_id']:{k:r[k] for k in ('query_text','domain','permission','timestamp','snapshot')}
        for r in requests(S)}
    writes=readcsv(dest/'writes.csv')
    events=[(seconds(r['timestamp']),2,n,i) for n,(i,r) in enumerate(q.items())]
    events.extend((float(w['written']),1,int(w['seq']),w) for w in writes)
    events.extend((seconds(u['timestamp']),0,n,(u['doc_id'],u['new_ver']))
                  for n,u in enumerate(b.get_updates(S)))
    version=defaultdict(lambda:1)
    pool=OrderedDict()
    at_start={}
    snap=None
    out=[]
    for t,kind,n,item in sorted(events):
        if kind==0:
            doc,v=item
            assert v>version[doc]
            version[doc]=v
            continue
        if kind==1:
            i=item['req']
            r=q[i]
            assert observed[i]=='miss' and seconds(r['timestamp'])==float(item['arrival'])<=t
            assert r['snapshot']['index']==snap
            docs=item['docs'].split('|')
            assert all(at_start[i].get(d,1)==version[d] for d in docs)
            k=r['query_text'],r['permission']
            pool[k]=(i,t,docs)
            pool.move_to_end(k)
            if len(pool)>param['slots']:pool.popitem(last=False)
            continue
        i=item
        r=q[i]
        if r['snapshot']['index']!=snap:
            pool.clear()
            snap=r['snapshot']['index']
        at_start[i]=dict(version)
        k=r['query_text'],r['permission']
        z=dict(req=i,t=t,status=observed[i])
        out.append(z)
        if z['status']=='exact':
            if k in pool:pool.move_to_end(k)
            continue
        vec=b.emb_map[k[0]]
        top=-2
        for (txt,perm),(j,wb,docs) in pool.items():
            if txt==k[0] or PERM_RANK[perm]>PERM_RANK[k[1]] or q[j]['domain']!=r['domain']:continue
            similarity=float(np.dot(vec,b.emb_map[txt]))
            if similarity>top:
                top=similarity
                chosen=j,wb,docs
        if top<param['threshold']:
            z['status']='below' if top>-2 else 'empty'
            continue
        j,wb,docs=chosen
        assert q[j]['snapshot']['index']==snap and wb<=t
        subject=subjects(r,q[j]['query_text'],q[j]['domain'])
        changes=[d for d in docs if version[d]!=at_start[j].get(d,1)]
        z.update(status='candidate',source=j,start=seconds(q[j]['timestamp']),written=wb,
            permission_equal=int(r['permission']==q[j]['permission']),cosine=top,
            subject='unknown' if subject is None else 'match' if subject else 'different',
            docs='|'.join(docs),notified='|'.join(changes),visible_ok=int(not changes))
    assert len(out)==15000
    table(D/'candidates.csv',out)

def score():
    events=bundle(S).get_updates(S)
    bydoc=defaultdict(list)
    for u in events:
        f=seconds(u['eval_only']['effective_at'])
        n=seconds(u['timestamp'])
        assert f<=n
        bydoc[u['doc_id']].append((f,n,u['event_id'],u['new_ver']))
    for changes in bydoc.values():
        assert [x[-1] for x in sorted(changes)]==sorted(x[-1] for x in changes)
    labels={r['req_id']:r['eval_only'] for r in requests(S)}
    day=[r for r in readcsv(D/'candidates.csv') if 86400<=float(r['t'])<172800]
    counts=Counter(r['status'] for r in day)
    dump(D/'population.json',dict(day=len(day),**counts))
    rows=[]
    for r in day:
        if r['status']!='candidate':continue
        src=labels[r['source']]
        current=labels[r['req']]
        obs=set(r['docs'].split('|'))
        gold=set(src['gold_doc_ids'])
        a,t=float(r['start']),float(r['t'])
        def changed(ds):
            return {eid for d in ds for f,n,eid,_ in bydoc[d] if a<f<=t}
        after={eid for d in obs&gold for f,n,eid,_ in bydoc[d] if a<f<=t<n}
        stale=changed(gold)
        instant=changed(obs)
        mismatch=src['task_id']!=current['task_id']
        subject=r['subject']=='match'
        visible=subject and bool(int(r['visible_ok']))
        delayed=visible and bool(after)
        rows.append(dict(**r,mismatch=int(mismatch),stale=int(bool(stale)),unsafe=int(mismatch or bool(stale)),
                  stale_ids='|'.join(sorted(stale)),instant_ids='|'.join(sorted(instant)),
                  missing_ids='|'.join(sorted(stale-instant)),delay_ids='|'.join(sorted(after)),
                  similarity=1,subject_ok=int(subject),visible=int(visible),instant=int(subject and not instant),
                  attributable=int(delayed),delay_only=int(delayed and not mismatch and stale==after)))
    table(D/'risk_detail.csv',rows)
    result=[]
    for key in ('similarity','subject_ok','visible','instant'):
        accepted=[r for r in rows if r[key]]
        bad=sum(r['unsafe'] for r in accepted)
        good=len(accepted)-bad
        result.append(dict(rule=key,total=len(day),candidates=len(rows),accepted=len(accepted),safe=good,unsafe=bad,
            mismatch=sum(r['mismatch'] for r in accepted),stale=sum(r['stale'] for r in accepted),
            both=sum(r['mismatch']*r['stale'] for r in accepted),
            lost=sum(1-r['unsafe'] for r in rows)-good,good_per100=round(100*good/len(day),4),
            bad_per100=round(100*bad/len(day),4),bad_pct=round(100*bad/len(accepted),4) if accepted else None))
    table(D/'risk.csv',result)
    print(counts,Counter(r['subject'] for r in rows),sum(r['attributable'] for r in rows),sum(r['delay_only'] for r in rows))
    for r in result:print(r)
if __name__=='__main__':
    freeze()
    score()
