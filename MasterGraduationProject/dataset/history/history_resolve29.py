"""Cross-check exact event IDs on the two archive hosts. Snapshot metadata does not reassign pages."""
from history_ship29 import server,guard,read,DIR,PLAN,PIN,STATUS as TRANSPORT,label
from base import D,P,R,sha,js,now
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from redirect_source import classify
import threading,json,gzip,base64,hashlib,time,sys,os
PROGRESS=R/'history_resolve29_progress.json'
REPORT=R/'history_resolve29.json'
CODE=D/'history_member29.py'
FOUND=DIR/'observations'
CHECKS=DIR/'validation'
ROLE='e02abc958928dfd67778e5dbf31163a03d173c07f46955ea55354a14028a63a0'
FEB='b3bf0aab87ae83b1344c2f4e4d4261ac1353822abc55d82ca32be254dc92e14d'

def encode(d):return (json.dumps(d,sort_keys=True,ensure_ascii=False,separators=(',',':'))+'\n').encode()
def checkbytes(path,b,write):
    if not path.exists() and write:
        t=path.with_suffix(path.suffix+'.%d.tmp'%os.getpid())
        with t.open('xb') as f:f.write(b)
        t.rename(path)
    assert path.read_bytes()==b
def refs():
    assert sha(PLAN)==PIN and sha(R/'opening_roles29.json')==ROLE and sha(R/'feb_targets29.json')==FEB
    p=DIR.parent/'opening_roles29.jsonl.gz'
    assert sha(p)==read(R/'opening_roles29.json')['details_sha256']
    with gzip.open(p,'rb') as f:missing={r['page_id']:r for r in map(json.loads,f) if r['role']=='unresolved'}
    path=DIR.parent/'feb29/targets.json.gz'
    assert sha(path)==read(R/'feb_targets29.json')['target_sha256']
    items={}
    for t in json.loads(gzip.decompress(path.read_bytes())):
        pid=t['page_id']
        if pid in missing:
            assert t['rev']==missing[pid]['rev'] and t['ts']<'2025-02-01' and t['expected_digest']
            items[pid]={k:t[k] for k in ('rev','page_id','ts','parent','title','nbytes','expected_digest')}
            items[pid]['prior']=missing[pid]['body']
    assert len(items)==len({r['rev'] for r in items.values()})==403
    return items

def verdict(t,r,seen):
    if r is None:return 'revision_not_in_owner_volume' if seen else 'page_not_in_owner_volume'
    if t['rev']!=r['rev']:raise ValueError('revision')
    if r['hidden'] or not r.get('content'):return 'no_visible_text'
    if r['observed_owner']!=t['page_id']:return 'owner_differs'
    if r['ts']!=t['ts'].replace(' ','T')+'Z' or r['ts']>='2025-02-01' or r['parent']!=t['parent']:return 'metadata_differs'
    if r['model']!='wikitext' or r['format'] not in (None,'text/x-wiki'):return 'other_model'
    raw=gzip.decompress(base64.b64decode(r['content'],validate=True))
    if hashlib.sha256(raw).hexdigest()!=r['sha256']:raise ValueError('transfer')
    if len(raw)!=t['nbytes'] or len(raw)!=r['bytes'] or r['length']!=len(raw):return 'length_differs'
    actual=int(hashlib.sha1(raw).hexdigest(),16)
    if not r['declared'] or any(int(v,36)!=actual for v in (t['expected_digest'],r['declared'],r['text_digest'] or r['declared'])):
        return 'digest_differs'
    kind=classify(raw.decode('utf8'))[0]
    if r['observed_ns']!=0 or r['observed_title']!=t['title'].replace(' ','_'):return 'snapshot_label_differs'
    if kind=='no_directive':return 'exact_ordinary_body'
    if kind in ('direct','qualified'):return 'exact_redirect'
    return 'directive_review'

def inspect(job,items,write,code):
    h=job['host'];name=label(job);n=job['seq']
    ack=P/'logs'/(h+'_'+name+'.json')
    assert sha(ack)==read(TRANSPORT)['signed_proofs'][str(n)]
    path=name+'/'+job['file']
    receipt=read(ack);proof=DIR/('%03d.json'%n);src=read(proof)
    assert src['job']==job and src['plan']==PIN and receipt['host']==h
    assert receipt['hashes']['phase2_20261225/'+path]==src['sha256']
    assert receipt['hashes']['phase2_20261225/'+name+'/'+proof.name]==sha(proof)
    targets=[items[p] for p in job['pages']]
    args=dict(path=path,bytes=job['bytes'],sha256=src['sha256'],targets=targets)
    p=FOUND/('%03d.json.gz'%n)
    if not p.exists():
        assert write
        obj=server(h,code+'\nserve(root,params,digest)\n',args)
        obj.update(archive=src['sha256'],member_code=sha(CODE),arguments=hashlib.sha256(encode(args)).hexdigest())
        checkbytes(p,gzip.compress(encode(obj),mtime=0),True)
    data=json.loads(gzip.decompress(p.read_bytes()))
    assert data['archive']==src['sha256'] and data['member_code']==sha(CODE) and data['arguments']==hashlib.sha256(encode(args)).hexdigest()
    found={x['rev']:x for x in data['records']}
    assert len(found)==len(data['records']) and found.keys()<={x['rev'] for x in targets}
    rows=[]
    for t in targets:
        rec=found.get(t['rev'])
        status=verdict(t,rec,t['page_id'] in data['page_ids'])
        rows.append(dict(page_id=t['page_id'],rev=t['rev'],prior=t['prior'],finding=status,volume=n,host=h,
            payload_sha256=rec.get('sha256') if rec else None))
    q=CHECKS/('%03d.json'%n)
    doc=dict(transport=sha(ack),observation=sha(p),counts=data['counts'],rows=rows)
    checkbytes(q,encode(doc),write)
    return doc,sha(q)

def run(write):
    assert __debug__ and sha(D/'redirect_source.py')=='a69549aa93ad96caf1679ad26debbbb199cc97bc9037d69fd06677212e8a9901'
    items=refs();jobs=read(PLAN)['jobs'];code=CODE.read_text(encoding='utf8')
    if write:
        FOUND.mkdir(exist_ok=True);CHECKS.mkdir(exist_ok=True)
    statuses={};proofs={};errors={};active={};mu=threading.Lock();start=time.monotonic()
    def update():
        if write:js(PROGRESS,dict(utc=now(),processed=len(proofs),volumes=len(jobs),pages=len(statuses),expected_in_ranges=402,
              findings=Counter(x['finding'] for x in statuses.values()),errors=errors,active=active,proofs=proofs,
              closed=len(proofs)==len(jobs),draw_allowed=False,integrated=False))
    def lane(host):
        try:
            while True:
                meta=read(TRANSPORT)
                with mu:
                    todo=[j for j in jobs if j['host']==host and str(j['seq']) not in proofs]
                    ready=[x for x in todo if str(x['seq']) in meta['signed_proofs']]
                if not todo:return
                if not ready:
                    if not write or meta['errors'].get(host) or time.monotonic()-start>86400:raise RuntimeError('see shipping')
                    time.sleep(10);continue
                j=ready[0];num=str(j['seq'])
                with mu:active[host]=j['seq'];update()
                result,signature=inspect(j,items,write,code)
                with mu:
                    proofs[num]=signature;active.pop(host)
                    for r in result['rows']:
                        assert r['page_id'] not in statuses
                        statuses[r['page_id']]=r
                    update()
                    print(now(),host,num,len(proofs),len(statuses),Counter(r['finding'] for r in result['rows']),flush=True)
        except Exception as exc:
            with mu:errors[host]=type(exc).__name__+' '+str(exc)[:170];update()
            raise
    update()
    with ThreadPoolExecutor(max_workers=2) as pool:
        fs=[pool.submit(lane,h) for h in ('gpu04','gpu05')]
        for f in fs:f.result()
    assert len(proofs)==92 and items.keys()-statuses.keys()=={81719834}
    doc=dict(acquisition=PIN,script=sha(D/'history_resolve29.py'),decoder=sha(CODE),results=proofs,
        findings=Counter(x['finding'] for x in statuses.values()),checked=len(statuses),outside_ranges=[81719834],
        integrated=False,draw_allowed=False,limitations='Check exact dated revisions only. Missing IDs are not evidence of deletion.')
    checkbytes(REPORT,encode(doc),write)
if __name__=='__main__':
    with guard('decode'):run(sys.argv[1:]==['--follow'])
