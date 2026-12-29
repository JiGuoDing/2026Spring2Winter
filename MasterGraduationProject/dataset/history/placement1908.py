"""Pin the 24 dual-host batches following a completely signed checkpoint."""
import json
from base import R, sha
from storage_budget import HOSTS
from placement1332 import assign

PLAN = R/'placement_1333_1908.json'
ROUTES = R/'route_coverage1332.json'
SCAN = R/'storage_before1908.json'


def reservations():
    scan=json.loads(SCAN.read_bytes())
    route=json.loads(ROUTES.read_bytes())
    prior=json.loads((R/'body_queue1332.json').read_bytes())
    assert scan['stable_paths'] and scan['root']=='/data1/jgd/workplace/agent_trace_dataset'
    assert prior['verified']==prior['integrated_through']==1332
    assert (route['baseline'],route['reserved_through'],route['reservation_sha256'])==(1332,1332,[])
    assert (route['first'],route['last'],len(route['selected']))==(1333,1908,576)
    measured={h:scan['hosts'][h]['bytes'] for h in HOSTS}
    new={h:0 for h in HOSTS}
    jobs={}
    for off in range(0,576,24):
        group=route['selected'][off:off+24]
        hosts=assign([x['size'] for x in group],{h:measured[h]+new[h] for h in HOSTS})
        for n,(x,h) in enumerate(zip(group,hosts,strict=True),1333+off):
            jobs[f'p{n}']=dict(host=h,file=x['file'],bytes=x['size'],sha256=x['sha256'])
            new[h]+=x['size']
    assert sum(new.values())==route['totals']['size']
    return dict(routes_sha256=sha(ROUTES),scan_sha256=sha(SCAN),measured=measured,
                source_bytes=new,jobs=jobs)


if __name__=='__main__':
    data=reservations()
    if not PLAN.exists():
        with PLAN.open('x',encoding='utf8') as f:
            json.dump(data,f,indent=2)
    assert data==json.loads(PLAN.read_bytes())
    print(data['measured'],data['source_bytes'],sha(PLAN))
