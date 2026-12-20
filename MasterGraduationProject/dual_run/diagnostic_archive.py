"""Build a portable evidence bundle for the reviewed 33 pairs.

Include accepted task records, not credentials, private server files, duplicate
SQLite snapshots or unaccepted trials. Re-use the frozen base data for replay.
"""
import csv
import io
import json
from pathlib import Path
import sys
from zipfile import ZipFile, ZIP_DEFLATED, Path as ZipPath
from . import candidate, review_results
from .runtime import ROOT, EXP, digest, read


def verify_program(lock):
    """Check a completed batch against its own sources, never for resuming work."""
    if all(candidate.sha(ROOT/name)==h for name,h in lock['code'].items()):
        return
    if lock['max_tokens']!=4096:
        raise ValueError('Current source differs from the measured program')
    saved=ROOT/'docs/operations/exp3_output16k_20261219/pre16k_sources.zip'
    assert candidate.sha(saved)=='1aaffde0cb75d1a0a0c854a0307ea2c8bae1161b0afdd9aeab68f50b9f15747d'
    with ZipFile(saved) as z:
        for name,h in lock['code'].items():
            assert candidate.sha(ZipPath(z)/name)==h,name


def verify_archive(path):
    """Offline join of all task rows, server timings and frozen pair receipts."""
    with ZipFile(path) as z:
        def load(name):
            return json.loads(z.read(name))
        assert z.testzip() is None and len(z.namelist())==len(set(z.namelist()))
        lock=load('paired/lock.json')
        assert len(lock['pairs'])==33
        package=ZipPath(z)
        assert candidate.sha(package/'candidate/MANIFEST.json')==lock['manifest']
        for mode in ('light','scale'):
            assert candidate.sha(package/f'schema/{mode}.json')==lock['public_schema']
            assert reconcile_controlled(package,mode)==load('verification.json')['controlled_calls'][mode]
        stamp=digest(lock)
        jobs=[]
        calls=set()
        for index,item in enumerate(lock['pairs'],1):
            prefix=f"paired/{index:02d}-{item['event']}-{item['arm']}/"
            ref=load(prefix+'accepted.json')
            result=load(prefix+ref['file'])
            assert digest(result)==ref['digest'] and ref['lock']==stamp
            assert [r['thinking'] for r in result['rows']]==item['modes']
            expected={}
            for row in result['rows']:
                assert row['lock']==stamp and row['event']==item['event'] and row['arm']==item['arm']
                for seg in (row['warm'],row['target']['timing']):
                    for c in seg['gpu04']:
                        assert c['id'] not in calls
                        calls.add(c['id'])
                        expected[c['id']]=(c['tool'],c['service_ms'])
            assert len(expected)==len(result['server'])
            assert expected=={c['id']:(c['tool'],c['service_ms']) for c in result['server']}
            a,b=sorted(result['rows'],key=lambda r:r['thinking'])
            for row in (a,b):
                jobs.append(dict(event=row['event'],arm=row['arm'],thinking=row['thinking'],
                                 steps=row['steps'],wall_s=row['wall']/1000,
                                 model_s=sum(t['latency_ms'] for t in row['target']['timing']['inference'])/1000))
        table=list(csv.DictReader(io.StringIO(z.read('tasks.csv').decode('utf-8-sig'))))
        assert len(table)==len(jobs)==66
        for task,row in zip(jobs,table,strict=True):
            for k,v in task.items():
                if isinstance(v,float):
                    assert abs(v-float(row[k]))<1e-6
                else:
                    assert str(v)==row[k]
        assert len(calls)==load('verification.json')['autonomous_calls']
        assert load('paired/complete.json')==dict(lock=stamp,pairs=33,rows=66)
        assert len(load('ordering_check.json'))==66
        pairs=list(csv.DictReader(io.StringIO(z.read('pairs.csv').decode('utf-8-sig'))))
        assert len(pairs)==33
        for i,pair in enumerate(pairs):
            off,on=table[i*2:i*2+2]
            assert off['input_hash']==on['input_hash']
            assert (pair['event'],pair['arm'])==(off['event'],off['arm'])
            assert (pair['off_pass'],pair['on_pass'])==(off['steps'],on['steps'])
            for metric in review_results.METRICS:
                x,y=float(off[metric]),float(on[metric])
                assert float(pair[metric+'_off'])==x and float(pair[metric+'_on'])==y
                assert abs(float(pair[metric+'_delta'])-(y-x))<1e-6
                if x:
                    assert abs(float(pair[metric+'_pct'])-100*(y-x)/x)<1e-6
                else:
                    assert not pair[metric+'_pct']
        print('Offline checks passed:',len(jobs),'tasks,',len(calls),'calls')

def reconcile_controlled(root,mode):
    folder=root/('checks-'+mode)
    summary=read(folder/'summary.json')
    runs=[json.loads(s) for s in (folder/'runs.jsonl').read_bytes().splitlines()]
    assert len(runs)==72 and len(summary['checks'])==6
    assert not summary['errors'] and all(x['passed'] for x in summary['checks'])
    assert all(x['score']['quality_pass'] for x in runs)
    assert len({(x['log']['event_id'],x['log']['arm']) for x in runs})==72
    log,=[p for p in folder.iterdir() if p.name.startswith('gpu04') and p.name.endswith('calls.jsonl')]
    client=[json.loads(s) for s in log.read_bytes().splitlines()]
    server=read(folder/'server.json')
    def key(r):
        return r['id'],r['tool'],r['service_ms']
    assert len({r['id'] for r in client})==len(client)==len(server)==summary['matched']
    assert sorted(map(key,client))==sorted(map(key,server))
    return len(client)

def validate(root,partial=False):
    rows,pairs,count=review_results.collect(root,partial)
    lock=read(root/'paired/lock.json')
    manifest=read(root/'candidate/MANIFEST.json')
    for fn,obj in manifest['files'].items():
        assert candidate.sha(root/'candidate'/fn).upper()==obj['sha256']
    for fn,obj in read(EXP/'MANIFEST.json')['files'].items():
        assert candidate.sha(EXP/fn).upper()==obj['sha256']
    verify_program(lock)
    assert candidate.sha(root/'schema/light.json')==candidate.sha(root/'schema/scale.json')==lock['public_schema']
    control={m:reconcile_controlled(root,m) for m in ['light','scale']}
    attempts=list((root/'paired').glob('*/*/session.json'))
    sources={}
    accepted=set()
    for receipt in sorted((root/'paired').glob('*/accepted.json')):
        path=receipt.parent/read(receipt)['file']
        accepted.add(path.parent)
        session=read(path.parent/'session.json')
        for k,v in lock['model'].items():
            assert session['model'][k]==v
        for m in ('light','scale'):
            for k,v in lock['endpoints'][m].items():
                assert session['endpoints'][m][k]==v
        sources.setdefault(session['model']['folder'].split('/')[-1],[]).append(receipt.parent.name)
        for r in read(path)['rows']:
            assert read(path.parent/(str(r['thinking'])+'.json'))==r
    unaccepted=[str(a.parent.relative_to(root)) for a in attempts if a.parent not in accepted]
    if not partial:
        assert read(root/'paired/complete.json')==dict(lock=digest(lock),pairs=33,rows=66)
        assert len(rows)==66 and len(pairs)==33
        assert not any(r['reasoning_signal'] for r in rows if not r['thinking'])
    return dict(pairs=len(pairs),autonomous_calls=count,controlled_calls=control,
                serving_sessions=sources,unaccepted_attempts=unaccepted,
                incomplete_rows=sum(len(list((root/a).glob('[FT]*.json'))) for a in unaccepted))

def archive(root,dest):
    assert __debug__
    verification=validate(root)
    dest.mkdir(exist_ok=True,parents=True)
    files=['candidate/MANIFEST.json','schema/scale.json','schema/light.json','health.json',
           'paired/lock.json','paired/complete.json']
    for m in ('scale','light'):
        for p in (root/('checks-'+m)).iterdir():
            if p.suffix in ('.json','.jsonl'):
                files.append(p.relative_to(root).as_posix())
    for receipt in sorted((root/'paired').glob('*/accepted.json')):
        path=receipt.parent/read(receipt)['file']
        files.extend(s.relative_to(root).as_posix() for s in (receipt,path,path.parent/'session.json'))
    summary=['audit.json','tasks.csv','pairs.csv','summary.json','ordering_check.json']
    artifacts={name:(root/name).read_bytes() for name in sorted(files+summary)}
    artifacts['verification.json']=json.dumps(verification,indent=2).encode()
    for name,data in artifacts.items():
        if any(token in data for token in (b'Bearer ',b'VLLM_API_KEY',b'"reasoning":',b'"reasoning_content":',b'<|channel>thought')):
            raise ValueError('Do not export private channels: '+name)
    with ZipFile(dest/'evidence.zip','x',compression=ZIP_DEFLATED,compresslevel=9) as z:
        for name,data in artifacts.items():
            z.writestr(name,data)
    with ZipFile(dest/'evidence.zip') as z:
        assert z.testzip() is None and all(z.read(n)==b for n,b in artifacts.items())
    for name in summary+['verification.json']:
        with (dest/name).open('xb') as f:
            f.write(artifacts[name])
    verify_archive(dest/'evidence.zip')
    print('Archive SHA256',candidate.sha(dest/'evidence.zip'))

if __name__=='__main__':
    if not __debug__:
        raise RuntimeError('Assertions are required')
    if len(sys.argv)==2:
        verify_archive(Path(sys.argv[1]))
    else:
        archive(Path(sys.argv[1]),Path(sys.argv[2]))
