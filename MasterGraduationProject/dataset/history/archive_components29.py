"""Recover a complete receive() using the producer's POSIX *path components* ordering."""
from pathlib import PurePosixPath
import sys,hashlib
from archive_frame29 import HOSTS,execute,send,D,P,read,save,encoded,sha,digest
from base import R
from jan_download29 import lock
LABEL='opening_diagnostics29'
ACK=P/'logs/gpu04_opening_diagnostics29.json'
OUT=R/'opening_diagnostics29_storage.json'
PIN='4bc431e0e15a2b570591c9fb33e638092a664bc6532d22d749987cbd93a09475'

def manifest(d):
    return ''.join(d[k]+'  '+k+'\n' for k in sorted(d,key=PurePosixPath)).encode()

def deliver(publish):
    assert __debug__ and sha(ACK)==PIN
    original=read(ACK);hashes=original['hashes']
    assert len(hashes)==113
    h=digest(manifest(hashes))
    assert h=='6ff2d1fa6fb3fc23a5ef04d0fa24aa2fa133f3ef8d6497e94df93bfe660b7008'
    files={}
    for name,value in hashes.items():
        path=PurePosixPath(name)
        assert path.parts[:2]==('phase2_20261225',LABEL) and '..' not in path.parts
        leaf=path.relative_to('phase2_20261225',LABEL)
        if leaf.suffix=='.py':src=D/leaf
        elif leaf.suffix=='.json' and len(leaf.parts)==1:src=R/leaf
        else:src=P/'tail3108'/leaf
        assert src.resolve()==src and D in src.parents and sha(src)==value
        files[path.relative_to('phase2_20261225').as_posix()]=src
    results={}
    for host in HOSTS:
        receipt=P/'logs'/(host+'_'+LABEL+'.json')
        if not receipt.exists():
            assert host=='gpu05' and publish and not OUT.exists()
            assert execute(host,"""p=root/args
assert p.resolve()==p and not p.exists() and not list(root.glob('UPLOAD_SHA256_*_'+args+'.txt'))
print(shutil.disk_usage(root).free)""",LABEL)>10**12+original['bytes']
            send(host,LABEL,files)
        ack=read(receipt)
        assert ack['host']==host and ack['hashes']==hashes and ack['files']==113 and ack['bytes']==original['bytes']
        assert execute(host,"""folder=root/args['label']
assert folder.resolve()==folder and folder.is_dir() and all(p.resolve()==p for p in folder.rglob('*'))
assert digest(root.parent/args['manifest'])==args['h']
vals={p.relative_to(root.parent).as_posix():digest(p) for p in folder.rglob('*') if p.is_file()}
assert vals==args['hashes']
print('true')""",dict(h=h,manifest=ack['manifest'],label=LABEL,hashes=hashes))
        results[host]=dict(receipt=ack,manifest_sha256=h)
    record=dict(hosts=results,draw_allowed=False,integrated=False,check_script=sha(D/'archive_components29.py'),
                sort_order='PurePosixPath, as in node_audit.record')
    if publish:save(OUT,encoded(record))
    assert read(OUT)==record
    print(sha(OUT),h)
if __name__=='__main__':
    with lock('archive_diagnostic'):deliver(sys.argv[1:]==['--publish'])
