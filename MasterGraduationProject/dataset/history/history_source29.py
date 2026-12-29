"""Acquire verified 20250201 full-history volumes for 403 dated event revisions only."""
from feb_targets29 import P,R,D,URL,HEADER,LIST,PIN,read,save,encoded,sha,digest,now,js,ensure_space
from jan_download29 import lock
from concurrent.futures import ThreadPoolExecutor
from collections import Counter
import sys,requests,threading,hashlib,time,json,gzip,re,os

DIR=P/'tail3108/supplement29'
INVENTORY=DIR/'dumpstatus.json'
PLAN=R/'history_source29.json'
STATE=R/'history_source29_progress.json'
PUB='3d438339c61cfcc7c240ea35d740a5a120ac8c1b5a32428856c4135bed78a964'
OPEN='e02abc958928dfd67778e5dbf31163a03d173c07f46955ea55354a14028a63a0'
FEB='b3bf0aab87ae83b1344c2f4e4d4261ac1353822abc55d82ca32be254dc92e14d'
BATCH=32*1024*1024

def selected():
    doc=R/'opening_roles29.json'
    assert __debug__ and sha(doc)==OPEN and sha(R/'feb_targets29.json')==FEB
    src=DIR.parent/'opening_roles29.jsonl.gz'
    assert sha(src)==read(doc)['details_sha256']
    with gzip.open(src,'rb') as f:remain={x['page_id']:x for x in map(json.loads,f) if x['role']=='unresolved'}
    assert len(remain)==431
    f=DIR.parent/'feb29/targets.json.gz'
    assert sha(f)==read(R/'feb_targets29.json')['target_sha256']
    targets={}
    for r in json.loads(gzip.decompress(f.read_bytes())):
        p=r['page_id']
        if p in remain:
            assert r['rev']==remain[p]['rev'] and '2025-01-22'<=r['ts']<'2025-02-01' and r['expected_digest']
            targets[p]={k:r[k] for k in ('rev','page_id','ts','parent','title','nbytes','expected_digest')}
            targets[p]['prior']=remain[p]['body']
    assert len(targets)==len({x['rev'] for x in targets.values()})==403
    return targets

def build():
    assert sha(INVENTORY)==PUB and sha(LIST)==PIN
    d=read(INVENTORY)['jobs']['metahistory7zdump']
    assert d['status']=='done'
    hashes={r.split()[1]:r.split()[0] for r in LIST.read_text().splitlines() if len(r.split())==2}
    items=[];seen=set();targets=selected()
    for name,info in d['files'].items():
        m=re.fullmatch(r'enwiki-20250201-pages-meta-history\d+\.xml-p(\d+)p(\d+)\.7z',name)
        if not m:continue
        lo,hi=map(int,m.groups())
        pages=sorted(p for p in targets if lo<=p<=hi)
        if not pages:continue
        assert not seen.intersection(pages) and hashes[name]==info['sha1'] and info['url']=='/enwiki/20250201/'+name
        seen.update(pages)
        items.append(dict(file=name,bytes=int(info['size']),sha1=hashes[name],lo=lo,hi=hi,pages=pages))
    items.sort(key=lambda x:(-len(x['pages']),x['bytes'],x['lo']))
    sizes=Counter()
    for n,it in enumerate(items,1):
        h=min(('gpu04','gpu05'),key=lambda h:sizes[h])
        sizes[h]+=it['bytes']
        it.update(host=h,seq=n)
    assert len(items)==92 and targets.keys()-seen=={81719834} and sum(sizes.values())==32515097263
    return dict(jobs=items,source=URL,inventory=PUB,sha1sums=PIN,by_host=sizes,scope=OPEN,targets=403,
                outside_ranges=[81719834],draw_allowed=False,integrated=False,source_completed=d['updated'])

class Refused(Exception):pass

def get(c,x,stop):
    path=DIR/x['file'];tmp=path.with_suffix('.7z.partial')
    if not path.exists():
        ensure_space(190)
        count=tmp.stat().st_size if tmp.exists() else 0
        while count<x['bytes']:
            if stop.is_set():return
            last=min(x['bytes'],count+BATCH)-1
            with c.get(URL+x['file'],headers={**HEADER,'Range':f'bytes={count}-{last}'},stream=True,timeout=(18,100)) as r:
                if r.status_code in (403,429):raise Refused(r.status_code)
                r.raise_for_status()
                if r.status_code!=206 or r.headers.get('Content-Range')!=f"bytes {count}-{last}/{x['bytes']}":
                    raise ValueError('invalid range receipt')
                with tmp.open('ab') as f:
                    for b in r.iter_content(512*1024):
                        if stop.is_set():return
                        assert count+len(b)<=last+1
                        f.write(b);count+=len(b)
                if count!=last+1:raise IOError('short source')
            time.sleep(.2)
    src=path if path.exists() else tmp
    assert src.stat().st_size==x['bytes']
    a=hashlib.sha1();b=hashlib.sha256()
    with src.open('rb') as f:
        for block in iter(lambda:f.read(1048576),b''):a.update(block);b.update(block)
    assert a.hexdigest()==x['sha1'],x['file']
    if src==tmp:
        assert not path.exists();tmp.rename(path)
    proof=DIR/('%03d.json'%x['seq'])
    doc=dict(job=x,sha256=b.hexdigest(),plan=sha(PLAN))
    save(proof,encoded(doc))
    assert read(proof)==doc
    return sha(proof)

def run():
    plan=build()
    save(PLAN,encoded(plan));assert PLAN.read_bytes()==encoded(plan)
    stop=threading.Event();mutex=threading.Lock()
    it=iter(plan['jobs']);completed={}
    def state(error=None):
        current=[x for x in plan['jobs'] if str(x['seq']) in completed]
        js(STATE,dict(utc=now(),verified=len(completed),volumes=len(plan['jobs']),bytes=sum(x['bytes'] for x in current),
           planned_bytes=sum(plan['by_host'].values()),planned_pages_in_verified_volumes=sum(len(x['pages']) for x in current),
           error=error,receipts=completed,closed=len(completed)==92,draw_allowed=False,integrated=False))
    def lane():
        with requests.Session() as c:
            while not stop.is_set():
                with mutex:x=next(it,None)
                if x is None:return
                try:
                    for trial in range(6):
                        try:h=get(c,x,stop);break
                        except (requests.RequestException,IOError) as ex:
                            print(now(),x['seq'],type(ex).__name__,str(ex)[:150],flush=True)
                            if trial==5 or stop.wait(min(90,4*2**trial)):raise
                    if h is None:return
                    with mutex:
                        completed[str(x['seq'])]=h
                        if not stop.is_set():state()
                        print(now(),x['seq'],x['host'],len(completed),x['bytes'],len(x['pages']),flush=True)
                except Exception as exc:
                    stop.set()
                    with mutex:state(type(exc).__name__+' '+str(exc)[:150])
                    raise
    state()
    with ThreadPoolExecutor(max_workers=2) as pool:
        jobs=[pool.submit(lane) for _ in range(2)]
        for job in jobs:job.result()
    assert len(completed)==92
if __name__=='__main__':
    if sys.argv[1:]==['--fetch']:
        with lock('history_source29'):run()
    else:assert PLAN.read_bytes()==encoded(build())
