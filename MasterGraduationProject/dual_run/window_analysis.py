"""Separate work actually skipped from timing variation on calls made by both methods."""
from collections import defaultdict
from pathlib import Path
import sys
from .runtime import read,digest
from .trial_report import csv_table,COMPARE,SHORT
from .trial_audit import read_phase,deliveries,canonical

PHASES=['controlled','autonomous','targeted','short']


def actual(row):
    out=defaultdict(list)
    for role,e,t in deliveries(row):
        index={c['id']:c for c in t['timing']['gpu04']if c['tool'] in ('sql','rag')}
        for a in t['trace']:
            for i in a['calls']:
                c=index.pop(i)
                key=(role,e,a['kind'],canonical(a['args']))
                out[key].append((a['step'],i,c['client_ms']))
        assert not index
    return out


def contrast(phase,base,test):
    a,b=actual(base),actual(test)
    for key in sorted(a.keys()|b.keys(),key=str):
        role,e,tool,query=key
        for pos in range(max(len(a[key]),len(b[key]))):
            before=a[key][pos] if pos<len(a[key]) else (None,None,0)
            after=b[key][pos] if pos<len(b[key]) else (None,None,0)
            kind='shared' if before[1] and after[1] else 'removed' if before[1] else 'added'
            yield dict(phase=phase,event=base['event'],role=role,source=e,
                       baseline=base['arm'],method=test['arm'],tool=tool,category=kind,
                       step=before[0]or after[0],signature=digest(query),
                       before_id=before[1],after_id=after[1],before_ms=before[2],
                       after_ms=after[2],delta_ms=before[2]-after[2])


def render(root,dest):
    seen=set()
    changes=[]
    summaries=[]
    retention=[]
    for phase in PHASES:
        lock,facts,rows=read_phase(root,phase,'scale',False,seen)
        for case in lock['cases']:
            arms={r['arm']:r for r in rows if r['event']==case['event']}
            if phase=='short':
                for r in arms.values():
                    pending={r['task']+'/'+kind+'/'+step for kind,steps in r['target']['marked'].items()for step in steps}
                    assert r['valid_after_update']==sorted(set(r['kept'])-pending-{r['task']+'/resp'})
                    for i,item in enumerate(r['decisions']):
                        retention.append(dict(stream=r['event'],arm=r['arm'],position=i+1,**item,
                            budget=r['budget_bytes'],final_bytes=r['used_bytes'],kept=r['kept'],
                            valid=r['valid_after_update'],response_hit=r['competing_resp_hit'],calls=r['calls']))
            for baseline,method in (SHORT if phase=='short' else COMPARE):
                b,t=arms[baseline],arms[method]
                paired=list(contrast(phase,b,t))
                changes.extend(paired)
                for tool in ('sql','rag'):
                    parts=[p for p in paired if p['tool']==tool]
                    removed=[p for p in parts if p['category']=='removed']
                    added=[p for p in parts if p['category']=='added']
                    shared=[p for p in parts if p['category']=='shared']
                    delta=sum(p['delta_ms']for p in parts)
                    savings=sum(p['before_ms']for p in removed)
                    extra=sum(p['after_ms']for p in added)
                    noise=sum(p['delta_ms']for p in shared)
                    assert abs(delta-(savings-extra+noise))<1e-5
                    summaries.append(dict(phase=phase,event=b['event'],baseline=baseline,method=method,
                        tool=tool,matched=len(shared),removed=len(removed),added=len(added),
                        removed_ms=savings,added_ms=extra,shared_delta_ms=noise,net_delta_ms=delta,
                        before_ms=sum(x['before_ms']for x in parts),after_ms=sum(x['after_ms']for x in parts)))
                assert sum(bool(p['before_id'])for p in paired)==b['calls']
                assert sum(bool(p['after_id'])for p in paired)==t['calls']
    csv_table(dest/'call_pairs.csv',changes)
    csv_table(dest/'work_delta.csv',summaries)
    csv_table(dest/'retention_decisions.csv',retention)
    cal=read(root/'precalibration/lock.json')
    csv_table(dest/'calibration.csv',[dict(component=k,sample=i+1,ms=cost,mean=cal['costs'][k])
                  for k,items in cal['samples'].items()for i,cost in enumerate(items)])
    print(len(changes),'paired occurrences',len(summaries),'event comparisons',len(retention),'retention decisions')


if __name__=='__main__':
    render(Path(sys.argv[1]),Path(sys.argv[2]))
