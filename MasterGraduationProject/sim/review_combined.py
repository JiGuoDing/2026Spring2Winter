"""Verify sealed or completed stream artifacts without starting a simulator."""
from collections import Counter
from pathlib import Path
from unittest.mock import patch
import argparse, csv, gzip
import numpy as np
from . import aggregate_costs as ag, attribute_costs as at, review_costs as rv, audit_safe_reuse as truth
from .formal_combined import (EXP,ROOT,ENV,BUDGETS,TEST_STREAMS,FULL,PRIORITY,LRU,COMBINED,FIXED,
    SHARED,SELECTIVE,NEW,METHODS,SET,fc,guard,now,digest,read,stem,write_json,write_rows,seal,
    manifest,reference,identical,jobs,repeats,OLD,PREVIOUS,PILOT)
from .contracts import parse_iso_ts
COVER='unified_gdsf_cover'
ORIGINAL_FIXED='fixed_gdsf_avoided'
REPORT=EXP.with_name(EXP.name+'_review')

def sources():
    return {x.name:digest(x) for x in [Path(__file__),*[Path(m.__file__) for m in (ag,at,rv,truth)]]}

def inputs(dest,s):
    return {f.name:digest(f) for f in sorted((dest/'runs').glob(s+'__*')) if f.is_file()}

def check_method(f,job,data):
    meta=read(f.with_suffix('.json'))
    s,e,b,m=job
    d=meta['diagnostics']
    sim=meta['simulator']
    v=sim.get('gdsf_checks',{})
    assert sim['policy']==(FULL if m==PRIORITY else m)
    assert d['residency']['used']<=BUDGETS[b]['budget_bytes']+1e-6
    assert meta['gate']==SET['shared']
    if m in NEW:
        assert v['fixed_partition']==(m==FIXED)
        assert v['shared_enabled']==(m!=SELECTIVE)
        assert v['selective_enabled']==(m in (COMBINED,SELECTIVE))
        assert set(v['clocks'])==(set(rv.POOLS) if m==FIXED else {'all'})
        assert v['notifications']==200 and v['suspended_evictions']>=0
        if m!=SELECTIVE:
            assert v['shared_new']>0 and abs(v['end_apportioned_rag_bytes']-sim['final_pool_bytes']['rag'])<1e-6
        if m in (SHARED,FIXED):
            assert d['age_victims']==0
        assert v.get('temporary_promotions',0)==v.get('restored',0)+d['age_victims']
    count=Counter()
    if m in NEW or m==PRIORITY:
        for t,i,domain,n,size,k in rv.lines(f.with_suffix('.evictions.gz')):
            q=data[i]
            h=dict(fc.DAILY)[domain]
            assert parse_iso_ts(q['timestamp'])*h+86400*q['notices'] < t*h+86400*(n-4)
            if m in NEW:
                assert k in ('rag','plan','act')
            count[k]+=1
        if m in NEW:
            assert all(count[k]==v.get('age_to_'+k,0) for k in ['plan','rag','act'])
    assert sum(count.values())==d['age_victims']
    witness=reference(job)
    if witness:
        identical(f,witness)
    return dict(job=stem(job),selective=m in (COMBINED,SELECTIVE),
        check='prior' if m not in NEW else 'pilot' if witness else 'new',
        peak=sim['peak_total_bytes'],capacity=sim['budget_bytes'],age=d['age_victims'],
        temporary=v.get('temporary_promotions',0),restored=v.get('restored',0),
        **{'age_to_'+k:count[k] for k in rv.POOLS})

def work_info(a,eligible,invoice):
    c={k:a[:,i] for i,k in enumerate(rv.FIELDS)}
    hit=(c['exact']+c['semantic']).astype(bool)
    assert np.array_equal(~hit,c['resp'])
    out=dict(hit=hit,latency=c['ms'],direct_ms=c['direct_ms'])
    for k in ['safe','unsafe','correct','stale','long_sql']:
        out[k]=c[k].astype(bool)
    for k in ['plan','rag','sql']:
        calls=c[k].astype(bool)
        assert not (calls & (hit | ~eligible[k])).any()
        out[k]=calls
        out[k+'_reuse']=eligible[k] & ~hit & ~calls
    out.update(invoice_sql=out['sql']&invoice,invoice_ms=invoice*c['sql_service_ms'],
               other_sql_ms=~invoice*c['sql_service_ms'],long_ms=out['long_sql']*c['sql_service_ms'])
    return out

def stream(dest,out,s):
    assert s in TEST_STREAMS
    lock=read(dest/'protocol.json')
    assert lock['jobs']==list(map(list,jobs())) and lock['lock']==guard()
    before=inputs(dest,s)
    assert sum(x.endswith('.json') for x in before)==72
    folder=out/s
    folder.mkdir(exist_ok=False,parents=True)
    state=rv.load_stream(s)
    data=state[0]
    tasks={x['query_text']:x['task_id'] for x in rv.loads(fc.V12_DIR/'paraphrases_2400.jsonl')}
    inv={x['key'] for x in read(fc.PROFILE/'protocol.json')['sql'] if x['invoice']}
    invoice=np.array([tasks[q['query_text']] in inv for q in data.values()])
    eligible={k:np.array([v in q['obj_types'] for q in data.values()])
              for k,v in [('plan','plan'),('rag','rag'),('sql','act')]}
    reports=[]; strata=[]; checks=[]; work=[]; changes=[]; risks=[]
    for b in BUDGETS:
        for e in ENV:
            base=fc.service(s,e).cost.repair_gold_acc_full
            accuracy=np.array([at.modeled_accuracy(q,base) for q in data.values()])
            traces={}
            for m in METHODS:
                job=(s,e,b,m)
                path=dest/'runs'/stem(job)
                with patch.object(rv,'PRIORITY',m if m in NEW else PRIORITY):
                    a,miss,groups=rv.inspect(path,job,*state)
                assert np.array_equal(a[:,4],accuracy & (a[:,2]==0))
                checks.append(check_method(path,job,data))
                with (folder/(stem(job)+'.npz')).open('xb') as f:
                    np.savez_compressed(f,blocks=a.reshape(300,50,-1).sum(axis=1),times=a[:,0])
                reports.append(dict(job=stem(job),mismatch=miss,**dict(zip(rv.FIELDS,a.sum(axis=0)))))
                for (kind,key),g in groups.items():
                    strata.append(dict(job=stem(job),kind=kind,key=key,n=g['requests'],safe=g['safe'],
                                       unsafe=g['unsafe'],stale=g['stale']))
                traces[m]=work_info(a,eligible,invoice)
                work.append(dict(env=e,case=b,method=m,stream=s,**{k:at.scalar(v) for k,v in traces[m].items()}))
            for m in METHODS:
                if m==COMBINED:
                    continue
                changes.append(dict(env=e,case=b,target=COMBINED,reference=m,stream=s,
                                    **at.transitions(traces[COMBINED],traces[m])))
            # Preserve request-level disagreements with the primary controls.
            for m in (FULL,LRU,FIXED,SHARED,SELECTIVE):
                for j in np.flatnonzero(traces[COMBINED]['unsafe']!=traces[m]['unsafe']):
                    risks.append(dict(env=e,case=b,stream=s,reference=m,index=int(j),
                                      combined=int(traces[COMBINED]['unsafe'][j]),baseline=int(traces[m]['unsafe'][j])))
            print(now(),s,b,e,len(reports),flush=True)
    ids=list(data)
    for row in risks:
        row['req_id']=ids[row.pop('index')]
    for name,rows in [('audit',reports),('strata',strata),('checks',checks),('work',work),
                      ('transitions',changes),('risks',risks)]:
        write_rows(folder/(name+'.csv'),rows)
    assert inputs(dest,s)==before
    write_json(folder/'checked.json',dict(time=now(),sources=before,review=sources(),n=len(reports)))
    seal(folder)
    print('stream PASS',s,flush=True)

def pairs():
    for e in ENV:
        for b in BUDGETS:
            for m in METHODS:
                if m!=COMBINED:
                    yield 'combined',(e,b,COMBINED),(e,b,m)
            for target,ref in [(SHARED,FULL),(SELECTIVE,FULL),(SHARED,FIXED),(FULL,ORIGINAL_FIXED),
                               (FULL,COVER),(FULL,LRU),(FIXED,ORIGINAL_FIXED)]:
                yield 'ablation',(e,b,target),(e,b,ref)
            for m in METHODS:
                if b!='main':
                    yield 'capacity',(e,b,m),(e,'main',m)
                if e=='heavy':
                    yield 'cost',(e,b,m),('normal',b,m)

def combine(out,name,labels):
    rows=[r for s in TEST_STREAMS for r in ag.table(out/s/(name+'.csv'))]
    totals={}
    for row in rows:
        key=tuple(row[k] for k in labels)
        target=totals.setdefault(key,Counter())
        for k,v in row.items():
            if k not in labels and k!='stream':
                target[k]+=float(v)
    rows.extend(dict(zip(labels,key),stream='all',**counts) for key,counts in totals.items())
    return rows

def verify_files(dest,out):
    assert manifest(dest)==(dest/'SHA256SUMS').read_text(encoding='utf8')
    p=read(dest/'protocol.json')
    assert p['lock']==guard() and p['validation']==SET and p['capacity']==BUDGETS
    for tasks,summary,dir in [(jobs(),'summary','runs'),(repeats(),'repeat','repeat')]:
        assert p['jobs' if dir=='runs' else 'repeats']==list(map(list,tasks))
        for j,r in zip(tasks,ag.table(dest/(summary+'.csv')),strict=True):
            assert r=={k:str(v) for k,v in read(dest/dir/(stem(j)+'.json'))['row'].items()}
            if dir=='repeat':
                identical(dest/dir/stem(j),dest/'runs'/stem(j))
    for s in TEST_STREAMS:
        d=out/s
        assert manifest(d)==(d/'SHA256SUMS').read_text(encoding='utf8')
        record=read(d/'checked.json')
        assert record['review']==sources() and record['sources']==inputs(dest,s) and record['n']==72

def aggregate(dest,out):
    verify_files(dest,out)
    with patch.object(ag,'jobs',jobs):
        metrics,space,blocks=ag.aggregate(dest,out)
    assert len(metrics)==len(space)==288 and len(blocks)==72
    contrasts=list(pairs())
    assert len(set(contrasts))==len(contrasts)
    changes=combine(out,'transitions',['env','case','target','reference'])
    work=combine(out,'work',['env','case','method'])
    index={(r['env'],r['case'],r['method'],r['stream']):r for r in metrics}
    for r in work:
        v=index[r['env'],r['case'],r['method'],r['stream']]
        for k in ('plan','sql','rag','unsafe','safe','correct','long_sql'):
            assert v[k]==float(r[k])
        assert abs(v['mean_ms']-float(r['latency'])/v['n'])<1e-6
    for x in changes:
        a,b=[index[x['env'],x['case'],m,x['stream']] for m in [COMBINED,x['reference']]]
        for k in ['unsafe','safe','stale','correct']:
            assert float(x[k+'_new'])-float(x[k+'_lost'])==a[k]-b[k]
        for k in ['sql','rag','plan','long_sql','unsafe','latency']:
            delta=sum(float(x[group+'_'+k]) for group in ['both_miss','both_hit','target_only_hit','reference_only_hit'])
            if k=='latency':
                assert abs(delta/a['n']-a['mean_ms']+b['mean_ms'])<1e-5
            else:
                assert delta==a[k]-b[k]
    counts=Counter(row['check'] for s in TEST_STREAMS for row in ag.table(out/s/'checks.csv'))
    assert counts==dict(prior=144,pilot=18,new=54)
    for r in ag.table(PREVIOUS/'stats/metrics.csv'):
        if r['case']=='gate':
            continue
        a=index[r['env'],r['case'],r['method'],r['stream']]
        for k in ['mean_ms','p95_ms','safe','unsafe','sql','rag','correct','plan','resp','stale']:
            assert abs(float(r[k])-a[k])<1e-5
    stats=out/'stats'
    stats.mkdir()
    for key,rows in [('metrics',metrics),('capacity',space),('work',work),('transitions',changes),
                     ('contrasts',ag.differences(metrics,contrasts)),('intervals',ag.ci(blocks,contrasts))]:
        write_rows(stats/(key+'.csv'),list(rows))
    write_json(stats/'audit.json',dict(time=now(),status='PASS',sources=sources(),batch=digest(dest/'SHA256SUMS'),
       groups=216,requests=3240000,repeats=4,configurations=72,pairs=len(contrasts),equivalence=dict(counts)))
    seal(stats)
    print(now(),'stats PASS',flush=True)

if __name__=='__main__':
    ap=argparse.ArgumentParser()
    ap.add_argument('task',choices=[*TEST_STREAMS,'stats'])
    ap.add_argument('--batch',type=Path,default=EXP)
    ap.add_argument('--out',type=Path,default=REPORT)
    opt=ap.parse_args()
    assert __debug__
    if opt.task=='stats':
        aggregate(opt.batch,opt.out)
    else:
        stream(opt.batch,opt.out,opt.task)
