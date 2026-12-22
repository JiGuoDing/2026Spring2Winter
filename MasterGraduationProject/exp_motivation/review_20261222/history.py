"""Rebuild the historical exhibits without running the original writers."""
from .common import *
from exp_motivation.scripts import m0_real_benchmark_reuse as bm
from statistics import fmean
from collections import OrderedDict
from sim.rekey.base import SQL

def stages():
    rag=next(float(r['mean_ms']) for r in readcsv(A/'rag_rerank_costs.csv') if r['stage']=='e2e_rag')
    act=next(float(r['mean_ms']) for r in readcsv(A/'act_prod_costs.csv')
             if (r['concurrency'],r['difficulty'],r['stage'])==('8','all','e2e_client'))
    costs=[]
    profiles=readcsv(R/'m1_stage_costs_profiles.csv')
    detail=readcsv(R/'m1_stage_costs.csv')
    for ix,file in [(1,'real_calibration_300'),(2,'fast_calibration_50'),(2,'real_calibration_300_gemma-4-26b-a4b')]:
        p=profiles[ix]
        a=readcsv(A/(file+'.csv'))
        plan,resp=[fmean(float(r[f't_{k}_ms']) for r in a) for k in ('plan','resp')]
        assert len(a)==(50 if file=='fast_calibration_50' else 300)
        for k,v in zip(('plan','resp','rag','act'),(plan,resp,rag,act)):
            if len(a)==300:
                ref=next(r for r in detail if r['profile_id']==p['profile_id'] and r['stage']==k)
                assert abs(v-float(ref['mean_ms']))<.01
            if ix==1 or len(a)==50:assert abs(v-float(p[k+'_mean_ms']))<0.02,(v,p)
        ratio=100*(rag+act)/(plan+resp+rag+act)
        if ix==1 or len(a)==50:assert abs(ratio-float(p['non_model_share_pct']))<.011
        costs.append(dict(model=p['model_name'],n=len(a),plan_ms=plan,resp_ms=resp,rag_ms=rag,act_ms=act,external_pct=ratio))
    table(D/'costs.csv',costs)
def bench():
    results=[]
    ref=readcsv(R/'m0_real_benchmark_reuse.csv')
    for p,col,row in zip(('spider_val','bird_mini_dev_sqlite'),('query','SQL'),ref[1:]):
        a=read(A/'external_benchmarks'/(p+'.json'))
        def dup(fn):return len(a)-len({(r['db_id'],fn(r[col])) for r in a})
        n=len(a)
        assert round(100*dup(bm.norm_sql)/n,2)==float(row['act_exact_sql_pct'])
        assert round(100*dup(bm.plan_op_template)/n,2)==float(row['plan_op_template_pct'])
        results.append(dict(benchmark=p,n=n,sql=dup(bm.norm_sql),literal=dup(str),operator=dup(bm.plan_op_template)))
    table(D/'bench.csv',results)
def old_keys():
    summary=[]
    ids={r['req_id']:r['task_id'] for r in lines(E/'request_context.jsonl')}
    for seed in range(42,47):
        a=sorted(lines(E/'streams'/f'seed{seed}.jsonl'),key=lambda r:(r['timestamp'],r['req_id']))
        c=OrderedDict()
        hits=flag=act=0
        for r in a:
            act+='act' in r['obj_types']
            k=r.get('act_key')
            if k:
                flag+=1
                s=r['snapshot']['index']
                hits+=c.get(k)==s
                c[k]=s
                c.move_to_end(k)
                if len(c)>int(46*.25): c.popitem(last=False)
        summary.append(dict(seed=seed,n=len(a),flag=flag,eligible=act,old_hits=hits,pct=100*hits/flag))
        if seed==42:
            x,y=(next(r for r in a if r['req_id']==i) for i in ('r000030','r000036'))
            i,j=ids[x['req_id']],ids[y['req_id']]
            assert x['act_key']==y['act_key'] and x['snapshot']['index']==y['snapshot']['index'] and SQL[i]!=SQL[j]
            print(x['act_key'],i,j)
    assert round(fmean(x['pct'] for x in summary),2)==33.05
    table(D/'legacy.csv',summary)
def updates():
    src=lines(A/'request_stream.jsonl')
    events=lines(A/'update_events.jsonl')
    assert len(events)==40 and len(src)==3000
    original={r['event_id']:r for r in lines(A/'update_impact_summary.jsonl')}
    groups=defaultdict(Counter)
    pairs=[]
    for u in events:
        e=u['event_id']
        c=Counter()
        for r in src:
            if u['doc_id'] not in r['gold_doc_ids']:continue
            spans=r['gold_fact_spans']
            changed=sum(x['chunk_id'] in u['changed_chunk_ids'] for x in spans)
            bucket='pre' if r['timestamp']<u['effective_at'] else 'delay' if r['timestamp']<u['timestamp'] else 'post'
            c['doc_affected_reqs']+=1
            c['claim_affected_reqs']+=changed>0
            c['false_invalidation_reqs']+=not changed
            c['local_repair_cnt']+=0<2*changed<len(spans)
            c['major_change_cnt']+=changed>0 and 2*changed>=len(spans)
            pairs.append(dict(event=e,req=r['req_id'],kind=u['change_type'],period=bucket,spans=len(spans),changed=changed))
            for b in (bucket,'all'):
                groups[b].update(dict(total=1,unchanged=int(not changed),changed=int(changed>0),minor=int(0<2*changed<len(spans))))
        for k in ('doc_affected_reqs','claim_affected_reqs','false_invalidation_reqs','local_repair_cnt','major_change_cnt'):
            assert c[k]==original[e][k],(e,k,c[k],original[e][k])
    for g in readcsv(R/'m3_update_impact_by_type.csv'):
        a=[p for p in pairs if g['change_type'] in (p['kind'],'TOTAL')]
        assert len(a)==int(g['doc_affected_pairs']) and sum(p['changed']>0 for p in a)==int(g['claim_affected_pairs'])
    table(D/'pairs.csv',pairs)
    table(D/'updates.csv',[dict(period=b,**c) for b,c in groups.items()])
    print(groups)
if __name__=='__main__':
    stages()
    bench()
    old_keys()
    updates()
