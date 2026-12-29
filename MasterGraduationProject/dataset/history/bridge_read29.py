"""Check fixed successor revisions only after primary February reads; missing event fields stay missing."""
from bridge_index29 import PLAN,DOC,targets,HOME
from feb_read29 import WORK,PLAN as PRIMARY,PROGRESS,fetch,lock,requests,js,now,ensure_space
from jan_ranges import D,R,encoded,digest,sha,save,read
from jan_repair_verify import _parse,_decompress,verify_block
from archive_frame29 import HOSTS,pack
from collections import Counter,defaultdict
import time,gzip,json,sys

ROOT=HOME/'bridge_read29'
OUT=R/'bridge_read29.json'
STATE=R/'bridge_read29_progress.json'
RECEIPT=R/'bridge_read29_storage.json'
ROWS=ROOT/'checked.jsonl.gz'
INDEX=ROOT/'index.json'

def verify(raw,subset):
    # When event length is unavailable, the only available byte count for
    # verification is the XML declaration itself. Do not call it independent.
    expected={p:dict(v) for p,v in subset.items()}
    if any(t['nbytes'] is None for t in expected.values()):
        pages=_parse(_decompress(raw,all(t['end_inclusive'] is None for t in expected.values())))
        for page in pages:
            i=page.findtext('id','')
            if not i.isdecimal() or int(i) not in expected:continue
            row=expected[int(i)]
            rev=page.find('revision')
            if rev is None or rev.findtext('id')!=str(row['rev']):continue
            text=rev.find('text')
            n=text.get('bytes','') if text is not None else ''
            if row['nbytes'] is None and n.isdecimal():row['nbytes']=int(n)
    results=[]
    for r in verify_block(raw,expected):
        t=subset[r['page_id']]
        title=t['index_title']==t['title'].replace(' ','_')
        if not r['verified']:decision=r['reason']
        elif not title:decision='index_title_differs'
        elif not r['event_digest_verified'] or t['nbytes'] is None:decision='xml_only_payload'
        else:decision='matching_event_payload'
        results.append(dict(**r,prior=t['prior'],event_nbytes=t['nbytes'],index_title_matches=title,decision=decision))
    return results

def local_block(job,n,a,b,xml):
    raw,meta=fetch(None,xml,job,WORK/f'{n:02d}',False)
    e,=[v for v in meta['entries'] if v['start']==a]
    assert e['end']==(b if b is not None else meta['length']-1)
    part=raw[e['offset']:e['offset']+e['size']]
    assert digest(part)==e['sha256']
    return part

def run(publish):
    assert __debug__
    start=time.monotonic()
    while not (DOC.is_file() and read(PROGRESS)['closed']):
        if not publish or read(PROGRESS)['error'] or time.monotonic()-start>3600:raise RuntimeError('check February jobs first')
        time.sleep(10)
    assert sha(PLAN)==read(DOC)['sha256'] and sha(D/'bridge_index29.py')==read(DOC)['script']
    requested=targets()
    items=json.loads(gzip.decompress(PLAN.read_bytes()))
    assert len(items)==len(requested) and {t['page_id'] for t in items}==requested.keys()
    existing={(job['number'],a):job for job in read(PRIMARY)['jobs'] for a,b,ids in job['blocks']}
    bykey=defaultdict(dict);checked={}
    for t in items:
        pid=t['page_id']
        assert all(t[k]==v for k,v in requested[pid].items())
        if 'xml' in t:bykey[t['source_no'],t['start']][pid]=t
        else:checked[pid]=dict(page_id=pid,rev=t['rev'],prior=t['prior'],decision='no_index_entry',verified=False)
    assert len(bykey)==read(DOC)['blocks']
    if publish:ensure_space(150);ROOT.mkdir(exist_ok=True)
    streams={h:bytearray() for h in HOSTS};index=[];net=0
    def status(error=None,closed=False):
        if publish:js(STATE,dict(utc=now(),blocks=len(index),expected=len(bykey),accounted=len(checked),
                    targets=len(items),closed=closed,error=error,draw_allowed=False,outside_candidates=True))
    status()
    try:
        with requests.Session() as c:
            for (n,a),subset in sorted(bykey.items()):
                t=next(iter(subset.values()));b=t['end_inclusive'];xml=t['xml']
                assert all((v['xml'],v['end_inclusive'])==(xml,b) for v in subset.values())
                prev=existing.get((n,a))
                if prev:raw=local_block(prev,n,a,b,xml)
                else:
                    folder=ROOT/f'{n:02d}'
                    if publish:folder.mkdir(exist_ok=True)
                    job=dict(number=n,start=a,end=b,blocks=[[a,b,sorted(subset)]])
                    raw,meta=fetch(c,xml,job,folder,publish)
                    net+=meta['bytes']
                assert b is None or len(raw)==b-a+1
                host=min(streams,key=lambda h:len(streams[h]))
                index.append(dict(host=host,xml=xml,start=a,end=b,offset=len(streams[host]),size=len(raw),
                    sha256=digest(raw),reused=prev is not None,targets=sorted(subset)))
                streams[host].extend(raw)
                for r in verify(raw,subset):
                    assert r['page_id'] not in checked
                    checked[r['page_id']]=r
                if len(index)%10==0 or len(index)==len(bykey):
                    status();print(now(),len(index),len(bykey),flush=True)
        assert checked.keys()==requested.keys()
        report=dict(script=sha(D/'bridge_read29.py'),plan=sha(DOC),targets=len(checked),blocks=len(index),bytes_read=net,
                    cached=sum(e['reused'] for e in index),decisions=Counter(x['decision'] for x in checked.values()),
                    prior_by_decision={prior:Counter(x['decision'] for x in checked.values() if x['prior']==prior)
                      for prior in sorted(set(x['prior'] for x in checked.values()))},
                    outside_candidates=True,draw_allowed=False,integrated=False,full_archive_verified=False,
                    limits='Snapshot-only byte counts or checksums are not independent corroboration. No missing event fields are filled, and later revisions are not substituted.')
        data={ROWS:gzip.compress(b''.join(encoded(checked[k]) for k in sorted(checked)),mtime=0),
              INDEX:encoded(index),**{ROOT/(h+'.bin'):bytes(v) for h,v in streams.items()}}
        report['hashes']={k.name:digest(v) for k,v in data.items()}
        data[OUT]=encoded(report)
        for k,v in data.items():
            if publish:save(k,v)
            assert sha(k)==digest(v)
        common=[PLAN,DOC,OUT,ROWS,INDEX]+[D/(name+'.py') for name in ('bridge_index29','bridge_read29',
                  'test_bridge_read29','feb_read29','jan_repair_verify','redirect_source')]
        acks={}
        for h in HOSTS:
            files={p.name:p for p in common+[ROOT/(h+'.bin')]}
            acks[h]=pack(h,'bridge_read29',files,publish and not RECEIPT.exists())
        signed=dict(hosts=acks,draw_allowed=False,integrated=False)
        if publish:save(RECEIPT,encoded(signed))
        assert read(RECEIPT)==signed
        status(closed=True);print(report['decisions'],sha(RECEIPT))
    except Exception as exc:
        status(error=type(exc).__name__+': '+str(exc)[:140]);raise
if __name__=='__main__':
    with lock('bridge_read'):run(sys.argv[1:]==['--follow'])
