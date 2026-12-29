"""Read-only whole SQLite index recovery probe. No database copies on disk."""
from land import ROOT,remote,D,P,R,sha,subprocess,json
from base import now

WORKER=r'''
from pack_history import *
import time
assert socket.gethostname()=='gpu05' and Path.cwd()==ROOT/'control'
assert hasattr(sqlite3.Connection,'deserialize') and shutil.disk_usage(ROOT).free>10**12
assert int(next(x.split()[1] for x in open('/proc/meminfo') if x.startswith('MemAvailable:')))>32*10**6
inputs=PARAMS
order=sorted(((ROOT/'shards'/job/'index.sqlite').stat().st_size,job) for job in inputs)
def query(conn):
    conn.execute('pragma query_only=on')
    conn.execute('pragma temp_store=memory')
    assert conn.execute('pragma quick_check').fetchone()==('ok',)
    return [
        conn.execute('select count(*),min(rev),max(rev),count(distinct page) from revision').fetchall(),
        conn.execute('select status,count(*),sum(bytes) from revision where ts<? group by status order by status',('2025-02-01',)).fetchall(),
        conn.execute('select rev,page,ts,digest,block,offset from revision where ts<? and status=? order by ts desc,rev desc limit 20',('2025-02-01','ok')).fetchall()
    ]
def trial(size,job):
    manifest,pin,count=inputs[job]
    assert digest(ROOT/manifest)==pin
    members={k:h for h,k in (line.split('  ',1) for line in (ROOT/manifest).read_text().splitlines())}
    path=ROOT/'shards'/job/'index.sqlite'
    assert size<300*10**6 and path.resolve()==path
    before=path.read_bytes()
    expected=members[str(path.relative_to(BASE))]
    assert hashlib.sha256(before).hexdigest()==expected and len(before)==size
    disk=sqlite3.connect(path.as_uri()+'?mode=ro&immutable=1',uri=True)
    baseline=query(disk)
    disk.close()
    assert baseline[0][0][0]==count
    measures={}
    for level in (3,9):
        t=time.monotonic()
        frames=[]
        for p in range(0,size,1<<20):
            block=before[p:p+(1<<20)]
            cap=z.ZSTD_compressBound(len(block))
            buf=ct.create_string_buffer(cap)
            n=z.ZSTD_compress(buf,cap,block,len(block),level)
            assert not z.ZSTD_isError(n)
            frames.append((buf.raw[:n],len(block)))
        encoded=time.monotonic()
        restored=b''.join(codec(frame,length) for frame,length in frames)
        decoded=time.monotonic()
        assert restored==before and hashlib.sha256(restored).hexdigest()==expected
        memory=sqlite3.connect(':memory:')
        memory.deserialize(restored)
        assert query(memory)==baseline
        memory.close()
        measures[level]=dict(compressed=sum(len(f[0]) for f in frames),frames=len(frames),
            encode_sec=round(encoded-t,4),decode_sec=round(decoded-encoded,4))
    return dict(job=job,original=size,sha256=expected,revisions=count,levels=measures,
                byte_equal=True,quick_check=True,queries_equal=3)
out=[trial(*order[(2*j+1)*len(order)//10]) for j in range(5)]
print(json.dumps(out))
'''

def run():
    inputs={}
    for i in range(2,709,2):
        job=f'p{i:02}'
        x=json.loads((P/'expansion'/(job+'.proof')).read_bytes())
        assert x['host']=='gpu05' and x['job']==job and x['receipt'].endswith('_body_'+job+'.txt')
        inputs[job]=(x['receipt'],x['proof_sha256'],x['counts']['total']-x['counts'].get('future',0))
    cmd=f'cd {ROOT}/control && nice -n 18 /data1/jgd/software/miniconda3/bin/python -B -'
    output=remote('gpu05',cmd,input=WORKER.replace('PARAMS',repr(inputs)).encode(),stdout=subprocess.PIPE,timeout=240)
    cases=json.loads(output.stdout)
    assert len({x['job'] for x in cases})==5
    summary={}
    for level in ('3','9'):
        summary[level]={k:round(sum(x['levels'][level][k] for x in cases),4)
                        for k in ('compressed','encode_sec','decode_sec')}
    return dict(utc=now(),host='gpu05',source_count=len(inputs),selection='10/30/50/70/90 percent by index bytes, through 708',
                original=sum(x['original'] for x in cases),levels=summary,cases=cases,script=sha(D/'check_cold_indexes.py'),
                changed_dataset=False,measured_query_latency=False)

if __name__=='__main__':
    dest=R/'cold_indexes708.json'
    if not dest.exists():
        obj=run()
        with dest.open('x',encoding='utf8') as f:json.dump(obj,f,indent=2)
    obj=json.loads(dest.read_bytes())
    assert obj['script']==sha(D/'check_cold_indexes.py')
    print(obj['original'],obj['levels'])
