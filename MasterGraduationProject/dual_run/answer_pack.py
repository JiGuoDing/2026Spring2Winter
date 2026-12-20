"""Export paired answer trials without credentials or endpoint configuration."""
from pathlib import Path
import hashlib
from zipfile import ZipFile,ZIP_DEFLATED
import sys
from . import answer_run,answer_audit,answer_replay,candidate,policy_pack
from .runtime import ROOT,read,save
from .trial_evidence import SECRET


def inputs(root):
    for f in ['policy_plan.json','scope.json','independent_check.json','baseline.json']:
        yield root/f
    for prof in ['normal','heavy']:
        folder=root/prof
        for f in ['policy_profile.json','reconcile.json']:
            yield folder/f
        for p in (folder/'candidate').rglob('*'):
            if p.suffix in ('.json','.jsonl'):
                yield p
        stage=folder/'smoke-autonomous-scale'
        for k in ('lock.json','complete.json','rubric.json','preflight_*.json','*/accepted.json',
                  '*/*/result.json','*/*/[1-4].json','gpu04_scale_calls.jsonl'):
            yield from stage.glob(k)


def store(root,rep):
    files={}
    for version,r in [('first',root),('second',root.parent/'recheck'/root.name),('final',root.parent/'confirmed'/root.name)]:
        for p in inputs(r):
            files[version+'/'+p.relative_to(r).as_posix()]=p
    files['replay.json']=root/'replay.json'
    for k in ['tests.json','tests_final.json','postcheck.json','storage.json']:
        files[k]=root/k
    with ZipFile(rep/'receipts.zip','x',compression=ZIP_DEFLATED)as z:
        hashes={}
        for name,p in sorted(files.items()):
            data=p.read_bytes()
            if SECRET.search(data):
                raise RuntimeError('Sensitive field in '+name)
            hashes[name]=hashlib.sha256(data).hexdigest()
            z.writestr(name,data)
        z.writestr('evidence.sha256',''.join(f'{h}  {k}\n' for k,h in hashes.items()))
    policy_pack.inspect(rep/'receipts.zip')
    sources=set(policy_pack.sources())|set(answer_run.sources())
    for g in ['answer*.py','test_answer*.py','test_policy_guard.py']:
        sources.update(p.relative_to(ROOT).as_posix()for p in (ROOT/'dual_run').glob(g))
    with ZipFile(rep/'final_sources.zip','x',compression=ZIP_DEFLATED)as z:
        for p in sorted(sources):
            z.write(ROOT/p,p)
    print('archived',len(files),'receipts and',len(sources),'sources')


def verify(rep,work):
    work.mkdir(parents=True,exist_ok=False)
    entries=policy_pack.inspect(rep/'receipts.zip')
    with ZipFile(rep/'receipts.zip')as z:
        z.extractall(work)
    outputs={}
    for version in ['first','second','final']:
        source=rep/(version+'_sources.zip')
        with ZipFile(source) as z:
            assert z.testzip() is None
            if version=='final':
                for path in z.namelist():
                    assert z.read(path)==(ROOT/path).read_bytes()
        with (work/source.name).open('xb')as f:
            f.write(source.read_bytes())
        _,stats=answer_audit.evaluate(work/version,work,version)
        outputs[version]=stats
        for suffix in ('_runs.csv','_review.json'):
            name=version+suffix
            assert (work/name).read_bytes()==(rep/name).read_bytes()
    assert read(work/'replay.json')==read(rep/'replay.json')
    print('verified',entries,'inputs and 6 identical tables')
    return outputs


if __name__=='__main__':
    assert __debug__
    if sys.argv[1]=='store':
        store(Path(sys.argv[2]),Path(sys.argv[3]))
    elif sys.argv[1]=='verify':
        verify(Path(sys.argv[2]),Path(sys.argv[3]))
