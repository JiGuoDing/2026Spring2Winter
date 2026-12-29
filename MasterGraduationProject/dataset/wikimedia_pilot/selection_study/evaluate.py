"""Independent exact-label check, paired rescoring, and manifest verification, no model required."""
from pathlib import Path
import csv,collections,hashlib,json,sys,re
from statistics import median
D=Path(__file__).resolve().parent
def load(p):return json.loads(p.read_text(encoding='utf8'))
def lines(p):return list(map(json.loads,p.read_text(encoding='utf8').splitlines()))
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def writecsv(p,rs):
    with p.open('x',encoding='utf-8',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(rs[0]))
        w.writeheader();w.writerows(rs)
def counts(rs):
    return dict(n=len(rs),ok=sum(x['right'] for x in rs),invalid=sum(x['tool']=='invalid' for x in rs),length=sum(x['reason']=='length' for x in rs))
def grouped(rs,*cols):
    bins=collections.defaultdict(list)
    for x in rs:bins[tuple(x[c] for c in cols)].append(x)
    return bins
def strings(c):
    native=['titles','edits','markers','one','private','screen','scope']
    renamed=['count_distinct_titles','list_revised_pages','inspect_three_pages','inspect_page_12','inspect_page_75901582','filter_revised_pages','summarize_all_pages']
    labels={}
    for i,t in enumerate(native):
        mode=c['menu']
        if mode=='drop_'+t:continue
        val=t
        if mode in ['rename','both','alias_'+t]:val=renamed[i]
        if mode=='neutral':val='choice_'+chr(97+i)
        assert (val+' = ' in c['prompt']) or ('"name":"'+val+'"' in c['prompt'])
        labels[val]=t
    assert c['task'] in labels.values()
    return labels
def dataset(label):
    p=D/label
    setup=load(p/'setup.json');done=load(p/'complete.json')
    assert setup['cases']==sha(D/'cases.jsonl') and done['output']==sha(p/'answers.jsonl')
    for name,h in setup['scripts'].items():assert sha(D/name)==h
    if (p/'driver.json').exists():
        dr=load(p/'driver.json')
        assert dr['code']==sha(D/'extension.py') and dr['extra']==sha(D/'extra.jsonl')
        assert dr['staged_sha256']==sha(D.parent/'private'/('choice_'+label)/'inference.py')
    raw=lines(p/'answers.jsonl')
    data=lines(D/'cases.jsonl');extra=lines(D/'extra.jsonl')
    out=[];seen=set();byphase=collections.defaultdict(set)
    for item in raw:
        phase=item['phase'];i=item['id']
        assert (phase,i) not in seen
        seen.add((phase,i));byphase[phase].add(i)
        case=(extra if phase=='follow' else data)[i];assert case['id']==i
        label_map=strings(case)
        text=item['text'].strip().strip('*. '+chr(96)).lower()
        assert label_map.get(text,'invalid')==item['tool']
        out.append(dict(model=label,phase=phase,id=i,group=case['group'],lang=case['lang'],task=case['task'],start=case['start'],form=case['form'],menu=case['menu'],tool=item['tool'],right=int(item['tool']==case['task']),reason=item['reason'],nin=item['nin'],nout=item['nout'],rendered=item['rendered']))
    if 'main' in byphase:
        assert byphase['main']==set(range(len(data)))
        subset=[c for c in data if c['group']=='matrix' and c['menu']=='original']
        assert byphase['solo']=={c['id'] for c in subset if c['form'] in ('base','contract')}
        valid={x['id'] for x in out if x['phase']=='main' and x['tool']!='invalid'}
        expected={c['id'] for c in subset if c['form'] in ('base','contract','p0','p1','p2')}
        assert byphase['blind']==byphase['schema_review']==expected&valid
        if label=='gemma26':assert byphase['think']==expected
        for k,group in grouped([x for x in out if x['phase']=='main' and x['form']=='base' and x['menu']=='original'],'task','lang','start').items():
            assert len(group)==5 and len(set(x['rendered'] for x in group))==1
    else:
        assert byphase['follow']==set(range(len(extra)))
        if label=='follow26':assert len(byphase['long'])==16
    return out
def compare(rows):
    pairs=[]
    for (model,phase,task,lang),rs in grouped(rows,'model','phase','task','lang').items():
        maps=grouped(rs,'menu')
        base={(r['start'],r['form']):r for r in rs if r['menu']=='original'}
        for (mode,),xs in maps.items():
            if not base:continue
            t=collections.Counter((base[x['start'],x['form']]['right'],x['right']) for x in xs)
            pairs.append(dict(model=model,phase=phase,lang=lang,task=task,menu=mode,**counts(xs),fixed=t[0,1],broken=t[1,0],both_right=t[1,1],both_wrong=t[0,0]))
    return pairs
def evaluate(dst,labels):
    rows=[x for k in labels for x in dataset(k)]
    dst.mkdir()
    writecsv(dst/'decisions.csv',rows)
    taskset=[x for x in rows if (x['group']=='matrix' and x['phase']=='main') or x['group']=='new']
    writecsv(dst/'paired.csv',compare(taskset))
    lens=['model','phase','group','task','lang','form','menu']
    writecsv(dst/'strata.csv',[dict(**dict(zip(lens,k)),**counts(v),choices=json.dumps(dict(collections.Counter(x['tool'] for x in v)),sort_keys=True)) for k,v in grouped(rows,*lens).items()])
    print('verified',len(rows))
    for (model,phase),rs in grouped(rows,'model','phase').items():
        print(model,phase,counts(rs))
    files=[D/f for f in ('inference.py','run.py','cases.py','follow.py','extension.py','evaluate.py','cases.jsonl','extra.jsonl')]
    files+=[f for k in labels for f in (D/k).glob('*.json*') if f.name!='host.json']
    files+=list(dst.glob('*.csv'))
    with (dst/'manifest.json').open('x',encoding='utf8') as f:json.dump({p.relative_to(D).as_posix():sha(p) for p in files},f,indent=2)
if __name__=='__main__':evaluate(D/sys.argv[1],sys.argv[2:])
