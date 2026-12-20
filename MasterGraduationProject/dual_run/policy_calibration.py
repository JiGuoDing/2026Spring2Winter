"""Recompute the volume choice and all latency distributions from individual calls."""
from pathlib import Path
import random
import sys
from .runtime import read,digest
from .trial_audit import match_logs
from .policy_receipts import lines
from .invoice_pilot import summarize,expected
from . import candidate
from .invoice_extension import check


def audit(root,seen,*,full=True):
    plan=read(root/'policy_plan.json')
    lock=read(root/'invoice_lock.json')
    assert lock['protocol']==candidate.sha(root/'policy_plan.json')
    assert plan['eligible_median_ms']==[5000,8000] and (plan['probes'],plan['warm'],plan['n'])==(1,2,20)
    results={}
    aggregate=[]
    samples=[]
    modes=['pilot']
    if (root/'test-backup').exists():
        modes.append('backup')
    if (root/'test-extension').exists():
        modes.append('extension')
        assert read(root/'extension.json')['tested']==check(root)
        assert lock['extension']==candidate.sha(root/'extension.json')
    if full:
        modes.append('full')
    for mode in modes:
        p=root/('test-'+mode)
        data=lines(p/'requests.jsonl')
        calls=lines(p/'gpu04_calls.jsonl')
        assert calls[0]['tool']=='health' and len(calls)==len(data)+1
        match_logs(calls,read(p/'server.json'),seen)
        keys=([str(k)for k in plan['tiers']]+['normal'] if mode=='pilot' else
              [str(plan['backup'])] if mode=='backup' else ['56'] if mode=='extension' else sorted(plan['queries']))
        if mode=='backup':
            assert not any(v['eligible']for v in results.values())
        ordered=[]
        rng=random.Random(plan['seed'])
        for i in range(23):
            rng.shuffle(keys)
            ordered.extend((i,k)for k in keys)
        for (i,k),r,c in zip(ordered,data,calls[1:],strict=True):
            assert (i,k)==(r['index'],r['key'])
            assert r['stage']==('probe' if i==0 else 'warm' if i<=2 else 'measure')
            assert c['tool']=='sql' and all(r[key]==v for key,v in c.items())
            sha,truth=expected(root,mode,k)
            assert sha==r['database'] and digest(plan['queries'][k if mode=='full' else '04'])==r['sql_sha']
            assert r['error'] or r['rows']==truth
            assert 0<=r['database_ms']<=r['service_ms']+.1
            samples.append(dict(mode=mode,**r))
        values=summarize(data)
        assert values==read(p/'summary.json')
        for k,v in values.items():
            aggregate.append(dict(mode=mode,key=k,n=v['queries'],errors=v['errors'],eligible=v['eligible'],
                **{timer+'_'+stat:n for timer in ('database_ms','service_ms','client_ms') for stat,n in v[timer].items()}))
        if mode!='full':
            assert lock['requests'][mode]==candidate.sha(p/'requests.jsonl')
            results.update(values)
    assert results==lock['tested'] and lock['selected']==min(int(k)for k,r in results.items()if k!='normal' and r['eligible'])
    return aggregate,samples


if __name__=='__main__':
    assert __debug__
    audit(Path(sys.argv[1]),set(),full='--pilot' not in sys.argv)
    print('volume selection verified')
