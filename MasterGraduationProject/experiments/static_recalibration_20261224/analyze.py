"""Paired statistics, including original per-stream constraints, computed after locking."""
from .evaluate import *
from sim.rekey.review import pairs
from sim.online_cluster import extract_online_query_slots
from collections import defaultdict

def load_arm(root,job,arm):
    folder=root/'test' if arm=='static' else HIST/arm
    p=folder/r.stem(job)
    if arm=='on':
        original=r.OUT/'runs'/p.name
        for ext in EXTS:
            with gzip.open(original.with_suffix(ext)) as a,gzip.open(p.with_suffix(ext)) as b:
                assert a.read()==b.read()
    data=r.readcsv(p.with_suffix('.csv.gz'))
    values=np.array([[z['kind']=='miss',z['unsafe'],z['fg_ms'],z['act'],z['rag'],z['plan']] for z in data],dtype=float)
    assert np.array_equal(values,np.load((folder/'rows'/p.name).with_suffix('.npy')))
    stats=r.read((folder/'rows'/p.name).with_suffix('.json'))
    assert stats['safe']==len(data)-int(values[:,:2].sum())
    return values,stats,[z['req_id'] for z in data],data

def tags(rows,fields):
    out=Counter()
    for x in rows:
        if x['kind']=='miss':continue
        who='exact'
        if x['kind']=='semantic':
            u,v=fields[x['source']],fields[x['req_id']]
            who='unknown' if not (u and v) else 'match' if u==v else 'conflict'
        out[who+('_unsafe' if int(x['unsafe']) else '_safe')]+=1
    return out

def main(root):
    sel=check_sources(root)
    t=root/'test'
    lock=r.read(t/'frozen.json')
    assert lock['selection']==r.digest(root/'selection.json') and lock['script']==r.digest(HERE/'evaluate.py')
    assert len(r.readcsv(t/'verified.csv'))==12 and len(r.readcsv(root/'prior/verified.csv'))==2
    metrics=[];changes=[];intervals=[];details=[];eligibility=[]
    arms=('static','on','off')
    for group,streams in [('original',r.TEST_STREAMS),('independent',r.NEW)]:
        for e in r.ENV:
            keys=[(e,'gate',k) for k in arms]
            arr=defaultdict(list);stats=defaultdict(list)
            grouped=Counter()
            def report(sample,data,rows):
                for k in keys:
                    item=pairs.metric(sample,k,rows[k],data[k])
                    metrics.append(item)
                    assert item['safe']+item['unsafe_reuses']+item['resp']==item['n']
                comparisons=[]
                for ref in keys[1:]:
                    line=pairs.pair(sample,'static vs '+ref[-1],keys[0],ref,data[keys[0]],data[ref])
                    line['within']=int(line['bad_change']<=0)
                    line['improves']=int(line['within'] and line['safe_change']>0)
                    changes.append(line)
                    comparisons.append(line.copy())
                if sample==group:
                    pairs.bootstrap(keys,data,[('rule',keys[0],q) for q in keys[1:]],comparisons)
                    for v in comparisons:
                        for bs in collect.PROTOCOL['blocks']:
                            summary=dict(sample=sample,env=e,reference=v['reference'],block=bs)
                            for field in ('safe100','risk100','delta_ms','saved_pct'):
                                for bound in ('lo','hi'):
                                    summary[field+'_'+bound]=v[f'{field}_{bs}_{bound}']
                            intervals.append(summary)
            for s in streams:
                job=(s,e,'gate','adaptive')
                ids=None;types={}
                fields={x['req_id']:extract_online_query_slots(x['query_text'],x['domain']).subject_terms for x in r.requests(s)}
                for k in keys:
                    a,stat,ids0,rows=load_arm(root,job,k[-1])
                    assert ids is None or ids==ids0
                    ids=ids0
                    arr[k].append(a);stats[k].append(stat)
                    types[k]=tags(rows,fields)
                    assert sum(types[k].values())==stat['safe']+stat['unsafe_reuses']
                    details.append(dict(stream=s,env=e,arm=k[-1],**types[k]))
                report(s,{k:arr[k][-1] for k in keys},{k:[stats[k][-1]] for k in keys})
                grouped.update(types[keys[0]])
                grouped.subtract(types[keys[1]])
            report(group,{k:np.concatenate(arr[k]) for k in keys},stats)
            grouped_rows=[x for x in changes if x['sample'] in streams and x['env']==e and x['reference']=='on']
            assert len(grouped_rows)==3
            eligibility.append(dict(group=group,env=e,within=sum(x['within'] for x in grouped_rows),
                  improved=sum(x['improves'] for x in grouped_rows),**grouped))
    for name,rows in [('metrics',metrics),('paired',changes),('intervals',intervals),('subjects',details),('groups',eligibility)]:
        r.table(root/(name+'.csv'),rows)
    assert r.digest(CHAPTER)==r.read(root/'protocol.json')['chapter']
    r.dump(root/'audit.json',dict(chapter=r.digest(CHAPTER),selected=sel['params'],test_jobs=12,
             checks='validation controls vs archive, tool costs and cache provenance, task and version recomputation, no feedback, exact trace pairing, static semantic bounds',
             script=r.digest(Path(__file__)),prior_check=r.digest(HERE/'check_prior.py'),
             blocks=collect.PROTOCOL['blocks'],draws=collect.PROTOCOL['draws'],finished=r.fc.now()))
    r.fc.seal(root)
    print(eligibility)

if __name__=='__main__':main(HERE/sys.argv[1])
