"""Launch a dedicated SSH-attached BF16 server. Disconnect releases only this job."""
import argparse
import json
import secrets
import socket
import subprocess
import time
from pathlib import Path
from urllib import request, error

SSH = ['ssh','-T','-o','BatchMode=yes','-o','StrictHostKeyChecking=yes','-o',
       'ServerAliveInterval=20','-o','ServerAliveCountMax=4','-o','ExitOnForwardFailure=yes']
NAME = 'gemma-4-26b-a4b'
REMOTE = r'''
set -eu
umask 077
cd "$HOME/g4"
dir=$(mktemp -d "$HOME/g4/logs/dual_XXXXXXXX")
echo "$dir"
read -r VLLM_API_KEY
export VLLM_API_KEY
export CUDA_VISIBLE_DEVICES=CARDS_HERE HF_HOME="$HOME/models/hf" OMP_NUM_THREADS=8
export PATH="$HOME/venvs/vllm-g4/bin:$PATH"
export TMPDIR="$dir"
test -z "$(ss -Hlnt 'sport = :8000')"
nvidia-smi -i "$CUDA_VISIBLE_DEVICES" --query-gpu=index,uuid,memory.used,utilization.gpu,fan.speed,temperature.gpu --format=csv,noheader,nounits > "$dir/cards"
awk -F, '($3>100 || $4>0 || $5 !~ /^ *[0-9]+ *$/ || $6>80){exit 1} END{if(NR!=2)exit 1}' "$dir/cards"
"$HOME/venvs/vllm-g4/bin/vllm" serve /data1/models/gemma-4-26B-A4B-it \
 --host 127.0.0.1 --port 8000 --served-model-name gemma-4-26b-a4b \
 --tensor-parallel-size 2 --dtype bfloat16 --max-model-len 32768 \
 --gpu-memory-utilization 0.80 --max-num-seqs 4 --no-enable-prefix-caching \
 --enable-prompt-tokens-details --enable-auto-tool-choice --tool-call-parser gemma4 \
 >"$dir/vllm.log" 2>&1 </dev/null &
pid=$!
trap 'kill -TERM "$pid" 2>/dev/null || true; wait "$pid" || true' EXIT
while kill -0 "$pid" 2>/dev/null; do
 if read -t 5 -r line; then break; else code=$?; test "$code" -gt 128 || break; fi
done
'''
def available():
    raw = subprocess.check_output([*SSH,'gpu02','nvidia-smi --query-gpu=index,memory.used,utilization.gpu,fan.speed,temperature.gpu --format=csv,noheader,nounits'],timeout=25,text=True)
    cards = []
    for row in raw.splitlines():
        fields = [s.strip() for s in row.split(',')]
        if (len(fields)!=5 or not all(s.isdigit() for s in fields[:4])
                or not fields[4].replace('.', '', 1).isdigit()):
            continue
        i,used,busy,fan=map(int,fields[:4])
        temp=float(fields[4])
        # GPU 0 failed a CUDA request on 17 December. Keep it out until separately retested.
        if i in (1,2,3) and used<=100 and busy==0 and temp<=80:
            cards.append(i)
    return cards


def launch(root, cards, *, reasoning=False, remote_port=8000):
    if type(remote_port) is not int or not 1024<=remote_port<=65535:
        raise ValueError('Invalid loopback port')
    import shlex
    # Keep a private, transient endpoint description in the user's profile, outside Git.
    key = secrets.token_hex(32)
    path = profile(root)
    start = time.monotonic()
    with socket.socket() as sock:
        sock.bind(('127.0.0.1',0))
        port = sock.getsockname()[1]
    if len(set(cards))!=2 or not set(cards)<=set(available()):
        raise RuntimeError('Need two idle healthy cards')
    script=REMOTE.replace('CARDS_HERE',','.join(map(str,cards)))
    script=script.replace(':8000',':'+str(remote_port)).replace('--port 8000','--port '+str(remote_port))
    if reasoning:
        script=script.replace('--tool-call-parser gemma4','--tool-call-parser gemma4 --reasoning-parser gemma4')
    proc = subprocess.Popen([*SSH,'-L',f'127.0.0.1:{port}:127.0.0.1:{remote_port}','gpu02',
                             'bash -c '+shlex.quote(script)],stdin=subprocess.PIPE,stdout=subprocess.PIPE)
    try:
        folder = proc.stdout.readline().decode().strip()
        if not folder.startswith('/home/jgd/g4/logs/dual_'):
            raise RuntimeError('SSH startup failed')
        print('Remote log directory',folder,flush=True)
        proc.stdin.write((key+'\n').encode())
        proc.stdin.flush()
        base = f'http://127.0.0.1:{port}/v1'
        for _ in range(180):
            if proc.poll() is not None:
                raise RuntimeError('Server exited, inspect remote job log')
            time.sleep(5)
            try:
                models = get_models(base,key)
            except (OSError,error.URLError):
                continue
            if NAME not in models:
                raise RuntimeError('Wrong model')
            break
        else:
            raise TimeoutError('Startup timeout')
        info = dict(cards=cards,precision='BF16',tp=2,model=NAME,context=32768,
                    prefix_cache=False,reasoning_parser=reasoning,folder=folder,ready_seconds=round(time.monotonic()-start,2))
        with (root/('model-'+folder.split('/')[-1]+'.json')).open('x') as f:
            json.dump(info,f)
        with path.open('x') as f:
            json.dump([base,key,cards],f)
        print('Ready',info,flush=True)
        while time.monotonic()-start < 14*3600 and not (root/'stop-model').exists():
            if proc.poll() is not None:
                raise RuntimeError('SSH connection ended')
            time.sleep(5)
    finally:
        if path.exists() and json.loads(path.read_text())[1] == key:
            path.unlink()
        proc.stdin.close()
        proc.wait(timeout=120)

def profile(root):
    return Path.home()/('.dual-experiment-'+root.name+'.tmp')

def get_models(base,key):
    req=request.Request(base+'/models',headers={'Authorization':'Bearer '+key})
    with request.urlopen(req,timeout=8) as r:
        return [m['id'] for m in json.load(r)['data']]

def connect(root):
    base,key,_=json.loads(profile(root).read_text())
    if not base.startswith('http://127.0.0.1:') or NAME not in get_models(base,key):
        raise RuntimeError('Model endpoint changed')
    return base,key

if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('root',type=Path)
    parser.add_argument('--cards',nargs=2,type=int)
    parser.add_argument('--reasoning',action='store_true')
    parser.add_argument('--remote-port',type=int,default=8000)
    args=parser.parse_args()
    launch(args.root,args.cards or available()[:2],reasoning=args.reasoning,remote_port=args.remote_port)
