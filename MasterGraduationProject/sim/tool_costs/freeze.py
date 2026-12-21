"""Reconcile logged calls with remote receipts. Fail closed on incomplete timing pools."""
from collections import Counter,defaultdict
import json
import math
import re
import statistics as stats
import subprocess
import sys
from dual_run import model
from dual_run.runtime import ROOT
from gpu04_client import service_records
from sim.run_safe_reuse import write_rows,write_json,V4_LOCK
from sim import contracts
from .prepare import folder,HOME,STREAM,lines,sha
from .profile import prices,read,enabled
from .supplement import schedule

SCENARIOS=('normal','heavy','rag','window')


def scenarios(dest):
    return [env for env in SCENARIOS if env!='heavy' or (dest/'heavy').exists()]


def source_file(dest,name):
    archive=dest/'initial'/(name+'.txt')
    return archive if archive.is_file() else HOME/name

def summary(times):
    ts=sorted(times)
    assert ts and all(t>0 and math.isfinite(t) for t in ts)
    return dict(n=len(ts),mean=stats.fmean(ts),p50=stats.median(ts),p95=ts[math.ceil(len(ts)*.95)-1],maximum=ts[-1])


def reconcile(dest,local,name):
    # Fetch only service receipts from this job. No configuration or credentials.
    path=read(dest/'backend.json')['path']
    if not re.fullmatch('/data1/jgd/workplace/check_[a-z0-9_]+',path):
        raise ValueError('Unexpected service directory')
    saved=dest/'server.json'
    if saved.is_file():
        remote=read(saved)
    else:
        payload=subprocess.check_output([*model.SSH,'-n','gpu04',f'cat {path}/service.log'],timeout=45)
        remote=list(service_records(payload.splitlines()))
        write_json(saved,remote)
    calls={r['id']:(r['tool'],r['service_ms']) for r in local}
    assert len(remote)==len(local)==len(calls) and calls=={r['id']:(r['tool'],r['service_ms']) for r in remote},name
    return len(calls)


def review(dest,env,spec):
    out=dest/'rag_retry' if env=='rag' and (dest/'rag_retry').exists() else dest/env
    start,end=read(out/'start.json'),read(out/'end.json')
    assert start['spec']==sha(dest/'protocol.json')
    if env=='window':
        assert start['client']==sha(source_file(dest,'window.py')) and start['server']==sha(source_file(dest,'invoice_window.py'))
        assert read(out/'backend.json')['parent']==spec['sha']['heavy']
    else:
        if start['program']!=sha(source_file(dest,'measure.py')):
            assert env in ('normal','heavy') and start['program']==sha(dest/'measure_initial.py.txt')
    times=list(lines(out/'receipts.jsonl'))
    raw=[x for p in sorted(out.rglob('gpu04*calls.jsonl')) for x in lines(p)]
    calls={x['id']:x for x in raw if x['tool']!='health'}
    assert len(calls)==len(times)==len({x['id'] for x in times})
    orders=spec['plans']['heavy' if env=='window' else env]
    assert [(t['round'],t['key']) for t in times if not t['concurrency']]==[
            (i,k) for i,order in enumerate(orders) for k in order]
    jobs={j['key']:j for j in spec['rag' if env=='rag' else 'sql']}
    series=defaultdict(list)
    for t in times:
        assert calls[t['id']].items()<=t.items() and t['client_ms']>=t['service_ms']>0
        assert t['tool']==('rag' if env=='rag' else 'sql')
        if env=='rag':
            assert t['current'] and t['current_hits'] and t['background']>=0 and t['reranked']>0 and t['rerank_ms']>0
        elif not t['error']:
            assert t['columns']==jobs[t['key']]['columns']
        if not t['concurrency']:
            series[t['key']].append(t)
    probes={}
    for group in end['probes']:
        c=group['concurrency']
        rows=[x for x in times if x['concurrency']==c]
        assert len(rows)==group['n']==24 and all(not (x['error'] or x['truncated'] or x['empty']) for x in rows)
        assert Counter(x['key'] for x in rows)==Counter(x['key'] for x in times if x['concurrency']==1)
        probes[c]=dict(**summary([x['client_ms'] for x in rows]),qps=len(rows)/group['seconds'])
    assert set(probes)==({1,2,4} if env in ('normal','rag') else set())
    eligible,table={},[]
    for k,rs in sorted(series.items()):
        metered=rs[1:]
        bad=sum(bool(x['error']) for x in metered)
        truncated=sum(bool(x['truncated']) for x in metered)
        empty=sum(not x['error'] and x['empty'] for x in metered)
        unique=len({x['result'] for x in rs if not x['error']})
        valid=unique==1 and not any(x['truncated'] or x['empty'] or x['error'] for x in rs)
        samples=[x['client_ms'] for x in metered]
        table.append(dict(env=env,key=k,valid=valid,errors=bad,empty=empty,truncated=truncated,
                          result_variants=unique,**summary(samples)))
        if valid:
            eligible[k]=samples
    print(env,'templates',len(eligible),'of',len(series),'failed',sum(t['errors'] for t in table),
          'empty',sum(t['empty'] for t in table),flush=True)
    return raw,eligible,table,probes


def include_supplement(dest,spec,pools):
    folder=dest/'supplement'
    meta=read(folder/'start.json')
    assert meta['query_timeout'] is None and meta['client_timeout'] is None
    assert meta['spec']==sha(dest/'protocol.json') and meta['server']==sha(HOME/'uncapped.py')
    assert meta['client']==sha(HOME/'supplement.py')
    w=read(dest/'window/backend.json')
    assert meta['sha']==dict(spec['sha'],window=w['stats']['sha256'])
    plans=dict(read(dest/'backend.json')['plans'],window=w['plans'])
    info=read(folder/'backend.json')
    assert info['query_timeout'] is None
    times=list(lines(folder/'receipts.jsonl'))
    raw=list(lines(folder/'gpu04_calls.jsonl'))
    calls={t['id']:t for t in raw if t['tool']=='sql'}
    assert len(times)==len(calls)==read(folder/'end.json')['count']
    assert [(t['tier'],t['round'],t['key']) for t in times]==list(map(tuple,meta['work']))==schedule(dest)
    jobs={j['key']:j for j in spec['sql']}
    series=defaultdict(list)
    for t in times:
        k,env=t['key'],t['tier']
        assert calls[t['id']].items()<=t.items() and t['client_ms']>=t['service_ms']>0
        assert not t['error'] and not t['truncated'] and t['columns']==jobs[k]['columns']
        assert info['plans'][env][k]==plans[env][k]
        series[env,k].append(t)
    table=[]
    for (env,k),rows in sorted(series.items()):
        stress=env=='heavy'
        assert len(rows)==(1 if stress else 11)
        assert len({x['result'] for x in rows})==1
        measured=[t for t in rows if t['round']>0]
        samples=[t['client_ms'] for t in measured]
        valid=not stress and not any(t['empty'] for t in rows)
        if not stress:
            pools[env].pop(k,None)
            if valid:
                pools[env][k]=samples
        table.append(dict(env=env+'_uncapped',key=k,valid=valid,errors=0,
                          empty=sum(t['empty'] for t in measured),truncated=0,
                          result_variants=1,**summary(samples)))
    assert sum(x['tier']=='heavy' for x in times)==10
    return raw,table


def base_table(task):
    match=re.search(r'\bFROM\s+(fact_\w+)',task['sql'],re.I)
    return match[1] if match else None


def fill(jobs,usable,origin):
    pool={}
    for k,t in jobs.items():
        src=origin
        ids=[k]
        if k not in usable:
            group=[j for j in usable if jobs[j]['difficulty']==t['difficulty']]
            if not group:
                raise ValueError('Insufficient measured templates in '+origin)
            same=[j for j in group if base_table(t) and base_table(jobs[j])==base_table(t)]
            ids=sorted(same or group)
            src+='_fallback_'+('table' if same else 'group')
        pool[k]=dict(difficulty=t['difficulty'],source=src,templates=ids,
                     samples=[x for j in ids for x in usable[j]])
    return pool


def coverage(spec,valid):
    q={x['key']:x for x in spec['rag']}
    samples={x['req_id']:x for x in lines(STREAM) if x['req_id'] in q}
    assert set(samples)==set(valid)==set(q)
    # Only for post-call evidence overlap. No retrieval filter or cost uses these labels.
    checks=Counter()
    for k,row in valid.items():
        x=samples[k]
        docs=set(row['docs'])
        checks['current_nonempty']+=bool(row['current_hits'])
        checks['gold_overlap']+=bool(docs.intersection(x['eval_only']['gold_doc_ids']))
        checks['observed_overlap']+=bool(docs.intersection(x['observed_doc_ids']))
        checks['samples']+=1
    return checks


def workload(sql,rag):
    # Check routing without touching a test stream or using evaluation labels.
    aliases={}
    for q in lines(STREAM.parents[1]/'paraphrases_2400.jsonl'):
        assert aliases.setdefault(q['query_text'],q['task_id'])==q['task_id']
    groups={(x['domain'],x['permission']) for x in rag.values()}
    demand=Counter()
    samples=0
    for q in lines(STREAM):
        k=aliases[q['query_text']]
        assert (k in sql['normal'])==('act' in q['obj_types'])
        if 'act' in q['obj_types']:
            demand[k]+=1
        if 'rag' in q['obj_types']:
            assert (q['domain'],q['permission']) in groups
            samples+=1
    coverage={}
    for env,pool in sql.items():
        stats=Counter()
        for k,t in pool.items():
            stats[t['source']]+=demand[k]
        coverage[env]=stats
    return dict(potential_calls=sum(demand.values()),rag=samples,by_task=demand,
                rag_strata=len(groups),by_source=coverage)


def build(dest):
    enabled()
    spec=read(dest/'protocol.json')
    for name,expected in spec['inputs'].items():
        p=ROOT/name
        if p.parent==HOME:
            p=source_file(dest,p.name)
        assert sha(p)==expected,name
    b=read(dest/'backend.json')
    assert spec['sha']==b['sha'] and spec['catalog']==b['catalog'] and b['source']==spec['source']
    assert len(b['plans']['normal'])==140 and len(b['plans']['heavy'])==10
    tables,probes,allraw,pools=[],{},[],{}
    for env in scenarios(dest):
        raw,pools[env],table,probes[env]=review(dest,env,spec)
        if env!='window':
            allraw.extend(raw)
        else:
            win=reconcile(dest/env,raw,env)
        tables.extend(table)
    rag_dir=dest/'rag'
    if (dest/'rag_retry').exists():
        assert not (rag_dir/'end.json').exists() and not (rag_dir/'receipts.jsonl').stat().st_size
        # The worker imported the initial program before the new file was saved.
        # It sampled the on-disk hash again at the start of RAG warmup.
        assert read(rag_dir/'start.json')['program']==sha(source_file(dest,'measure.py'))
        excluded=[x for p in rag_dir.rglob('gpu04*calls.jsonl') for x in lines(p)]
        assert Counter(x['tool'] for x in excluded)=={'health':1,'rag':1}
        allraw.extend(excluded)
        rag_dir=dest/'rag_retry'
    extra,uncapped=include_supplement(dest,spec,pools)
    tables.extend(uncapped)
    total=win+reconcile(dest,allraw,'main')+reconcile(dest/'supplement',extra,'uncapped')
    assert len(pools['rag'])==len(spec['rag'])
    evidence=coverage(spec,{x['key']:x for x in lines(rag_dir/'receipts.jsonl') if x['round']==1})
    rag={j['key']:dict(domain=j['domain'],permission=j['permission'],samples=pools['rag'][j['key']])
         for j in spec['rag']}
    jobs={j['key']:j for j in spec['sql']}
    normal=fill(jobs,pools['normal'],'normal')
    invoices={k:t for k,t in jobs.items() if t['invoice']}
    tier='window'
    if {invoices[k]['difficulty'] for k in pools[tier]}!={'join','nested_agg'}:
        raise ValueError('No supported higher-cost profile')
    high={**normal,**fill(invoices,pools[tier],tier)}
    sql=dict(normal=normal,heavy=high)
    cost={name:prices(data,rag) for name,data in sql.items()}
    inputs=dict(spec['inputs'])
    for p in [HOME/'prepare.py',HOME/'endpoint.py',HOME/'uncapped.py',HOME/'supplement.py',
              HOME/'measure.py',HOME/'window.py',HOME/'invoice_window.py',HOME/'freeze.py',
              HOME/'profile.py', HOME/'engine.py',ROOT/'sim/gdsf.py',ROOT/'sim/unified_byte_scheduler.py',
              ROOT/'sim/c4_queue_and_runner.py',ROOT/'sim/contracts.py',ROOT/'sim/set_scheduler.py',
              ROOT/'sim/online_cluster.py',ROOT/'sim/safe_reuse.py',ROOT/'sim/pilots/expired_first/trial.py',
              V4_LOCK,STREAM.parents[1]/'updates/v1_val_2_updates.jsonl',STREAM.parents[1]/'query_embeddings_v1.npz',
              ROOT/'sim/run_safe_reuse.py',ROOT/'sim/run_v5_experiments.py',ROOT/'sim/maintenance.py',
              ROOT/'sim/run_adaptive_gdsf.py',ROOT/'sim/run_v5_gdsf.py',ROOT/'sim/audit_safe_reuse.py',
              ROOT/'sim/audit_adaptive_gdsf.py',contracts.ACT_PROD_300_JSONL,contracts.ACT_PROD_CSV,
              contracts.SPLIT_CONTRACT_PATH,contracts.ACT_PLAN_POOL_PATH]:
        inputs[p.relative_to(ROOT).as_posix()]=sha(p)
    write_rows(dest/'templates.csv',tables)
    write_json(dest/'profile.json',dict(sql=sql,rag=rag,prices=cost,inputs=inputs,probes=probes,
              heavy_source=tier,coverage=evidence,validation_coverage=workload(sql,rag),verified_receipts=total))
    write_json(dest/'finished.json',dict(status='frozen',verified=total,scope='calibration only'))
    with (dest/'SHA256SUMS').open('x',encoding='utf8',newline='\n') as f:
        for p in sorted(dest.rglob('*')):
            if p.is_file() and p.name!='SHA256SUMS':
                f.write(f'{sha(p)}  {p.relative_to(dest).as_posix()}\n')
    print(total,'verified',tier,evidence,cost)


if __name__=='__main__':
    build(folder(sys.argv[1]))
