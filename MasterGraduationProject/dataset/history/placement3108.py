"""Reserve both hosts only after the 2,484 checkpoint is complete."""
from base import R,sha
from placement1332 import assign
from storage_budget import HOSTS,DATASET_ROOT
from route_after2484 import BASELINE,END,CHECK,SIGNATURE,ROUTES,TAIL,load,pin

PLAN=R/'placement_2485_3108.json'
SCAN=R/'storage_before3108.json'


def capture():
    assert sha(CHECK)==SIGNATURE
    prior=load(CHECK)
    scan=prior['storage']
    assert scan['stable_paths'] and scan['root']==DATASET_ROOT
    assert {h:scan['hosts'][h]['bytes'] for h in HOSTS}==prior['stats']['host_bytes']
    assert sum(scan['hosts'][h]['bytes'] for h in HOSTS)==scan['physical']
    return dict(scan,checkpoint_sha256=SIGNATURE)


def reservations():
    scan,route=load(SCAN),load(ROUTES)
    assert scan==capture()
    assert route['checkpoint_sha256']==SIGNATURE and route['tail_sha256']==sha(TAIL)
    assert (route['baseline'],route['reserved_through'],route['reservation_sha256'])==(BASELINE,BASELINE,[])
    assert (route['first'],route['last'],len(route['selected']))==(BASELINE+1,END,END-BASELINE)
    measured={h:scan['hosts'][h]['bytes'] for h in HOSTS}
    new={h:0 for h in HOSTS}
    jobs={}
    for off in range(0,END-BASELINE,24):
        group=route['selected'][off:off+24]
        hosts=assign([x['size'] for x in group],{h:measured[h]+new[h] for h in HOSTS})
        for n,(x,h) in enumerate(zip(group,hosts,strict=True),BASELINE+1+off):
            jobs[f'p{n}']=dict(host=h,file=x['file'],bytes=x['size'],sha256=x['sha256'])
            new[h]+=x['size']
    assert len(jobs)==END-BASELINE and sum(new.values())==route['totals']['size']
    assert len({x['file'] for x in jobs.values()})==len(jobs)
    return dict(routes_sha256=sha(ROUTES),scan_sha256=sha(SCAN),measured=measured,
                pending_inputs={h:0 for h in HOSTS},pending_jobs=[],source_bytes=new,jobs=jobs)


if __name__=='__main__':
    if not __debug__:
        raise RuntimeError('assertions required')
    pin(SCAN,capture())
    data=reservations()
    pin(PLAN,data)
    print(data['measured'],data['source_bytes'],sha(PLAN))
