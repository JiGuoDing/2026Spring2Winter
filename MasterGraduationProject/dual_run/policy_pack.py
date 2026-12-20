"""Package the minimum reconstruction inputs. Excludes endpoints, auth, model logs and DBs."""
import hashlib
from pathlib import Path
import sys
from zipfile import ZipFile,ZIP_DEFLATED
from . import candidate,policy_report,policy_run
from .runtime import ROOT,read,save
from .trial_evidence import SECRET


def paths(root):
    for pat in ('policy_plan.json','baseline.json','tests*.json','invoice_lock.json','extension.json','april*.json',
                'history/*.json','full/*.json','postcheck.json','storage.json',
                'pilot_?.log','backup.log','additional.log','build.log'):
        yield from root.glob(pat)
    for folder in sorted(root.glob('test-*')):
        for name in ('gpu04_calls.jsonl','requests.jsonl','summary.json','server.json'):
            yield folder/name
    for profile in ('normal','heavy'):
        folder=root/profile
        yield folder/'policy_profile.json'
        yield folder/'reconcile.json'
        for file in (folder/'candidate').rglob('*'):
            if file.suffix in ('.json','.jsonl'):
                yield file
        for phase in ('controlled','autonomous'):
            p=folder/f'smoke-{phase}-scale'
            for g in ('complete.json','lock.json','rubric.json','preflight_*.json','*/accepted.json',
                      'gpu04_scale_calls.jsonl','*/*/result.json','*/*/[1-4].json'):
                yield from p.glob(g)


def inspect(archive):
    with ZipFile(archive)as z:
        assert z.testzip() is None and len(set(z.namelist()))==len(z.namelist())
        checks={n:h for h,n in (x.split('  ',1)for x in z.read('evidence.sha256').decode().splitlines())}
        assert set(z.namelist())==set(checks)|{'evidence.sha256'}
        for name,h in checks.items():
            assert name and '..' not in Path(name).parts and not Path(name).is_absolute()
            assert ':'not in name and '\\'not in name
            data=z.read(name)
            if SECRET.search(data)or hashlib.sha256(data).hexdigest()!=h:
                raise ValueError('Sensitive field or invalid digest in '+name)
    return len(checks)


def pack(root,dest):
    items={p.relative_to(root).as_posix():p for p in paths(root)}
    for p in items.values():
        assert p.is_file() and p.resolve().is_relative_to(root.resolve())
        if SECRET.search(p.read_bytes()):
            raise ValueError('Potential secret in '+str(p))
    h={k:candidate.sha(v)for k,v in items.items()}
    manifest=''.join(h[k]+'  '+k+'\n'for k in sorted(h))
    with ZipFile(dest,'x',compression=ZIP_DEFLATED,compresslevel=6)as z:
        for k,p in sorted(items.items()):
            z.write(p,k)
        z.writestr('evidence.sha256',manifest)
    print(inspect(dest),'files',candidate.sha(dest))


def sources():
    out=policy_run.program('autonomous')
    for pattern in ['invoice*.py','policy*.py','trial_report.py','trial_evidence.py','window_analysis.py',
                    'test_policy*.py','test_window.py']:
        for p in (ROOT/'dual_run').glob(pattern):
            out[p.relative_to(ROOT).as_posix()]=candidate.sha(p)
    for rel in ('dual_run/__init__.py','dataset/darp_eval/exp3_multiscene/build_exp3_multiscene.py',
                'dataset/darp_eval/exp3_multiscene/verify_exp3_multiscene.py'):
        out[rel]=candidate.sha(ROOT/rel)
    return out


def archive_code(rep):
    files=sources()
    with ZipFile(rep/'sources.zip','x',compression=ZIP_DEFLATED,compresslevel=6)as z:
        for name in sorted(files):
            data=(ROOT/name).read_bytes()
            if SECRET.search(data.replace(b'"Authorization": self.auth',b'').replace(
                                      b'"Authorization": f"Bearer {self.api_key}"',b'')):
                raise ValueError('Unexpected sensitive literal '+name)
            z.writestr(name,data)
    return files


def rebuild(dest,work):
    archive=dest/'evidence.zip'
    count=inspect(archive)
    info=read(dest/'sources.json')
    assert info['archive']==candidate.sha(archive)
    with ZipFile(dest/'sources.zip')as z:
        assert set(z.namelist())==set(info['files'])
        for name,h in info['files'].items():
            assert candidate.sha(ROOT/name)==hashlib.sha256(z.read(name)).hexdigest()==h,name
    work.mkdir(parents=True,exist_ok=False)
    with ZipFile(archive)as z:
        z.extractall(work)
    policy_report.build(work,work/'reconstructed')
    def hashes(folder):
        return {p.name:candidate.sha(p)for p in folder.iterdir()if p.is_file()}
    out=hashes(work/'reconstructed')
    assert out==hashes(dest/'tables')
    print(count,'archive entries;',len(out),'identical tables and review files')
    return dict(entries=count,identical=len(out),sha256=out)


if __name__=='__main__':
    assert __debug__
    op,path,other=sys.argv[1:]
    if op=='create':
        rep=Path(other)
        pack(Path(path),rep/'evidence.zip')
        assert not (rep/'sources.json').exists()
        save(rep/'sources.json',dict(archive=candidate.sha(rep/'evidence.zip'),files=archive_code(rep)))
    elif op=='verify':
        rebuild(Path(path),Path(other))
    else:
        raise ValueError(op)
