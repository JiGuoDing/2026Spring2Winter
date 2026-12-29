"""Read targets by February dump offset, with the opening time and exact event digest fixed."""
import gzip,time,sys,re,json
from collections import Counter,defaultdict
from jan_plan29 import spans
from jan_download29 import lock,cut
import requests
from jan_repair_verify import verify_block,BlockError
from feb_targets29 import (ROOT,SUMMARY,TARGET,IDX,manifest,HEADER,URL,PIN,AUDIT,save,read,encoded,
                          digest,sha,now,js,ensure_space,R,D,REFERENCE)

WORK=ROOT/'sources'
PROGRESS=R/'feb_read29_progress.json'
REPORT=R/'feb_read29.json'
ROWS=ROOT/'checks.jsonl.gz'
PLAN=ROOT/'fetch.json'
UNIT=1024**2

def groups(data):
    grouped=defaultdict(dict)
    for t in data:
        if 'xml' in t:
            block=grouped[t['source_no']].setdefault(t['start'],[t['start'],t['end_inclusive'],[]])
            assert block[1]==t['end_inclusive']
            block[2].append(t['page_id'])
    result=[]
    for n,v in sorted(grouped.items()):
        for row in spans(sorted(v.values()),penalty=512*1024,cap=10*UNIT):
            result.append(dict(number=n,**row))
    return result

def load():
    info=read(SUMMARY)
    assert __debug__ and info['script']==sha(D/'feb_targets29.py') and info['sha1sums']==PIN
    assert info['frame']==REFERENCE and info['audit']==AUDIT and info['target_sha256']==sha(TARGET)
    items=json.loads(gzip.decompress(TARGET.read_bytes()))
    refs={p['page_id']:p for p in items}
    seq=manifest()
    assert len(items)==len(refs)==2515 and len({r['rev'] for r in items})==2515
    for pid,t in refs.items():
        if 'xml' not in t:continue
        a,b,name,h,xml=seq[t['source_no']-1]
        assert a<=pid<=b and xml==t['xml'] and name==t['index'] and h==info['indexes'][name]['sha1']
        assert t['expected_digest'] and '2025-01-22'<=t['ts']<'2025-02-01'
    jobs=groups(items)
    assert sum(len(j['blocks']) for j in jobs)==info['blocks']
    assert sum(len(ids) for j in jobs for a,b,ids in j['blocks'])==info['located']
    assert sorted(pid for pid in refs if 'xml' not in refs[pid])==info['no_index_entry']
    return refs,seq,jobs

class ServiceStop(RuntimeError):pass

def transfer(c,xml,a,b):
    assert re.fullmatch(r'enwiki-20250201-pages-articles-multistream\d+\.xml-p\d+p\d+\.bz2',xml)
    assert 0<=a and (b is None or 0<=b-a<10*UNIT)
    with c.get(URL+xml,headers={**HEADER,'Range':f"bytes={a}-{b if b is not None else ''}"},
               stream=True,timeout=(14,90)) as resp:
        if resp.status_code in (403,429):raise ServiceStop(resp.status_code)
        resp.raise_for_status()
        m=re.fullmatch(r'bytes (\d+)-(\d+)/(\d+)',resp.headers.get('Content-Range',''))
        if resp.status_code!=206 or not m:raise IOError('no range proof')
        lo,hi,length=map(int,m.groups())
        if (lo,hi)!=(a,b if b is not None else length-1) or hi>=length or not 0<hi-lo+1<=16*UNIT:
            raise IOError('unexpected range')
        body=bytearray()
        for chunk in resp.iter_content(256*1024):
            if len(body)+len(chunk)>hi-lo+1:raise IOError('oversized')
            body.extend(chunk)
        if len(body)!=hi-lo+1:raise IOError('incomplete range')
        return bytes(body),length

def fetch(c,xml,job,folder,network):
    name=str(job['start'])
    block=folder/(name+'.bin');proof=folder/(name+'.json')
    if not proof.exists():
        if not network:raise FileNotFoundError(proof)
        for i in range(5):
            try:raw,length=transfer(c,xml,job['start'],job['end']);break
            except (requests.RequestException,OSError):
                if i==4:raise
                time.sleep(5*(i+1))
        filtered,entries=cut(raw,job)
        obj=dict(xml=xml,start=job['start'],length=length,bytes=len(raw),sha256=digest(filtered),
                 entries=entries,plan=digest(encoded(job)))
        save(block,filtered);save(proof,encoded(obj))
        time.sleep(.18)
    raw=block.read_bytes();meta=read(proof)
    assert meta['plan']==digest(encoded(job)) and meta['sha256']==digest(raw) and meta['xml']==xml
    assert meta['start']==job['start'] and meta['bytes']==(job['end']+1 if job['end'] is not None else meta['length'])-job['start']
    return raw,meta

def check(job,meta,raw,refs):
    cursor=0;rows=[]
    for (a,b,ids),e in zip(job['blocks'],meta['entries'],strict=True):
        assert a==e['start'] and e['end']==(b if b is not None else meta['length']-1)
        assert ids==e['pages'] and cursor==e['offset'] and e['size']==e['end']-a+1
        body=raw[cursor:cursor+e['size']];cursor+=e['size']
        assert digest(body)==e['sha256']
        part={p:refs[p] for p in ids}
        assert all(t['xml']==meta['xml'] and t['start']==a and t['end_inclusive']==b for t in part.values())
        result=verify_block(body,part)
        assert [r['page_id'] for r in result]==sorted(ids)
        for r in result:
            t=part[r['page_id']]
            if r['verified']:
                assert r['event_digest_verified'] and r['digest']==t['expected_digest']
                assert (r['rev'],r['nbytes'],r['parent'],r['ts'])==(t['rev'],t['nbytes'],t['parent'],t['ts'])
            observed_name_ok=t['title'].replace(' ','_')==t['index_title']
            r.update(number=job['number'],block=a,index_title_matches=observed_name_ok,
                assessment='exact_opening' if r['verified'] and observed_name_ok else
                    ('index_title_differs' if r['verified'] else r['reason']))
            rows.append(r)
    assert cursor==len(raw)
    return rows

def run(network):
    if network:
        start=time.monotonic()
        while not SUMMARY.exists():
            if time.monotonic()-start>2400:raise TimeoutError('no verified indexes')
            time.sleep(6)
        ensure_space(180);WORK.mkdir(exist_ok=True)
    refs,seq,jobs=load()
    controls={f:sha(D/f) for f in ('feb_read29.py','feb_targets29.py','jan_plan29.py','jan_download29.py','jan_repair_verify.py','redirect_source.py')}
    plan=dict(inputs=sha(SUMMARY),controls=controls,jobs=jobs)
    if network:save(PLAN,encoded(plan))
    else:assert read(PLAN)==plan
    info=read(SUMMARY)
    held=info['no_index_entry']
    by_source=defaultdict(list)
    for j in jobs:by_source[j['number']].append(j)
    checked={p:dict(page_id=p,rev=refs[p]['rev'],verified=False,assessment='no_index_entry') for p in held}
    counts=Counter(r['assessment'] for r in checked.values())
    stats=Counter();pieces={}
    def update(closed=False,error=None):
        if network:js(PROGRESS,dict(utc=now(),sources=len(pieces),expected_sources=len(by_source),requests=len(jobs),
            stats=stats,accounted=len(checked),expected=len(refs),findings=counts,closed=closed,error=error,draw_allowed=False))
    update()
    try:
        with requests.Session() as c:
            for n,work in by_source.items():
                _,_,idx,_,xml=seq[n-1]
                folder=WORK/f'{n:02d}'
                if network:folder.mkdir(exist_ok=True)
                assert sha(IDX/idx)==info['indexes'][idx]['sha256']
                book=[];length=None
                for job in work:
                    raw,meta=fetch(c,xml,job,folder,network)
                    assert length is None or length==meta['length']
                    length=meta['length']
                    for row in check(job,meta,raw,refs):
                        pid=row['page_id']
                        assert pid not in checked
                        checked[pid]=row;counts[row['assessment']]+=1
                    book.append(meta)
                    stats.update(requests=1,compressed_bytes=len(raw),network_bytes=meta['bytes'],blocks=len(meta['entries']))
                    if stats['requests']%8==0:update()
                pieces[str(n)]=dict(index=idx,xml=xml,length=length,receipts=digest(encoded(book)),ranges=len(work))
                update()
                print(now(),n,len(checked),dict(counts),stats['requests'],len(jobs),flush=True)
    except Exception as e:
        update(error=type(e).__name__+' '+str(e)[:160]);raise
    assert checked.keys()==refs.keys() and stats['blocks']==info['blocks'] and stats['requests']==len(jobs)
    payload=gzip.compress(b''.join(encoded(checked[k]) for k in sorted(checked)),mtime=0)
    doc=dict(plan=sha(PLAN),sources=pieces,targets=len(refs),stats=stats,findings=counts,rows_sha256=digest(payload),
             full_archive_digest_verified=False,integrated=False,draw_allowed=False,
             limit='Only exact target revisions strictly before 2025-02-01 count as opening evidence. Later or absent revisions do not decide survival.')
    if network:
        save(ROWS,payload);save(REPORT,encoded(doc));update(True)
    else:assert ROWS.read_bytes()==payload and read(REPORT)==json.loads(encoded(doc))
    print(dict(counts),sha(REPORT))

if __name__=='__main__':
    with lock('feb_read'):run(sys.argv[1:]==['--follow'])
