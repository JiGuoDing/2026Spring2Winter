"""Gemma follow-up. Same driver in a new private staging directory, with longer generation budget only in thinking mode."""
from follow import *
import os
def run_extension(model,folder,cards):
    dst=ROOT/folder;dst.mkdir()
    cases=list(map(json.loads,(ROOT/'extra.jsonl').read_text(encoding='utf8').splitlines()))
    issue=(ROOT/'inference.py').read_text(encoding='utf8')
    assert issue.count('512 if thinking')==1
    stage=PILOT/'private'/('choice_'+folder);stage.mkdir()
    issue=issue.replace('    from vllm import', "    os.environ['NCCL_P2P_DISABLE']='1'\n    from vllm import").replace('enforce_eager=True','disable_custom_all_reduce=True,enforce_eager=True')
    with (stage/'inference.py').open('x',encoding='utf8') as f:f.write(issue.replace('512 if thinking','2048 if thinking'))
    # worker uploads its driver from the working directory. Record the actual staged file separately.
    os.chdir(stage)
    random.Random(594).shuffle(cases)
    with worker(dst,MODELS[model],cards) as ask,(dst/'answers.jsonl').open('x',encoding='utf8') as f:
        save(dst/'driver.json',dict(staged_sha256=sha(stage/'inference.py'),original=sha(ROOT/'inference.py'),extra=sha(ROOT/'extra.jsonl'),code=sha(ROOT/'extension.py')))
        for i in range(0,len(cases),24):
            group=cases[i:i+24]
            ret=ask([[dict(role='user',content=x['prompt'])] for x in group])
            assert len(ret['outputs'])==len(group)
            for j,(c,o) in enumerate(zip(group,ret['outputs'])):
                x=o['text'].strip().strip('*. '+chr(96)).lower()
                if c['group']=='single':
                    options=[alias[k] if c['menu']=='alias_'+name else name for k,name in enumerate(tool_names)]
                    selected=tool_names[options.index(x)] if x in options else 'invalid'
                else:selected=parse(x,c['menu'])
                f.write(json.dumps(dict(id=c['id'],phase='follow',batch=i//24,position=j,tool=selected,**o))+'\n')
            f.flush()
        print('follow-up complete',flush=True)
        if model=='gemma26':
            subset=[x for x in map(json.loads,(ROOT/'cases.jsonl').read_text(encoding='utf8').splitlines())
                if x['group']=='matrix' and x['menu']=='original' and x['form'] in ('base','contract')]
            ret=ask([[dict(role='user',content=x['prompt'])] for x in subset],True)
            assert len(ret['outputs'])==16
            for j,(c,o) in enumerate(zip(subset,ret['outputs'])):
                f.write(json.dumps(dict(id=c['id'],phase='long',batch=0,position=j,tool=parse(o['text'],c['menu']),**o))+'\n')
            f.flush()
    save(dst/'complete.json',dict(output=sha(dst/'answers.jsonl')))
if __name__=='__main__':run_extension(sys.argv[1],sys.argv[2],sys.argv[3].split(','))
