"""Locate the entire January anchor set regardless of the annual result."""
from queue_jan_targets29_index import MAP,MAP_HASH,SOURCE,INDEX_HASH,R,D,HOME,read,save,sha,encoded
from tail_index import indexes,index_path,verify,locate
from tail_title_events import decode
from concurrent.futures import ThreadPoolExecutor
import gzip,json,sys
from base import now
from jan_ranges import digest
DIR=HOME/'anchor_restore29'
OUT=DIR/'index.json.gz'
def select():
    assert __debug__ and sha(MAP)==MAP_HASH and sha(SOURCE)==read(MAP)['data_sha256']
    with gzip.open(SOURCE,'rb') as f:
        rows={r['page_id']:r for r in map(json.loads,f) if r['next_check']=='different_or_absent_december'}
    assert len(rows)==516 and all(x['jan_ordinary'] for x in rows.values())
    return rows
def run(check):
    assert sha(R/'tail_index3108.json')==INDEX_HASH
    files=read(R/'tail_index3108.json')['indices']
    rows=select()
    def search(pair):
        n,(lo,hi,num,idx,h,xml)=pair
        keys={p for p in rows if lo<=p<=hi}
        if not keys:return []
        path=index_path(idx)
        verify(path,h)
        assert sha(path)==files[idx]['sha256']
        return [dict(page_id=p,source=n,index=idx,xml=xml,start=a,end_inclusive=b,title=decode(t))
                for p,(a,b,t) in locate(path,keys).items()]
    with ThreadPoolExecutor(max_workers=2) as pool:
        data=[]
        for result in pool.map(search,enumerate(indexes(),1)):
            if result:data.extend(result);print(now(),len(data),flush=True)
    ids={x['page_id'] for x in data}
    assert ids<=rows.keys() and len(ids)==len(data)
    blob=gzip.compress(encoded(dict(script=sha(D/'anchor_locate29.py'),source=MAP_HASH,indices=INDEX_HASH,
        rows=sorted(data,key=lambda t:t['page_id']),absent=sorted(rows.keys()-ids))),mtime=0)
    if not check:DIR.mkdir(exist_ok=True);save(OUT,blob)
    assert OUT.read_bytes()==blob
    print(digest(blob))
if __name__=='__main__':run(sys.argv[1:]==['--check'])
