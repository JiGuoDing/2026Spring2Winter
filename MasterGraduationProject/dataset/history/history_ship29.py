"""Forward acknowledged full-history volumes once into new directories, with bytewise readback."""
import json,time,sys,os,tarfile,shlex,subprocess
from base import P,R,D,js,sha,now
from land import remote,ROOT
from concurrent.futures import ThreadPoolExecutor
import threading,msvcrt
DIR=P/'tail3108/supplement29'
PLAN=R/'history_source29.json'
STATUS=R/'history_ship29_progress.json'
INPUT=R/'history_source29_progress.json'
PIN='90bd10df2da8f3d2bcb83faae59dae86c0eb45f93ceb4efc65509ec7022b21dc'
def read(p):return json.loads(p.read_bytes())
def label(job):return 'revision_feb29_%03d'%job['seq']
def guard(name):
    f=(DIR/(name+'.lock')).open('a+b');f.seek(0)
    msvcrt.locking(f.fileno(),msvcrt.LK_NBLCK,1)
    return f

def server(h,src,params):
    assert h in ('gpu04','gpu05')
    prefix="""from pathlib import Path
import os,sys,hashlib,json,shutil,socket
root=Path(%r)
assert root==Path.cwd()==root.resolve() and root.stat().st_uid==os.getuid() and socket.gethostname().split('.')[0]==%r
def digest(path):
    assert path.resolve()==path and root in path.parents
    d=hashlib.sha256()
    with path.open('rb') as f:
        for buf in iter(lambda:f.read(1<<20),b''):d.update(buf)
    return d.hexdigest()
params=%r
"""%(ROOT,h,params)
    out=remote(h,'cd '+ROOT+' && nice -n 15 python3 -B -',input=(prefix+src).encode(),stdout=subprocess.PIPE,timeout=1200)
    return json.loads(out.stdout)
def ship(job,publish):
    h=job['host'];key=label(job);file=job['file']
    proof=DIR/('%03d.json'%job['seq'])
    rec=read(proof)
    assert rec['plan']==PIN and rec['job']==job and sha(proof)==read(INPUT)['receipts'][str(job['seq'])]
    src=DIR/file
    assert src.stat().st_size==job['bytes'] and src.resolve()==src
    check=P/'logs'/(h+'_'+key+'.json')
    prefix='phase2_20261225/'+key+'/'
    expected={prefix+file:rec['sha256'],prefix+proof.name:sha(proof)}
    if not check.exists():
        assert publish and server(h,"""p=root/params
assert p.resolve()==p and not p.exists() and not list(root.glob('UPLOAD_SHA256_*_'+params+'.txt'))
print(shutil.disk_usage(root).free)""",key)>10**12+job['bytes']
        code=(D/'node_audit.py').read_text(encoding='utf8')+'\nreceive()\n'
        with subprocess.Popen(['ssh','-T','-o','BatchMode=yes','-o','ConnectTimeout=20','-o','ServerAliveInterval=15',
                 '-o','ServerAliveCountMax=5',h,'python3 -B -c '+shlex.quote(code)+' '+key],
                  stdin=subprocess.PIPE,stdout=subprocess.PIPE) as proc:
            with tarfile.open(fileobj=proc.stdin,mode='w|',bufsize=1024**2) as tar:
                for path in (src,proof):tar.add(str(path),arcname=key+'/'+path.name,recursive=False)
            proc.stdin.close()
            result=proc.stdout.read()
            if proc.wait():raise RuntimeError('receive failed for '+key)
        ack=json.loads(result);assert ack['hashes']==expected
        js(check,ack)
    ack=read(check)
    assert ack['host']==h and ack['hashes']==expected and ack['bytes']==job['bytes']+proof.stat().st_size
    assert server(h,"""d=root/params['label'];m=root.parent/params['manifest']
assert d.resolve()==d and m.resolve()==m and root in m.parents
assert set(d.iterdir())=={root.parent/k for k in params['hashes']}
assert m.read_text()==''.join(v+'  '+k+'\\n' for k,v in sorted(params['hashes'].items()))
assert all(digest(root.parent/k)==v for k,v in params['hashes'].items())
print('true')""",dict(label=key,manifest=ack['manifest'],hashes=expected))
    return sha(check)

def run():
    assert __debug__ and sha(PLAN)==PIN
    jobs=read(PLAN)['jobs']
    completed={};mu=threading.Lock();errors={}
    start=time.monotonic()
    def state():
        active=[j for j in jobs if str(j['seq']) in completed]
        js(STATUS,dict(utc=now(),signed=len(active),expected=len(jobs),verified_local=read(INPUT)['verified'],
             bytes_by_host={h:sum(v['bytes'] for v in active if v['host']==h) for h in ['gpu04','gpu05']},
             pages_in_signed_sources=sum(len(v['pages']) for v in active),
             signed_proofs=completed,errors=errors,closed=len(active)==len(jobs),integrated=False,draw_allowed=False))
    def lane(h):
        try:
            while True:
                info=read(INPUT)
                with mu:
                    todo=[x for x in jobs if x['host']==h and str(x['seq']) not in completed]
                    ready=[x for x in todo if str(x['seq']) in info['receipts']]
                if not todo:return
                if not ready:
                    if info['error'] or time.monotonic()-start>86400:raise RuntimeError('check source acquisition')
                    time.sleep(8);continue
                j=ready[0];proof=ship(j,True)
                with mu:
                    completed[str(j['seq'])]=proof;state()
                    print(now(),h,j['seq'],len(completed),flush=True)
        except Exception as e:
            with mu:errors[h]=type(e).__name__+' '+str(e)[:180];state()
            raise
    state()
    with ThreadPoolExecutor(max_workers=2) as pool:
        items=[pool.submit(lane,h) for h in ('gpu04','gpu05')]
        for f in items:f.result()
if __name__=='__main__':
    if sys.argv[1:]==['--follow']:
        with guard('ship'):run()
    else:raise ValueError('use --follow')
