"""Append verified overlap evidence to a separate directory on both hosts. Never replace an existing file."""
import json,time,sys,msvcrt,hashlib
from base import P,R,D,sha,now
from jan_ranges import read,encoded,save
from jan_extra29 import DIR,FINAL,DETAILS,SOURCE,INDEX,PLAN,SPEC,RUN,STATE
from tail_frame_store29 import execute
from land import send

TAG='jan_extra29'
OUT=R/'jan_extra29_storage.json'
HOSTS=('gpu04','gpu05')

def material():
    doc=read(FINAL)
    assert doc['targets']==640 and sum(doc['checked'].values())==640
    assert doc['draw_allowed']==doc['integrated']==False
    for f,h in doc['sha256'].items():assert sha(D/f)==h
    assert read(INDEX)['sha256']==sha(SOURCE) and read(PLAN)['script']==sha(D/'jan_extra29_plan.py')
    src=[FINAL,DETAILS,SOURCE,INDEX,PLAN,SPEC,RUN,D/'jan_extra29_plan.py',D/'jan_extra29.py',
         D/'test_jan_extra29.py',D/'jan_extra29_store.py']
    assert all(f.is_file() and f==f.resolve() for f in src)
    assert len(set(p.name for p in src))==len(src)
    return {TAG+'/'+f.name:f for f in src}

def archive(publish=False):
    files=material()
    hashes={'phase2_20261225/'+k:sha(v) for k,v in files.items()}
    h=hashlib.sha256(''.join(v+'  '+k+'\n' for k,v in sorted(hashes.items())).encode()).hexdigest()
    total=sum(p.stat().st_size for p in files.values())
    hosts={}
    for host in HOSTS:
        ack=P/'logs'/f'{host}_{TAG}.json'
        if not ack.exists():
            assert publish and not OUT.exists()
            free=execute(host,"""folder=root/args
assert folder.resolve()==folder and not folder.exists()
assert not list(root.glob('UPLOAD_SHA256_*_'+args+'.txt'))
assert shutil.disk_usage(root).free>10**12
print(shutil.disk_usage(root).free)""",TAG)
            assert free>10**12+total
            send(host,TAG,files)
        result=read(ack)
        assert result['hashes']==hashes and result['host']==host and result['bytes']==total
        check=execute(host,"""
import gzip
folder=root/args['tag']
assert digest(root.parent/args['manifest'])==args['manifest_hash']
assert {p.relative_to(root.parent).as_posix():digest(p) for p in folder.iterdir()}==args['hashes']
with gzip.open(folder/'checks.jsonl.gz','rb') as f:rows=[json.loads(line) for line in f]
by_page={r['page_id']:r for r in rows}
assert len(by_page)==len(rows)==640
index=json.loads((folder/'index.json').read_bytes())
seen=set()
with (folder/'selected.bin').open('rb') as f:
    for b in index['blocks']:
        assert f.tell()==b['local_offset']
        assert hashlib.sha256(f.read(b['retained_bytes'])).hexdigest()==b['block_sha256']
        for p in b['pages']:
            assert p not in seen and by_page[p]['source']==b['source'] and by_page[p]['start']==b['start']
            seen.add(p)
    assert not f.read(1)
assert seen==set(by_page)
print(json.dumps(dict(pages=len(rows),blocks=len(index['blocks']),sha256=digest(folder/'selected.bin'))))
""",dict(tag=TAG,manifest=result['manifest'],manifest_hash=h,hashes=hashes))
        assert check['blocks']==read(PLAN)['blocks'] and check['sha256']==sha(SOURCE)
        hosts[host]=dict(receipt=result,readback=check)
    data=encoded(dict(hosts=hosts,manifest_sha256=h,bytes_per_host=total,report_sha256=sha(FINAL),
                      integrated=False,draw_allowed=False))
    if publish:save(OUT,data)
    else:assert OUT.read_bytes()==data
    print(now(),total,sha(OUT),flush=True)

if __name__=='__main__':
    if not __debug__:raise RuntimeError('assertions required')
    if sys.argv[1:]==['--follow']:
        with (DIR/'store.lock').open('a+b') as g:
            g.seek(0);msvcrt.locking(g.fileno(),msvcrt.LK_NBLCK,1)
            start=time.monotonic()
            while not FINAL.exists():
                if time.monotonic()-start>6*3600:raise TimeoutError('Not complete after six hours')
                time.sleep(15)
            archive(True)
    elif len(sys.argv)==1:archive(False)
    else:raise ValueError('use --follow to wait for completion and publish')
