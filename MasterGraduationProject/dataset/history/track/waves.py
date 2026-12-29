"""Append entire monthly cohorts, reusing the signed v5 generator and backends locally.

From dataset/history, python -B -m track.waves --run. No SSH and no result cache.
The two domains use separate database connections. Each ordered wave is complete;
the coordinator merges them by (at, id), keeping the observed host of each step.
"""
from collections import Counter
from contextlib import closing
from hashlib import sha256
from pathlib import Path
import json
import sys
import time

from scale import generate as g, execute
from scale.check import verify_detail
from scale import wiki, finance
from datetime import date,datetime
from live import replay
from unified.replay import require
from unified.generate import canon, digest, save, lines, load_lines
from unified.wiki import duckdb

HERE=Path(__file__).resolve().parent
BASE=g.HISTORY/'private'/'track29'/'waves'
WAVES=(11,12)
CHECKPOINT=64
PIN="f375b8ac2b22398860651a0ef5b01370efb63a99c273095e3bc43ad37b467f72"

def wire(value):
    if isinstance(value,datetime):return value.isoformat()+("Z" if value.tzinfo is None else "")
    if isinstance(value,date):return value.isoformat()
    raise TypeError(type(value).__name__)

def frozen():
    require(digest(g.OUT/'manifest.json')==PIN,"Original manifest changed")
    manifest=g.data(g.OUT/'manifest.json')
    require(manifest['count']==50101,"Base size")
    for k,v in manifest['input_sha256'].items():
        require(digest(g.HISTORY/k)==v,k)
    for k,v in manifest['files'].items():
        require(digest(g.OUT/k)==v,k)
    levels=g.data(g.OUT/'levels.json')
    require([x['wave'] for x in levels]==list(range(11)) and levels[-1]['count']==50101,"Wave scope")
    return dict(base=PIN,code=execute.files()|{f:digest(g.HISTORY/f) for f in (
        'chain/check.py','scale/check.py','live/replay.py','track/waves.py')},duckdb=duckdb.__version__,
        python=sys.version.split()[0],host='local',no_result_cache=True)

def plan(n):
    require(n in WAVES,'Invalid wave')
    group,rows=g.plan_wave(n)
    rows.sort(key=lambda r:(r['at'],r['id']))
    g.validate(rows,[])
    users={u['user'] for u in group['users']}
    require(len(users)==60 and users=={r['user'] for r in rows},'Wave membership')
    require({r['at'][:10] for r in rows}=={f'2025-02-{j:02}' for j in range(1,29)},'Month')
    return group,rows

def validate(r,t,objects):
    require((r['id'],r['at'])==(t['id'],t['at']),'Receipt key')
    steps=t['steps']
    if r['intent'] in g.BRANCHES:
        first=steps[0]
        replay.verify(r,r['steps'][0],first,objects,False)
        status=first['status']
        require(len(steps)==1+int(status=='ok'),'Wrong chain length')
        if len(steps)>1:
            verify_detail(r,first,steps[1])
        expected=(status,dict(follow_up={'ok':'executed','empty':'empty_rank','denied':'denied'}[status]))
    else:
        names=[r['steps'][0]] if steps[0]['status']=='denied' else r['steps']
        for name,s in zip(names,steps,strict=True):
            replay.verify(r,name,s,objects,False)
        expected=replay.assemble(r,steps)
    require(expected==(t['status'],t['derived']),'Delivery status')

def run_one(r,engine):
    at,tenant,obj=r['at'],r['tenant'],r['object']
    iswiki=r['scope']=='wiki'
    steps=[]
    for name,p in execute.build_steps(r):
        params=p.copy()
        target=params.pop('_after_ranking',None)
        result=(engine.execute(name,params,at,tenant,obj) if iswiki else
                engine.execute(name,dict(params,portfolio=obj),at,tenant))
        require(result['verified'] and result['status'] in ('ok','denied','empty'),'Unverified parent')
        steps.append(dict(result,host='local',tool=name))
        if target and result['rows']:
            if iswiki:
                detail=engine.execute(target,params,at,tenant,obj,prior=result)
            else:
                reports=[x[:2] for x in result['rows']]
                detail=engine.execute(target,dict(portfolio=obj,reports=reports),at,tenant)
            require(detail['verified'] and detail['snapshot']==result['snapshot'],'Follow-up')
            steps.append(dict(detail,host='local',tool=target))
    steps=json.loads(json.dumps(steps,default=wire,allow_nan=False))
    if r['intent'] in g.BRANCHES:
        status=steps[0]['status']
        derived=dict(follow_up={'ok':'executed','empty':'empty_rank','denied':'denied'}[status])
    else:status,derived=replay.assemble(r,steps)
    return dict(id=r['id'],at=at,steps=steps,status=status,derived=derived)

def summary(n,rows,trace,source,engines,folder):
    tools=Counter(step['tool'] for t in trace for step in t['steps'] if step['sql_calls'])
    statuses=Counter(t['status'] for t in trace)
    return dict(wave=n,source=source,engines=engines,count=len(rows),users=len({r['user'] for r in rows}),
        statuses=statuses,calls_by_script=tools,sql_calls=sum(tools.values()),
        trace_sha256=digest(folder/'trace.jsonl.gz'),rows_sha256=digest(folder/'rows.jsonl.gz'),
        group_sha256=digest(folder/'group.json'))

def execute_wave(n,source,engines,objects):
    start=time.monotonic()
    group,rows=plan(n)
    folder=BASE/str(n)
    chunks=folder/'blocks'
    chunks.mkdir(exist_ok=True,parents=True)
    credentials={k:dict(source_hashes=e.source_hashes,sql_hashes=e.sql_hashes) for k,e in engines.items()}
    binding=dict(source=source,engines=credentials)
    save(folder/'input.json',binding)
    save(folder/'group.json',group)
    lines(folder/'rows.jsonl.gz',rows)
    trace=[]
    for i in range(0,len(rows),CHECKPOINT):
        part=rows[i:i+CHECKPOINT]
        f=chunks/f'{i:04}.jsonl.gz'
        receipt=chunks/f'{i:04}.json'
        if not f.exists():
            results=[run_one(r,engines[r['scope']]) for r in part]
            for r,t in zip(part,results,strict=True):validate(r,t,objects)
            lines(f,results)
            save(receipt,dict(offset=i,count=len(part),sha256=digest(f)))
        else:
            require(g.data(receipt)==dict(offset=i,count=len(part),sha256=digest(f)),'Block digest')
            results=load_lines(f)
            for r,t in zip(part,results,strict=True):validate(r,t,objects)
        trace.extend(results)
        print(n,len(trace),len(rows),round(time.monotonic()-start,2),flush=True)
    lines(folder/'trace.jsonl.gz',trace)
    result=summary(n,rows,trace,source,credentials,folder)
    save(folder/'summary.json',result)
    print(n,result['statuses'],result['sql_calls'],digest(folder/'summary.json'),flush=True)

def run():
    source=frozen()
    objects=replay.scopes(g.OUT)
    print('init',source['duckdb'],flush=True)
    with closing(finance.Backend()) as f, closing(wiki.Backend()) as w:
        for n in WAVES:execute_wave(n,source,dict(wiki=w,filings=f),objects)
    require(frozen()==source,'Inputs changed while running')

def load(numbers=WAVES,verify=True):
    require(tuple(numbers) in (WAVES,WAVES[:1]),'Only whole successive waves')
    source=frozen()
    objects=replay.scopes(g.OUT)
    members=[];combined=[]
    for n in numbers:
        folder=BASE/str(n)
        summary_doc=g.data(folder/'summary.json')
        group,rows=plan(n)
        require(g.data(folder/'group.json')==group and load_lines(folder/'rows.jsonl.gz')==rows,'Cohort drift')
        trace=load_lines(folder/'trace.jsonl.gz')
        engines=g.data(folder/'input.json')['engines']
        require(summary_doc==summary(n,rows,trace,source,engines,folder),'Different wave proof')
        members.append(group)
        for r,t in zip(rows,trace,strict=True):
            if verify:validate(r,t,objects)
            require(r['id']==t['id'] and r['at']==t['at'] and all(
                s['host']=='local' and s['verified'] for s in t['steps']),'Local evidence')
            combined.append((r,t))
    combined.sort(key=lambda a:(a[0]['at'],a[0]['id']))
    rows,trace=map(list,zip(*combined))
    g.validate(rows,[])
    require(len({r['user'] for r in rows})==60*len(members),'Overlapping users')
    return members,rows,trace

if __name__=='__main__':
    if sys.argv[1:]==['--run']:run()
    elif not sys.argv[1:]:print([len(v) for v in load()])
    else:raise ValueError('Unknown arguments')
