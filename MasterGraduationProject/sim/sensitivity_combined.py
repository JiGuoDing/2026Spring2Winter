"""Post-hoc paired description. Do not filter primary outcomes or resimulate cache state."""
from pathlib import Path
import argparse,csv,gzip
import numpy as np
from .review_combined import (EXP,REPORT,ENV,BUDGETS,TEST_STREAMS,LRU,COMBINED,FULL,FIXED,SHARED,
    SELECTIVE,PRIORITY,COVER,ag,stem,manifest,write_rows,write_json,seal,digest,now)

def read_trace(dest,job):
    with gzip.open(dest/'runs'/(stem(job)+'.csv.gz'),'rt',encoding='utf8') as f:
        raw=csv.reader(f)
        fields=next(raw)
        assert fields[3]=='unsafe' and fields[6]=='fg_ms'
        ids=[]; rows=[]
        for row in raw:
            ids.append(row[0])
            rows.append((float(row[6]),int(row[3]),int(row[1]=='miss')))
    return ids,np.array(rows)

def run(dest,out):
    stats=out/'stats'
    for f in [dest,stats]:
        assert manifest(f)==(f/'SHA256SUMS').read_text(encoding='utf8')
    metrics={(r['env'],r['case'],r['method'],r['stream']):r for r in ag.table(stats/'metrics.csv')}
    results=[]
    for e in ENV:
        for b in BUDGETS:
            for m in [LRU,FULL,FIXED,SHARED,SELECTIVE,PRIORITY,COVER]:
                parts=[]
                for s in TEST_STREAMS:
                    ids,a=read_trace(dest,(s,e,b,COMBINED))
                    ref,r=read_trace(dest,(s,e,b,m))
                    assert ids==ref
                    parts.append(np.column_stack((a,r)))
                for s,part in zip([*TEST_STREAMS,'all'],[*parts,np.vstack(parts)]):
                    a,u,miss,r,v,other=part.T
                    keep=(u==0)&(v==0)
                    both=(miss==1)&(other==1)
                    for mth,t,k in [(m,r,v),(COMBINED,a,u)]:
                        row=metrics[e,b,mth,s]
                        assert abs(t.mean()-float(row['mean_ms']))<1e-6 and k.sum()==int(row['unsafe'])
                    gain=r-a
                    assert np.isclose(gain.sum(),gain[keep].sum()+gain[~keep].sum())
                    results.append(dict(env=e,case=b,reference=m,stream=s,n=len(a),retained=int(keep.sum()),
                        either_unsafe=int((~keep).sum()),new=int((u>v).sum()),avoided=int((v>u).sum()),
                        primary_pct=100*gain.sum()/r.sum(),paired_pct=100*gain[keep].sum()/r[keep].sum(),
                        primary_ms=gain.mean(),paired_ms=gain[keep].mean(),
                        unsafe_subset_contribution_ms=gain[~keep].sum()/len(a),
                        both_miss=int(both.sum()),both_miss_contribution_ms=gain[both].sum()/len(a)))
    d=out/'sensitivity'
    d.mkdir()
    write_rows(d/'paired.csv',results)
    write_json(d/'scope.json',dict(time=now(),source=digest(Path(__file__)),rows=len(results),
        input=digest(dest/'SHA256SUMS'),stats=digest(stats/'SHA256SUMS'),
        scope='Post-hoc paired subset excluding either-side unsafe reuse. Full trajectories unchanged, not counterfactual.'))
    seal(d)

if __name__=='__main__':
    ap=argparse.ArgumentParser()
    ap.add_argument('--batch',type=Path,default=EXP)
    ap.add_argument('--out',type=Path,default=REPORT)
    opt=ap.parse_args()
    assert __debug__
    run(opt.batch,opt.out)
