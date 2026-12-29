"""Download one queue through two persistent public HTTP sessions with append-only recovery."""
from jan_plan29 import *
from concurrent.futures import ThreadPoolExecutor
import threading,random,os
from base import js

RAW=WORK/'selected'
STATE=R/'jan_download29_progress.json'
FROZEN='a4020b02f7fe12e5f120032c417f179b03ec6067d6a246c03e9dc8e62663ebb7'

def frozen():
    if sha(PLAN)!=FROZEN:raise ValueError('changed plan')
    return load()['batch']

def lock(name):
    import msvcrt
    guard=(WORK/(name+'.lock')).open('a+b')
    guard.seek(0)
    msvcrt.locking(guard.fileno(),msvcrt.LK_NBLCK,1)
    return guard

def cut(raw,span):
    pos=0;records=[];out=[]
    for a,b,ids in span['blocks']:
        start=a-span['start']
        end=b-span['start']+1 if b is not None else len(raw)
        if not 0<=start<end<=len(raw):raise ValueError('out of bounds')
        data=raw[start:end]
        if not data.startswith(b'BZh'):raise ValueError('bad block header')
        records.append(dict(start=a,end=a+len(data)-1,pages=ids,offset=pos,size=len(data),sha256=digest(data)))
        out.append(data);pos+=len(data)
    return b''.join(out),records

def check(batch,root):
    raw=(root/'blocks.bin').read_bytes()
    index=read(root/'index.json')
    assert index['plan']==FROZEN and index['batch']==digest(encoded(batch)) and index['sha256']==digest(raw)
    expected=[v for s in batch['spans'] for v in s['blocks']]
    pos=0
    for (a,b,ids),entry in zip(expected,index['blocks'],strict=True):
        assert pos==entry['offset'] and a==entry['start'] and ids==entry['pages']
        assert b is None or entry['end']==b
        n=entry['size'];assert 0<n==entry['end']-a+1
        assert digest(raw[pos:pos+n])==entry['sha256']
        pos+=n
    assert pos==len(raw)
    return index

def batch_one(batch,client,stop):
    key=batch['key']
    root=RAW/key
    root.mkdir(exist_ok=True)
    if not (root/'index.json').exists():
        content=[];rows=[];transfers=[];pos=0
        for span in batch['spans']:
            if stop.is_set():return None
            if span.get('cached'):
                data=(D/span['cached']).read_bytes()
                assert digest(data)==span['sha256']
            else:
                for i in range(6):
                    try:
                        data,meta=retrieve(client,batch['xml'],span['start'],span['end'])
                        break
                    except (requests.RequestException,OSError) as e:
                        if i==5:raise
                        print(now(),'retry',key,span['start'],type(e).__name__,flush=True)
                        if stop.wait(min(80,4*(2**i))):return None
                transfers.append(meta)
                if stop.wait(.12):return None
            piece,records=cut(data,span)
            for row in records:
                row['offset']+=pos
            rows.extend(records);content.append(piece);pos+=len(piece)
        raw=b''.join(content)
        assert len({x['length'] for x in transfers})<=1
        info=dict(key=key,xml=batch['xml'],host=batch['host'],plan=FROZEN,batch=digest(encoded(batch)),blocks=rows,
                  transfers=transfers,sha256=digest(raw),utc=now())
        save(root/'blocks.bin',raw)
        save(root/'index.json',encoded(info))
    return check(batch,root)

def run():
    jobs=frozen();RAW.mkdir(exist_ok=True)
    ensure_space(236)
    stop=threading.Event();mutex=threading.Lock()
    done={};failed={};counts=Counter()
    work=iter(jobs)
    def progress():
        js(STATE,dict(utc=now(),plan=FROZEN,planned=len(jobs),completed=len(done),counts=counts,receipts=done,
                failures=failed,closed=len(done)==len(jobs),verified_bodies=False,integrated=False))
    def lane():
        with requests.Session() as client:
            while not stop.is_set():
                with mutex:job=next(work,None)
                if job is None:return
                key=job['key']
                try:
                    ensure_space(230)
                    info=batch_one(job,client,stop)
                    if info is None:return
                    with mutex:
                        done[key]=sha(RAW/key/'index.json')
                        counts.update(pages=job['pages'],blocks=len(info['blocks']),received=sum(t['bytes'] for t in info['transfers']),
                            requests=len(info['transfers']),stored=sum(t['size'] for t in info['blocks']))
                        progress()
                        print(now(),key,len(done),counts['pages'],counts['requests'],flush=True)
                except Exception as exc:
                    with mutex:
                        failed[key]=type(exc).__name__+': '+str(exc)[:160];progress()
                    stop.set()
                    raise
    with ThreadPoolExecutor(max_workers=2) as pool:
        fs=[pool.submit(lane) for i in range(2)]
        for f in fs:f.result()
    assert len(done)==len(jobs) and counts['pages']==30997 and counts['blocks']==26196 and counts['requests']==2467
    print(now(),'all downloaded',dict(counts))

if __name__=='__main__':
    if sys.argv[1:]==['--run']:
        with lock('download'):run()
    else:print(len(frozen()))
