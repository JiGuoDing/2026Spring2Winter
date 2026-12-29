"""New immutable two-host allocation. No volume or project size limit."""
from datetime import datetime
import json
from base import R, P, sha
from storage_budget import HOSTS

PLAN = R/'placement_1045_1332.json'
ROUTES = R/'route_coverage876.json'
SCAN = R/'storage_before1332.json'


def assign(sizes, used):
    if set(used) != set(HOSTS) or len(sizes)!=24 or min(sizes)<=0 or min(used.values())<0:
        raise ValueError('invalid reservations')
    load=dict(used)
    result=[None]*24
    for i in sorted(range(24),key=lambda i:(-sizes[i],i)):
        candidates=[h for h in HOSTS if result.count(h)<16]
        h=min(candidates,key=lambda k:(load[k],k))
        result[i]=h
        load[h]+=sizes[i]
    assert all(8<=result.count(h)<=16 for h in HOSTS)
    return result


def reservations():
    scan=json.loads(SCAN.read_bytes())
    route=json.loads(ROUTES.read_bytes())
    assert scan['stable_paths'] and scan['root']=='/data1/jgd/workplace/agent_trace_dataset'
    assert (route['first'],route['last'],len(route['selected']))==(1045,1332,288)
    measured={h:scan['hosts'][h]['bytes'] for h in HOSTS}
    # Count unacknowledged inputs as committed. Do not predict decoded sizes.
    cutoff=datetime.fromisoformat(scan['started']).timestamp()
    pending={h:0 for h in HOSTS}
    pending_jobs=[]
    for i in range(877,1045,24):
        p=R/f'ranges_{i}_{i+23}.json'
        assert sha(p)==route['reservation_sha256'][(i-877)//24]
        for row in json.loads(p.read_bytes()):
            h,job=row['host'],row['job']
            log=P/'logs'/f'{h}_source_{job}.json'
            if not log.is_file() or log.stat().st_mtime>cutoff:
                pending[h]+=row['bytes']
                pending_jobs.append(job)
    new={h:0 for h in HOSTS}
    jobs={}
    for off in range(0,288,24):
        group=route['selected'][off:off+24]
        hosts=assign([x['size'] for x in group],{h:measured[h]+pending[h]+new[h] for h in HOSTS})
        for n,(x,h) in enumerate(zip(group,hosts),1045+off):
            jobs[f'p{n}']=dict(host=h,file=x['file'],bytes=x['size'],sha256=x['sha256'])
            new[h]+=x['size']
    assert sum(new.values())==route['totals']['size']
    return dict(routes_sha256=sha(ROUTES),scan_sha256=sha(SCAN),measured=measured,
                pending_inputs=pending,pending_jobs=pending_jobs,source_bytes=new,jobs=jobs)


if __name__=='__main__':
    data=reservations()
    if not PLAN.exists():
        with PLAN.open('x',encoding='utf8') as f:
            json.dump(data,f,indent=2)
    assert data==json.loads(PLAN.read_bytes())
    print(data['measured'],data['pending_inputs'],data['source_bytes'],sha(PLAN))
