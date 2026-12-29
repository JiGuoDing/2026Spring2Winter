"""Recover signed-off work after SSH loss. Never replace a shard, source, receipt or partial."""
from extend_bodies import choices,run as extend,read
from next_archives import process_one,host_for
from body_checkpoint import *
from land import remote
import subprocess
def recover(i):
    assert 61<=i<=3108
    key=f'p{i:02}';host=host_for(i)
    if (home/(key+'.proof')).exists():return verify(i)
    first=61+24*((i-61)//24)
    ref=choices(first)[i-first]
    receipt=home/(key+'.done')
    if not receipt.exists():
        code="""from node_audit import *
key=sys.argv[1]
shard=ROOT/'shards'/key
proof=list(ROOT.glob('UPLOAD_SHA256_*_body_'+key+'.txt'))
if not proof:
    print(json.dumps({'state':'wait' if shard.exists() else 'absent'}))
else:
    assert len(proof)==1
    files={str((shard/name).relative_to(BASE)) for name in ['stats.json','opening.tsv.gz','body.zst','index.sqlite']}
    hashes={line.split('  ',1)[1]:line.split('  ',1)[0] for line in proof[0].read_text().splitlines()}
    assert set(hashes)==files
    subprocess.run(['sha256sum','--quiet','-c',str(proof[0])],cwd=str(BASE),check=True)
    stats=json.loads((shard/'stats.json').read_text())
    meta=json.loads((ROOT/'inputs'/(key+'.json')).read_text())
    assert meta['sha256']==stats['sha256'] and stats['source']==meta['file']
    print(json.dumps(dict(summary=stats['counts'],ack=dict(host=socket.gethostname(),files=len(hashes),
        bytes=sum((BASE/k).stat().st_size for k in hashes),manifest=str(proof[0].relative_to(BASE)),hashes=hashes))))
"""
        obj=json.loads(remote(host,f'cd {ROOT}/control && nice -n 15 python3 -B - '+key,input=code.encode(),stdout=subprocess.PIPE,timeout=240).stdout)
        if obj.get('state')=='wait':return None
        if obj.get('state')=='absent':return 'absent'
        assert obj['ack']['host']==host and (P/'logs'/(host+'_source_'+key+'.json')).is_file()
        js(receipt,obj)
    process_one(i-1,ref)
    r=verify(i)
    js(R/(key+'_reattached.json'),dict(utc=now(),job=key,host=host,remote_manifest=r['receipt'],proof_sha256=r['proof_sha256'],counts=r['counts']))
    print(now(),'verified',key,flush=True)
    return r
def wait_job(i):
    for _ in range(60):
        try:
            if recover(i):return
        except (subprocess.CalledProcessError,subprocess.TimeoutExpired) as ex:
            if isinstance(ex,subprocess.CalledProcessError) and ex.returncode!=255:raise
        time.sleep(30)
    raise TimeoutError(i)
def main():
    if '--recover' in sys.argv:
        for key in sys.argv[2:]:wait_job(int(key))
        return
    # The original process must exit before the next writer starts.
    if '--after-catalog' in sys.argv:
        prior=int(sys.argv[sys.argv.index('--start')+1])-1
        assert prior in range(156,3085,24) and len(read(R/f'xml{prior}_months18_storage.json'))==3
        original=None
    else:original=int(sys.argv[sys.argv.index('--after')+1])
    for _ in range(240):
        if original is None:break
        listing=subprocess.check_output(['tasklist.exe','/FI',f'PID eq {original}','/FO','CSV','/NH'])
        if ('"'+str(original)+'"').encode() not in listing:break
        time.sleep(20)
    else:raise TimeoutError('awaiting original worker')
    first=int(sys.argv[sys.argv.index('--start')+1]) if '--start' in sys.argv else (85 if '--next' in sys.argv else 61)
    assert first in range(61,3086,24)
    if first==1333:
        from bridge_sources import wait_tail
        wait_tail(first)
    progress=R/f'ranges_{first:03}_{first+23:03}_progress.json'
    for attempt in range(5):
        if (R/f'xml{first+23}_months18_storage.json').exists():return
        previous=read(progress) if progress.exists() else {'failures':{}}
        for k in previous['failures']:wait_job(int(k[1:]))
        try:extend(first)
        except (AssertionError,subprocess.CalledProcessError,OSError) as ex:
            print(now(),'interrupted',str(ex)[:150],flush=True)
            if attempt==4 or not progress.exists() or not read(progress)['failures']:raise
            time.sleep(90)
if __name__=='__main__':main()
