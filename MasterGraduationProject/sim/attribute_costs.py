"""Attribute tool work to direct answer reuse and to intermediate reuse on paired requests."""
from collections import Counter
import csv,gzip,sys,hashlib
from pathlib import Path
import numpy as np

from .formal_costs import (TEST_STREAMS,V12_DIR,FULL,PRIORITY,ENV,SET,PROFILE,guard,now,service,
                           stem,write_rows,write_json,read,digest,manifest,seal)
from .review_costs import loads,lines
from .aggregate_costs import table

def modeled_accuracy(q,base):
    # Independent reconstruction of the frozen simulator's modeled accuracy labels.
    difficulty='nested_agg' if 'plan' in q['obj_types'] else 'join' if 'act' in q['obj_types'] else 'single_table'
    p=base+dict(single_table=.18,join=.12,nested_agg=.05)[difficulty]
    token=f"{SET['model']}|{q['eval_only']['task_id']}|{difficulty}|fresh".encode()
    return int(hashlib.blake2b(token,digest_size=8).hexdigest(),16)/2**64<max(.55,min(.96,p))
def get(folder,key,ids,invoice,eligible):
    p=folder/stem(key)
    with gzip.open(p.with_suffix('.csv.gz'),'rt',encoding='utf8') as f:
        items=list(csv.DictReader(f))
    assert [x['req_id'] for x in items]==ids
    hit=np.array([x['kind']!='miss' for x in items])
    unsafe=np.array([int(x['unsafe']) for x in items],bool)
    values=dict(hit=hit,safe=hit&~unsafe,unsafe=unsafe,stale=np.array([x['stale']=='1' for x in items]),
                correct=np.array([x['accurate']=='1' for x in items]))
    for k,name in [('plan','plan'),('rag','rag'),('sql','act')]:
        on=~hit&eligible[k]
        calls=np.array([int(x[name]) for x in items],bool)
        assert not (calls&~on).any()
        values[k]=calls
        values[k+'_reuse']=on&~calls
        values[k+'_ms']=np.array([float(x[name+'_ms']) for x in items])
    values['resp_ms']=np.array([float(x['resp_ms']) for x in items])
    values['latency']=np.array([float(x['fg_ms']) for x in items])
    values['direct_ms']=values['latency']*hit
    idx={k:i for i,k in enumerate(ids)}
    service=np.zeros(len(ids))
    for x in lines(p.with_suffix('.tools.gz')):
        if x['tool']=='sql':
            service[idx[x['req_id']]]=x['ms']
    values['invoice_sql']=values['sql']&invoice
    values['long_sql']=service>=5000
    values['invoice_ms']=service*invoice
    values['other_sql_ms']=service*~invoice
    values['long_ms']=service*values['long_sql']
    return values

def scalar(x):
    return float(x.sum()) if x.dtype.kind=='f' else int(x.sum())

def transitions(a,b):
    buckets={'both_miss':~a['hit']&~b['hit'],'both_hit':a['hit']&b['hit'],
             'target_only_hit':a['hit']&~b['hit'],'reference_only_hit':~a['hit']&b['hit']}
    assert (sum(buckets.values())==1).all()
    out=Counter()
    for name,mask in buckets.items():
        out[name]=int(mask.sum())
        for k in ['sql','rag','plan','long_sql','unsafe','latency','invoice_ms']:
            out[name+'_'+k]=scalar(a[k][mask])-scalar(b[k][mask])
    for kind in ['safe','unsafe','correct','stale']:
        out[kind+'_new']=int((a[kind]&~b[kind]).sum())
        out[kind+'_lost']=int((~a[kind]&b[kind]).sum())
    return out

def main(dest,metrics,out):
    assert __debug__ and guard()['profile']==digest(PROFILE/'SHA256SUMS')
    assert manifest(dest)==(dest/'SHA256SUMS').read_text(encoding='utf8')
    assert manifest(metrics)==(metrics/'SHA256SUMS').read_text(encoding='utf8')
    index={(x['stream'],x['env'],x['case'],x['method']):x for x in table(metrics/'metrics.csv')}
    out.mkdir(exist_ok=False)
    count=[]; pairs=[]
    tasks={x['query_text']:x['task_id'] for x in loads(V12_DIR/'paraphrases_2400.jsonl')}
    inv={x['key'] for x in read(PROFILE/'protocol.json')['sql'] if x['invoice']}
    for s in TEST_STREAMS:
        requests=list(loads(V12_DIR/f'streams/{s}.jsonl'))
        base=service(s,'normal').cost.repair_gold_acc_full
        assert np.isfinite(base)
        acc=np.array([modeled_accuracy(q,base) for q in requests])
        ids=[q['req_id'] for q in requests]
        invoice=np.array([tasks[q['query_text']] in inv for q in requests])
        eligible={k:np.array([field in q['obj_types'] for q in requests])
                 for k,field in [('plan','plan'),('sql','act'),('rag','rag')]}
        for env in ENV:
            for case in ('gate','main','prior','historic'):
                data={}
                for key in index:
                    if key[:3]!=(s,env,case):
                        continue
                    m=key[-1]
                    z=get(dest/'runs',key,ids,invoice,eligible)
                    assert np.array_equal(z['correct'],acc&~z['unsafe']),key
                    data[m]=z
                    row=index[key]
                    vals={k:scalar(v) for k,v in z.items()}
                    for k in ['safe','unsafe','correct','sql','rag','plan','long_sql']:
                        assert vals[k]==int(row[k])
                    for k in ['rag_ms','plan_ms','resp_ms','direct_ms']:
                        assert abs(vals[k]/15000-float(row[k]))<1e-6
                    assert abs(vals['sql_ms']/15000-float(row['act_ms']))<1e-6
                    count.append(dict(env=env,case=case,method=m,stream=s,**vals))
                targets=['adaptive'] if case=='gate' else [FULL,PRIORITY]
                for target in targets:
                    for ref in data:
                        if target==ref or (target==PRIORITY and ref!=FULL) or ref==PRIORITY:
                            continue
                        pairs.append(dict(env=env,case=case,target=target,reference=ref,stream=s,
                                          **transitions(data[target],data[ref])))
    for name,items,labels in [('work',count,['env','case','method']),
                              ('transitions',pairs,['env','case','target','reference'])]:
        groups={}
        for x in items:
            key=tuple(x[k] for k in labels)
            group=groups.setdefault(key,Counter())
            group.update({k:v for k,v in x.items() if k!='stream' and k not in labels})
        items.extend(dict(zip(labels,key),stream='all',**v) for key,v in groups.items())
        write_rows(out/(name+'.csv'),items)
    write_json(out/'audit.json',dict(status='PASS',end=now(),runner=digest(Path(__file__)),
               batch=digest(dest/'SHA256SUMS'),metrics=digest(metrics/'SHA256SUMS')))
    seal(out)
    print('PASS',now())

if __name__=='__main__':
    main(*map(Path,sys.argv[1:]))
