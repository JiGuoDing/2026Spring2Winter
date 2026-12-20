"""Calibrate single requests before any high-volume method comparison."""
from pathlib import Path
import json
import math
import random
import re
from statistics import mean,median
import subprocess
import sys
from .runtime import ROOT,RemoteTools,append,read,save,digest
from . import model,isolated,candidate
from .trial_audit import match_logs


def expected(root,mode,key):
    if key=='normal':
        f=root/'normal/candidate'
    elif mode=='full':
        f=root/'full'
    else:
        meta=read(root/f'april{key}.json')
        assert meta['script']==candidate.sha(ROOT/'dual_run/invoice_data.py')
        return meta['sha256'],meta['data']['rows']
    db='db/base_v0.sqlite'
    source=read(f/'oracle.json')['snapshots'][db]
    return source['sha256'],source['results']['sql_inv_2024-'+(key if mode=='full' else '04')]['independent']


def summarize(rows):
    summary={}
    for key in sorted({r['key'] for r in rows}):
        group=[r for r in rows if r['key']==key]
        values=[r for r in group if r['stage']=='measure']
        assert len(values)==20 and len(group)==23
        result=dict(queries=len(values),errors=sum(bool(x['error'])for x in group),sha=group[0]['database'])
        for timer in ['database_ms','service_ms','client_ms']:
            t=sorted(r[timer]for r in values)
            result[timer]=dict(mean=mean(t),median=median(t),p95=t[math.ceil(.95*len(t))-1])
        result['eligible']=not result['errors'] and 5000<=result['database_ms']['median']<=8000
        summary[key]=result
    return summary


def run(root,mode):
    assert __debug__ and re.fullmatch('exp3_policy_[0-9_]+',root.name) and mode in ('pilot','backup','extension','full')
    plan=read(root/'policy_plan.json')
    folder=root/('test-'+mode)
    folder.mkdir(exist_ok=False)
    if mode=='extension':
        from .invoice_extension import check
        rule=read(root/'extension.json')
        assert rule['tested']==check(root) and rule['last']==56 and rule['original']==candidate.sha(root/'policy_plan.json')
        assert rule['driver']==candidate.sha(ROOT/'dual_run/invoice_extension.py')
    driver='invoice_extension.py serve' if mode=='extension' else 'invoice_service.py '+mode
    command=(f'cd {isolated.BASE}/{root.name} && umask 077 && env CUDA_VISIBLE_DEVICES="" OPENBLAS_NUM_THREADS=1 '
        f'TMPDIR="$PWD" nice -n 5 {isolated.BASE}/agent_tools_20261216/env/bin/python -B -u {driver}')
    p=subprocess.Popen([*model.SSH,'-o','ConnectTimeout=20','gpu04',command],stdin=subprocess.PIPE,stdout=subprocess.PIPE)
    api=None
    try:
        address=json.loads(p.stdout.readline())
        api=RemoteTools(folder,isolated=address)
        st=api.status
        assert st['executor']==candidate.sha(ROOT/'dataset/db/executor.py') and st['timeout']==15
        assert st['plan']==candidate.sha(root/'policy_plan.json')
        save(folder/'endpoints.json',dict(probe=dict(path=address[0],status=st)))
        options=list(st['inputs'])
        rng=random.Random(plan['seed'])
        rows=[]
        for i in range(23):
            rng.shuffle(options)
            for key in options:
                sha,truth=expected(root,mode,key)
                assert sha==st['inputs'][key]
                sql=plan['queries'][key if mode=='full' else '04']
                res=api.request('sql',snapshot=key,sql=sql,permission=plan['permission'])
                call=api.calls[-1]
                label='probe' if i==0 else 'warm' if i<3 else 'measure'
                error=res['error'] or res['truncated']
                if not error and (res['rows']!=truth or res['columns']!=['cnt','amt']):
                    error='wrong result'
                item=dict(**call,key=key,stage=label,index=i,database=sha,sql_sha=digest(sql),error=error,rows=res['rows'])
                append(folder/'requests.jsonl',item)
                rows.append(item)
                assert call['database_ms']<=call['service_ms']+.1
                if i in (0,2,10,22):
                    print(label,i,key,call['database_ms'],error,flush=True)
        server=isolated.verify(folder,'probe',api.calls)
        match_logs(api.calls,server,set())
        save(folder/'server.json',server)
        data=summarize(rows)
        save(folder/'summary.json',data)
        print({k:r['database_ms']['median'] for k,r in data.items()})
        if mode=='full':
            assert all(r['eligible']for r in data.values()),'Full profile outside target'
        else:
            tested=read(root/'test-pilot/summary.json')
            stages=['pilot']
            if mode=='extension':
                assert set(data)=={'56'}
                tested.update(read(root/'test-backup/summary.json'))
                stages.append('backup')
            if mode in ('extension','backup'):
                stages.append(mode)
                assert not any(s['eligible']for s in tested.values())
                tested.update(data)
            choices=sorted(int(k)for k,r in tested.items()if k!='normal' and r['eligible'])
            if choices:
                assert not (root/'invoice_lock.json').exists()
                save(root/'invoice_lock.json',dict(selected=choices[0],tested=tested,
                    generator=candidate.sha(ROOT/'dual_run/invoice_data.py'),protocol=st['plan'],
                    **({'extension':candidate.sha(root/'extension.json')} if mode=='extension' else {}),
                    requests={name:candidate.sha(root/f'test-{name}/requests.jsonl')for name in stages}))
                print('VOLUME LOCKED',choices[0])
            else:
                print('NO ELIGIBLE LEVEL')
    finally:
        if api:api.close()
        p.stdin.close()
        p.wait(timeout=60)


if __name__=='__main__':
    run(Path(sys.argv[1]),sys.argv[2])
