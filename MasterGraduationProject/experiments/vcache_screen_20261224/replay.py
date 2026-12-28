"""Read-only observer for the normal-cost adaptive gate. Run from project root."""
import gzip, hashlib, inspect, json, sys
from pathlib import Path
from concurrent.futures import ProcessPoolExecutor
from unittest.mock import patch
from experiments.shuffled_schedule_20261224 import run as sched
from experiments.shuffled_schedule_20261224.run import r, f, SEEDS, STREAMS
from sim.rekey import runtime as rt

HERE = Path(__file__).resolve().parent
SH = sched.HERE / 'batch'
TASKS = [(s,i) for i in [0,*SEEDS] for s in STREAMS]
EXTS = ['.csv.gz','.tools.gz','.events.gz']

def instrument():
    fn = r.entry.run_simulation
    src = inspect.getsource(fn)
    def add(anchor, body, before=False):
        nonlocal src
        assert src.count(anchor)==1,anchor
        src = src.replace(anchor,body+'\n'+anchor if before else anchor+'\n'+body)
    add('        # Step 1: Exact `resp` lookup',
        '        best_entry, best_sim, subject_match = None, -1.0, None',True)
    add('        # Record fresh online observation in Q_rep BEFORE admission',
        '''        bundle._observe.append([ev_t_s,"q",req_onl["req_id"],hit_kind,
            best_entry.req_id if best_entry else "", best_entry.store_seq if best_entry else 0,
            best_sim,subject_match,snap,stamp,earliest,list(obs_doc_ids)])''',True)
    add('            stale_entries = classified["stale"] + classified["uncertain"]',
        '''            bundle._observe.append([ev_t_s,"u",u_online["event_id"],doc_id,u_online["domain"],[x.req_id for x in stale_entries]])''')
    add('            cache.purge_superseded_snapshot(snap)',
        '            bundle._observe.append([ev_t_s,"s",snap])')
    call='                _commit_fg_response(**wb_payload)'
    add(call,'''                obs_prev = {k:v.req_id for k,v in cache.resp_pool.items()}''',True)
    add(call,'''                obs_new = wb_payload["req_onl_data"]
                obs_ent = cache.resp_pool.get(obs_new["resp_key"])
                obs_seq = obs_ent.store_seq if obs_ent and obs_ent.req_id == obs_new["req_id"] else 0
                obs_removed = [(v,"replace" if k in cache.resp_pool else "capacity") for k,v in obs_prev.items()
                    if k not in cache.resp_pool or cache.resp_pool[k].req_id != v]
                bundle._observe.append([ev_t_s,"f",obs_new["req_id"],obs_seq,obs_removed])''')
    with patch.object(rt.inspect,'getsource',return_value=src):
        return rt.specialized(fn,True)[0]

def sha(p):
    with gzip.open(p) as h:
        return hashlib.sha256(h.read()).hexdigest()

def worker(args):
    root,s,seed=args
    dest=root/str(seed)
    b=r.bundle(s)
    old=b.get_updates(s)
    if s==f.VAL:
        ref=r.V/'exp1_normal_grid_2'
        updates=old
    else:
        job,path,ref=sched.locate(SH,s,seed,'primary')
        updates=f.read(path)
        sched.validate(old,updates)
        assert updates==(sched.shuffle(old,seed,s) if seed else old)
    p=dest/ref.name
    assert not list(dest.glob(p.name+'.*'))
    obs=[]
    with patch.object(rt,'RUN',instrument()),patch.object(b,'_observe',obs,create=True),patch.dict(b._updates_cache,{s:updates}):
        if s==f.VAL:
            with r.active(s,True) as log:
                r.val.replay((r.PROFILE,dest,'normal',r.val.FIRST,'grid_2',r.val.gate(2),None))
                log.save(p)
        else:
            r.replay((dest,job))
    assert old==b.get_updates(s)
    hashes={}
    for ext in EXTS:
        actual=sha(str(p)+ext)
        assert actual==sha(str(ref)+ext),(s,seed,ext)
        if not seed and s!=f.VAL:
            assert actual==sha(str(r.OUT/'runs'/ref.name)+ext)
        hashes[ext]=actual
    q={x[2]:x[3] for x in obs if x[1]=='q'}
    assert len(q)==(7199 if s==f.VAL else 15000),len(q)
    assert {x[2] for x in obs if x[1]=='f'}=={k for k,v in q.items() if v=='miss'}
    out=p.with_suffix('.obs.gz')
    with gzip.open(out,'xt',encoding='utf8',compresslevel=1) as h:
        for x in obs:
            h.write(json.dumps(x,separators=(',',':'),allow_nan=False)+'\n')
    result=dict(stream=s,seed=seed,requests=len(q),hits=sum(v!='miss' for v in q.values()),
                observed=f.digest(out),**hashes)
    f.save(p.with_suffix('.verified'),result)
    return result

def run(root,n):
    checks=sched.inputs()
    assert checks['chapter']==f.read(sched.BASE/'locked.json')['chapter']
    root.mkdir()
    for seed in [0,*SEEDS]:
        (root/str(seed)).mkdir()
    f.save(root/'inputs.json',dict(script=f.digest(Path(__file__)),chapter=checks['chapter'],
        protocol=checks['reference_protocol'],python=checks['python'],numpy=checks['numpy'],tasks=TASKS))
    with ProcessPoolExecutor(n) as pool:
        first=pool.submit(worker,(root,f.VAL,0)).result()
        print(first,flush=True)
        assert first['hits']==4089
        rows=[first]
        for z in pool.map(worker,[(root,s,i) for s,i in TASKS]):
            print(z['stream'],z['seed'],z['hits'],flush=True)
            rows.append(z)
    f.table(root/'verified.csv',rows)

if __name__=='__main__':
    run(HERE/sys.argv[1],int(sys.argv[2]))
