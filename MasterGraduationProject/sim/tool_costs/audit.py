"""Recheck the calibration, manifest and validation artifacts. No replay, SSH or writes."""
from collections import Counter
import csv
import gzip
import sys
import statistics as stats
from pathlib import Path

from .profile import verify,read,digest
from .freeze import review,scenarios,include_supplement,lines,workload,coverage
from .validate import (HERE,VAL,FIRST,SECOND,BASE,GRID,POLICIES,PRIORITY,
                       previous_batches,audit,score,choose,REFERENCES)


def verify_costs(path):
    verify(path)
    spec=read(path/'protocol.json')
    p=read(path/'profile.json')
    jobs={j['key']:j for j in spec['sql']}
    logs,pools=[],{}
    for env in scenarios(path):
        raw,pools[env],_,probes=review(path,env,spec)
        assert p['probes'][env]=={str(k):v for k,v in probes.items()}
        logs.extend(raw)
    rag=path/'rag'
    if (path/'rag_retry').exists():
        logs.extend(x for f in rag.rglob('gpu04*calls.jsonl') for x in lines(f))
        rag=path/'rag_retry'
    extra,_=include_supplement(path,spec,pools)
    logs.extend(extra)
    server=read(path/'server.json')+read(path/'window/server.json')+read(path/'supplement/server.json')
    assert p['heavy_source']=='window'
    key=lambda x:(x['id'],x['tool'],x['service_ms'])
    assert len(logs)==len(server)==len({x['id'] for x in logs})==p['verified_receipts']
    assert Counter(map(key,logs))==Counter(map(key,server))
    assert p['coverage']==coverage(spec,{x['key']:x for x in lines(rag/'receipts.jsonl') if x['round']==1})
    assert p['validation_coverage']==workload(p['sql'],p['rag'])
    assert pools['rag']=={k:item['samples'] for k,item in p['rag'].items()}
    for env,sql in p['sql'].items():
        assert sql.keys()==jobs.keys()
        for k,item in sql.items():
            tier=p['heavy_source'] if env=='heavy' and jobs[k]['invoice'] else 'normal'
            assert item['source'].split('_')[0]==tier
            assert item['difficulty']==jobs[k]['difficulty']
            assert all(jobs[j]['difficulty']==item['difficulty'] for j in item['templates'])
            if k in pools[tier]:
                assert item['templates']==[k] and item['source']==tier
            else:
                assert '_fallback_' in item['source']
            assert item['samples']==[t for j in item['templates'] for t in pools[tier][j]]
        for diff in ('all','join','nested_agg'):
            data=[v['samples'] for v in sql.values() if diff=='all' or v['difficulty']==diff]
            mean=stats.fmean(stats.fmean(x) for x in data)
            assert mean==p['prices'][env]['sql_mean'][diff]
            median=p['prices'][env]['sql_p50'][diff]
            for side in (-1,1):
                assert sum(sum(side*(x-median)>0 for x in pool)/len(pool) for pool in data)<=len(data)/2+1e-8
    return p


def check(profile,out):
    p=verify_costs(profile)
    expected=''.join(f'{digest(f)}  {f.relative_to(out).as_posix()}\n'
                     for f in sorted(out.rglob('*')) if f.is_file() and f!=out/'SHA256SUMS')
    assert expected==(out/'SHA256SUMS').read_text(encoding='utf8')
    settings=read(out/'settings.json')
    result=read(out/'acceptance.json')
    assert result['code']=={f.name:digest(f) for f in HERE.glob('*.py')}
    assert result['protected']==previous_batches()
    assert settings['profile']==digest(profile/'SHA256SUMS') and settings['validation']==VAL
    assert settings['formal_runs']==result['formal']==0 and result['status']=='PASS'
    with (out/'validation.csv').open(encoding='utf-8',newline='') as f:
        rows=list(csv.DictReader(f))
    models={FIRST:{BASE,'fixed60','fixed120'}|{f'grid_{b}' for b in GRID},SECOND:set(POLICIES)|{PRIORITY}}
    expected={(env,section,k) for env in ('normal','heavy') for section in models for k in models[section]}
    assert len(rows)==len(expected)==46
    decoded=[]
    for raw in rows:
        env,section,name=(raw[x] for x in ('environment','section','strategy'))
        expected.remove((env,section,name))
        stem=f'{section}_{env}_{name}'
        meta=read(out/(stem+'.json'))
        row=meta['row']
        assert {k:str(v) if v is not None else '' for k,v in row.items()}==raw
        with gzip.open(out/(stem+'.csv.gz'),'rt',encoding='utf8') as f:
            trace=[(z['req_id'],z['kind'],z['source'],int(z['unsafe']),int(z['stale']),
                    int(z['accurate']),float(z['fg_ms'])) for z in csv.DictReader(f)]
        assert score(trace,settings['profile_slo'][env]).items()<=row.items()
        if section==SECOND:
            assert meta['simulator']['peak_total_bytes']<=settings['budget']['budget_bytes']
            assert meta['policy']==settings['shared']
        decoded.append(row)
    assert not expected
    for env in ('normal','heavy'):
        group=[r for r in decoded if r['environment']==env and r['section']==FIRST]
        assert settings['selected'][env]=={k:choose(group,v) for k,v in REFERENCES.items()}
    for f in (out/'repeat').glob('*.gz'):
        assert gzip.decompress(f.read_bytes())==gzip.decompress((out/f.name).read_bytes())
    assert len(list((out/'repeat').glob('*.gz')))==2*result['repeat_pairs']==8
    check=audit(profile,out,decoded)
    assert check.items()<=result.items()
    print('PASS',p['verified_receipts'],'remote receipts',check)


if __name__=='__main__':
    check(Path(sys.argv[1]),Path(sys.argv[2]))
