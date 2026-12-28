"""Validation-only calibration of fixed, subject-conditional raw cosine cutoffs."""
import sys, inspect, gzip, json
from pathlib import Path
from functools import lru_cache
from concurrent.futures import ProcessPoolExecutor
from unittest.mock import patch
from contextlib import contextmanager
from experiments.feedback_ablation_20261224.run import r, inputs, CHAPTER
from sim.rekey import runtime as rt
from sim.online_cluster import extract_online_query_slots

HERE=Path(__file__).resolve().parent
VAL=r.val.VAL
GRID=list(r.val.GRID)
UNKNOWN=[.92,.93,.94,.95,.96,.97,.98,1.0]
BUDGET=66
EXTS=['.csv.gz','.tools.gz','.events.gz']

@lru_cache(None)
def key(text,d):
    return extract_online_query_slots(text,d).hard_param_key()

class Static(r.entry.RiskGateC1):
    def __init__(self,**kwargs):
        assert kwargs['sim_threshold']==.88
    def assign_cluster(self,*args,**kwargs):
        # No cluster state. The lazy invalidator does not schedule cluster repairs.
        return 'unused'
    def record_feedback(self,*args,**kwargs):
        raise AssertionError('feedback forbidden')
    def eval_prior_only_allowed(self,*args,**kwargs):
        raise AssertionError('prior scoring forbidden')
    def allow_semantic_reuse(self,req,online_cid,sim,sys_epoch,delta_t_gain_ms,
            candidate_query_text=None,candidate_domain=None,subject_match=None):
        assert subject_match is None or type(subject_match)==bool
        if subject_match is False or sim<(self.match if subject_match is True else self.unknown):
            return False,0.
        return key(req['query_text'],req['domain'])==key(candidate_query_text,candidate_domain),0.

@lru_cache(None)
def compiled():
    fn=r.entry.run_simulation
    src=inspect.getsource(fn)
    # Preserve all timing, exact matching, candidate selection, and original result-key adaptation.
    start=src.index('                if cfg.c1_mode == "lightweight_feedback_v5":')
    stop=src.index('                if allowed:\n',start)
    src=src[:start]+src[stop:]
    start=src.index('                    if cfg.c1_mode == "lightweight_feedback_v5":')
    stop=src.index('                else:\n                    fg_ms += cost.resp_sem_fallback_ms',start)
    src=src[:start]+src[stop:]
    start=src.index('    if cfg.c1_mode == "lightweight_feedback_v5":\n        assert (feedback_judgable_count')
    stop=src.index('    return {',start)
    src=src[:start]+'''    assert not feedback_seen_req_ids and not sem_hit_req_ids
    assert not feedback_judgable_count and not feedback_skipped_count
'''+src[stop:]
    assert src.count('req_fb_payload =')==1
    with patch.object(rt.inspect,'getsource',return_value=src):
        return rt.specialized(fn,True)[0]

@contextmanager
def static(params):
    b,m,u=params
    assert 0<b<=8 and .92<=m<=u<=1
    class Rule(Static):
        match=m
        unknown=u
    with patch.object(rt,'RUN',compiled()),patch.object(r.entry,'RiskGateC1',Rule),patch.dict(
            r.fc.GATES,{'adaptive':r.val.gate(b)}):
        yield

def label(params):
    return 'static_'+'_'.join(str(round(v*10000)) for v in params)

def run_one(work):
    dest,e,params=work
    name=label(params) if params else 'control'
    p=dest/f'exp1_{e}_{name}'
    assert not list(dest.glob(p.name+'.*'))
    def play(b):
        with r.active(VAL,True) as ledger:
            row=r.val.replay((r.PROFILE,dest,e,r.val.FIRST,name,r.val.gate(b),None))
            ledger.save(p)
        r.verify(p,VAL,e)
        return row
    if params:
        with static(params):row=play(params[0])
    else:
        row=play(2)
        for ext in EXTS:
            with gzip.open(p.with_suffix(ext)) as a,gzip.open(r.V/f'exp1_{e}_grid_2{ext}') as b:
                assert a.read()==b.read(),ext
        assert row['unsafe_reuses']==BUDGET
    assert row['n']==7199
    return dict(match=params[1] if params else None,unknown=params[2] if params else None,
                feasible=int(row['unsafe_reuses']<=BUDGET),**row)

def params_of(row):return (row['budget'],row['match'],row['unknown'])
def rank(x):
    return (-x['safe'],x['unsafe_reuses'],x['budget'],-x['unknown'],-x['match'])

def refine(best):
    b,m,u=params_of(best)
    j=GRID.index(b)
    low=GRID[max(0,j-1)]
    high=GRID[min(len(GRID)-1,j+1)]
    budgets=[(b+low)/2,b,(b+high)/2]
    cuts=[round(u+offset,4) for offset in (-.005,0,.005)]
    return sorted({(k,a,t) for k in budgets for t in cuts for a in [.92,.93,.94] if a<=t<=1})

def main(root,n):
    check=inputs()
    root.mkdir()
    dest=root/'validation'
    dest.mkdir()
    coarse=[(b,.92,u) for b in GRID for u in UNKNOWN]
    r.dump(root/'protocol.json',dict(chapter=check['chapter'],source=check['reference_protocol'],
        script=r.digest(Path(__file__)),started=r.fc.now(),python=check['python'],numpy=check['numpy'],
        calibration_stream=VAL,cut=r.val.CUT,validation_cap=BUDGET,coarse=coarse,
        refinement=inspect.getsource(refine),tie_break=inspect.getsource(rank),
        selection='Maximize normal validation safe among candidates with both costs <=66 unsafe. Check heavy in normal rank order. One frozen rule for all streams.',
        test='Each stream and cost separately against v6 adaptive. No tuning on test. Original no-write ablation as secondary reference.'))
    with ProcessPoolExecutor(n) as pool:
        controls=list(pool.map(run_one,[(dest,e,None) for e in r.ENV]))
        r.table(root/'controls.csv',controls)
        print('controls',[(x['safe'],x['unsafe_reuses']) for x in controls],flush=True)
        trials=[]
        def screen(group,phase):
            for x in pool.map(run_one,[(dest,'normal',params) for params in group]):
                trials.append(dict(phase=phase,**x))
                if len(trials)%10==0:print('normal',len(trials),flush=True)
        screen(coarse,'coarse')
        best=min((x for x in trials if x['feasible']),key=rank)
        r.table(root/'coarse.csv',trials)
        extra=[x for x in refine(best) if x not in coarse]
        r.dump(root/'refinement.json',dict(around=best,extra=extra))
        print('refinement',params_of(best),len(extra),flush=True)
        screen(extra,'refine')
        r.table(root/'normal.csv',trials)
        feasible=sorted([x for x in trials if x['feasible']],key=rank)
        heavy=[]
        for candidate in feasible:
            h=pool.submit(run_one,(dest,'heavy',params_of(candidate))).result()
            heavy.append(h)
            if h['feasible']:break
        assert heavy[-1]['feasible']
        r.table(root/'heavy.csv',heavy)
    assert r.digest(CHAPTER)==check['chapter']
    selection=dict(params=params_of(candidate),normal=candidate,heavy=h,controls=controls,
        validation_count=len(trials),normal_feasible=len(feasible),heavy_checks=len(heavy),locked=r.fc.now(),
        inputs={p.name:r.digest(p) for p in root.iterdir() if p.is_file()})
    r.dump(root/'selection.json',selection)
    print('locked',selection['params'],candidate['safe'],h['safe'],flush=True)

if __name__=='__main__':main(HERE/sys.argv[1],int(sys.argv[2]))
