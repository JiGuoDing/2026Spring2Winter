"""Recompute summary tables from the independently verified choices."""
from evaluate import *
def summary(labels):
    rows=[x for lab in labels for x in dataset(lab)]
    for (model,),rs in grouped(rows,'model').items():
        print('\n'+model,len(rs))
        for phase in ['main','follow']:
            main=[x for x in rs if x['phase']==phase and x['group'] in ('matrix','new')]
            if not main:continue
            g=grouped(main,'task','lang')
            for key,group in sorted(g.items()):
                print(key,' '.join(k[0]+'='+str(sum(x['right'] for x in v))+'/'+str(len(v)) for k,v in sorted(grouped(group,'menu').items())))
        variants=[r for r in rs if r['phase']=='main' and r['menu']=='original' and r['group']=='matrix' and r['task']=='scope' and r['lang']=='en']
        print('original',[(v[0],','.join(x['tool'] for x in sorted(g,key=lambda x:x['start']))) for v,g in sorted(grouped(variants,'form').items())])
        for ph in ('solo','blind','schema_review','think','long'):
            subset=[x for x in rs if x['phase']==ph]
            if not subset:continue
            print(ph,counts(subset),'joint EN',counts([x for x in subset if x['task']=='scope' and x['lang']=='en']))
        cases=[r for r in rs if r['phase']=='main' and r['menu']=='original' and r['form']=='base']
        print('repeat disagreement groups',sum(len(set(x['tool'] for x in g))>1 for g in grouped(cases,'lang','task','start').values()))
        words=[r for r in rs if r['group']=='words']
        if words:
            for i in range(4):
                print('lexical',i,{k:dict(collections.Counter(r['tool'] for r in words if r['form'].split('|')[i]==k)) for k in sorted({r['form'].split('|')[i] for r in words})})
            print('single edits',[(k,counts(g)) for k,g in sorted(grouped([r for r in rs if r['group']=='single'],'menu').items())])
def integrity():
    for d in ['positions','report']:
        for file,h in load(D/d/'manifest.json').items():assert sha(D/file)==h,file
    from format_probe import audit
    checked=audit('formats26')
    saved=list(csv.DictReader((D/'formats26/decisions.csv').open(encoding='utf8')))
    assert saved==[{k:str(v) for k,v in row.items()} for row in checked]
    print('Verified main, position and format reports.')
if __name__=='__main__':
    if len(sys.argv)>1:summary(sys.argv[1:])
    else:integrity()
