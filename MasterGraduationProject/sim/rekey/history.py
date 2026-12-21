"""Conservative bounds. A nominal earlier arrival is not proof of a committed source."""
from .base import *
def audit(s):
    req=requests(s)
    info={x['req_id']:((x['act_key'],x['permission'],x['snapshot']['index']),x['eval_only']['task_id'],
          x['eval_only']['truth_value_hash'],'act' in x['obj_types'],x['timestamp']) for x in req}
    assert len(info)==15000
    out=[]
    for d in (old.OLD,old.EXP):
        for job in read(d/'protocol.json')['jobs']:
            if job[0]!=s or (d==old.OLD and job[2]!='gate'):continue
            p=d/'runs'/stem(job)
            rows=readcsv(p.with_suffix('.csv.gz'))
            assert len(rows)==len(info) and {x['req_id'] for x in rows}==info.keys()
            with gzip.open(p.with_suffix('.tools.gz'),'rt') as f:
                bill=Counter((x['req_id'],x['tool']) for x in map(json.loads,f))
            assert bill==Counter((x['req_id'],tool) for x in rows for col,tool in [('act','sql'),('rag','rag')] if x[col]=='1')
            first=defaultdict(dict)
            for rid,t in bill:
                if t=='sql':
                    k,q,h,a,ts=info[rid]
                    assert a
                    for name in (SQL[q],h):
                        first[k][name]=min(ts,first[k].get(name,ts))
            c=Counter(dict(hit=0,whole=0,future_only=0,unresolved=0,charged=0))
            for x in rows:
                rid=x['req_id']
                k,q,h,a,ts=info[rid]
                if x['kind']!='miss' or not a:
                    assert (rid,'sql') not in bill
                    continue
                if (rid,'sql') in bill:
                    c['charged']+=1
                    continue
                c['hit']+=1
                assert first[k]
                earliest=min(first[k].get(SQL[q],'~'),first[k].get(h,'~'))
                label='whole' if earliest=='~' else 'future_only' if earliest>ts else 'unresolved'
                c[label]+=1
                if job==['v1_test_4','normal','main',old.COMBINED] and rid in ('r000072','r000084'):
                    dump(OUT/(rid+'.json'),dict(key=k,query=q,sql=SQL[q],label=label,
                         candidates=[(rr,info[rr][1],info[rr][4],SQL[info[rr][1]]) for rr,t in bill if t=='sql' and info[rr][0]==k]))
            out.append(dict(stream=s,env=job[1],case=job[2],method=job[3],**c))
    assert len(out)==93
    return out
if __name__=='__main__':
    from concurrent.futures import ProcessPoolExecutor
    OUT.mkdir(exist_ok=False)
    dump(OUT/'historical.json',check_history())
    with ProcessPoolExecutor(3) as workers:
        rows=sum(workers.map(audit,TEST_STREAMS),[])
    table(OUT/'historical.csv',rows)
    for method,expected in [('adaptive',[(1094,5809),(1082,5816)]),(old.LRU,[(2674,9109),(2674,9112)]),(old.COMBINED,[(2095,5417),(3811,7631)])]:
        for e,pair in zip(ENV,expected):
            group=[r for r in rows if r['method']==method and r['env']==e and r['case'] in ('main','gate')]
            got=tuple(sum(r[k] for r in group) for k in ('whole','hit'))
            print(method,e,got,flush=True)
            assert got==pair
