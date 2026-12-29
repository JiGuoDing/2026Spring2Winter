"""Pin the January snapshot locators of tail overlap pages not in the initial recovery."""
import sys,json,gzip
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from base import D,R,P,db,sha,now
from tail_index import HOME,indexes,index_path,verify,locate
from jan_ranges import read,encoded,save
from tail_title_events import decode
from tail_january import january_files
from candidate_merge29 import bound
from jan_download29 import RAW
from jan_publish29 import ACKS

DIR=HOME/'extra29'
PLAN=R/'jan_extra29_plan.json'
SPEC=DIR/'locators.json'
PINS={'jan_reconcile29':'d1f85bbc1b1be7d4621800198f05a9b71535c1df09b4a163608fd59fcfe6fdae',
      'tail_index3108':'c2102a68f92a8510d5a76f498316f104d50e558f1b6a7263fb6f2d9617271f7c',
      'tail_projection3108':'5aee2ced7675f4e82060d6996c1340d40dcf39bf85838de9e9bd9bbc45cfc486',
      'tail_january3108':'2340594740997581097c99fd35c80893fdc80f8a0ff61dd0b6b4b587fc24f472'}

def select():
    for n,h in PINS.items():assert sha(R/(n+'.json'))==h
    review=read(R/'tail_projection3108.json')['files']['review']
    assert sha(D/review['path'])==review['sha256']
    checked={}
    parts=january_files(checked)
    assert all(read(R/'tail_january3108.json')['inputs'][k]==v for k,v in checked.items())
    with db(threads=1,limit='680MB') as c:
        rows=c.execute("""select r.page_id,r.comparison,r.candidate_rev,r.rev,j.rev,j.ts,j.parent,j.nbytes,j.redirect,j.wiki
            from read_parquet(?) r left join read_parquet(?) j using(page_id)
            where need='pending' and scope='overlap' and comparison in ('absent','unreadable','different_revision')
            order by r.page_id""",[str(D/review['path']),parts]).fetchall()
    assert len(rows)==len({r[0] for r in rows})==661
    data=bound()
    ids={r[0] for r in rows}
    refs={r[0]:dict(zip(data['columns'],r,strict=True)) for r in data['rows'] if r[0] in ids}
    selected={};held=[]
    for pid,reason,rev,alt,snap,t,parent,n,redirect,wiki in rows:
        p=refs[pid]
        assert p['rev']==rev
        if rev!=snap:
            held.append(dict(page_id=pid,rev=rev,jan_rev=snap,reason=reason))
            continue
        assert wiki and not redirect and t is not None and str(t)<'2025-02-01' and n>0
        selected[pid]=dict(page_id=pid,rev=rev,ts=str(t),parent=parent or 0,nbytes=n,
                           previous=reason,alternate_rev=alt,candidate_title=p['title'],
                           expected_digest=p['event_hash'] if str(t)>='2025-01-22' else None)
    assert Counter(v['previous'] for v in selected.values())=={'absent':594,'unreadable':45,'different_revision':1}
    assert len(held)==21
    return selected,held

def plan():
    DIR.mkdir(exist_ok=True)
    items,other=select()
    by_page={}
    print(now(),'selected',len(items),len(other),flush=True)
    known=read(R/'tail_index3108.json')['indices']
    def inspect(i,source):
        lo,hi,no,name,h,xml=source
        wanted={k for k in items if lo<=k<=hi}
        if not wanted:return {}
        path=index_path(name)
        verify(path,h)
        assert sha(path)==known[name]['sha256']
        located=locate(path,wanted)
        assert set(located)==wanted
        return {pid:dict(index=name,xml=xml,source=i,start=s,end_inclusive=e,title=decode(title)) for pid,(s,e,title) in located.items()}
    with ThreadPoolExecutor(max_workers=2) as pool:
        for found in pool.map(inspect,range(1,69),indexes()):
            assert not (found.keys() & by_page.keys())
            by_page.update(found)
            if found:print(now(),'located',len(by_page),flush=True)
    assert by_page.keys()==items.keys()
    blocks={}
    for pid,t in items.items():
        t.update(by_page[pid])
        k=(t['xml'],t['start'])
        b=blocks.setdefault(k,dict(source=t['source'],xml=k[0],start=k[1],end=t['end_inclusive'],pages=[]))
        assert b['end']==t['end_inclusive']
        b['pages'].append(pid)
    for key,h in read(R/'jan_reconcile29.json')['proofs'].items():
        f=ACKS/(key+'.json');assert sha(f)==h
        file=RAW/key/'index.json'
        assert sha(file)==read(f)['hashes']['index.json']
        index=read(file)
        for seg in index['blocks']:
            k=(index['xml'],seg['start'])
            if k not in blocks:continue
            b=blocks[k]
            assert 'cached' not in b and b['end'] in (None,seg['end'])
            b.update(cached=key,offset=seg['offset'],size=seg['size'],sha256=seg['sha256'])
    ordered=sorted(blocks.values(),key=lambda b:(b['source'],b['start']))
    save(SPEC,encoded(dict(targets=list(items.values()),held=other,blocks=ordered)))
    report=dict(pins=PINS,script=sha(D/'jan_extra29_plan.py'),locator_sha256=sha(SPEC),
        targets=len(items),alternate=sum(v['previous']=='different_revision' for v in items.values()),
        title_changes=sum(v['title']!=v['candidate_title'] for v in items.values()),
        other_revisions=len(other),blocks=len(ordered),available=sum('cached' in b for b in ordered),
        bytes_needed=sum(b['end']-b['start']+1 for b in ordered if 'cached' not in b and b['end'] is not None),
        requests=sum('cached' not in b for b in ordered),
        tails=sum(b['end'] is None for b in ordered if 'cached' not in b),draw_allowed=False,integrated=False)
    save(PLAN,encoded(report))
    print(report)
if __name__=='__main__':plan()
