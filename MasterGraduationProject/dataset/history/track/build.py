"""One February development stream. Only the added demand is run anew, locally."""
from collections import Counter,defaultdict
from contextlib import closing,ExitStack
from datetime import date,datetime,timedelta
from hashlib import sha256
from heapq import merge
from pathlib import Path
import gzip,json,sys,time
from continuation import workflows as w
from continuity.reports import FROZEN, MANIFEST_SHA256, SUMMARY_SHA256
from track import policy
from track.reference import verify
from scale.generate import PUBLIC,HISTORY,RESULTS
from unified.generate import duckdb,canon,digest,lines,pin
from unified.replay import require

OUT=RESULTS/'track29'
STAGE=HISTORY/'private/track29'
HERE=Path(__file__).resolve().parent
FILING=HISTORY/'business/filings/portable_staging/filing.parquet'
CONTROL={
    FROZEN/'manifest.json':MANIFEST_SHA256,FROZEN/'dual/summary.json':SUMMARY_SHA256,
    RESULTS/'continuation_catalog.json':'ddee4e7627c5db929cd7645eeb09251b12d6041058eee9b628e137b22b2f44cf',
    RESULTS/'continuation_distribution.json':'66ecced560fc807a7683da1f7d75ab7765e4a47d03fcde6cc0017b107fc41a29',
    RESULTS/'finance_portable_v1.json':'8d978ec3df61a8b94568370815f4a6e7e5ed3bab6434ef2a950e7931fc3b6a3c',
    RESULTS/'calendar_days.json':'c3a07f58d1f45d88cb8934c3c95a1c6dcc4c8afaee3cac38bbeb4b9650bf81e9',
}
def read(p):return json.loads(p.read_bytes())
def encode(v):return (canon(v)+'\n').encode()
def key(pair):return (pair[0]['at'],pair[0]['id'])

def validate_sources():
    files=CONTROL.copy()
    require(all(digest(p)==h for p,h in files.items()),"release input changed")
    old=read(FROZEN/'manifest.json')
    receipt=read(FROZEN/'dual/summary.json')
    require(old['count']==receipt['requests']==50101 and receipt['manifest_sha256']==MANIFEST_SHA256,"old release")
    files.update({FROZEN/name:h for name,h in old['files'].items()})
    files[FROZEN/'dual/trace.jsonl.gz']=receipt['trace_sha256']
    files[FILING]=read(RESULTS/'finance_portable_v1.json')['files'][FILING.name]['sha256']
    release=read(RESULTS/'continuation_distribution.json')
    require(release['index']['version']==15,"wrong release")
    for where in release['index']['files'].values():
        for name,(n,h) in where.items():
            p=HISTORY/name
            require(p.stat().st_size==n and files.setdefault(p,h)==h,"catalog changed")
    for p,h in files.items():require(digest(p)==h,str(p))
    return {p.relative_to(HISTORY).as_posix():h for p,h in files.items()}

def events():
    postings=defaultdict(dict);traffic={}
    # Read only identifiers and release times. Outcomes never enter this calendar.
    with duckdb.connect(":memory:",config={"threads":1}) as db:
        rows=db.execute("""select accession,cik,ready from read_parquet(?)
                          where period='2024-12-31' and ready<'2025-03-01' order by ready,cik""",[str(FILING)])
        for acc,cik,t in rows.fetchall():
            require(t==datetime.combine(t.date(),datetime.min.time()),"publication time")
            postings[t.date()][cik]=dict(cik=cik,accession=acc,ready=t.isoformat()+"Z")
    calendar=read(RESULTS/'calendar_days.json')['days']
    for i in range(28):
        day=policy.START+policy.DAY*i
        stat_date=day-2*policy.DAY
        f=calendar[stat_date.strftime("%Y%m%d")]
        traffic[day]=dict(ready=f['ready'],stat_day=str(stat_date),source_sha256=f['sha256'])
    return postings,traffic

def inherited():
    with gzip.open(FROZEN/'requests.jsonl.gz') as rq,gzip.open(FROZEN/'bindings.jsonl.gz') as bk, \
          gzip.open(FROZEN/'dual/trace.jsonl.gz') as tr:
        for a,b,c in zip(rq,bk,tr,strict=True):
            r,v,t=map(json.loads,(a,b,c))
            require(r['id']==v['id']==t['id'] and t['at']==r['at'] and r.keys()&v.keys()=={'id'},'old order')
            r.update(v)
            yield r,t

def arguments(r):return (r["intent"],r["object"],r["params"],r["at"],r["tenant"])

def checked(r,first,steps):
    goal,scope,params,at,tenant=args=arguments(r)
    plan=w.prepare(*args)
    require(len(steps)==2 and all(s["verified"] and s["status"]=="ok" and s["sql_calls"]==1 for s in steps),
            "verification failed")
    require(steps[0]['rows']==first['rows'] and steps[0]['reference_sha256']==first['reference_sha256'],
            "original ranking changed")
    for s,name in zip(steps,r['steps'],strict=True):
        require(s['tool']==name and s['host']=='local',"wrong tool")
    require(steps[1]['sql_sha256']==w.SERVICES[goal].SQL_HASHES[goal],"SQL signature")
    checker=w._wiki_receipt if goal==w.wiki.TOOL else w._finance_receipt
    checker(steps,scope,params,at,tenant)
    if goal==w.wiki.TOOL:require(steps[0]['snapshot']==first['snapshot'],"wrong daily snapshot")
    receipt=dict(**plan,first=steps[0]['rows'],second=steps[1]['rows'],verified=True,status='verified',sql_calls=2,
                 snapshot=steps[1]['snapshot'],step_snapshots=[s['snapshot'] for s in steps])
    require(verify(*args,receipt),"independent computation")
    return dict(id=r['id'],at=at,steps=steps,status='ok',
                derived=dict(follow_up='executed',case_source=r['case_source'],matching_prior_rows=True))

def run_requests(rows,sources):
    """Open each backend once. Run both SQL statements for every new request."""
    with ExitStack() as pool:
        engines={}
        for i,r in enumerate(rows,1):
            goal,scope,params,at,tenant=args=arguments(r)
            w.prepare(*args)
            service=w.SERVICES[goal]
            if goal not in engines:
                engine=pool.enter_context(closing(service.Backend()))
                require(engine.db.execute("select current_setting('threads')").fetchone()==(1,),"SQL thread budget")
                engines[goal]=engine
            engine=engines[goal]
            if goal==w.wiki.TOOL:
                steps=engine.follow(scope,params,at,tenant)
            else:
                p=dict(params,portfolio=scope)
                first=engine.execute(service.PARENT,p,at,tenant)
                require(first['verified'] and first['rows'],"finance parent missing")
                steps=[first,engine.execute(goal,p,at,tenant,prior=first)]
            trace=checked(r,sources[r['case_source']],[dict(s,host='local',tool=name) for s,name in zip(steps,r['steps'],strict=True)])
            yield r,trace
            if i%100==0:print("review SQL",i,len(rows),flush=True)

def checkpoint(tag,pairs):
    """Each wave contains different users, so their prior commitments are disjoint."""
    rows,cases,sources=policy.plan(pairs,*events())
    print(tag,len(rows),Counter(r['intent'] for r in rows),Counter(r['state'] for r in cases),flush=True)
    path=STAGE/(tag+'_reviews.jsonl.gz')
    receipt=STAGE/(tag+'_reviews.json')
    signature=dict(inputs=sha256(encode([rows,cases])).hexdigest(),source=code(False))
    if not receipt.exists():
        data=list(run_requests(rows,sources))
        lines(path,[t for _,t in data])
        pin(receipt,encode(dict(**signature,sha256=digest(path))))
    require(read(receipt)==dict(**signature,sha256=digest(path)),"review checkpoint")
    with gzip.open(path,'rb') as stream:
        trace=list(map(json.loads,stream))
    for r,t in zip(rows,trace,strict=True):
        require(checked(r,sources[r['case_source']],t['steps'])==t,"changed observation")
    return list(zip(rows,trace,strict=True)),cases

def code(include_waves):
    modules=['track/build.py','track/policy.py','track/reference.py','chain/check.py','business/filings/reference.py',
             'unified/sec.py','results/chain_feb_v4/objects.json','expanded/wiki.py','continuation/workflows.py']
    if include_waves:modules.append('track/waves.py')
    return {name:digest(HISTORY/name) for name in modules}

def main():
    validate_sources()
    STAGE.mkdir(exist_ok=True,parents=True)
    original,cases=checkpoint('inherited',inherited())
    print("signed",len(original),len(cases))

if __name__=='__main__':main()
