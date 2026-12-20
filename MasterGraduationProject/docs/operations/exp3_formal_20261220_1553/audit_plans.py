"""Separate what the model requested from pre-planning reads. No network access."""
from pathlib import Path
from zipfile import ZipFile
from collections import Counter,defaultdict
import json,sys,csv,hashlib
folder,out=map(Path,sys.argv[1:])
assert __debug__
def digest(obj):
    return hashlib.sha256(json.dumps(obj,sort_keys=True,ensure_ascii=False,separators=(',',':')).encode()).hexdigest()
def parse(name):
    with (folder/'tables'/name).open(encoding='utf-8-sig')as stream:return list(csv.DictReader(stream))
def table(fn,rows):
    with (out/fn).open('x',encoding='utf-8-sig',newline='')as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
def calls(t):
    return [[v['function'] for v in r['choice']['message'].get('tool_calls')or []] for r in t['timing']['inference']]
diffs=defaultdict(list)
for a in parse('attribution.csv'):
    if a['phase']=='autonomous' and a['baseline']=='DepGraph-Base' and a['method']=='DARP' and a['reason']=='different_plan':
        diffs[a['event'],int(a['round'])].append(a)
items=[]
plans=[]
with ZipFile(folder/'evidence/receipts.zip')as z:
    def dec(k):return json.loads(z.read(k))
    for phase in ['autonomous','short']:
        prefix='formal-'+phase+'-scale/'
        facts=dec(prefix+'rubric.json')
        for case in dec(prefix+'lock.json')['cases']:
            e,r=case['event'],case['round']
            path=prefix+e+'_r'+str(r)+'/'
            batch=dec(path+dec(path+'accepted.json')['file'])['rows']
            byarm={x['arm']:x['target']for x in batch}
            j=dict(phase=phase,event=e,round=r)
            for k,fn in [('initial_messages',lambda t:t['timing']['inference'][0]['input_hash']),
                         ('tool_submissions',calls),('ordered_steps',lambda t:t['log']['ordering']),
                         ('answer',lambda t:t['answer_text'])]:
                j[k+'_distinct']=len({digest(fn(t)) for t in byarm.values()})
            plans.append(j)
            if phase!='autonomous':continue
            b=byarm['DepGraph-Base']
            n=sum(b['log']['before_planning'].values())
            executed=[a for a in b['trace'] if a['calls']]
            for a in diffs[e,r]:
                step=a['step']
                found,=[(idx,x)for idx,x in enumerate(executed) if a['request']in x['calls']]
                index,old=found
                assert old['action']=='read' and old['step']==step
                current=[tr['step'] for tr in byarm['DARP']['trace']]
                latest={v['step'] for v in b['log']['ordering']}
                items.append(dict(event=e,round=r,step=step,branch=old['branch'],request_id=a['request'],
                    marked=step in b['marked'][old['kind']],before_planning=index<n,position=index+1,
                    preplanning_reads=n,absent_from_model_steps=step not in latest,absent_from_method=step not in current,
                    outside_current_branches=old['branch']not in facts[e]['branches'],equal_tool_submissions=j['tool_submissions_distinct']==1))
assert len(plans)==88 and len(items)==28
for k in list(plans[0])[3:]:print(k,Counter(v[k]for v in plans))
for k in ['marked','before_planning','absent_from_model_steps','absent_from_method','outside_current_branches','equal_tool_submissions']:
    print(k,Counter(v[k]for v in items))
out.mkdir(exist_ok=False)
table('paired_plans.csv',plans)
table('different_plan.csv',items)
