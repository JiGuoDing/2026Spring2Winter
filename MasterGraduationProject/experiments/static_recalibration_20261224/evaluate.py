"""Run one validation-locked static rule on independent fresh-cache replays."""
from .calibrate import *
from experiments.feedback_ablation_20261224 import run as ablation
from sim.rekey.review import collect
from sim.online_cluster import verify_lightweight_subject_consistency
import numpy as np
from collections import Counter

HIST=ablation.HERE/'batch'

def check_sources(root):
    sel=r.read(root/'selection.json')
    protocol=r.read(root/'protocol.json')
    assert protocol['chapter']==r.digest(CHAPTER)
    assert protocol['script']==r.digest(HERE/'calibrate.py')
    assert all(r.digest(root/k)==v for k,v in sel['inputs'].items())
    assert all(sel[e]['unsafe_reuses']<=BUDGET for e in r.ENV)
    assert all(list(params_of(sel[e]))==sel['params'] for e in r.ENV)
    assert r.fc.manifest(HIST)==(HIST/'SHA256SUMS').read_text(encoding='utf8')
    assert r.read(HIST/'protocol.json')['chapter']==protocol['chapter']
    return sel

def verify_static(bundle,s,trace,params):
    _,same,unknown=params
    data={x['req_id']:x for x in bundle.get_stream(s)}
    counts=Counter()
    for x in trace:
        if x['kind']=='miss':continue
        a=data[x['source']];b=data[x['req_id']]
        if x['kind']=='exact':
            assert a['query_text']==b['query_text'] and a['permission']==b['permission']
            continue
        t=a['query_text'];d=a['domain']
        assert d==b['domain'] and key(t,d)==key(b['query_text'],d)
        match=verify_lightweight_subject_consistency(b,t,d)
        assert match is not False
        sim=float(np.dot(bundle.emb_map[t],bundle.emb_map[b['query_text']]))
        assert sim>=(same if match is True else unknown)
        counts['match' if match is True else 'unknown']+=1
    return counts

def worker(args):
    dest,job,params=args
    s,e,_,_=job
    p=dest/r.stem(job)
    assert not list(dest.glob(p.name+'.*'))
    with static(params):
        r.replay((dest,job))
    meta=r.read(p.with_suffix('.json'))
    fb=meta['simulator']['lightweight_feedback']
    assert fb['unique_feedback_req_count']==fb['skipped_count']==fb['judgable_count']==0
    assert meta['gate']['budget']==params[0] and meta['gate']['subject']
    ref=r.OUT/'runs'/p.name
    assert meta['config']==r.read(ref.with_suffix('.json'))['config']
    with patch.object(collect,'file',return_value=p),patch.object(collect,'D',dest):
        collect.read_one(job,False)
    stats=r.read((dest/'rows'/p.name).with_suffix('.json'))
    c=verify_static(r.bundle(s),s,r.readcsv(p.with_suffix('.csv.gz')),params)
    assert sum(c.values())==stats['semantic']
    check=dict(stream=s,env=e,params=params,semantic_match=c['match'],semantic_unknown=c['unknown'],
        feedback_writes=0,clusters=0,source_check=True)
    r.dump(p.with_suffix('.rule'),check)
    return check

def main(root,n):
    sel=check_sources(root)
    dest=root/'test'
    (dest/'rows').mkdir(parents=True)
    r.dump(dest/'frozen.json',dict(selection=r.digest(root/'selection.json'),params=sel['params'],
        script=r.digest(Path(__file__)),history_manifest=r.digest(HIST/'SHA256SUMS'),started=r.fc.now(),
        note='adapter overrides the legacy risk class in memory; actual rule stored in .rule'))
    with ProcessPoolExecutor(n) as pool:
        checks=[]
        for x in pool.map(worker,[(dest,j,sel['params']) for j in ablation.JOBS]):
            print(x['stream'],x['env'],flush=True)
            checks.append(x)
    r.table(dest/'verified.csv',checks)

if __name__=='__main__':main(HERE/sys.argv[1],int(sys.argv[2]))
