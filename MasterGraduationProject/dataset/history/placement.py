"""Append-only host reservations. A later disk scan cannot change old routes."""
from base import R,sha
from storage_budget import TARGET,LIMIT,HOSTS
import json

PLAN=R/'placement_901_1044.json'
SCAN=R/'storage_balance750.json'
ROUTES=R/'route_coverage660.json'
RESERVED_SHA256='f6a7da8ac5ca8cf8cf3e6af751419d7efa37eac3a49f72c2f8147497b7b30fa0'

def allocate(sizes,used,target=TARGET,*,replay_901=False):
    """Pick a byte share for the lighter node, bounded to keep both CPUs busy."""
    if set(used)!=set(HOSTS) or min(used.values())<0 or len(sizes)!=24 or min(sizes)<=0:
        raise ValueError('invalid placement inputs')
    low,high=sorted(HOSTS,key=lambda h:used[h])
    balance=used[high]-used[low]
    remaining=max(1,target-sum(used.values()))
    share=min(.80,.5+.5*balance/remaining)
    # Include space for evidence tables co-located with gpu04's event history.
    if high=='gpu04' and balance>0:
        share=min(.80,share+.08*min(1,balance/(.10*target)))
    order=sorted(range(24),key=lambda i:(-sizes[i],i))
    assigned=[high]*24
    weight=0
    for pos,i in enumerate(order):
        # Replay the original reservation exactly. Future plans limit the
        # count on the lighter host, not the index of the volume in the queue.
        count=pos if replay_901 else assigned.count(low)
        options=[low,high] if count<16 else [high]
        if pos-assigned.count(low)>=(8 if replay_901 else 16):options=[low]
        # Greedy allocation against desired byte fraction of arrivals so far.
        if low in options and (len(options)==1 or weight+sizes[i]/2<=share*sum(sizes[j] for j in order[:pos+1])):
            assigned[i]=low
            weight+=sizes[i]
    assert 8<=assigned.count(low)<=16
    return assigned

def verify_reservations():
    """Replay the fixed 144 assignments, never issue a new historical receipt."""
    assert sha(PLAN)==RESERVED_SHA256
    signed=json.loads(PLAN.read_bytes())
    src=json.loads(ROUTES.read_bytes())
    scan=json.loads(SCAN.read_bytes())
    assert (src['first'],src['last'])==(901,1044) and len(src['selected'])==144
    assert scan['stable_paths'] and scan['within_budget'] and scan['budget_bytes']==LIMIT
    assert scan['root'].endswith('/agent_trace_dataset')
    used={h:scan['hosts'][h]['bytes'] for h in HOSTS}
    reserved={h:0 for h in HOSTS}
    jobs={}
    for off in range(0,144,24):
        chunk=src['selected'][off:off+24]
        hosts=allocate([x['size'] for x in chunk],{h:used[h]+reserved[h] for h in HOSTS},replay_901=True)
        for index,(r,host) in enumerate(zip(chunk,hosts),901+off):
            jobs[f'p{index}']=dict(host=host,file=r['file'],bytes=r['size'],sha256=r['sha256'])
            reserved[host]+=r['size']
    assert sum(reserved.values())==src['totals']['size']
    fields=dict(routes_sha256=sha(ROUTES),scan_sha256=sha(SCAN),measured=used,
                source_bytes=reserved,initial_budget=LIMIT,planning_target=TARGET,jobs=jobs)
    assert all(signed[k]==v for k,v in fields.items())
    return signed

def host_for(i,source_hash=None):
    if type(i) is not int or not 1<=i<=3108:raise ValueError('unreserved job')
    if i>1044:
        if i>2484:
            import placement3108 as new
            assert sha(new.PLAN)=='16f7678c721f9c1b9daf12cfad3b8995018be24b1249c7c3382e9e53b9458c22'
        elif i>1908:
            import placement2484 as new
            assert sha(new.PLAN)=='955c427c16dc12a6abe30cea0f35f6223931ad32b44f7ce218f91577e26b2aaf'
        elif i>1332:
            import placement1908 as new
            assert sha(new.PLAN)=='412446493e2b8a8801501d97e3cce2ffe6eab9bd7fe4031a54b9ca7be63d9d9b'
        else:
            import placement1332 as new
            assert sha(new.PLAN)=='342369f0138a415b026132dd950cc359f18f2a1ed24b64d8de572ef4a4f1f4c4'
        spec=json.loads(new.PLAN.read_bytes())
        assert spec['routes_sha256']==sha(new.ROUTES) and spec['scan_sha256']==sha(new.SCAN)
        row=spec['jobs'][f'p{i}']
        if source_hash is not None and source_hash!=row['sha256']:raise ValueError('source mismatch')
        if row['host'] not in HOSTS:raise ValueError('unauthorized host')
        return row['host']
    if i<=900:return 'gpu04' if i%2 else 'gpu05'
    assert sha(PLAN)==RESERVED_SHA256
    spec=json.loads(PLAN.read_bytes())
    assert spec['routes_sha256']==sha(ROUTES) and spec['scan_sha256']==sha(SCAN)
    row=spec['jobs'][f'p{i}']
    pin=json.loads(ROUTES.read_bytes())['selected'][i-901]
    assert (row['file'],row['bytes'],row['sha256'])==(pin['file'],pin['size'],pin['sha256'])
    if source_hash is not None and source_hash!=row['sha256']:raise ValueError('source mismatch')
    if row['host'] not in HOSTS:raise ValueError('unauthorized host')
    return row['host']

if __name__=='__main__':print(verify_reservations()['source_bytes'])
