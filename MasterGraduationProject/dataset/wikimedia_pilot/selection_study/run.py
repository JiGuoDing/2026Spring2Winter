"""Run sequentially on idle cards. Send prompts only, never labels or evaluation results."""
from cases import *
from service import read,ro
import contextlib,subprocess,secrets,time
MODELS={'gemma26':'gemma-4-26B-A4B-it','qwen30':'Qwen3-30B-A3B-Instruct','gemma12':'gemma-4-12B-it','qwen32':'Qwen3-32B'}
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def save(p,x):
    with p.open('x',encoding='utf8') as f:json.dump(x,f,ensure_ascii=False,indent=2)
def parse(s,mode):
    options=alias if mode in ('both','rename') else (['choice_'+chr(97+i) for i in range(7)] if mode=='neutral' else tool_names)
    x=s.strip().strip('*. '+chr(96)).lower()
    return tool_names[options.index(x)] if x in options and mode!='drop_'+x else 'invalid'
@contextlib.contextmanager
def worker(dst,model,cards):
    remote='wm_choice_'+secrets.token_hex(6)
    host='gpu02'
    info=subprocess.check_output(['ssh',host,'df -h ~; nvidia-smi --query-gpu=index,memory.used,utilization.gpu --format=csv,noheader,nounits; nvidia-smi --query-compute-apps=pid,used_memory --format=csv; test -x ~/venvs/vllm-g4/bin/python'],text=True)
    print(info,flush=True)
    for card in cards:assert re.search(r'^'+card+r', [0-4], 0$',info,re.M)
    subprocess.run(['ssh',host,'mkdir -m 700 '+remote],check=True)
    subprocess.run(['scp','inference.py',host+':'+remote+'/inference.py'],check=True)
    cmd='cd '+remote+' && exec env CUDA_VISIBLE_DEVICES='+','.join(cards)+' HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 VLLM_NO_USAGE_STATS=1 OMP_NUM_THREADS=4 VLLM_LOGGING_LEVEL=WARNING ~/venvs/vllm-g4/bin/python -u inference.py '+model
    save(dst/'host.json',dict(remote=remote))
    with (dst/'ssh.log').open('x',encoding='utf8') as log:
        proc=subprocess.Popen(['ssh','-T',host,cmd],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=log,encoding='utf-8',errors='replace')
        def recv():
            for line in proc.stdout:
                if '@@CHOICE@@' in line:return json.loads(line.split('@@CHOICE@@',1)[1])
                log.seek(0,2);log.write(line);log.flush()
            raise RuntimeError('worker exit, inspect log')
        def ask(dialogs,thinking=False):
            proc.stdin.write(json.dumps(dict(dialogs=dialogs,thinking=thinking))+'\n');proc.stdin.flush()
            return recv()
        try:
            meta=recv();assert meta['model']==model
            save(dst/'setup.json',dict(**meta,cases=sha(ROOT/'cases.jsonl'),scripts={f:sha(ROOT/f) for f in ['run.py','cases.py','inference.py']}))
            print('loaded',model,flush=True)
            yield ask
        finally:
            proc.stdin.close()
            for _ in proc.stdout:pass
            print('exit',proc.wait(),flush=True)
def run(label,dst,cards):
    dst.mkdir(); cases=[json.loads(s) for s in (ROOT/'cases.jsonl').read_text(encoding='utf8').splitlines()]
    db=ro(PILOT/'private/lab2/lab.db')
    base=[c for c in cases if c['group']=='matrix' and c['menu']=='original' and c['form'] in ('base','contract','p0','p1','p2')]
    prime=[c for c in cases if c['group']=='matrix' and c['menu']=='original' and c['form'] in ('base','contract')]
    def dialog(c):return [dict(role='user',content=c['prompt'])]
    with worker(dst,MODELS[label],cards) as ask, (dst/'answers.jsonl').open('x',encoding='utf8') as f:
        def batches(phase,data,n=24):
            outputs={}
            for bi,i in enumerate(range(0,len(data),n)):
                batch=data[i:i+n]
                ret=ask([d for c,d in batch],phase=='think')
                assert len(ret['outputs'])==len(batch)
                for pos,((c,d),o) in enumerate(zip(batch,ret['outputs'])):
                    item=dict(id=c['id'],phase=phase,batch=bi,position=pos,batch_ns=ret['ns'],**o,tool=parse(o['text'],c['menu']))
                    if len(d)>1:item.update(second_turn=d[2]['content'])
                    f.write(json.dumps(item,ensure_ascii=False)+'\n');outputs[c['id']]=item
                f.flush()
                if bi%8==0:print(phase,i+len(batch),len(data),flush=True)
            return outputs
        batches('solo',[(c,dialog(c)) for c in prime],1)
        order=cases.copy();random.Random(4621).shuffle(order)
        ans=batches('main',[(c,dialog(c)) for c in order])
        # Same extra decision budget with and without actual schema information.
        review=[];blind=[]
        for c in base:
            item=ans[c['id']];tool=item['tool']
            if tool=='invalid':continue
            data=read(db,c['start']+30,tool,'A')
            if tool=='screen':schema='Two lists of edited pages (passing, unknown) plus total edited pages. List lengths '+str([len(data[0]),len(data[1])])
            elif tool=='edits':schema='All revised pages, rows with ID, title, revision frequency. Row count '+str(len(data))
            elif tool=='scope':schema='Four integer counts for the complete collection: readable, missing, readable <=9, edited subset of third count.'
            elif tool=='titles':schema='One number: count of distinct titles.'
            else:schema='Rows with ID, revision and marker count. Row count '+str(len(data))
            for group,obs in [(review,'Observed result: '+schema),(blind,'The tool ran successfully.')]:
                msg=obs+' Check whether the result meets the entire request. Select again from the same menu, keeping the tool if appropriate. Return ONLY the single tool name.'
                group.append((c,dialog(c)+[dict(role='assistant',content=item['text']),dict(role='user',content=msg)]))
        batches('blind',blind);batches('schema_review',review)
        if label=='gemma26':batches('think',[(c,dialog(c)) for c in base])
    save(dst/'complete.json',dict(output=sha(dst/'answers.jsonl')))
if __name__=='__main__':
    run(sys.argv[1],ROOT/sys.argv[2],sys.argv[3].split(','))
