"""Replicate the paired format test on a different model. No real tool calls."""
from format_probe import *
from keepalive import launch as alive
from collections import Counter
def replicate(model,folder,cards):
    dst=ROOT/folder;dst.mkdir()
    items=probes()
    assert items==lines(ROOT/'formats26/inputs.jsonl')
    stage=PILOT/'private'/('choice_'+folder);stage.mkdir()
    with (stage/'inference.py').open('x',encoding='utf8') as f:f.write(driver())
    os.chdir(stage)
    random.Random(1976).shuffle(items)
    with worker(dst,MODELS[model],cards) as ask,(dst/'answers.jsonl').open('x',encoding='utf8') as f:
        save(dst/'driver.json',dict(staged_sha256=sha(stage/'inference.py'),inputs=sha(ROOT/'formats26/inputs.jsonl'),code=sha(ROOT/'replicate.py')))
        for i in range(0,len(items),24):
            group=items[i:i+24];ret=ask([dict(question=c['prompt']) for c in group])
            assert len(ret['outputs'])==len(group)
            for j,(c,o) in enumerate(zip(group,ret['outputs'])):
                # Ignore template-specific terminal tokens, consistently for all conditions.
                name=o['text'].split('<|im_end|>')[0].split('<turn|>')[0].strip().strip('*. '+chr(96)).lower()
                f.write(json.dumps(dict(id=c['id'],batch=i//24,position=j,tool=name if name in tool_names else 'invalid',**o))+'\n')
            f.flush()
            if i%240==0:print('format',i+len(group),len(items),flush=True)
    save(dst/'complete.json',dict(output=sha(dst/'answers.jsonl')))
def audit_copy(folder):
    p=ROOT/folder;meta=load(p/'driver.json')
    assert load(p/'complete.json')['output']==sha(p/'answers.jsonl')
    assert meta['inputs']==sha(ROOT/'formats26/inputs.jsonl') and meta['code']==sha(ROOT/'replicate.py')
    assert meta['staged_sha256']==sha(PILOT/'private'/('choice_'+folder)/'inference.py')
    corpus=probes();raw=lines(p/'answers.jsonl')
    assert sorted(o['id'] for o in raw)==list(range(len(corpus)))
    rows=[]
    for o in raw:
        x=corpus[o['id']]
        name=re.split(r'<\|im_end\|>|<turn\|>',o['text'])[0].strip().strip('*. '+chr(96)).lower()
        assert o['tool']==(name if name in tool_names else 'invalid')
        rows.append(dict(**{k:v for k,v in x.items() if k!='prompt'},tool=o['tool'],right=int(o['tool']==x['task'])))
    for k,g in sorted(grouped(rows,'source','menu').items()):print(k,len(g),sum(x['right'] for x in g),sum(x['tool']=='invalid' for x in g))
    return rows
if __name__=='__main__':
    if len(sys.argv)>2:
        subprocess.Popen=alive
        replicate(sys.argv[1],sys.argv[2],sys.argv[3].split(','))
    else:writecsv(ROOT/sys.argv[1]/'decisions.csv',audit_copy(sys.argv[1]))
