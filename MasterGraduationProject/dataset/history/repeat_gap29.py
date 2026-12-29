"""Closest earlier arrivals, with change of user and intent on the very same source.
A recurrence has no implication for availability, cache admission or validity at delivery.
"""
from collections import Counter,defaultdict
from datetime import datetime
import json,sys
from statistics import median
from stability29 import D,R,MARKERS,STRICT,REVIEW,DAY,read,digest,cohorts,stream,item
from stability29_steps import signatures,GROWTH
from jan_ranges import encoded,save
PIN='1f41f75abb34c307d66eb8af5c93c635a0d259a94b66b3d4d4c88a060559c4f8'
REPORT=R/'repeat_gap29.json'

def closest(x,when,out,hist):
    valid=[(int((when-time).total_seconds()),task,src) for time,task,src,y,value in hist
        if time<when and y.action!=REVIEW and y.user!=x.user and y.intent!=x.intent and out==value]
    return min(valid) if valid else None
def stats(pairs):
    times=sorted(x[0] for x in pairs)
    if not times:return dict(requests=0)
    assert times[0]>0
    return dict(requests=len(times),median_seconds=median(times),p90_seconds=times[(9*len(times)-1)//10],
       by_seconds={str(t):sum(v<=t for v in times) for t in (1,10,60,300,900,3600,21600,86400)},
       pairs_by_position=Counter(x[2] for x in pairs),weekly=Counter(x[3] for x in pairs))
def run(write):
    assert __debug__ and digest(R/'stability29_steps_grow29.json')==PIN
    ref=read(R/'stability29_steps_grow29.json')
    mode=ref['results'][STRICT];overall=mode['groups']['all/all']
    assert digest(D/'stability29_steps.py')==ref['script']
    directory=R/'grow29'
    ack=read(R/'grow29_storage.json')
    assert ref['release_summary']==ack['summary_sha256']==digest(directory/'summary.json')
    assert ack['verification']==read(MARKERS['grow29'])
    summary=read(directory/'summary.json');members=cohorts(read(directory/'users.json'),summary['waves'])
    rules=[(a,b,datetime.fromisoformat(lo),datetime.fromisoformat(hi))
           for a,b,lo,hi in read(R/'filing_business_v1.json')['report']['rules']]
    hist=defaultdict(list);day='';origins={};samples=defaultdict(list);counts=Counter();examples={}
    for r,t in stream(directory,summary,members):
        x=item(r,t,members[r['user']],rules,origins)
        when=datetime.fromisoformat(x.at[:-1])
        if day!=x.at[:10]:
            day=x.at[:10]
            hist=defaultdict(list,{k:v for k,v in hist.items() if v[-1][0].date()>=(when-DAY).date()})
        grants=[(lo.isoformat(),hi.isoformat()) for a,b,lo,hi in rules if a==x.tenant and b==x.domain and lo<=when<hi]
        steps=signatures(x,t['steps'],grants);best={}
        for i,(tool,keys,out,nonempty) in enumerate(steps,1):
            if not nonempty:continue
            source=closest(x,when,out,hist.get(keys[STRICT],()))
            if source:
                lag,task,src=source
                week=(when.day-1)//7+1;pos=f'{src}->{i}';counts[tool]+=1
                for k in ('all','growth' if tool==GROWTH else 'other'):
                    best[k]=min(best.get(k,(float('inf'),)),(lag,tool,pos,week))
                if tool not in examples:
                    examples[tool]=dict(first_source=task,target=r['id'],source_step=src,target_step=i,seconds=lag)
            if x.action!=REVIEW and x.status=='ok':
                hist[keys[STRICT]].append((when,r['id'],i,x,out))
        for k,v in best.items():samples[k].append(v)
    g={k:stats(v) for k,v in samples.items()}
    assert sum(counts.values())==overall['cross_intent_steps'] and g['all']['requests']==overall['cross_intent']
    assert g['other']['requests']==overall['cross_intent_non_growth']
    for tool,n in counts.items():assert mode['by_position_and_tool']['all/'+tool]['cross_intent']==n
    for week,n in g['all']['weekly'].items():assert n==mode['groups'][f'week/{week}/all']['cross_intent']
    result=dict(script=digest(D/'repeat_gap29.py'),verification=PIN,storage=digest(R/'grow29_storage.json'),
       summaries=g,steps_by_tool=counts,first_examples=examples,
       both=g['other']['requests']+g['growth']['requests']-g['all']['requests'],
       definition='Closest strictly earlier successful regular request in another intent by another user. One minimum per target per group. Times are differences of request arrivals. Not completion times, cache hits or TTL recommendations.')
    if write:save(REPORT,encoded(result))
    assert REPORT.read_bytes()==encoded(result)
    print(g,digest(REPORT))
if __name__=='__main__':run(sys.argv[1:]==['--save'])
