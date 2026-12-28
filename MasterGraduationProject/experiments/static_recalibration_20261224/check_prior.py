"""Check that suppressing feedback and replacing its prior by a fixed threshold agree."""
from .calibrate import *
from .evaluate import verify_static
from sim.online_cluster import RiskGateC1
from experiments.feedback_ablation_20261224.run import HERE as PREVIOUS

def cutoff(match):
    gate=RiskGateC1()
    def allow(sim):
        return gate.eval_prior_only_allowed(sim,1000,subject_match=match)
    if allow(.92):return .92
    low,high=.92,1.
    for _ in range(60):
        mid=(low+high)/2
        if allow(mid):high=mid
        else:low=mid
    assert allow(high) and not allow(low)
    return high

def main(root):
    dest=root/'prior'
    dest.mkdir()
    params=(2,cutoff(True),cutoff(None))
    results=[]
    for e in r.ENV:
        p=dest/f'exp1_{e}_off'
        with patch.object(RiskGateC1,'record_feedback',lambda *args:None),r.active(VAL,True) as log:
            row=r.val.replay((r.PROFILE,dest,e,r.val.FIRST,'off',r.val.gate(2),None))
            log.save(p)
        check=run_one((dest,e,params))
        x=dest/f'exp1_{e}_{label(params)}'
        for ext in EXTS:
            with gzip.open(p.with_suffix(ext)) as a,gzip.open(x.with_suffix(ext)) as b:
                assert a.read()==b.read()
        verify_static(r.bundle(VAL),VAL,r.readcsv(x.with_suffix('.csv.gz')),params)
        assert row['safe']==check['safe'] and row['unsafe_reuses']==check['unsafe_reuses']
        results.append(dict(**row,match=params[1],unknown=params[2],identical=True))
    r.table(dest/'verified.csv',results)
    print(results)

if __name__=='__main__':main(HERE/sys.argv[1])
