"""Follow verified January batches; keep each original selected compressed block on its assigned host."""
from concurrent.futures import ThreadPoolExecutor
from collections import Counter
import json,threading,time,subprocess,sys
from jan_download29 import frozen,FROZEN,RAW,lock,check
from jan_verify29 import STATE as VERIFIED,PINS
from jan_repair_store import store_batch,NAMES,_receipt
from jan_ranges import D,R,read,encoded,sha,save,now,WORK
from base import js

STATE=R/'jan_storage29_progress.json'
ACKS=WORK/'receipts'
CODE={f:sha(D/f) for f in ['jan_publish29.py','jan_repair_store.py','node_audit.py']}

def inputs(job,receipt):
    root=RAW/job['key']
    files={k:root/k for k in NAMES}
    index=check(job,root)
    evidence=read(files['records.json'])
    assert evidence['key']==job['key'] and evidence['plan']==FROZEN and evidence['inputs']==PINS
    assert evidence['index_sha256']==sha(files['index.json']) and sha(files['records.json'])==receipt
    ids={p for x in index['blocks'] for p in x['pages']}
    assert len(evidence['rows'])==len(ids)==job['pages']
    assert ids=={x['page_id'] for x in evidence['rows']}
    return files

def send(job,receipt):
    host=job['host'];key=job['key']
    files=inputs(job,receipt)
    p=ACKS/(key+'.json')
    info=dict(host=host,key=key,files={k:[v.stat().st_size,sha(v)] for k,v in files.items()})
    if p.is_file():ack=read(p)
    else:
        for i in range(4):
            try:
                ack=store_batch(host,key,files)
                break
            except (subprocess.CalledProcessError,subprocess.TimeoutExpired,json.JSONDecodeError) as e:
                if i>=3:raise
                print(now(),key,'repeat same source after connection or readback failure',type(e).__name__,flush=True)
                time.sleep(12*(i+1))
    assert ack==_receipt(info,ack['manifest'])
    save(p,encoded(ack))
    return sha(p),ack['bytes']

def run(follow):
    ACKS.mkdir(exist_ok=True)
    jobs=frozen();mutex=threading.Lock()
    proofs={};errors={};pages=Counter();sizes=Counter();counts=Counter()
    def progress():
        js(STATE,dict(utc=now(),plan=FROZEN,scripts=CODE,expected=len(jobs),stored=len(proofs),proofs=proofs,
            batches_by_host=counts,pages_by_host=pages,bytes_by_host=sizes,errors=errors,integrated=False,
            closed=len(proofs)==len(jobs)))
    def lane(host):
        last=time.monotonic()
        todo={j['key']:j for j in jobs if j['host']==host}
        while todo:
            if VERIFIED.is_file():
                v=read(VERIFIED)
                assert v['pins']==PINS and v['plan']==FROZEN
                for key in sorted(v['receipts'].keys() & todo.keys()):
                    job=todo.pop(key)
                    try:
                        proof,size=send(job,v['receipts'][key])
                    except Exception as exc:
                        with mutex:
                            errors[key]=type(exc).__name__+' '+str(exc)[:150]
                            progress()
                        raise
                    with mutex:
                        proofs[key]=proof;sizes[host]+=size;pages[host]+=job['pages'];counts[host]+=1
                        progress()
                        print(now(),host,key,len(proofs),sum(pages.values()),flush=True)
                    last=time.monotonic()
                if v['closed'] and todo:raise RuntimeError('missing validated inputs')
            if not follow or not todo:break
            if time.monotonic()-last>3600:raise TimeoutError(host)
            time.sleep(7)
    with ThreadPoolExecutor(max_workers=2) as pool:
        fs=[pool.submit(lane,h) for h in ('gpu04','gpu05')]
        for f in fs:f.result()
    if follow:assert len(proofs)==403 and sum(pages.values())==30997
    print(now(),'receipts',len(proofs),dict(pages))

if __name__=='__main__':
    with lock('store'):run(sys.argv[1:]==['--follow'])
