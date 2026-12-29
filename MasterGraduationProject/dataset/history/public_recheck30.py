"""Small, anonymous follow-up for unanswered revision IDs only. No login, edits or lookup by title."""
from base import D,R,P,now,sha,ensure_space
from jan_ranges import read,encoded,digest,save
from pending_api29 import URL,HEADER,split,args_for,MAX_RESPONSE
from feb_targets29 import URL as MIRROR
from datetime import datetime,timedelta
from collections import Counter
import sys,time,gzip,requests,hashlib,json
HOME=P/'tail3108'
WORK=HOME/'public_recheck30'
SQL='enwiki-20250201-redirect.sql.gz'
FROZEN='b69a0147e0dc067f11ad4ef4f60a897f32cc9574fc9bf18a6552b586c42736dc'
API='9bf006acb14885f0eb1bc3e1a1d8ed24a2bd4a76ea19044c2ae7d90a5361c147'
def raw_rows(path,h):
    assert sha(path)==h
    with gzip.open(path) as f:return list(map(json.loads,f))
def scope():
    p=R/'frame_proposal29_092.json';q=R/'pending_api29.json'
    assert __debug__ and sha(p)==FROZEN and sha(q)==API
    before=read(q)
    a=raw_rows(HOME/'supplement29/frame_proposal29_092.jsonl.gz',read(p)['details_sha256'])
    b=raw_rows(HOME/'pending_api29/observations.jsonl.gz',before['details_sha256'])
    missing={x['rev']:x['page_id'] for x in a if x['proposal']=='missing_body'}
    ids={x['rev']:x for x in b if x['rev'] in missing}
    assert len(ids)==len(missing)==132 and all(ids[r]['page_id']==pid for r,pid in missing.items())
    assert Counter(x['status'] for x in ids.values())=={'badrevids':80,'batch_refused_429':5,'not_requested':47}
    return ids
def fetch():
    items=scope()
    assert datetime.fromisoformat(now())>=datetime.fromisoformat(read(R/'pending_api29.json')['last'])+timedelta(hours=2)
    todo=sorted(k for k,x in items.items() if x['status']!='badrevids')
    assert len(todo)==52
    WORK.mkdir(exist_ok=True)
    with requests.Session() as client:
        last=None
        for i in range(0,len(todo),20):
            ids=todo[i:i+20];args=args_for(ids)
            path=WORK/('query_%02d.json.gz'%i)
            if path.exists():
                r=json.loads(gzip.decompress(path.read_bytes()))
                assert r['params']==args
                if r['status']!=200 or 'data' not in r:return
                continue
            if last is not None:time.sleep(max(0,40-time.monotonic()+last))
            with client.get(URL,params=args,headers=HEADER,timeout=(15,80),stream=True,allow_redirects=False) as response:
                rec=dict(url=URL,utc=now(),params=args,status=response.status_code,wait=response.headers.get('Retry-After'))
                if response.status_code==200:
                    data=bytearray()
                    for block in response.iter_content(32768):
                        if len(data)+len(block)>MAX_RESPONSE:raise ValueError('size')
                        data.extend(block)
                    d=json.loads(data)
                    rec['response_sha256']=digest(data)
                    if 'query' in d and not any(k in d for k in ('error','warnings','continue')):
                        assert split(d['query'],ids).keys()==set(ids)
                        rec['data']=d
                    else:rec['reason']=d.get('error',{}).get('code','unexpected')
                last=time.monotonic()
            save(path,gzip.compress(encoded(rec),mtime=0))
            if 'data' not in rec:
                print(now(),i,'stopped',rec['status'],rec.get('reason'),rec.get('wait'));return
            print(now(),i,Counter(x['status'] for x in split(rec['data']['query'],ids).values()))
def redirect_dump():
    p=HOME/'supplement29/dumpstatus.json';q=P/'roster/sha1sums.txt'
    assert __debug__ and sha(p)=='3d438339c61cfcc7c240ea35d740a5a120ac8c1b5a32428856c4135bed78a964'
    assert sha(q)=='d004b50e72518a3fd369401144fe98675b384081a7e5ae1d217dc364c4645216'
    info=read(p)['jobs']['redirecttable'];v=info['files'][SQL]
    assert info['status']=='done' and v['url']=='/enwiki/20250201/'+SQL
    assert [x.split()[0] for x in q.read_text().splitlines() if x.split()[-1:]==[SQL]]==[v['sha1']]
    ensure_space(100);WORK.mkdir(exist_ok=True);src=WORK/SQL;partial=WORK/(SQL+'.partial')
    if not src.exists():
        with requests.Session() as client:
            while True:
                pos=partial.stat().st_size if partial.exists() else 0
                if pos==v['size']:break
                last=min(pos+32*1024**2,v['size'])-1
                with client.get(MIRROR+SQL,headers={**HEADER,'Range':f'bytes={pos}-{last}'},stream=True,timeout=(20,100)) as resp:
                    assert resp.status_code==206 and resp.headers['Content-Range']==f"bytes {pos}-{last}/{v['size']}"
                    with partial.open('ab') as f:
                        for block in resp.iter_content(2**19):
                            assert f.tell()+len(block)<=last+1
                            f.write(block)
                    assert partial.stat().st_size==last+1
                print(now(),partial.stat().st_size)
        with partial.open('rb') as f:assert hashlib.file_digest(f,'sha1').hexdigest()==v['sha1']
        assert not src.exists()
        partial.rename(src)
    assert src.stat().st_size==v['size']
    with src.open('rb') as f:assert hashlib.file_digest(f,'sha1').hexdigest()==v['sha1']
    save(WORK/'source.json',encoded(dict(sha256=sha(src),entry=v,updated=info['updated'],url=MIRROR+SQL)))
if __name__=='__main__':
    if sys.argv[1:]==['--redirect']:redirect_dump()
    elif sys.argv[1:]==['--unanswered']:fetch()
    else:print(len(scope()))
