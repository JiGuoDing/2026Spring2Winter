"""Stress-test seven matched menu positions; isolate real native calls from text choices."""
from run import *
from collections import Counter
import os
def driver():
    f=(ROOT/'inference.py').read_text(encoding='utf8')
    a=f.index("        thinking=job")
    b=f.index("        t=time.monotonic_ns()",a)
    block="""        thinking=False
        prompts=[]
        for msg in job['dialogs']:
            definition=msg.get('tools')
            prompts.append(tok.apply_chat_template([dict(role='user',content=msg['question'])],tools=definition,
                tokenize=False,add_generation_prompt=True,enable_thinking=False))
        sp=SamplingParams(temperature=0,max_tokens=96,skip_special_tokens=False)
"""
    staged=f[:a]+block+f[b:]
    return staged.replace('    from vllm import', "    os.environ['NCCL_P2P_DISABLE']='1'\n    from vllm import").replace('enforce_eager=True','disable_custom_all_reduce=True,enforce_eager=True')
def generate():
    source=[c for c in map(json.loads,(ROOT/'extra.jsonl').read_text(encoding='utf8').splitlines()) if c['group']=='new' and c['menu']=='original']
    source += [c for c in map(json.loads,(ROOT/'cases.jsonl').read_text(encoding='utf8').splitlines()) if c['group']=='matrix' and c['task']=='scope' and c['form'] in ('base','contract') and c['menu']=='original']
    records=[]
    for c in source:
        assert c['prompt'].endswith(MENU)
        q=c['prompt'][:-len(MENU)]
        for shift,mode in itertools.product(range(7),['original','lines','describe','schema','json_old','native','native_desc']):
            indices=list(range(7));indices=indices[shift:]+indices[:shift]
            descs=[v.split(' = ')[1] for v in orig] if mode in ['original','lines','json_old','native'] else desc
            if mode.startswith('native'):
                toolset=[dict(type='function',function=dict(name=tool_names[i],description=descs[i],parameters=dict(type='object',properties={},required=[]))) for i in indices]
                msg=dict(question=q+'\nCall exactly one tool for this request. All use the bound historical snapshot and question parameters.',tools=toolset)
            elif mode in ['schema','json_old']:
                kinds=['scalar','rows','rows','rows','rows','two lists and a count','four counts']
                entries=[json.dumps(dict(name=tool_names[i],output=kinds[i],description=descs[i]),separators=(',',':')) for i in indices]
                msg=dict(question=q+head+'\n'.join(entries)+tail)
            else:
                sep=['\n']*6 if mode=='lines' else [' ','\n','\n',' ','\n','\n']
                val=''.join(('' if j==0 else sep[j-1])+tool_names[i]+' = '+descs[i] for j,i in enumerate(indices))
                msg=dict(question=q+head+val+tail)
            if not shift and mode in ['original','lines','describe','schema']:assert msg['question']==q+render(mode)
            records.append(dict(id=len(records),source=c['group'],task=c['task'],lang=c['lang'],start=c['start'],form=c['form'],menu=mode,shift=shift,msg=msg))
    return records
def score(s,mode):
    if mode.startswith('native'):
        calls=re.findall(r'<\|tool_call>call:([a-z_]+)\{\s*\}<tool_call\|>',s)
        if len(calls)==1 and s.count('<|tool_call>')==1 and calls[0] in tool_names:return calls[0]
        return 'invalid'
    return parse(s.split('<turn|>')[0],'original')
def run_rotation(label,folder,cards):
    dst=ROOT/folder;dst.mkdir()
    items=list(map(json.loads,(ROOT/'rotation.jsonl').read_text(encoding='utf8').splitlines()))
    assert items==generate()
    stage=PILOT/'private'/('choice_'+folder);stage.mkdir()
    with (stage/'inference.py').open('x',encoding='utf8') as f:f.write(driver())
    os.chdir(stage)
    random.Random(916).shuffle(items)
    with worker(dst,MODELS[label],cards) as ask,(dst/'answers.jsonl').open('x',encoding='utf8') as f:
        save(dst/'driver.json',dict(staged_sha256=sha(stage/'inference.py'),original=sha(ROOT/'inference.py'),inputs=sha(ROOT/'rotation.jsonl'),code=sha(ROOT/'rotation.py')))
        for i in range(0,len(items),24):
            group=items[i:i+24];ret=ask([x['msg'] for x in group])
            assert len(ret['outputs'])==len(group)
            for j,(c,o) in enumerate(zip(group,ret['outputs'])):
                chosen=score(o['text'],c['menu'])
                f.write(json.dumps(dict(id=c['id'],batch=i//24,position=j,tool=chosen,**o))+'\n')
            f.flush()
            if i%240==0:print('rotation',i+len(group),len(items),flush=True)
    save(dst/'complete.json',dict(output=sha(dst/'answers.jsonl')))
if __name__=='__main__':
    if len(sys.argv)==1:
        cases=generate()
        with (ROOT/'rotation.jsonl').open('x',encoding='utf8') as f:
            for x in cases:f.write(json.dumps(x,ensure_ascii=False)+'\n')
        print(len(cases),sha(ROOT/'rotation.jsonl'))
    else:run_rotation(sys.argv[1],sys.argv[2],sys.argv[3].split(','))
