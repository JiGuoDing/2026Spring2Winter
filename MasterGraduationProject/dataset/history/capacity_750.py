"""Conditional space projections from immutable input receipts, never used for eligibility."""
from base import R,P,D,rows,sha
from storage_budget import LIMIT,TARGET,HOSTS
import json
from collections import Counter

def read(label):
    return json.loads((R/(label+'.json')).read_bytes())

def project():
    full=read('storage_balanced708')
    phase=read('storage_phase708')
    assert full['stable_paths'] and phase['stable_paths'] and full['budget_bytes']==LIMIT
    catalog=read('catalog_xml708_months18')
    taken={r['file'] for r in catalog['routes']}
    routefile=R/'annual_archive_routes.csv'
    assert sha(routefile)==read('route_coverage660')['inventory_sha256']
    original={x['file']:x for x in rows(routefile)}
    assert len(original)==3449 and len(taken)==710
    classes=Counter()
    for f,r in original.items():
        if f in taken:continue
        if r['kind']!='range':classes['split']+=1
        elif any(int(r['start_page'])<=i<=int(r['end_page']) for i in catalog['revision_pieces_pending']):
            classes['overlap']+=1
        else:classes['ordinary']+=1
    assert sum(classes.values())+len(taken)==len(original)
    jobs=[json.loads((P/'expansion'/f'p{i:02}.proof').read_bytes()) for i in range(1,709)]
    scheduled=[x for n in range(709,1045,24) for x in read(f'ranges_{n}_{n+23}')]
    assert len(scheduled)==336 and len({x['file'] for x in scheduled}-taken)==336
    assert len({x['file'] for x in jobs})==708 and all(x['file'] in taken for x in jobs)
    for x in jobs+scheduled:
        assert x['bytes']==int(original[x['file']]['source_bytes'])
        assert x['sha256']==original[x['file']]['sha256']
    ratio=sum(x['shard_bytes'] for x in jobs)/sum(x['bytes'] for x in jobs)
    # Two scans are a few minutes apart. Remove live inputs and shards before
    # adding forecast values, to avoid counting prefetched files twice.
    fixed={}
    for h in HOSTS:
        extras=full['hosts'][h]['bytes']-full['hosts'][h]['parts']['phase2_20261225']
        fixed[h]=extras+sum(v for k,v in phase['hosts'][h]['parts'].items()
                           if k.split('/')[0] not in ('inputs','shards'))
    est={}
    for end in (708,900,1044):
        est[end]={}
        for h in HOSTS:
            staged=sum(x['bytes'] for x in scheduled[:end-708] if x['host']==h)
            known=sum(x['bytes']+x['shard_bytes'] for x in jobs if x['host']==h)
            est[end][h]=fixed[h]+known+round(staged*(1+ratio))
    raw=sum(int(r['source_bytes']) for r in original.values())
    desired={h:TARGET//2-full['hosts'][h]['bytes'] for h in HOSTS}
    return dict(limit=LIMIT,target=TARGET,automatic_through=1044,remaining_after708=classes,
                unqueued_ordinary=classes['ordinary']-len(scheduled),illustrative_new_bytes_for_equal_split=desired,
                observed_shard_over_source=ratio,through_with_fixed_other_files=est,full_raw=raw,
                all_raw_and_full_derivatives_plus_fixed=round(raw*(1+ratio))+sum(fixed.values()),
                caveat='Same expansion ratio as 708 non-random volumes. Other files held fixed. Does not include future evidence snapshots, new tasks or special-format differences.',
                inputs={s:sha(R/(s+'.json')) for s in ('storage_balanced708','storage_phase708','catalog_xml708_months18','placement_901_1044')},
                script=sha(D/'capacity_750.py'))

if __name__=='__main__':
    data=project()
    path=R/'capacity_750_708.json'
    text=json.dumps(data,indent=2)
    if not path.exists():
        with path.open('x',encoding='utf8') as f:f.write(text)
    assert json.loads(text)==read(path.stem)
    print(text)
