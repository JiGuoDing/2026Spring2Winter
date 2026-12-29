"""Close the next 24 only after full transfer and readback. Preserve earlier immutable comparison points."""
from store_coverage import read,group
from body_checkpoint import *

def current():
    plan=read(R/'more_ranges.json')
    initial=read(R/'more_ranges_progress.json')
    assert len(plan)==24
    valid=[]
    counts=Counter()
    for i,row in enumerate(plan,37):
        if not (home/f'p{i:02}.proof').is_file():continue
        r=verify(i)
        assert all(row[k]==r[k] for k in ('job','file','host','sha256'))
        valid.append(r['job'])
        counts.update(r['counts'])
    bad=set(initial['failures'])
    status=dict(utc=now(),verified=len(valid),jobs=valid,planned=len(plan),counts=counts,
                recovered=sorted(bad.intersection(valid)),unresolved=sorted(bad.difference(valid)),
                outstanding=[r['job'] for r in plan if r['job'] not in valid])
    js(R/'range_receipts.json',status)
    print(now(),len(valid),status['unresolved'],flush=True)
    return len(valid)
def publish():
    name='xml60_months18'
    for _ in range(360):
        if current()==24:break
        time.sleep(90)
    else:raise TimeoutError('check range_receipts.json')
    if not (R/(name+'.json')).exists():checkpoint(60,18)
    meta=read(R/(name+'.json'))
    path=S/(name+'.parquet')
    assert meta['routed']==62 and meta['opening_sha256']==sha(path)
    assert meta['opening_ids']==sum(meta['opening_groups'].values())
    ack=[]
    for host in ('gpu04','gpu05'):
        ack.append(group(host,name+'_catalog',{'routing/'+k:R/k for k in ['catalog_'+name+'.json',name+'.json']}))
    ack.append(group('gpu04',name+'_evidence',{'population/'+path.name:path}))
    js(R/(name+'_storage.json'),ack)
if __name__=='__main__':
    if sys.argv[1:]==['--follow']:publish()
    else:current()
