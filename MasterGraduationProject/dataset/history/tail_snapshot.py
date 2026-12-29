"""Check all nine January targets in the first multistream segment, preserving the source blocks."""
import csv,gzip,json,sys,time
from collections import defaultdict
from tail_index import indexes,index_path,verify,TARGETS,HOME,URL,HEADER
from tail_stage import save
from trace_january_blocks import index_offsets,verify_block
from base import D,R,P,sha,ensure_space
import requests

DATA=HOME/'snapshot_first'
REPORT=R/'tail_snapshot_first3108.json'

def run(download):
    summary=json.loads((R/'tail_recovery3108.json').read_bytes())
    assert summary['files']['private/tail3108/january_targets.csv.gz']==sha(TARGETS)
    lo,hi,i,name,h,xml=indexes()[0]
    verify(index_path(name),h)
    with gzip.open(TARGETS,'rt',encoding='utf8') as f:
        pages={int(r['page_id']):r for r in csv.DictReader(f) if lo<=int(r['page_id'])<=hi}
    blocks=defaultdict(list)
    offsets=index_offsets(index_path(name).read_bytes(),pages)
    assert set(offsets)==set(pages) and len(pages)==9
    for pid,(a,b,title) in offsets.items():
        assert b and 0<=a<=b and b-a<16*1024**2
        blocks[a,b].append(pid)
    assert len(blocks)==7
    ensure_space(230)
    DATA.mkdir(exist_ok=True)
    entries={};out=[];failures={}
    with requests.Session() as client:
        for (a,b),ids in sorted(blocks.items()):
            path=DATA/(xml+'.'+str(a)+'.block')
            if not path.exists() and download:
                for attempt in range(3):
                    try:
                        with client.get(URL+xml,headers=dict(HEADER,Range=f'bytes={a}-{b}'),stream=True,timeout=(12,60)) as resp:
                            if resp.status_code in (429,403):raise RuntimeError('policy response '+str(resp.status_code))
                            resp.raise_for_status()
                            assert resp.status_code==206 and resp.headers['Content-Range'].startswith(f'bytes {a}-{b}/')
                            raw=resp.content
                        assert len(raw)==b-a+1
                        save(path,raw)
                        time.sleep(1)
                        break
                    except requests.RequestException:
                        if attempt==2:raise
                        time.sleep(6)
            raw=path.read_bytes()
            assert len(raw)==b-a+1
            entries[path.name]=dict(sha256=sha(path),start=a,end=b,pages=sorted(ids))
            for pid in ids:
                row=pages[pid]
                expected=[pid,int(row['rev']),row['jan_ts'].replace(' ','T')+'Z',int(row['jan_bytes']),
                          row['title'],int(row['jan_parent'] or 0),None]
                if not row['title']:
                    failures[pid]='unverified title'
                    continue
                try:out.append(verify_block(raw,expected,offsets[pid][2]))
                except AssertionError:failures[pid]='block identity or content mismatch'
            print(a,b,len(ids),len(out),flush=True)
    assert len(out)+len(failures)==len(pages)
    report=dict(index=name,index_sha1=h,source=URL+xml,script=sha(D/'tail_snapshot.py'),
        reader=sha(D/'trace_january_blocks.py'),targets=sha(TARGETS),blocks=entries,requested=len(pages),
        bytes=sum(b-a+1 for a,b in blocks),verified=len(out),rows=out,failures=failures,
        full_archive_verified=False,full_history=False,draw_allowed=False,integrated=False)
    save(REPORT,json.dumps(report,sort_keys=True,indent=2).encode())
    return report

if __name__=='__main__':
    assert __debug__
    print(run(sys.argv[1:]==['--fetch'])['verified'])
