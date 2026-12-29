"""Keep the 1,428 review's two-host measurement and each later pinned source separate."""
from datetime import datetime
from base import P,R,sha
from storage_budget import HOSTS,DATASET_ROOT
from placement1332 import assign
from route_after1908 import BASELINE,PRIOR,END,CHECK,ROUTES,TAIL,load,pin

PLAN = R/'placement_1909_2484.json'
SCAN = R/'storage_before2484.json'


def capture():
    """Freeze which prior source receipts already existed at the start of the disk measurement."""
    report = load(CHECK)
    snap = report['storage']
    assert snap['stable_paths'] and snap['root']==DATASET_ROOT
    assert {h:snap['hosts'][h]['bytes'] for h in HOSTS}==report['stats']['host_bytes']
    cutoff = datetime.fromisoformat(snap['started']).timestamp()
    covered = {}
    for i in range(BASELINE+1,PRIOR,24):
        for x in load(R/f'ranges_{i}_{i+23}.json'):
            h,key=x['host'],x['job']
            path = P/'logs'/f'{h}_source_{key}.json'
            if path.exists() and path.stat().st_mtime<=cutoff:
                ack = load(path)
                assert ack['host']==h and ack['hashes']['phase2_20261225/inputs/'+x['file']]==x['sha256']
                covered[key] = sha(path)
    return dict(snap,checkpoint_sha256=sha(CHECK),prior_receipt_sha256=covered)


def reservations():
    scan,route=load(SCAN),load(ROUTES)
    assert scan['checkpoint_sha256']==route['checkpoint_sha256']==sha(CHECK)
    assert scan['stable_paths'] and scan['root']==DATASET_ROOT and scan['hosts']==load(CHECK)['storage']['hosts']
    assert (route['baseline'],route['reserved_through'],route['first'],route['last'])==(BASELINE,PRIOR,PRIOR+1,END)
    assert len(route['selected'])==END-PRIOR and route['tail_sha256']==sha(TAIL)
    measured={h:scan['hosts'][h]['bytes'] for h in HOSTS}
    pending={h:0 for h in HOSTS}
    committed=set(scan['prior_receipt_sha256'])
    unacknowledged=[]
    for i,pinned in zip(range(BASELINE+1,PRIOR,24),route['reservation_sha256'],strict=True):
        path=R/f'ranges_{i}_{i+23}.json'
        assert sha(path)==pinned
        for x in load(path):
            key=x['job']
            if key in committed:
                committed.remove(key)
            else:
                pending[x['host']]+=x['bytes']
                unacknowledged.append(key)
    assert not committed
    new={h:0 for h in HOSTS}
    jobs={}
    for off in range(0,END-PRIOR,24):
        group=route['selected'][off:off+24]
        hosts=assign([x['size'] for x in group],{h:measured[h]+pending[h]+new[h] for h in HOSTS})
        for i,(x,h) in enumerate(zip(group,hosts,strict=True),PRIOR+1+off):
            jobs[f'p{i}']=dict(host=h,file=x['file'],bytes=x['size'],sha256=x['sha256'])
            new[h]+=x['size']
    assert len(jobs)==END-PRIOR and sum(new.values())==route['totals']['size']
    return dict(routes_sha256=sha(ROUTES),scan_sha256=sha(SCAN),measured=measured,
                pending_inputs=pending,pending_jobs=unacknowledged,source_bytes=new,jobs=jobs)


if __name__=='__main__':
    if not __debug__:
        raise RuntimeError('assertions required')
    if not SCAN.exists():
        pin(SCAN,capture())
    data=reservations()
    pin(PLAN,data)
    print(data['measured'],data['pending_inputs'],data['source_bytes'],sha(PLAN))
