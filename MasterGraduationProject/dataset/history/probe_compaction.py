"""Measure lossless compression on signed shards, on the host, without creating data copies."""
from land import *
from concurrent.futures import ThreadPoolExecutor

PROBE=r"""
from pack_history import *
import time
host,items=PARAMS
assert socket.gethostname().split('.')[0]==host
report=Counter()
def trial(payload,label):
    report[label+'_raw']+=len(payload)
    cap=z.ZSTD_compressBound(len(payload))
    buf=ct.create_string_buffer(cap)
    for level in (3,9):
        started=time.monotonic()
        n=z.ZSTD_compress(buf,cap,payload,len(payload),level)
        assert not z.ZSTD_isError(n)
        encoded=buf.raw[:n]
        report[label+'_ms'+str(level)]+=round(1000*(time.monotonic()-started))
        assert codec(encoded,len(payload))==payload
        report[label+'_zstd'+str(level)]+=n
for job,receipt,h in items:
    d=ROOT/'shards'/job
    assert d.resolve()==d and digest(ROOT/receipt)==h
    # Follow the signed digest for the block directory, then check each sampled block.
    pins={rel:sha for sha,rel in (line.split('  ',1) for line in (ROOT/receipt).read_text().splitlines())}
    db=d/'index.sqlite'
    assert digest(db)==pins[str(db.relative_to(BASE))]
    c=sqlite3.connect(db.as_uri()+'?mode=ro&immutable=1',uri=True)
    count=c.execute('select count(*) from block').fetchone()[0]
    ids=sorted(set((2*i+1)*count//16 for i in range(8))) if count else []
    with (d/'body.zst').open('rb') as src:
        for idx in ids:
            loc,size,raw,checksum=c.execute('select addr,compressed,raw,sha256 from block where id=?',(idx,)).fetchone()
            src.seek(loc)
            payload=codec(src.read(size),raw)
            assert hashlib.sha256(payload).hexdigest()==checksum
            trial(payload,'body')
            report['body_disk']+=size
            report['body_blocks']+=1
    # Adjacent SQLite pages, kept byte-for-byte to permit later random page reads.
    step=1024*1024
    n=(db.stat().st_size+step-1)//step
    with db.open('rb') as src:
        for idx in sorted(set((2*i+1)*n//16 for i in range(8))):
            src.seek(idx*step)
            trial(src.read(step),'index')
            report['index_blocks']+=1
    report['shards']+=1
    c.close()
print(json.dumps(report))
"""
def measure(host):
    items=[]
    for i in range(1 if host=='gpu04' else 2,637,2):
        m=json.loads((P/'expansion'/f'p{i:02}.proof').read_bytes())
        assert m['host']==host and m['job']==f'p{i:02}' and m['receipt'].endswith('_body_'+m['job']+'.txt')
        items.append((m['job'],m['receipt'],m['proof_sha256']))
    code=PROBE.replace('PARAMS',repr((host,items)))
    res=remote(host,f'cd {ROOT}/control && nice -n 18 python3 -B -',input=code.encode(),stdout=subprocess.PIPE)
    return json.loads(res.stdout)
if __name__=='__main__':
    hosts=['gpu04','gpu05']
    with ThreadPoolExecutor(max_workers=2) as pool:
        data=dict(zip(hosts,pool.map(measure,hosts)))
    from collections import Counter
    totals=sum(map(Counter,data.values()),Counter())
    assert totals['shards']==636
    obj=dict(hosts=data,totals=dict(totals),scope='systematic block probe, not sampling pages',script=sha(Path(__file__)),
        verified_bytes=True,changed_membership=False,produced_dataset=False)
    out=R/'compact_probe636.json'
    if not out.exists():js(out,obj)
    print(totals)
