import subprocess,json,secrets,contextlib,time
from rules import *
@contextlib.contextmanager
def worker(folder):
    remote='wm_pilot_'+secrets.token_hex(6)
    host='gpu02'
    subprocess.run(['ssh',host,'mkdir -m 700 '+remote],check=True)
    subprocess.run(['scp','worker.py',host+':'+remote+'/worker.py'],check=True)
    cmd='cd '+remote+' && exec env CUDA_VISIBLE_DEVICES=1,2 HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 VLLM_NO_USAGE_STATS=1 OMP_NUM_THREADS=4 VLLM_LOGGING_LEVEL=WARNING ~/venvs/vllm-g4/bin/python -u worker.py'
    with (folder/'ssh.log').open('x',encoding='utf8') as log:
        proc=subprocess.Popen(['ssh','-T',host,cmd],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=log,encoding='utf-8',errors='replace')
        def recv():
            for line in proc.stdout:
                if '@@WM@@' in line:return json.loads(line.split('@@WM@@',1)[1])
                log.seek(0,2);log.write(line);log.flush()
            raise RuntimeError('GPU worker stopped; inspect private SSH log')
        def send(batch):
            proc.stdin.write(json.dumps(batch)+'\n');proc.stdin.flush()
        try:
            start=recv();assert start['ready']
            write(folder/'model.json',dict(**start,remote=remote))
            print('loaded',start['model'],flush=True)
            yield send,recv
        finally:
            proc.stdin.close()
            for line in proc.stdout:
                if '@@WM@@' in line:write(folder/'finish.json',json.loads(line.split('@@WM@@',1)[1]))
            if proc.wait()!=0:print('worker error',proc.returncode)
