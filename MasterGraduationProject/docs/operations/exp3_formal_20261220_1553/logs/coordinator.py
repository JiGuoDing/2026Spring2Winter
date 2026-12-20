"""Serial coordinator for this authorized batch. Runs the frozen modules as independent processes.
No success-based retries. On error, keep all receipts and exit for diagnosis.
From project root: python -B -u <path to this script> after-controlled
"""
import sys, datetime, subprocess, time, json, os
from pathlib import Path
from collections import Counter
from urllib import request
logs=Path(__file__).resolve().parent
report=logs.parent
project=report.parents[2]
sys.path.insert(0,str(project))
from dual_run import release,experiment3 as trial,trial_audit,model
from dual_run.runtime import digest,read,save
meta=read(report/'evidence/before.json')
root=project/meta['root']
assert __debug__ and Path.cwd().resolve()==project
def stamp(): return datetime.datetime.now().astimezone().isoformat(timespec='seconds')
def record(name,status,args=()):
    with (logs/'operations.jsonl').open('a',encoding='utf-8') as stream:
        stream.write(json.dumps(dict(time=stamp(),job=name,action=status,arguments=args),ensure_ascii=False)+'\n')
    print(stamp(),name,status,flush=True)
def frozen():
    assert digest(release.verify(root,True))==meta['release']
    assert trial.source_hashes('short')==meta['program']
def start(name,module,args):
    frozen()
    cmd=[sys.executable,'-B','-u','-m','dual_run.'+module,str(root),*args]
    with (logs/(name+'.log')).open('xb')as so,(logs/(name+'.err')).open('xb')as se:
        record(name,'started',cmd[3:])
        return subprocess.Popen(cmd,stdout=so,stderr=se,stdin=subprocess.DEVNULL)
def run(name,module,*args):
    p=start(name,module,args)
    code=p.wait()
    record(name,'exited '+str(code))
    if code:raise RuntimeError('Inspect batch logs for '+name)
def gate(phase):
    frozen()
    seen=set()
    lock,_,rows=trial_audit.read_phase(root,phase,'scale',True,seen)
    assert len(rows)==len(meta['plan'][phase])*4
    if phase=='controlled':
        assert all(x['steps']for x in rows)
    record(phase,'verified '+str(len(rows))+' rows and '+str(len(seen))+' service receipts')
def wait_first():
    while True:
        ops=[json.loads(s)for s in (logs/'operations.jsonl').read_text('utf-8').splitlines()if s.strip()]
        ctr=[x for x in ops if x['job'].startswith('controlled0')]
        if ctr and ctr[-1]['action'].startswith('exited'):
            if ctr[-1]['action']!='exited 0':raise RuntimeError('Check controlled phase log before proceeding')
            break
        if (root/'stop-tools').exists():raise RuntimeError('Tool service stopped')
        time.sleep(10)
    gate('controlled')
def hardware():
    args=[*model.SSH,'-n','-o','ConnectTimeout=15','gpu02',
        'hostname; whoami; nvidia-smi --query-gpu=index,memory.used,utilization.gpu,fan.speed,temperature.gpu --format=csv,noheader,nounits; df -Pk ~; ss -Hlnt "sport = :18262"; test -e ~/venvs/vllm-g4/bin/vllm && echo ready']
    for attempt in range(3):
        try:
            lines=subprocess.check_output(args,stdin=subprocess.DEVNULL,timeout=32,text=True).strip().splitlines()
            break
        except (subprocess.CalledProcessError,subprocess.TimeoutExpired):
            if attempt==2:raise
            time.sleep(8)
    record('gpu02','preflight',lines)
    assert lines[:2]==['gpu02','jgd'] and lines[-1]=='ready' and not any(':18262' in l for l in lines)
    assert int(lines[7].split()[3])>30*1024**2
    idle=[]
    for ln in lines[2:6]:
        i,used,busy,fan,temp=(v.strip()for v in ln.split(','))
        if i in ['1','2','3'] and int(used)<=4 and int(busy)==0 and fan.isdigit() and float(temp)<70:idle.append(i)
    if len(idle)<2:raise RuntimeError('No free pair')
    return idle[:2]
def health():
    info=read(max(root.glob('model-dual*.json'),key=lambda p:p.stat().st_mtime_ns))
    assert info['model']==model.NAME and info['cards']==cards and info['precision']=='BF16'
    assert info['tp']==2 and info['context']==32768 and not info['prefix_cache']
    client=trial.EvidenceClient(root)
    assert client.output_limit==16384 and not client.thinking
    with request.urlopen(client.base[:-3]+'/health',timeout=15)as r:assert r.status==200
    req=request.Request(client.base+'/completions',data=json.dumps(dict(model=model.NAME,prompt='1 + 1 =',max_tokens=8,temperature=0)).encode(),headers={'Content-Type':'application/json','Authorization':'Bearer '+client.key})
    with request.urlopen(req,timeout=60)as r:
        assert r.status==200 and json.load(r)['choices'][0]['text'].strip()
    response=client.chat(messages=[dict(role='user',content='只回答就绪')],max_tokens=16)
    assert response['choice']['message']['content'].strip()
    record('gpu02','health, models, completions and chat verified',cards)
if __name__=='__main__':
    if sys.argv[1]=='after-controlled':
        wait_first()
    else:
        assert sys.argv[1]=='after-manual-check'
        gate('controlled')
    assert not model.profile(root).exists() and not (root/'stop-model').exists()
    cards=list(map(int,hardware()))
    name='inference'+str(time.time_ns())
    proc=start(name,'model',['--cards',*map(str,cards),'--reasoning','--remote-port','18262'])
    try:
        for _ in range(480):
            if proc.poll() is not None:raise RuntimeError('Model did not start')
            if model.profile(root).exists():break
            time.sleep(2)
        else:raise TimeoutError('Startup')
        health()
        if not (root/'precalibration/lock.json').exists():
            run('calibrate'+str(time.time_ns()),'retention')
        for phase in ('autonomous','short'):
            if not (root/('formal-'+phase+'-scale')/'complete.json').exists():
                run(phase+str(time.time_ns()),'experiment3',phase,'--formal')
            gate(phase)
        record('formal','all three phases signed')
    finally:
        if proc.poll() is None:
            (root/'stop-model').touch(exist_ok=False)
        record(name,'exited '+str(proc.wait(timeout=160)))
