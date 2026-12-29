"""Locate only the stable January queue IDs in previously verified, local January indexes."""
import gzip,json
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from base import P,D,R,sha,now
from jan_ranges import save,encoded,read
from tail_index import indexes,index_path,verify,locate,HOME
from tail_title_events import decode

DIR=HOME/'queue_jan29'
LOCATORS=DIR/'index.json.gz'
SOURCE=HOME/'queue_map29.jsonl.gz'
MAP=R/'queue_map29.json'
TYPES={'stable_rosters_different_opening':1288,'stable_rosters_no_opening':35,'stable_and_matching_needs_prior_review':6}
MAP_HASH='8ad244351aa3252ff3bd3615bf84bffa554bba347bf19049a104c511c51ef8e8'
INDEX_HASH='c2102a68f92a8510d5a76f498316f104d50e558f1b6a7263fb6f2d9617271f7c'

def select():
    assert __debug__ and sha(MAP)==MAP_HASH and sha(SOURCE)==read(MAP)['data_sha256']
    assert sha(D/'queue_map29.py')==read(MAP)['code']
    with gzip.open(SOURCE,'rb') as f:rows=list(map(json.loads,f))
    assert len(rows)==len({x['page_id'] for x in rows})==3869
    chosen={r['page_id']:r for r in rows if r['next_check'] in TYPES}
    assert Counter(x['next_check'] for x in chosen.values())==TYPES
    for pid,r in chosen.items():
        assert r['dec_rev']==r['jan_rev'] and r['stable'] and r['dec_ordinary'] and r['jan_ordinary']
        assert not any(r[k] for k in ('title_collision','revision_collision','children','other_claims','lifecycle_events','bridge_events'))
    return chosen

def explain():
    DIR.mkdir(exist_ok=True)
    chosen=select()
    path=R/'tail_index3108.json'
    assert sha(path)==INDEX_HASH
    files=read(path)['indices']
    def work(i,src):
        lo,hi,no,name,h,xml=src
        eligible={pid for pid in chosen if lo<=pid<=hi}
        if not eligible:return {}
        filename=index_path(name)
        verify(filename,h)
        assert files[name]['sha256']==sha(filename)
        res=locate(filename,eligible)
        return {pid:dict(page_id=pid,source=i,index=name,xml=xml,start=a,end_inclusive=b,title=decode(title)) for pid,(a,b,title) in res.items()}
    out={}
    with ThreadPoolExecutor(max_workers=3) as pool:
        for group in pool.map(work,range(1,69),indexes()):
            assert not group.keys()&out.keys()
            out.update(group)
            if group:print(now(),'located',len(out),flush=True)
    assert out.keys()<=chosen.keys()
    data=dict(script=sha(D/'queue_jan_targets29_index.py'),queue=MAP_HASH,index=INDEX_HASH,
        rows=[out[k] for k in sorted(out)],missing=sorted(chosen.keys()-out.keys()))
    save(LOCATORS,gzip.compress(encoded(data),mtime=0))
    print(len(out),len(data['missing']),sha(LOCATORS),flush=True)

if __name__=='__main__':explain()
