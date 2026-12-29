"""Append one named evidence bundle; compare existing receipts and remote hashes on retries."""
from pathlib import Path
import re,hashlib
from tail_frame_store29 import execute
from land import send
from jan_ranges import sha,read,D,P,encoded,save,digest

HOSTS=('gpu04','gpu05')
def pack(host,label,paths,publish):
    assert __debug__ and host in HOSTS and re.fullmatch('[a-z0-9_]+',label)
    files={label+'/'+key:path for key,path in paths.items()}
    assert files and all(path.resolve()==path and path.is_file() and D in path.parents for path in files.values())
    for k in files:assert re.fullmatch('[a-zA-Z0-9_.-]+(/[a-zA-Z0-9_.-]+)*',k) and '..' not in Path(k).parts
    hashes={'phase2_20261225/'+k:sha(v) for k,v in files.items()}
    total=sum(p.stat().st_size for p in files.values())
    h=hashlib.sha256(''.join(v+'  '+k+'\n' for k,v in sorted(hashes.items())).encode()).hexdigest()
    path=P/'logs'/(host+'_'+label+'.json')
    if not path.exists():
        if not publish:raise FileNotFoundError(path)
        free=execute(host,"""p=root/args
assert p.resolve()==p and not p.exists() and not list(root.glob('UPLOAD_SHA256_*_'+args+'.txt'))
print(shutil.disk_usage(root).free)""",label)
        assert free>10**12+total
        send(host,label,files)
    ack=read(path)
    assert ack['hashes']==hashes and ack['host']==host and ack['bytes']==total
    assert execute(host,"""assert digest(root.parent/args['manifest'])==args['manifest_sha256']
folder=root/args['label']
assert folder.resolve()==folder and folder.is_dir() and all(p.resolve()==p for p in folder.rglob('*'))
assert {p.relative_to(root.parent).as_posix():digest(p) for p in folder.rglob('*') if p.is_file()}==args['hashes']
print('true')""",dict(label=label,manifest=ack['manifest'],manifest_sha256=h,hashes=hashes))
    return dict(receipt=ack,manifest_sha256=h)

def bundle(label,paths,publish,out):
    result={}
    for host in HOSTS:result[host]=pack(host,label,paths,publish and not out.exists())
    doc=dict(hosts=result,draw_allowed=False,integrated=False)
    if publish:save(out,encoded(doc))
    assert read(out)==doc
    return sha(out)
