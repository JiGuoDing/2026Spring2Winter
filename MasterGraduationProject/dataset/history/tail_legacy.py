"""Reconstruct the two earlier zlib projections without changing the baseline."""
from collections import Counter,defaultdict
import gzip,json,sys,subprocess
from base import D,P,R,sha
from land import ROOT,remote
from tail_stage import save
from tail_review import targets,classify

DEST=P/'tail3108'/'legacy_opening.tsv.gz'
STATS=R/'tail_legacy3108.json'
CODE=D/'tail_legacy_node.py'
RULE=D/'redirect_source.py'
ACK=P/'logs'/'gpu05_legacy.json'
FRAME=R/'review_status3108.json'

def extract():
    ack=json.loads(ACK.read_bytes())
    assert len(ack['hashes'])==6 and ack['files']==6 and ack['host']=='gpu05'
    src=CODE.read_text(encoding='utf8')+f'\nstream({ack!r},{sha(RULE)!r})\n'
    result=remote('gpu05',f'cd {ROOT}/control && nice -n 15 python3 -B -',
                  input=src.encode(),stdout=subprocess.PIPE,timeout=420)
    assert len(gzip.decompress(result.stdout))>0
    save(DEST,result.stdout)

def local():
    data=P/'text/redirects.tsv.gz'
    signed=json.loads((P/'text/redirects.json').read_bytes())
    assert signed['sha256']==sha(data) and signed['parser']==sha(RULE)
    latest={}
    revs=set()
    with gzip.open(data,'rt',encoding='utf8') as f:
        for line in f:
            a,rev,p,ts,par,n,q,d,k,x,y=line.rstrip('\n').split('\t')
            assert rev not in revs and ts<'2025-03-08'
            revs.add(rev)
            if ts>='2025-02-01':continue
            ix=int(p)
            if ix not in latest or ts>latest[ix][0][2]:
                latest[ix]=[]
            elif ts<latest[ix][0][2]:continue
            latest[ix].append((p,rev,ts,par,n,q,d,k))
    assert len(revs)==signed['records']==501428
    raw=''.join('\t'.join(row)+'\n' for p,items in sorted(latest.items()) for row in sorted(items,key=lambda a:int(a[1]))).encode()
    assert gzip.decompress(DEST.read_bytes())==raw
    return latest

def capture_frame():
    pin=json.loads(FRAME.read_bytes())['combined_sha256']
    code="""import sys,json,gzip
sys.path[:0]=['runtime/python313','control']
from node_audit import digest,Path
import duckdb
c=duckdb.connect(config={'threads':1,'memory_limit':'2GB','temp_directory':''})
f='childguard3108/combined.parquet'
assert digest(Path(f))==%r
rows=c.execute("select page_id,rev,nbytes,body from '"+f+"' where (page_id between 10 and 354) or (page_id between 75901582 and 75994485) order by page_id").fetchall()
sys.stdout.buffer.write(gzip.compress(json.dumps(rows).encode(),mtime=0))"""%pin
    result=remote('gpu04',f'cd {ROOT} && nice -n 15 /data1/jgd/software/miniconda3/bin/python -B -',
                  input=code.encode(),stdout=subprocess.PIPE,timeout=120)
    save(DEST.with_name('legacy_frame.json.gz'),result.stdout)

def build():
    pages=local()
    selected,review=targets()
    frame=DEST.with_name('legacy_frame.json.gz')
    subset=json.loads(gzip.decompress(frame.read_bytes()))
    assert len(subset)==len({r[0] for r in subset})==5796
    assert all(selected[p]==r and status=='not_covered' for p,r,n,status in subset)
    ranges=[r for r in json.loads((R/'catalog_xml3108_months18.json').read_bytes())['routes'] if r['storage']=='sqlite+zlib']
    assert len(ranges)==2 and all(any(a['lo']<=p<=a['hi'] for a in ranges) for p in pages)
    output=[]
    for a in ranges:
        lo,hi=a['lo'],a['hi']
        cnt=Counter()
        for p,rev,n,status in subset:
            if not lo<=p<=hi:continue
            rr=pages.get(p,[])
            state=classify(rev,[dict(rev=int(t[1]),status=t[5],digest=t[6],kind=t[7]) for t in rr])
            if state=='same_revision_readable_no_directive' and int(rr[0][4])!=n:state='length_mismatch'
            cnt[state]+=1
        output.append(dict(file=a['file'],opening_pages=sum(lo<=p<=hi for p in pages),
               pending=sum(cnt.values()),pending_outcomes=cnt,review_in_range=sum(lo<=p<=hi for p in review)))
    assert sum(a['pending'] for a in output)==5796
    return dict(through=3108,legacy_separate=True,integrated=False,draw_allowed=False,opening_pages=len(pages),
        opening_rows=sum(map(len,pages.values())),pending=5796,per_file=output,
        pins={str(p.relative_to(D).as_posix()):sha(p) for p in (DEST,frame,FRAME,ACK,CODE,RULE,P/'text/redirects.json',
               P/'text/redirects.tsv.gz',R/'tail_routes3108.json',D/'tail_legacy.py')})

if __name__=='__main__':
    if sys.argv[1:]==['--capture']:
        extract()
        capture_frame()
    out=build()
    save(STATS,json.dumps(out,sort_keys=True,indent=2).encode())
    print(out['opening_pages'],out['per_file'])
