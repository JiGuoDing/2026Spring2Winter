"""Conditional byte estimates, never used to choose pages, requests or routes."""
from base import R,P,D,sha,rows
import json

def read(p):
    return json.loads(p.read_bytes())

def estimate():
    baseline=read(R/'storage_accel27.json')
    # This reproducible comparison describes the historical snapshot only.
    assert baseline['stable_paths']
    LIMIT,TARGET=baseline['budget_bytes'],baseline['target_bytes']
    manifest=R/'annual_archive_routes.csv'
    ref={r['file']:r for r in rows(manifest)}
    basis=read(R/'time_basis636.json')
    assert sha(manifest)==basis['inventory_sha256'] and len(ref)==3449
    q=[r for n in range(637,878,24) for r in read(R/f'ranges_{n}_{n+23}.json')]
    assert len(q)==264 and sum(x['bytes'] for x in q)==basis['queue_bytes']
    signed=[read(P/'expansion'/f'p{i:02}.proof') for i in range(1,637)]
    assert len({r['file'] for r in signed+q})==900
    for r in signed+q:
        meta=ref[r['file']]
        assert r['sha256']==meta['sha256'] and r['bytes']==int(meta['source_bytes'])
    source=sum(r['bytes'] for r in signed)
    shard=sum(r['shard_bytes'] for r in signed)
    total=sum(int(r['source_bytes']) for r in ref.values())
    # Replace measured, still growing components with fixed route projections.
    # Leave old snapshots and unrelated partitions at their observed size.
    occupied=baseline['parts']
    fixed=sum(v for k,v in occupied.items() if k!='inputs' and k.split('/')[0]!='shards')
    views=occupied['partitions/views']
    events=occupied['history289/events']
    size900=source+basis['queue_bytes']
    return dict(snapshot=baseline['finished'],unit='bytes',limit=LIMIT,planning_target=TARGET,
        source636=source,shards636=shard,source900=size900,observed_other_components=fixed,
        through900_fixed_other_components=fixed+size900+round(size900*shard/source),
        all_raw=total,all_raw_plus_shards_only=total+round(total*shard/source),
        views=views,events=events,allowance_after_raw_events_views=TARGET-total-events-views,
        assumptions=['same ratio as first 636 signed shards, not a bound',
            'projection excludes growth of other components, metadata and filesystem rounding',
            'the full archive includes nonstandard ranges, estimate for comparison only'],
        inputs={n:sha(R/n) for n in ['time_basis636.json','storage_accel27.json','annual_archive_routes.csv']},
        script=sha(D/'space_projection.py'),release_verified=False)

if __name__=='__main__':
    obj=estimate()
    dest=R/'space_projection636.json'
    if dest.exists():
        recorded=read(dest)
        assert {k:v for k,v in recorded.items() if k!='script'}=={k:v for k,v in obj.items() if k!='script'}
        obj=recorded
    else:
        with dest.open('x',encoding='utf8') as f:json.dump(obj,f,indent=2)
    print(json.dumps(obj,indent=2))
