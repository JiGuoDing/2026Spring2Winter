"""Audit paired decisions across cyclic positions, separating the discovery questions from new items."""
from evaluate import *
from rotation import generate
def pos_data(folder,done=True):
    p=D/folder
    inputs=lines(D/'rotation.jsonl')
    assert inputs==generate()
    raw=lines(p/'answers.jsonl')
    if done:
        assert sorted(x['id'] for x in raw)==list(range(len(inputs)))
        meta=load(p/'driver.json')
        assert sha(p/'answers.jsonl')==load(p/'complete.json')['output']
        assert meta['staged_sha256']==sha(D.parent/'private'/('choice_'+folder)/'inference.py')
        assert meta['inputs']==sha(D/'rotation.jsonl') and meta['code']==sha(D/'rotation.py')
    rows=[]
    for o in raw:
        a=inputs[o['id']];t=a['task'];s=o['text'].strip()
        if a['menu'].startswith('native'):
            expected=r'<\|tool_call>call:([a-z_]+)\{\s*\}<tool_call\|>'
            found=re.findall(expected,s)
            choice=found[0] if len(found)==1 and s.count('<|tool_call>')==1 else ''
            names=[e['function']['name'] for e in a['msg']['tools']]
        else:
            choice=s.split('<turn|>')[0].strip().strip('*. '+chr(96)).lower()
            names=re.findall(r'"name":"([a-z_]+)"',a['msg']['question']) if a['menu'] in ('schema','json_old') else re.findall(r'(\b[a-z_]+) = ',a['msg']['question'])
        assert len(set(names))==len(names)==7
        choice=choice if choice in names else 'invalid'
        assert choice==o['tool']
        rows.append(dict(id=a['id'],source=a['source'],lang=a['lang'],task=t,form=a['form'],start=a['start'],menu=a['menu'],shift=a['shift'],
                         expected_position=names.index(t)+1,tool=choice,right=int(t==choice),reason=o['reason'],nin=o['nin'],nout=o['nout']))
    if done:
        for k,g in grouped(rows,'source','lang','task','form','start','menu').items():
            assert sorted(r['expected_position'] for r in g)==list(range(1,8))
    return rows
def score_positions(folder,output):
    dst=D/output;rs=pos_data(folder);dst.mkdir()
    writecsv(dst/'decisions.csv',rs)
    agg=[]
    for (src,lang,task,mode),g in grouped(rs,'source','lang','task','menu').items():
        qs=list(grouped(g,'start','form').values())
        choices=collections.Counter(x['tool'] for x in g)
        agg.append(dict(source=src,lang=lang,task=task,menu=mode,**counts(g),questions=len(qs),
              perfect=sum(all(r['right'] for r in q) for q in qs),switch=sum(len(set(r['tool'] for r in q))>1 for q in qs),choices=json.dumps(choices,sort_keys=True)))
    writecsv(dst/'position_summary.csv',agg)
    p=D/folder
    files=[p/'answers.jsonl',p/'setup.json',p/'complete.json',p/'driver.json',D/'rotation.py',D/'rotation.jsonl',D/'score_positions.py',*dst.glob('*.csv')]
    with (dst/'manifest.json').open('x',encoding='utf8') as f:json.dump({v.relative_to(D).as_posix():sha(v) for v in files},f,indent=2)
    for (src,m),v in grouped(rs,'source','menu').items():print(src,m,counts(v))
if __name__=='__main__':score_positions(*sys.argv[1:])
