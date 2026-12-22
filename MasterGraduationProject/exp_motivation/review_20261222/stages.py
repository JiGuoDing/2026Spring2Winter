"""Recompute stage counts using requests and charges, then audit every SQL generation."""
from .common import *
from sim.rekey.runtime import Catalog,signature
from sim.rekey.check import provenance
from sim.rekey.base import SQL
def negatives():
    a=lines(V12_DIR/'paraphrases_2400.jsonl')
    c=Catalog(a)
    t=[r['query_text'] for r in a if r['task_id']=='q061']
    r=dict(query_text=t[0],obj_types=['act'],permission='staff')
    k=c(r,'s0')
    assert k and k==c(dict(r,query_text=t[1]),'s0')
    assert k!=c(dict(r,permission='restricted'),'s0') and k!=c(r,'s1')
    assert not c(dict(r,query_text=''), 's0') and not c(dict(r,obj_types=[]),'s0')
    assert len(set(map(signature,SQL.values())))==len(SQL)==140
    for mid in ([],[('write',2,'a',1,'key','staff','s0'),('drop',3,'a',2,1,'capacity')]):
        try:
            provenance([('miss',1,'a'),*mid,('hit',4,'b','a',2,1,'key','staff','s0')],
                 {x:('sql','staff','s0') for x in 'ab'},{x:('q','hash') for x in 'ab'})
        except (KeyError,AssertionError): continue
        raise ValueError('nonresident result accepted')
def main():
    negatives()
    rows=[]
    (D/'stages').mkdir()
    for s,e,_,method in JOBS:
        p=OUT/'runs'/stem((s,e,'gate',method))
        verify(p,s,e)
        raw={r['req_id']:r for r in requests(s)}
        cat=Catalog(lines(source(s)/'paraphrases_2400.jsonl'))
        log=readcsv(p.with_suffix('.csv.gz'))
        meta=read(p.with_suffix('.json'))
        hits=meta['simulator']['hits']
        sources={}
        with gzip.open(p.with_suffix('.events.gz'),'rt') as f:
            for op,t,i,*args in map(json.loads,f):
                if op=='hit':
                    j,wb,g,*token=args
                    for q in (raw[i],raw[j]):
                        assert tuple(token)==cat(q,q['snapshot']['index'])
                    assert raw[i]['eval_only']['task_id']==raw[j]['eval_only']['task_id']
                    sources[i]=(j,wb,t,g)
        assert set(raw)=={x['req_id'] for x in log}
        counts=Counter()
        detail=[]
        for x in log:
            i=x['req_id']
            r=raw[i]
            miss=x['kind']=='miss'
            counts['requests']+=1
            counts['miss']+=miss
            counts['unsafe_answer']+=int(x['unsafe'])
            d=dict(req=i,kind=x['kind'])
            used=[]
            for k in ('plan','rag','act'):
                reach=miss and k in r['obj_types']
                billed=int(x[k] or 0)
                assert billed in (0,1) and billed<=reach
                d[k]='skip' if not reach else 'execute' if billed else 'reuse'
                counts[k+'_eligible']+=reach
                counts[k]+=reach-billed
                counts[k+'_calls']+=billed
                if reach and not billed: used.append(k)
            assert (i in sources)==('act' in used)
            counts['any']+=bool(used)
            counts['multi']+=len(used)>1
            if i in sources:
                j,wb,t,g=sources[i]
                cross=int(raw[j]['query_text']!=r['query_text'])
                counts['cross']+=cross
                d.update(sql_source=j,written=wb,lookup=t,generation=g,cross=cross)
            detail.append(d)
        for k in ('act','plan','rag'):
            assert counts[k]==hits[k] and counts[k+'_eligible']==hits[k+'_eligible']
            assert counts[k+'_calls']==meta['row']['sql' if k=='act' else k]
        assert counts['miss']==meta['row']['resp']
        table(D/'stages'/(p.name+'.csv'),detail)
        rows.append(dict(group='independent' if s in NEW else 'original',env=e,method=method,stream=s,**counts))
    table(D/'stages.csv',rows)
    totals=[]
    for g,e,m in dict.fromkeys((r['group'],r['env'],r['method']) for r in rows):
        a=[r for r in rows if (r['group'],r['env'],r['method'])==(g,e,m)]
        assert len(a)==3
        t={k:sum(r[k] for r in a) for k in a[0] if isinstance(a[0][k],int)}
        for key,den in [('plan','plan_eligible'),('rag','rag_eligible'),('act','act_eligible'),('any','miss'),('act','requests')]:
            v=[100*r[key]/r[den] for r in a]
            label=key+'_per_'+den
            t.update({label:round(100*t[key]/t[den],4),label+'_min':round(min(v),4),label+'_max':round(max(v),4)})
        totals.append(dict(group=g,env=e,method=m,**t))
        print(g,e,m,t['act'],t['act_eligible'],t['any'],t['miss'])
    table(D/'totals.csv',totals)
if __name__=='__main__':main()
