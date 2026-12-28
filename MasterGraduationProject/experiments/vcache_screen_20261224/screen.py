"""Post-process immutable observer logs. No score or simulator writes."""
from .replay import HERE, SH, TASKS, EXTS, f, r, sched, sha
from collections import defaultdict, Counter
from functools import lru_cache
from bisect import bisect_right
from sim.online_cluster import extract_online_query_slots
import gzip, json, sys, csv
from types import SimpleNamespace as Obj

@lru_cache(None)
def key(text, domain):
    return extract_online_query_slots(text,domain).hard_param_key()

@lru_cache(1)
def metadata(s):
    out={}
    qfile=f.paths(s,'primary')[0]
    f.verify(qfile)
    with qfile.open(encoding='utf-8-sig') as h:
        for x in map(json.loads,h):
            e=x['eval_only']
            out[x['req_id']]=Obj(t=sched.secs(x['timestamp']),text=x['query_text'],domain=x['domain'],
                perm=x['permission'],snap=x['snapshot']['index'],act='act' in x['obj_types'],
                key=key(x['query_text'],x['domain']),task=e['task_id'],gold=e['gold_doc_ids'])
            assert 'rag' in x['obj_types']
    return out

def band(sim):return 'main' if sim>=.92 else 'extension'
def readgz(path):
    with gzip.open(path,'rt',encoding='utf8') as h:
        return list(map(json.loads,h))

@lru_cache(None)
def manifest():
    return {k:v for v,k in (line.split('  ',1) for line in (sched.HERE/'SHA256SUMS').read_text().splitlines())}

def screen(root,s,seed):
    _,_,p=sched.locate(root,s,seed,'primary')
    _,path,ref=sched.locate(SH,s,seed,'primary')
    verified=f.read(p.with_suffix('.verified'))
    assert f.digest(p.with_suffix('.obs.gz'))==verified['observed']
    for z in [path,*[ref.with_suffix(e) for e in EXTS]]:
        assert f.digest(z)==manifest()[z.relative_to(sched.HERE).as_posix()]
    for e in EXTS:assert sha(p.with_suffix(e))==verified[e]
    meta=metadata(s)
    policy=r.val.gate(2)
    times=defaultdict(list)
    updates={}
    for x in f.read(path):
        times[x['doc_id']].append(sched.eff(x))
        updates[x['event_id']]=x
    def stale(a,b):
        return any(meta[a].t<t<=meta[b].t for d in meta[a].gold for t in times[d])
    def truth(a,b):
        same=meta[a].task==meta[b].task
        return ('stale' if same else 'both') if stale(a,b) else ('valid' if same else 'conflict')
    log=readgz(p.with_suffix('.obs.gz'))
    trace={x['req_id']:x for x in r.readcsv(p.with_suffix('.csv.gz'))}
    actions={x[2]:x[0] for x in readgz(p.with_suffix('.events.gz')) if x[0] in ('miss','hit')}
    tools=defaultdict(set)
    for x in readgz(p.with_suffix('.tools.gz')):tools[x['req_id']].add(x['tool'])
    q={}; finish={}; visits=defaultdict(list); candidates=[]
    drops={}; doc=defaultdict(list); notices=defaultdict(list); snaps=[]
    end=len(log)
    def record_loss(a,i,why):
        drops.setdefault(a,(i,why))
    def loss(a):return drops.get(a,(end,'end'))
    for i,x in enumerate(log):
        t,k,who=x[:3]
        if k=='s':snaps.append(i)
        elif k=='u':
            u=updates[who]
            assert t==sched.notice(u) and x[3:5]==[u['doc_id'],u['domain']]
            doc[x[3]].append(i);notices[x[4]].append(i)
            for a in x[5]:record_loss(a,i,'invalidation')
        elif k=='f':
            assert who not in finish and q[who].kind=='miss'
            assert abs(t-q[who].t-float(trace[who]['fg_ms'])/1000)<1e-5
            finish[who]=(i,x[3])
            for a,why in x[4]:record_loss(a,i,why)
        else:
            assert k=='q'
            _,_,b,kind,a,gen,sim,subject,snap,stamp,earliest,docs=x
            mb=meta[b]; row=trace[b]
            assert mb.t==t and mb.snap==snap and kind==row['kind']
            assert (stamp,earliest)==policy.window(mb.domain,t,len(notices[mb.domain]))
            assert (kind=='miss' and mb.act)==(b in actions)
            assert ('sql' in tools[b])==(actions.get(b)=='miss')
            assert kind=='miss' or not tools[b]
            q[b]=Obj(t=t,i=i,stamp=stamp,docs=set(docs),kind=kind,sim=sim,a=a)
            if a:
                assert finish[a][1]==gen>0 and loss(a)[0]>i and q[a].stamp>=earliest
                assert meta[a].domain==mb.domain and meta[a].snap==snap
            if kind=='semantic':
                assert a==row['source'] and sim>=.92
                assert int(row['stale'])==int(stale(a,b))
                assert int(row['unsafe'])==int(truth(a,b)!='valid')
            if not a or sim<.88:continue
            match=meta[a].key==mb.key
            ok=match and subject is not False
            reason=('params' if not match else 'floor' if sim<.92 else 'subject' if subject is False
                    else 'score' if kind=='miss' else 'allow')
            assert kind!='semantic' or (ok and reason=='allow')
            rec=dict(A=a,B=b,genA=gen,sim=sim,band=band(sim),param=int(match),
                     subject={None:'unknown',True:'match',False:'conflict'}[subject],
                     eligible=int(ok),reason=reason,decision=kind)
            candidates.append(rec)
            if ok:visits[a].append(b)
    assert len(q)==len(trace)==15000 and sum(map(len,notices.values()))==200
    assert all(a in finish for a in actions)
    def next_after(indices,i):
        pos=bisect_right(indices,i)
        return indices[pos] if pos<len(indices) else end
    def usable(a,b,i):
        domain=meta[a].domain
        t=log[i][0] if i<end else sched.H
        n=bisect_right(notices[domain],i)
        return min(q[a].stamp,q[b].stamp)>=policy.window(domain,t,n)[1]
    def sql(a):
        return {'miss':'call','hit':'cache',None:'absent'}[actions.get(a)]
    pairs=[]; chains=[]
    for c in candidates:
        if not c['eligible'] or c['decision']!='miss':continue
        a,b=c['A'],c['B']
        start,g=finish[b]
        da,wa=loss(a);db,wb=loss(b)
        # Stop at the first notice about any observed dependency, even after eviction.
        stop=min([next_after(snaps,q[a].i)]+[next_after(doc[d],q[z].i) for z in (a,b) for d in q[z].docs])
        sameperm=meta[a].perm==meta[b].perm
        both=meta[a].act and meta[b].act
        label=truth(a,b)
        live=da>start and start<stop and usable(a,b,start)
        local=live and both and sameperm
        share=local and g>0 and label=='valid'
        # B is not a source for negative evidence. A may hold its own observation.
        alive_end=(da==end or (share and wa=='capacity' and db==end))
        censor=bool(local and stop==end and usable(a,b,end) and alive_end)
        rec=dict(**c,finish_s=log[start][0],genB=g,sqlA=sql(a),sqlB=sql(b),
            domain=meta[a].domain,task=meta[a].task,tsA=q[a].t,tsB=q[b].t,
            ragA='call' if 'rag' in tools[a] else 'cache',ragB='call' if 'rag' in tools[b] else 'cache',
            both_sql=int(both),same_perm=int(sameperm),same_docs=int(q[a].docs==q[b].docs),
            label=label,live=int(live),local=int(local),share=int(share),censored=int(censor),
            lossA=wa,lossB=wb if g else 'no_write')
        count=Counter()
        if live:
            for src in (a,b):
                if src==b and not share:continue
                for z in visits[src]:
                    j=q[z].i
                    if j<=start or j>=stop or not usable(a,b,j):continue
                    if src==a:scope='local' if local else 'other'
                    elif j<da:scope='resident'
                    elif wa=='capacity':scope='capacity'
                    else:continue
                    assert j<loss(src)[0] and q[z].a==src
                    count[scope]+=1
                    chains.append(dict(A=a,B=b,C=z,band=c['band'],target=band(q[z].sim),scope=scope,
                        later_s=q[z].t,sim=q[z].sim,decision=q[z].kind,label=truth(src,z),
                        third=int(meta[z].text not in (meta[a].text,meta[b].text)),
                        scope_match=int(meta[z].perm==meta[a].perm),later_sql=int(meta[z].act),
                        calls=int(sql(a)=='call' and sql(b)=='call'),b_call=int(sql(b)=='call'),
                        both_rag=int(rec['ragA']==rec['ragB']=='call'),same_docs=rec['same_docs'],
                        original_label=label,source=src))
        pairs.append(dict(**rec,**{'n_'+k:count[k] for k in ['other','local','resident','capacity']}))
    baseline=Counter((x['kind'],int(x['unsafe'])) for x in trace.values())
    return candidates,pairs,chains,dict(exact=baseline['exact',0]+baseline['exact',1],
        semantic=baseline['semantic',0]+baseline['semantic',1],safe=baseline['exact',0]+baseline['semantic',0],
        unsafe=baseline['exact',1]+baseline['semantic',1],stale=sum(int(x['stale']) for x in trace.values()))

def export(root,out):
    out.mkdir()
    stats=[]
    for s,seed in sorted(TASKS):
        import time
        marker=sched.locate(root,s,seed,'primary')[2].with_suffix('.verified')
        for _ in range(150):
            if marker.exists():break
            time.sleep(2)
        candidates,pairs,chains,base=screen(root,s,seed)
        stats.append(dict(stream=s,seed=seed,**base,candidates=len(candidates),pairs=len(pairs),chains=len(chains)))
        for tag,rows in zip(('candidates','pairs','chains'),(candidates,pairs,chains)):
            with gzip.open(out/f'{s}_{seed}_{tag}.csv.gz','xt',encoding='utf-8-sig',newline='',compresslevel=1) as h:
                w=csv.DictWriter(h,fieldnames=rows[0])
                w.writeheader();w.writerows(rows)
        print(s,seed,len(pairs),len(chains),flush=True)
    f.table(out/'counts.csv',stats)

if __name__=='__main__':export(HERE/sys.argv[1],HERE/sys.argv[2])
