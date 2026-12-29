"""Transport a named set of approved files to a new version only."""
from base import *
import shlex,subprocess,tarfile
from contextlib import closing
ROOT='/data1/jgd/workplace/agent_trace_dataset/phase2_20261225'
def remote(host,cmd,**kwargs):
    assert host in ('gpu04','gpu05')
    return subprocess.run(['ssh','-T','-o','ConnectTimeout=35','-o','ConnectionAttempts=3','-o','ServerAliveInterval=15',
        '-o','ServerAliveCountMax=6','-o','BatchMode=yes',host,cmd],check=True,**kwargs)
def send(host,label,files):
    code=(D/'node_audit.py').read_text(encoding='utf8')+'\nreceive()\n'
    expected={'phase2_20261225/'+k:sha(p) for k,p in files.items()}
    with subprocess.Popen(['ssh','-T','-o','ConnectTimeout=35','-o','ConnectionAttempts=3','-o','BatchMode=yes',host,
        'python3 -B -c '+shlex.quote(code)+' '+shlex.quote(label)],stdin=subprocess.PIPE,stdout=subprocess.PIPE) as proc:
        with tarfile.open(fileobj=proc.stdin,mode='w|',bufsize=1024**2) as tar:
            for k,p in files.items():tar.add(str(p),arcname=k,recursive=False)
        proc.stdin.close()
        result=proc.stdout.read()
        if proc.wait():raise RuntimeError(label)
    ack=json.loads(result)
    assert ack['hashes']==expected
    js(P/'logs'/(host+'_'+label+'.json'),ack)
    print(now(),host,label,ack['files'],ack['bytes'],flush=True)
def init():
    for host in ('gpu05','gpu04'):
        files={'control/'+k:D/k for k in ['node_audit.py','gpu05_sources.json','redirect_source.py','results/archive_routes.csv','results/wiki_input.csv'] if (D/k).exists()}
        files['control/wiki_sources.csv']=T/'results/wiki_sources.csv'
        send(host,'wm_control',files)
    cmd='cd '+ROOT+'/control && nice python3 -B -c '+shlex.quote('from node_audit import legacy;legacy()')
    ack=remote('gpu05',cmd,stdout=subprocess.PIPE)
    js(P/'logs/gpu05_legacy.json',json.loads(ack.stdout))
    print('gpu05 legacy verified')
if __name__=='__main__':init()
