"""Materialize pinned expanded snapshots and offline evidence in a new run directory."""
from pathlib import Path
from zipfile import ZipFile
import argparse
import json
from .runtime import ROOT, EXP, read, save, digest
from .candidate import sha

DATASET='exp3_sql_20261220_101928'
BATCH='exp3_policy_20261220_113144'
ARCHIVES={
    DATASET+'/evidence.zip':'ad514e6dad98c238e6c692af9193effa59916a8306588e0ae01517c3eae32054',
    'exp3_answer_20261220_1346/receipts.zip':'2283712fa8d95b0ebd86890859cd415f6b3962b7354799cc6d6116342752081c'}
MANIFESTS={'normal':'c463cde29d335f2c9425d2939fa2504073d81441949f1430da8f623c06f73811',
           'heavy':'50f4da4db0137ad26367ad51ca8b88377c436ef1151fe7a6fea7c411871dbf19'}


def files(mode):
    sql,answers=(ROOT/'docs/operations'/name for name in ARCHIVES)
    for path,h in zip((sql,answers),ARCHIVES.values()):
        if sha(path)!=h:
            raise ValueError('Changed archive '+path.name)
    prefix='final/'+mode+'/'
    with ZipFile(answers) as z, ZipFile(sql) as s:
        for name in z.namelist():
            if name.startswith(prefix+'candidate/') or name==prefix+'policy_profile.json':
                yield name[len(prefix):],z.read(name)
        truth=json.loads(z.read('final/independent_check.json'))[mode]
        yield 'verification/currency.json',json.dumps(truth,sort_keys=True).encode()
        yield 'audit.json',s.read('source/audit.json')
        if mode=='normal':
            for name in s.namelist():
                if name.startswith('verification/') and name.endswith('.json'):
                    yield name,s.read(name)


def prepare(parent,purpose='check'):
    if not __debug__ or purpose not in ('check','measurement'):
        raise ValueError('Explicit run type and assertions required')
    folder=parent/BATCH
    folder.mkdir(parents=True,exist_ok=False)
    for mode in (['normal','heavy'] if purpose=='check' else ['normal']):
        root=folder/mode
        for name,data in files(mode):
            p=root/name
            assert p.resolve().is_relative_to(root.resolve())
            p.parent.mkdir(parents=True,exist_ok=True)
            with p.open('xb') as f:
                f.write(data)
        spec=identity(root,purpose)
        save(root/'release.json',spec)
        print(mode,digest(spec),flush=True)


def identity(root,purpose):
    from . import experiment3 as trial
    from .policy_run import PolicyAudit
    mode=root.name
    target=DATASET if mode=='normal' else BATCH
    if mode not in MANIFESTS or (mode=='heavy' and purpose!='check'):
        raise ValueError('Heavy is a diagnostic only')
    if trial.verify_data(root)!=MANIFESTS[mode]:
        raise ValueError('Changed dataset')
    profile=read(root/'policy_profile.json')
    assert profile==dict(dataset=target,profile=mode,service_sha=sha(EXP/'gpu04_service.py'),
                         timeout=5 if mode=='normal' else 15)
    audit=PolicyAudit(root)
    assert set(audit.events)==({'E16'} if mode=='heavy' else {f'E{i:02}' for i in range(1,19)})
    assert len(read(EXP/'MANIFEST.json')['files'])==35
    for k,v in read(EXP/'MANIFEST.json')['files'].items():
        assert sha(EXP/k).upper()==v['sha256']
    snapshots=read(root/'candidate/db_manifest.json')['snapshots']
    currency=read(root/'verification/currency.json')
    assert sha(root/'verification/currency.json')=={
        'normal':'b2697ebac9ea98601a691d03fd1fa487eda89421aef2af65dcfddc4739cb18bc',
        'heavy':'b49270b6f4ddc466e54ca262f930493b448cfcd4460da2c3e1f8d9320719a652'}[mode]
    assert currency['file']==snapshots['db/events/E16.sqlite']['sha256']
    assert len(snapshots)==(9 if mode=='normal' else 2)
    assert read(root/'candidate/MANIFEST.json')['dataset_id']==target
    return dict(version=1,mode=mode,purpose=purpose,profile=profile,manifest=MANIFESTS[mode],
                snapshots={k:v['sha256'] for k,v in snapshots.items()},
                archives=ARCHIVES,currency=digest(currency),audit=sha(root/'audit.json'))


def verify(root,formal=None):
    spec=read(root/'release.json')
    if formal is not None and spec['purpose']!=('measurement' if formal else 'check'):
        raise ValueError('No cross-use of measurement and integration directories')
    if spec!=identity(root,spec['purpose']):
        raise ValueError('Release drift')
    return spec


if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('parent',type=Path)
    p.add_argument('--purpose',choices=['check','measurement'],default='check')
    args=p.parse_args()
    prepare(args.parent.resolve(),args.purpose)
