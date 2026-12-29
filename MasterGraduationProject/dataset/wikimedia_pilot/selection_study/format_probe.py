"""Paired 2 x 2 comparison: markup and output declaration. Same tool names and descriptions."""
from rotation import *
from evaluate import load,lines,grouped,writecsv
def probes():
    src=[x for x in generate() if x['menu']=='lines']
    result=[]
    for x in src:
        k=x['shift'];order=list(range(7));order=order[k:]+order[:k]
        query=x['msg']['question'].rsplit(head,1)[0]
        labels=['scalar','rows','rows','rows','rows','two lists and a count','four counts']
        coarse=['number','table','table','table','table','tables with total','numeric vector']
        for mode in ['plain','plain_type','json','json_type','json_coarse']:
            entries=[]
            for idx in order:
                n=tool_names[idx];desc_i=orig[idx].split(' = ')[1]
                attr={'name':n}
                if mode.endswith('_type'):attr['output']=labels[idx]
                if mode=='json_coarse':attr['output']=coarse[idx]
                attr['description']=desc_i
                if mode.startswith('json'):s=json.dumps(attr,separators=(',',':'))
                else:s=n+' = '+(('output: '+labels[idx]+'. ') if mode.endswith('_type') else '')+desc_i
                entries.append(s)
            txt=query+head+'\n'.join(entries)+tail
            if mode=='plain':assert txt==x['msg']['question']
            result.append(dict(**{k:v for k,v in x.items() if k not in ('id','menu','msg')},id=len(result),menu=mode,prompt=txt))
    old=[x for x in generate() if x['menu']=='json_old']
    assert [x['prompt'] for x in result if x['menu']=='json_type']==[x['msg']['question'] for x in old]
    return result
def launch(folder,cards):
    dst=ROOT/folder;dst.mkdir()
    items=probes()
    with (dst/'inputs.jsonl').open('x',encoding='utf8') as f:
        for x in items:f.write(json.dumps(x,ensure_ascii=False)+'\n')
    stage=PILOT/'private'/('choice_'+folder);stage.mkdir()
    with (stage/'inference.py').open('x',encoding='utf8') as f:f.write(driver())
    os.chdir(stage)
    random.Random(1976).shuffle(items)
    with worker(dst,MODELS['gemma26'],cards) as ask,(dst/'answers.jsonl').open('x',encoding='utf8') as f:
        save(dst/'driver.json',dict(staged_sha256=sha(stage/'inference.py'),inputs=sha(dst/'inputs.jsonl'),code=sha(ROOT/'format_probe.py')))
        for i in range(0,len(items),24):
            group=items[i:i+24];ret=ask([dict(question=c['prompt']) for c in group])
            assert len(ret['outputs'])==len(group)
            for j,(c,o) in enumerate(zip(group,ret['outputs'])):
                f.write(json.dumps(dict(id=c['id'],batch=i//24,position=j,tool=score(o['text'],c['menu']),**o))+'\n')
            f.flush()
            if i%240==0:print('format',i+len(group),len(items),flush=True)
    save(dst/'complete.json',dict(output=sha(dst/'answers.jsonl')))
def audit(folder):
    p=ROOT/folder
    assert load(p/'complete.json')['output']==sha(p/'answers.jsonl')
    m=load(p/'driver.json')
    assert m['inputs']==sha(p/'inputs.jsonl') and m['code']==sha(ROOT/'format_probe.py')
    a=lines(p/'inputs.jsonl');b=lines(p/'answers.jsonl');rows=[]
    assert probes()==a and sorted(o['id'] for o in b)==list(range(len(a)))
    for o in b:
        x=a[o['id']]
        y=o['text'].split('<turn|>')[0].strip(' .*'+chr(96)+'\n')
        assert o['tool']==(y if y in tool_names else 'invalid')
        rows.append(dict(**{k:v for k,v in x.items() if k!='prompt'},tool=y,right=int(y==x['task'])))
    for g in grouped(rows,'start','task','form','lang','shift').values():assert len(set(x['menu'] for x in g))==5
    for k,g in sorted(grouped(rows,'source','menu').items()):
        print(k,len(g),sum(x['right'] for x in g))
    return rows
if __name__=='__main__':
    if len(sys.argv)>2:launch(sys.argv[1],sys.argv[2].split(','))
    else:writecsv(ROOT/sys.argv[1]/'decisions.csv',audit(sys.argv[1]))
