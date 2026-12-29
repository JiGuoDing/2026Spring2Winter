"""Verify original receipts, stream same-second groups, retain no content or user fields."""
from run_evidence import LAST_MONITORED_BATCH
import gzip,itertools,hashlib,json,zlib,base64
from body_checkpoint import verify,home,sha,R,js
def projection(n):
    assert n in range(204,LAST_MONITORED_BATCH+1,24)
    numbers=list(range(1,n+1))+([229,230] if n<229 else [])
    pins=[]
    data=[]
    for i in numbers:
        m=verify(i)
        path=home/(m['job']+'.tsv.gz')
        count=0
        with gzip.open(path,'rb') as inp:
            for pid,group in itertools.groupby(inp,key=lambda row:row.partition(b'\t')[0]):
                rows=list(group)
                count+=len(rows)
                if len(rows)<2:continue
                records=[r.rstrip(b'\n').decode('ascii').split('\t') for r in rows]
                assert m['lo']<=int(pid)<=m['hi'] and all(len(r)==8 and r[2]<'2025-02-01' for r in records)
                assert len({r[2] for r in records})==1
                data.extend([[i,*r] for r in records])
        assert count==m['counts']['opening_rows']
        pins.append([i,m['sha256'],sha(path),count])
    raw=json.dumps(data,separators=(',',':')).encode('ascii')
    info=dict(through=n,extra=numbers[n:],rows=len(data),pages=len(set(x[1] for x in data)),
        raw_sha256=hashlib.sha256(raw).hexdigest(),sources=pins)
    p=R/f'ties{n}_sources.json'
    if not p.exists():js(p,info)
    assert json.loads(p.read_bytes())==info
    path=home/f'ties{n}.bin'
    if not path.exists():
        with path.open('xb') as f:f.write(zlib.compress(raw,9))
    assert zlib.decompress(path.read_bytes())==raw
    print(n,len(data),info['pages'],path.stat().st_size,flush=True)
if __name__=='__main__':
    import sys
    projection(int(sys.argv[1]))
