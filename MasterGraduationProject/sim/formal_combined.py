"""Fresh experiment-two batch. Old results are read-only equivalence witnesses."""
import argparse, gc, gzip, platform, sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from . import combined_gdsf as algo, formal_costs as fc
from .formal_costs import (ROOT, ENV, BUDGETS, TEST_STREAMS, FULL, PRIORITY, SET, now, settings,
                           digest, read, manifest, seal, stem, write_rows, write_json)
from .combined_gdsf import COMBINED, FIXED, SELECTIVE, SHARED, NEW
METHODS=(*fc.METHODS,*NEW)
OLD=ROOT/'sim/results/v5_tool_formal_20261221'
PREVIOUS=OLD.with_name(OLD.name+'_review')
PILOT=ROOT/'sim/pilots/share_age'
RISK=PILOT.with_name('risk_guard')
MILESTONE=ROOT/'design/research/实验二_组合改进GDSF研究基线里程碑_2026-12-21.md'
EXP=ROOT/'sim/results/v5_exp2_combined_20261221_r2'
LRU='unified_lru_v5'
PILOT_MAP={COMBINED:'combined',SELECTIVE:'selective',SHARED:'shared'}

def guard():
    prior=read(OLD/'protocol.json')
    stamp=fc.guard()
    assert all(prior[k]==v for k,v in stamp.items())
    assert prior['validation']==SET and prior['settings']['seed']==42
    stamps={}
    for p in [OLD,PREVIOUS,PILOT/'v1',PILOT/'review',RISK/'v1',RISK/'review']:
        assert manifest(p)==(p/'SHA256SUMS').read_text(encoding='utf8')
        stamps[p.relative_to(ROOT).as_posix()]=digest(p/'SHA256SUMS')
    assert digest(OLD/'SHA256SUMS')==read(PREVIOUS/'delivery.json')['batch']
    paths=[MILESTONE,Path(__file__),Path(algo.__file__),RISK/'sources.csv',
           *PILOT.glob('*.py'),*RISK.glob('*.py'),PILOT/'README.md',RISK/'README.md',
           *sorted((ROOT/'thesis').rglob('*.md'))]
    return dict(legacy=stamp,manifests=stamps,files={p.relative_to(ROOT).as_posix():digest(p) for p in paths})

def jobs():
    return [(s,e,b,m) for s in TEST_STREAMS for b in BUDGETS for e in ENV for m in (*NEW,*fc.METHODS)]

def repeats():
    return [(TEST_STREAMS[0],e,'main',m) for e in ENV for m in (COMBINED,FIXED)]

def reference(job):
    s,e,b,m=job
    if m not in NEW:
        return OLD/'runs'/stem(job)
    if b=='main' and m in PILOT_MAP:
        return PILOT/'v1/primary'/stem((s,e,b,PILOT_MAP[m]))

def identical(path,ref):
    exts=['.csv.gz','.tools.gz']
    if ref.with_suffix('.evictions.gz').exists():
        exts.append('.evictions.gz')
    for ext in exts:
        with gzip.open(path.with_suffix(ext)) as x,gzip.open(ref.with_suffix(ext)) as y:
            assert x.read()==y.read(),(path,ref,ext)
    assert read(path.with_suffix('.json'))['row'] | {'method':'same'} == read(ref.with_suffix('.json'))['row'] | {'method':'same'}

def run(args):
    dest,job=args
    s,e,b,m=job
    with algo.bind(m):
        v=fc.run((dest,job))
    path=dest/stem(job)
    meta=read(path.with_suffix('.json'))
    assert meta['gate']==SET['shared']
    sim=meta['simulator']
    if m in NEW:
        a=sim['gdsf_checks']
        assert sim['policy']==m and a['notifications']==200
        assert a['fixed_partition']==(m==FIXED)
        assert a['shared_enabled']==(m!=SELECTIVE)
        assert a['selective_enabled']==(m in (COMBINED,SELECTIVE))
        assert (a['age_evicted']>0)==a['selective_enabled']
        assert a.get('temporary_promotions',0)==a.get('restored',0)+a['age_evicted']
        if a['shared_enabled']:
            assert abs(a['end_apportioned_rag_bytes']-sim['final_pool_bytes']['rag'])<1e-6
    ref=reference(job)
    if ref:
        identical(path,ref)
    gc.collect()
    return v

def main(dest,workers):
    lock=guard()
    assert len(set(jobs()))==len(jobs())==216 and len(METHODS)==12
    dest.mkdir(exist_ok=False)
    write_json(dest/'protocol.json',dict(lock=lock,start=now(),settings=settings(),validation=SET,
        seed=42,workers=workers,python=sys.version,numpy=fc.np.__version__,platform=platform.platform(),
        jobs=jobs(),repeats=repeats(),methods=METHODS,capacity=BUDGETS,primary=COMBINED,
        confidence=dict(seed=42,lengths=[500,50,1500],draws=10000),
        contrasts=['combined vs all controls','pooled share vs fixed share','add either change to avoided',
                   'historic & prior relative to main','heavy vs normal'],
        risk='Report all differences. Previous strict pilot limits were unmet. No retuning or noninferiority claim.'))
    print('lock',now(),dest,flush=True)
    for group,tasklist in [('runs',jobs()),('repeat',repeats())]:
        folder=dest/group
        folder.mkdir()
        result=[]
        with ProcessPoolExecutor(workers) as pool:
            for i,row in enumerate(pool.map(run,[(folder,j) for j in tasklist]),1):
                result.append(row)
                if i<=4 or i%12==0 or i==len(tasklist):
                    print(now(),group,i,len(tasklist),row['stream'],row['case'],row['env'],row['method'],flush=True)
        write_rows(dest/('summary.csv' if group=='runs' else 'repeat.csv'),result)
    for j in repeats():
        identical(dest/'repeat'/stem(j),dest/'runs'/stem(j))
    assert guard()==lock
    write_json(dest/'done.json',dict(time=now(),runs=len(jobs()),repeats=len(repeats()),
            historical=144,pilot=18,protected=True))
    seal(dest)
    print('SEALED',now(),flush=True)

if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--workers',type=int,default=4,choices=range(1,6))
    parser.add_argument('--name',default=EXP.name)
    opt=parser.parse_args()
    assert __debug__ and opt.name.replace('_','').isalnum()
    main(EXP.with_name(opt.name),opt.workers)
