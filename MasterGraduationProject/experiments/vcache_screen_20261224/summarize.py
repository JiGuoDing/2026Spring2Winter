"""Deduplicate on later request within stream and schedule before summing."""
from .screen import HERE,readgz,f,r,Counter,csv,gzip,sys
from .replay import SEEDS,STREAMS,TASKS
from collections import defaultdict

def load(folder,s,i,tag):
    with gzip.open(folder/f'{s}_{i}_{tag}.csv.gz','rt',encoding='utf-8-sig') as h:
        return list(csv.DictReader(h))

def funnel(c,p):
    held=[x for x in c if x['eligible']=='1']
    assert len(p)==sum(x['decision']=='miss' for x in held)
    a=[x for x in p if x['local']=='1']
    joint=[x for x in a if x['sqlA']==x['sqlB']=='call']
    def revisit(x):return int(x['n_local'])+int(x['n_resident'])+int(x['n_capacity'])>0
    return dict(top=len(c),params=sum(x['param']=='1' for x in c),
        eligible=len(held),match=sum(x['subject']=='match' for x in held),
        unknown=sum(x['subject']=='unknown' for x in held),recomputed=len(p),
        recompute_match=sum(x['subject']=='match' for x in p),recompute_unknown=sum(x['subject']=='unknown' for x in p),
        valid=sum(x['label']=='valid' for x in p),stale=sum(x['label']=='stale' for x in p),
        conflict=sum(x['label']=='conflict' for x in p),both=sum(x['label']=='both' for x in p),
        two_sql=sum(x['both_sql']=='1' for x in p),one_sql=sum((x['sqlA']=='absent')!=(x['sqlB']=='absent') for x in p),
        no_sql=sum(x['sqlA']==x['sqlB']=='absent' for x in p),live=sum(x['live']=='1' for x in p),
        no_write=sum(x['genB']=='0' for x in p),
        raw_revisited=sum(revisit(x) or int(x['n_other'])>0 for x in p),
        comparable=len(a),new_sql=sum(x['sqlB']=='call' for x in a),both_call=len(joint),
        only_B_call=sum(x['sqlA']=='cache' and x['sqlB']=='call' for x in a),
        only_A_call=sum(x['sqlB']=='cache' and x['sqlA']=='call' for x in a),
        both_cache=sum(x['sqlB']==x['sqlA']=='cache' for x in a),
        both_sql_rag=sum(x['ragA']==x['ragB']=='call' for x in joint),
        possible_shared=sum(x['share']=='1' for x in a),revisited=sum(map(revisit,a)),
        both_call_revisited=sum(map(revisit,joint)),censored=sum(x['censored']=='1' for x in a),
        censored_no_revisit=sum(x['censored']=='1' and not revisit(x) for x in a))

def opportunities(rows):
    byid={x['C']:x for x in rows}
    n=Counter((x['decision'],x['label']) for x in byid.values())
    assert sum(n.values())==len(byid)
    rejected=[x for x in byid.values() if x['decision']=='miss']
    safe=[x for x in rejected if x['label']=='valid']
    sources=Counter(x['source'] for x in safe)
    return dict(links=len(rows),seen=len(byid),rejected=len(rejected),relax=len(safe),
        rejected_stale=n['miss','stale'],rejected_conflict=n['miss','conflict'],rejected_both=n['miss','both'],
        kept=n['semantic','valid'],accepted_stale=n['semantic','stale'],
        accepted_conflict=n['semantic','conflict'],accepted_both=n['semantic','both'],
        unique_sources=len(sources),single_largest=max(sources.values(),default=0),
        top10=sum(v for _,v in sources.most_common(10)))

def strict(x):
    return x['calls']==x['scope_match']==x['third']==x['later_sql']=='1' and x['original_label']=='valid'

def scopes(rows):
    data=[x for x in rows if x['scope']!='other']
    qualified=[x for x in data if strict(x)]
    for name,items in [('broad',data),('strict',qualified)]:
        yield name+'_A',[x for x in items if x['scope']=='local']
        yield name+'_AB',[x for x in items if x['scope']!='capacity']
        yield name+'_all',items
    yield 'A_unfiltered',[x for x in rows if x['scope'] in ('other','local')]
    yield 'B_call',[x for x in data if x['b_call']=='1']
    yield 'both_call',[x for x in data if x['calls']=='1']
    yield 'strict_rag',[x for x in qualified if x['both_rag']=='1']
    yield 'strict_docs',[x for x in qualified if x['same_docs']=='1']

def aggregate(rows,exclude=()):
    by=defaultdict(Counter)
    for x in rows:
        by[tuple((k,v) for k,v in x.items() if k in ('seed','style','band','scope','target'))].update(
           {k:v for k,v in x.items() if k not in ('seed','style','stream','band','scope','target',*exclude)})
    return [dict(**dict(k),**v) for k,v in by.items()]

def run(folder,out):
    out.mkdir()
    funnels=[];seen=[];distribution=[];shortlist=[]
    for s,seed in TASKS:
        style=next(k for k,v in f.STYLES.items() if s in v)
        group=dict(seed=seed,style=style,stream=s)
        c,p,l=[load(folder,s,seed,k) for k in ('candidates','pairs','chains')]
        assert sum(sum(int(x['n_'+a]) for a in ('local','resident','capacity','other')) for x in p)==len(l)
        cases={x['B']:x for x in p}
        for b in ['main','extension','all']:
            def filt(items):return [x for x in items if b=='all' or x['band']==b]
            cp=filt(p)
            funnels.append(dict(**group,band=b,**funnel(filt(c),cp)))
            for sc,z in scopes(filt(l)):
                for target in ('all','main','extension'):
                    seen.append(dict(**group,band=b,scope=sc,target=target,
                                     **opportunities([x for x in z if target=='all' or x['target']==target])))
        use=[x for x in l if strict(x) and x['scope']!='other' and x['decision']=='miss' and x['label']=='valid']
        tasks=Counter({x['C']:cases[x['B']]['task'] for x in use}.values())
        distribution.append(dict(**group,distinct_tasks=len(tasks),safe=sum(tasks.values()),
            top_task=tasks.most_common(1)[0][0] if tasks else '',top_count=max(tasks.values(),default=0),
            top5=sum(v for k,v in tasks.most_common(5))))
        if seed:continue
        # Preselect distinct tasks for each stream, including negative controls.
        taken=set()
        for b in ('main','extension'):
            for tag in ('local','resident','capacity','risk','no_revisit','cached'):
                pick=None
                if tag=='no_revisit':
                    options=[(x,None) for x in p if x['local']=='1' and x['sqlA']==x['sqlB']=='call'
                          and x['censored']=='0' and all(x['n_'+k]=='0' for k in ('local','resident','capacity'))]
                else:
                    options=[(cases[x['B']],x) for x in l if x['scope']!='other' and
                        ((tag=='risk' and x['label']=='stale' and strict(x)) or
                        (tag=='cached' and cases[x['B']]['sqlB']=='cache' and x['decision']=='miss') or
                        (tag==x['scope'] and strict(x) and x['label']=='valid' and x['decision']=='miss'))]
                options=[(x,y) for x,y in options if x['band']==b and x['task'] not in taken]
                if not options:continue
                x,y=min(options,key=lambda z:(z[0]['B'],(z[1] or {}).get('C','')))
                taken.add(x['task'])
                shortlist.append(dict(**group,band=b,reason=tag,A=x['A'],B=x['B'],C=(y or {}).get('C',''),
                    domain=x['domain'],subject=x['subject'],simAB=x['sim'],sqlA=x['sqlA'],sqlB=x['sqlB'],
                    finish_s=x['finish_s'],later_s=(y or {}).get('later_s',''),simC=(y or {}).get('sim',''),
                    chosen=(y or {}).get('source',''),decision=(y or {}).get('decision',''),later_truth=(y or {}).get('label','')))
    for name,rows in [('funnel_stream',funnels),('funnel_style',aggregate(funnels)),
                  ('visits_stream',seen),('visits_style',aggregate(seen,('single_largest','top10'))),
                  ('concentration',distribution),('shortlist',shortlist)]:
        f.table(out/(name+'.csv'),rows)

if __name__=='__main__':run(HERE/sys.argv[1],HERE/sys.argv[2])
