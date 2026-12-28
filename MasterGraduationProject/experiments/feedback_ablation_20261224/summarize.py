"""Aggregate audited per-request traces and compute paired block bootstrap intervals."""
import sys
from pathlib import Path
import numpy as np
from sim.rekey.review import pairs
from sim.rekey.base import read, table, digest, dump, fc, stem, readcsv
from .run import HERE, JOBS, CHAPTER, LOCK

def main():
    assert __debug__ and sys.argv[1].isidentifier()
    dest=HERE/sys.argv[1]
    protocol=read(dest/'protocol.json')
    verified=read(dest/'verified.json')
    assert [tuple(x['job']) for x in verified]==JOBS
    assert protocol['reference_protocol']==LOCK and digest(CHAPTER)==protocol['chapter']
    assert protocol['script']==digest(HERE/'run.py')
    assert all(v['reference_traces_identical'] and v['arms']['off']['recorded']==0
               and v['arms']['off']['flips']==0 for v in verified)
    metrics, comparisons, intervals, transitions=[],[],[],[]
    for label,streams in [('original',pairs.TEST_STREAMS),('independent',pairs.NEW)]:
        for e in ('normal','heavy'):
            keys=[(e,'gate',a) for a in ('on','off')]
            rows={k:[] for k in keys}
            arrays={k:[] for k in keys}
            totals=np.zeros((3,3),dtype=int)
            for s in streams:
                ids=None
                trans=[]
                for k in keys:
                    p=dest/k[2]/'rows'/stem((s,e,'gate','adaptive'))
                    a=np.load(p.with_suffix('.npy'))
                    row=read(p.with_suffix('.json'))
                    ids0=[r['req_id'] for r in readcsv(p.parent.parent/(p.name+'.csv.gz'))]
                    assert ids is None or ids0==ids
                    ids=ids0
                    assert len(ids)==len(set(ids))==15000 and a.shape==(15000,6)
                    assert row['n']==15000 and row['stream']==s and row['env']==e
                    row['history_writes']=row['feedback_judgable_count'] if k[2]=='on' else 0
                    rows[k].append(row)
                    arrays[k].append(a)
                    metrics.append(pairs.metric(s,k,[row],a))
                    # 0=miss, 1=safe, 2=unsafe
                    trans.append((1-a[:,0]+a[:,1]).astype(int))
                np.add.at(totals,(trans[1],trans[0]),1)
                comparisons.append(pairs.pair(s,'feedback',*keys,*(arrays[k][-1] for k in keys)))
            data={k:np.concatenate(arrays[k]) for k in keys}
            for k in keys:
                m=pairs.metric(label,k,rows[k],data[k])
                assert m['safe']+m['unsafe_reuses']+m['resp']==45000
                metrics.append(m)
            change=pairs.pair(label,'feedback',*keys,*data.values())
            b=change.copy()
            pairs.bootstrap(keys,data,[('feedback',*keys)],[b])
            assert change['safe_change']==totals[:,1].sum()-totals[1].sum()
            assert change['bad_change']==totals[:,2].sum()-totals[2].sum()
            assert change['resp_change']==totals[:,0].sum()-totals[0].sum()
            comparisons.append(change)
            for size in protocol['bootstrap']['blocks']:
                row=dict(sample=label,env=e,block=size)
                for q in ['delta_ms','safe100','risk100','saved_pct','sql_per_req','rag_per_req']:
                    for end in ['lo','hi']:
                        row[q+'_'+end]=b[f'{q}_{size}_{end}']
                intervals.append(row)
            cats=['miss','safe','unsafe']
            for i,x in enumerate(cats):
                for j,y in enumerate(cats):
                    transitions.append(dict(sample=label,env=e,off=x,on=y,count=int(totals[i,j])))
            print(label,e,change,intervals[-len(protocol['bootstrap']['blocks'])],totals,flush=True)
    for name,items in [('metrics',metrics),('paired',comparisons),('intervals',intervals),('transitions',transitions)]:
        table(dest/(name+'.csv'),items)
    dump(dest/'analysis.json',dict(summary_script=digest(Path(__file__)),time=fc.now(),
                                  convention='on minus off, savings relative to off, safe100 and risk100 per 100 requests'))
    fc.seal(dest)

if __name__=='__main__':
    main()
