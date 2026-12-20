"""Verify restoration, original live services, scripts and old/new immutable SQL images."""
from pathlib import Path
import json
import re
import subprocess
import sys
from .runtime import ROOT,RemoteTools,save,read
from . import model,candidate,isolated,policy_history


REMOTE=r"""
from pathlib import Path
import shutil,hashlib,json,sys
p=Path.cwd()
def digest(q):
    with q.open('rb')as f:
        return hashlib.file_digest(f,'sha256').hexdigest()
plan=json.loads((p/'policy_plan.json').read_bytes())
results={}
for folder in [p.parent/plan['parent']['batch'],p]:
    d=folder/'full'
    records=json.loads((d/'db_manifest.json').read_bytes())['snapshots']
    hashes={k:digest(d/k)for k in records}
    assert all(hashes[k]==v['sha256'] and v['bytes']==(d/k).stat().st_size for k,v in records.items())
    results[folder.name]=dict(hashes=hashes,manifest=digest(d/'db_manifest.json'),oracle=digest(d/'oracle.json'))
print(json.dumps(dict(sql=results,files={f.name:digest(f)for f in p.glob('*.py')},
    storage={f.relative_to(p).as_posix():f.stat().st_size for f in p.rglob('*.sqlite')},
    free=shutil.disk_usage(p).free)))
"""


def storage(root):
    cmd='cd '+isolated.BASE+'/'+root.name+' && nice -n 8 '+isolated.BASE+'/agent_tools_20261216/env/bin/python -B -'
    res=json.loads(subprocess.check_output([*model.SSH,'-o','ConnectTimeout=15','gpu04',cmd],input=REMOTE.encode(),timeout=560))
    for name,h in res['files'].items():
        path=ROOT/('dual_run' if name.startswith('invoice_')else 'dataset/darp_eval/exp3_multiscene')/name
        assert candidate.sha(path)==h
    for d in ['normal','heavy']:
        folder=root/d/'candidate'
        h=res['sql'][read(root/d/'policy_profile.json')['dataset']]
        assert candidate.sha(folder/'db_manifest.json')==h['manifest']
        assert candidate.sha(folder/'oracle.json')==h['oracle']
    assert not (root/'storage.json').exists()
    save(root/'storage.json',res)
    print('verified immutable databases',sum(len(x['hashes'])for x in res['sql'].values()))


def services(root):
    status=[]
    base=ROOT/'docs/operations'/read(root/'baseline.json')['batch']
    for scale in [False,True]:
        api=RemoteTools(root/'after',scale=scale)
        try:
            schema=api.request('schema',tables=['fact_sales_daily','fact_deliveries','fact_invoices'])
            assert 'fact_sales_daily'in schema['key_table_columns']
            for k in ['sql_sales','sql_region_rank','sql_inv_2024-04']:
                q=read(base/'baseline/queries.json')[k]
                x=api.request('sql',snapshot='db/base_v0.sqlite',sql=q['sql'],permission=q['permission'])
                assert not x['error'] and x['rows']==q['rows']
            status.append(dict(scale=scale,status=api.status,health_and_sql=api.calls))
        finally:
            api.close()
    assert not model.profile(root).exists()
    paths=[read(root/p/'endpoints.json')['scale']['path'] for p in ['normal','heavy']]
    paths.extend(read(f)['probe']['path'] for f in root.glob('test-*/endpoints.json'))
    assert all(re.fullmatch('/data1/jgd/workplace/check_[a-z0-9_]+',p)for p in paths)
    cmd=' && '.join(f'test ! -e {p}/service.auth'for p in paths)
    subprocess.run([*model.SSH,'-n','-o','ConnectTimeout=15','gpu04',cmd],timeout=40,check=True)
    stats=subprocess.check_output([*model.SSH,'-n','gpu02',
        'nvidia-smi --query-gpu=index,memory.used,utilization.gpu,temperature.gpu --format=csv'],timeout=35,text=True)
    policy_history.verify(root)
    assert not (root/'postcheck.json').exists()
    save(root/'postcheck.json',dict(original=status,ephemeral_authorizations_released=len(paths),
        model_profile='released',after_gpu=stats))
    print('live backends',len(status),'closed tools',len(paths),stats)


if __name__=='__main__':
    root=Path(sys.argv[1])
    assert __debug__ and re.fullmatch(r'exp3_policy_[0-9_]+',root.name)
    if sys.argv[2]=='storage':
        storage(root)
    else:
        assert sys.argv[2]=='services'
        services(root)
