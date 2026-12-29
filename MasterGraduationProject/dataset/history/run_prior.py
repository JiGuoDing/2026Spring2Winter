"""Start or inspect a uniquely named pre-opening traffic worker and retrieve day receipts."""
from land import *
import time
def worker(label,start):
    assert label.isalnum()
    key=label+'_code'
    name='node_id_views.py' if label.startswith('idViews') else 'node_prior.py'
    if start:
        if not (P/'logs'/('gpu04_'+key+'.json')).exists():
            send('gpu04',key,{'method/'+label+'/node_prior.py':D/name})
        assert json.loads((P/'logs'/('gpu04_'+key+'.json')).read_bytes())['hashes']['phase2_20261225/method/'+label+'/node_prior.py']==sha(D/name)
        cmd=f'cd {ROOT} && test ! -e {label} && test ! -e method/{label}/run.log && (umask 022; nohup nice -n 15 /data1/jgd/software/miniconda3/bin/python -Bu method/{label}/node_prior.py {label} >method/{label}/run.log 2>&1 </dev/null & echo $!)'
        pid=remote('gpu04',cmd,stdout=subprocess.PIPE).stdout.decode().strip()
        assert pid.isdigit()
        js(R/(label+'_worker.json'),dict(pid=pid,utc=now(),host='gpu04',log='method/'+label+'/run.log',source=name,sha256=sha(D/name)))
        print(now(),pid,flush=True)
    config=json.loads((R/(label+'_worker.json')).read_bytes())
    script=f"""import json,os
from pathlib import Path
root=Path('{label}')
verified={{p.stem:json.loads(p.read_bytes()) for p in root.glob('????????.json') if list(Path('.').glob('UPLOAD_SHA256_*_{label}_'+p.stem+'.txt'))}}
f=root/'complete.json'
print(json.dumps(dict(alive=Path('/proc/{config["pid"]}').is_dir(),verified=len(verified),days=verified,
   summary=json.loads(f.read_bytes()) if f.exists() and list(Path('.').glob('UPLOAD_SHA256_*_{label}_window.txt')) else None)))
"""
    for _ in range(760):
        try:
            info=json.loads(remote('gpu04',f'cd {ROOT} && python3 -B -',input=script.encode(),stdout=subprocess.PIPE).stdout)
            js(R/(label+'.json'),dict(utc=now(),**info))
            print(now(),info['alive'],info['verified'],flush=True)
            if info['summary'] or not info['alive']:break
        except subprocess.CalledProcessError:pass
        if '--follow' not in sys.argv:break
        time.sleep(180)
if __name__=='__main__':worker(sys.argv[1],'--start' in sys.argv)
