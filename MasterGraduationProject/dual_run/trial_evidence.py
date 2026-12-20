"""Allowlist and verify the files exported for offline reconstruction."""
import argparse
import hashlib
from pathlib import Path
import re
import zipfile
from . import experiment3 as trial
from .runtime import ROOT, read, digest
from .trial_audit import read_phase

SECRET=re.compile(rb'Bearer [A-Za-z0-9_.-]{16,}|"(?:authorization|api_key|reasoning|reasoning_content|password)"\s*:',re.I)


def evidence(root,archive,formal=False,diagnostic=False,*,overview_only=False):
    files={}
    seen=set()
    phases=[('controlled','scale'),('autonomous','scale')]
    integrated=(root/'release.json').exists()
    if integrated:
        trial.release.verify(root,formal)
        for name in ('release.json','policy_profile.json','audit.json'):
            files[name]=root/name
    if (root/'candidate/db_manifest.json').is_file():
        if not formal:
            phases.append(('targeted','scale'))
            if integrated:
                phases.insert(0,('controlled','light'))
        for p in (root/'candidate').rglob('*'):
            if p.is_file() and p.suffix in ('.json','.jsonl'):
                files[p.relative_to(root).as_posix()]=p
        for p in (root/'verification').glob('*.json'):
            files[p.relative_to(root).as_posix()]=p
    elif not formal:
        phases.insert(0,('controlled','light'))
    if integrated and root.name=='heavy':
        phases=[('autonomous','scale')]
    elif not diagnostic:
        phases.append(('short','scale'))
        files['precalibration/lock.json']=root/'precalibration/lock.json'
        files['precalibration/gpu04_scale_calls.jsonl']=root/'precalibration/gpu04_scale_calls.jsonl'
    if overview_only:
        if not integrated or formal or diagnostic or root.name!='normal':
            raise ValueError('Not an overview-only check')
        phases=[('autonomous','scale'),('short','scale')]
    for phase,backend in phases:
        folder=trial.folder_for(root,phase,backend,formal)
        lock,_,rows=read_phase(root,phase,backend,formal,seen,
                               schedule=trial.overview_schedule if overview_only else trial.schedule)
        if overview_only:
            assert lock['diagnostic']=='operating_overview'
        if not diagnostic and trial.source_hashes(phase)!=lock['program']:
            raise ValueError('Archive with the exact runner revision')
        for name in ['complete.json','lock.json','rubric.json','preflight_*.json','*/accepted.json',
                     'gpu04*jsonl','*/*/result.json']:
            for p in folder.glob(name):
                files[p.relative_to(root).as_posix()]=p
        # Failed attempts are retained as individual records, never merged with a receipt.
        for p in folder.glob('*/*/[1-4].json'):
            if not (p.parent/'result.json').exists():
                files[p.relative_to(root).as_posix()]=p
    # candidate.build already creates audit.json in an offline reconstruction.
    files['source/audit.json']=root/'audit.json'
    hashes={}
    for name,path in files.items():
        payload=path.read_bytes()
        if SECRET.search(payload):
            raise ValueError('Unexpected sensitive field '+name)
        hashes[name]=hashlib.sha256(payload).hexdigest()
    with zipfile.ZipFile(archive,'x',compression=zipfile.ZIP_DEFLATED,compresslevel=7) as z:
        for name,path in sorted(files.items()):
            z.write(path,name)
        z.writestr('evidence.sha256',''.join(f'{h}  {n}\n' for n,h in sorted(hashes.items())))
    with zipfile.ZipFile(archive) as z:
        assert z.testzip() is None
        assert all(hashlib.sha256(z.read(k)).hexdigest()==h for k,h in hashes.items())
    print(archive.name,len(files),'files',len(seen),'checked calls',digest(hashes))


if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('root',type=Path)
    p.add_argument('archive',type=Path)
    p.add_argument('--formal',action='store_true')
    p.add_argument('--diagnostic',action='store_true',help='Archive a superseded pre-short integration check only')
    args=p.parse_args()
    if not __debug__ or (args.formal and args.diagnostic):
        raise ValueError('Unsupported archive mode')
    evidence(args.root,args.archive,args.formal,args.diagnostic)
