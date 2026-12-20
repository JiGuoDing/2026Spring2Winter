"""Descriptive diagnostics. Independent of selection, billing, review and scoring."""
from pathlib import Path
from collections import Counter,defaultdict
from statistics import mean,median
import csv,sys,json,math,hashlib
from zipfile import ZipFile
folder,out=map(Path,sys.argv[1:3])
assert __debug__
def read(name):
    with (folder/'tables'/(name+'.csv')).open(encoding='utf-8-sig',newline='')as f:return list(csv.DictReader(f))
def write(name,rows):
    with (out/(name+'.csv')).open('x',encoding='utf-8-sig',newline='')as f:
        w=csv.DictWriter(f,fieldnames=list(dict.fromkeys(k for row in rows for k in row)))
        w.writeheader()
        w.writerows(rows)
def group(rows,*keys):
    g=defaultdict(list)
    for r in rows:g[tuple(r[k] for k in keys)].append(r)
    return g
def total(rows,k):return sum(float(r[k]) for r in rows)
def ratio(x,y):return x/y if y else None
def digest(obj):
    return hashlib.sha256(json.dumps(obj,sort_keys=True,ensure_ascii=False,separators=(',',':')).encode()).hexdigest()
tasks=read('tasks')
deliveries=read('deliveries')
pairs=read('pairs')
groups=[]
burden=[]
for (phase,arm),rows in group(tasks,'phase','arm').items():
    for name,sub in [('all',rows),('four_all_rounds',[x for x in rows if any(
             p['phase']==phase and p['event']==x['event'] and p['four_all_rounds']=='True' for p in pairs)]),
             ('failed',[r for r in rows if r['dual']=='False'])]:
        if not sub:continue
        d=dict(phase=phase,arm=arm,sample=name,events=len(group(sub,'event')),n=len(sub))
        for k in 'sql rag calls historical within_request verified output_tokens model_turns fallbacks failed_sql deferred schema'.split():
            d[k]=int(total(sub,k))
        for k in 'wall model backend sql rag other sql_server rag_server update selection warm inclusive'.split():
            d[k+'_s']=total(sub,k+'_ms')/1000
        d['model_share']=d['model_s']/d['wall_s']
        d['mean_wall_s']=d['wall_s']/d['n']
        groups.append(d)
for (phase,event,arm,role),rows in group(deliveries,'phase','event','arm','role').items():
    a=dict(phase=phase,event=event,arm=arm,role=role,question=rows[0]['question'],runs=len(rows))
    for k in ('steps','hit','answer','dual'):
        a[k]=sum(r[k]=='True'for r in rows) if rows[0][k] else None
    for k in ('calls','sql','rag','verified','model_turns','output_tokens'):a[k]=int(total(rows,k))
    for k in ('backend_ms','wall_ms','model_ms','other_ms'):a[k+'_median']=median(float(r[k]) for r in rows)
    burden.append(a)
comparisons=[]
events=[]
for (phase,b,t),batch in group(pairs,'phase','baseline','method').items():
    for window in (['all_runs']if phase=='controlled'else ['all_runs','four_all_rounds']):
        use=[r for r in batch if r[window]=='True']
        if not use:continue
        tag=dict(phase=phase,baseline=b,method=t,sample=window)
        for event in ['none']+sorted({r['event']for r in use}):
            subset=[r for r in use if r['event']!=event]
            if not subset:continue
            mapping=group(subset,'event')
            d=dict(**tag,excluded=event,n=len(subset),events=len(mapping))
            for k in ('calls','backend_ms','model_ms','wall_ms','inclusive_ms'):
                den=total(subset,'base_'+k)
                saved=total(subset,k)
                d[k+'_base']=den
                d[k+'_saved']=saved
                d[k+'_fraction']=ratio(saved,den)
                d[k+'_equal_event']=mean(median(float(r[k])for r in g)for g in mapping.values())
            comparisons.append(d)
        for (e,),g in group(use,'event').items():
            d=dict(**tag,event=e,n=len(g),task=g[0]['task'],impact=g[0]['impact'])
            assert len(g)==4
            for k in ('calls','backend_ms','wall_ms','inclusive_ms'):
                values=[float(r[k])for r in g]
                d[k+'_min']=min(values)
                d[k+'_median']=median(values)
                d[k+'_max']=max(values)
                d[k+'_positive']=sum(i>0 for i in values)
            events.append(d)
sets=[]
tokens=[]
with ZipFile(folder/'evidence/receipts.zip')as z:
    def dec(name):return json.loads(z.read(name))
    for phase in ('controlled','autonomous','short'):
        path='formal-'+phase+'-scale/'
        for case in dec(path+'lock.json')['cases']:
            sub=path+case['event']+'_r'+str(case['round'])+'/'
            data=dec(sub+dec(sub+'accepted.json')['file'])
            for row in data['rows']:
                m=dict(phase=phase,event=row['event'],round=row['round'],method=row['arm'])
                if phase=='short':
                    sets.append(dict(**m,task=row['target_event'],competitor=row['competing_event'],
                        budget=row['budget_bytes'],full=row['full_bytes'],used=row['used_bytes'],
                        kept='|'.join(sorted(row['kept'])),hit=row['competing_resp_hit']))
                for role in ('target','competing'):
                    if role not in row:continue
                    item=row[role]
                    inf=item['timing']['inference']
                    tokens.append(dict(**m,role=role,answer_hash=digest(item.get('answer_text'))if phase!='controlled'else None,
                        tool_trace_hash=digest([(x['kind'],x['step'],x['branch'],x['args'])for x in item['trace']]),
                        actions=len(item['trace']),turns=len(inf),inference_errors=sum('error'in i for i in inf),
                        output_tokens=sum(i.get('generated',0)for i in inf),
                        max_new=max((i.get('generated',0)for i in inf),default=0)))
assert len(sets)==64 and len(tokens)==704
out.mkdir(exist_ok=False)
for name,rows in [('costs',groups),('roles',burden),('leave_one_out',comparisons),('rounds',events),('retention',sets),('outputs',tokens)]:
    write(name,rows)
    print(name,len(rows))
