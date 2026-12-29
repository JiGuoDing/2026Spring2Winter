"""Distribute the February source material by whole archive volume, with exact byte readback."""
from archive_frame29 import pack,bundle,HOSTS
from feb_read29 import *
from collections import defaultdict
from jan_ranges import P

STATUS=R/'feb_store29_progress.json'
ARCHIVE=R/'feb_store29.json'
MANIFEST=ROOT/'placement.json'
RECEIPTS=ROOT/'receipts'
INPUT_HASH='b3bf0aab87ae83b1344c2f4e4d4261ac1353822abc55d82ca32be254dc92e14d'
BATCH=5

def material(seq,n,jobs,refs):
    _,_,name,_,xml=seq[n-1]
    assert sha(IDX/name)==read(SUMMARY)['indexes'][name]['sha256']
    by_path={name:IDX/name}
    checks=[];rows=[]
    for job in jobs:
        assert n==job['number']
        folder=WORK/f'{n:02d}'
        raw,meta=fetch(None,xml,job,folder,False)
        checks.append(meta);rows.extend(check(job,meta,raw,refs))
        for ext in ('.json','.bin'):
            p=folder/(str(job['start'])+ext)
            by_path[f'sources/{n:02d}/'+p.name]=p
    return by_path,dict(receipts=digest(encoded(checks)),rows_sha256=digest(encoded(sorted(rows,key=lambda r:r['page_id']))),
                        rows=len(rows),archive=xml)

def distribute(publish):
    assert __debug__ and sha(SUMMARY)==INPUT_HASH
    refs,seq,jobs=load();g=defaultdict(list)
    for job in jobs:g[job['number']].append(job)
    assert sorted(g)==list(range(1,69))
    assert read(PLAN)['jobs']==jobs
    if publish:RECEIPTS.mkdir(exist_ok=True)
    size=Counter();book={};proofs={}
    start=time.monotonic()
    for offset in range(0,68,BATCH):
        end=min(offset+BATCH,68)
        while read(PROGRESS)['sources']<end:
            if not publish:raise RuntimeError('incomplete download')
            if read(PROGRESS)['error']:raise RuntimeError('see feb_read29_progress')
            if time.monotonic()-start>86400:raise TimeoutError('incomplete download')
            time.sleep(15)
        label=f'feb_blocks29_{offset+1:02d}_{end:02d}'
        proof=RECEIPTS/(label+'.json')
        files={}
        for n in range(offset+1,end+1):
            data,details=material(seq,n,g[n],refs)
            files.update(data)
            book[str(n)]=details
        host=min(HOSTS,key=lambda h:size[h])
        ack=pack(host,label,files,publish and not proof.exists())
        if publish:save(proof,encoded(ack))
        assert read(proof)==ack
        proofs[label]=sha(proof)
        size[host]+=ack['receipt']['bytes']
        for n in range(offset+1,end+1):
            book[str(n)].update(host=host,label=label)
        if publish:js(STATUS,dict(utc=now(),signed_volumes=end,expected_volumes=68,bytes_by_host=size,
                                  proofs=proofs,closed=False,integrated=False,draw_allowed=False))
        print(now(),label,host,dict(size),flush=True)
    while not REPORT.is_file():
        if not publish or time.monotonic()-start>86400:raise TimeoutError('no final report')
        time.sleep(5)
    result=read(REPORT)
    assert sha(ROWS)==result['rows_sha256'] and result['plan']==sha(PLAN)
    with gzip.open(ROWS,'rb') as src:data=list(map(json.loads,src))
    assert len(data)==len(set(r['page_id'] for r in data))==2515
    assert {r['page_id']:r['rev'] for r in data}=={pid:r['rev'] for pid,r in refs.items()}
    for n,a in book.items():
        assert a['receipts']==result['sources'][n]['receipts']
        assert a['rows_sha256']==digest(encoded([r for r in data if r.get('number')==int(n)]))
    assert sum(a['rows'] for a in book.values())==read(SUMMARY)['located']
    doc=dict(references=sha(SUMMARY),report=sha(REPORT),proofs=proofs,sources=book,bytes_by_host=size)
    if publish:save(MANIFEST,encoded(doc))
    assert read(MANIFEST)==doc
    common=[SUMMARY,TARGET,REPORT,ROWS,PLAN,MANIFEST,D/'feb_targets29.py',D/'feb_read29.py',D/'feb_store29.py',
            D/'archive_frame29.py',D/'jan_repair_verify.py',D/'redirect_source.py',D/'jan_plan29.py',D/'jan_download29.py']
    paths={p.name:p for p in common}
    paths.update({'receipts/'+k+'.json':RECEIPTS/(k+'.json') for k in proofs})
    signature=bundle('feb_control29',paths,publish,ARCHIVE)
    if publish:js(STATUS,dict(utc=now(),signed_volumes=68,expected_volumes=68,bytes_by_host=size,
                     proofs=proofs,closed=True,integrated=False,draw_allowed=False,archive=signature))
    print(now(),signature)
if __name__=='__main__':
    with lock('feb_store'):distribute(sys.argv[1:]==['--follow'])
