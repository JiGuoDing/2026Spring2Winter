"""Recover and independently reaggregate an exported smoke batch without database access."""
from collections import defaultdict
from pathlib import Path
import csv
import json
import sys
import zipfile
from . import candidate,trial_report,window_analysis
from .runtime import save,read
from .trial_audit import match_logs


def recover(package,work):
    work.mkdir(exist_ok=False,parents=True)
    archive=package/'evidence.zip'
    with zipfile.ZipFile(archive) as z:
        assert len(set(z.namelist()))==len(z.namelist())
        assert all((work/p).resolve().is_relative_to(work.resolve())for p in z.namelist())
        files={line.split('  ',1)[1]:line.split('  ',1)[0]for line in z.read('evidence.sha256').decode().splitlines()}
        assert set(z.namelist())==set(files)|{'evidence.sha256'}
        z.extractall(work)
        assert all(candidate.sha(work/name)==h for name,h in files.items())
    rebuilt=work/'tables'
    s=trial_report.build(work,rebuilt)
    window_analysis.render(work,rebuilt)
    target=package/'tables'
    hashes={p.name:candidate.sha(p)for p in rebuilt.iterdir()if p.suffix in ('.csv','.json')}
    assert len(hashes)>=15 and all(candidate.sha(target/k)==h for k,h in hashes.items())
    answer=target/'review_template.json'
    trial_report.build(work,work/'pending',reviews=answer)
    for p in (work/'pending').iterdir():
        if p.name!='summary.json':
            assert candidate.sha(p)==hashes[p.name]
    v=read(work/'verification/reconciliation.json')
    logs=[json.loads(s) for p in work.glob('*/gpu04*jsonl') for s in p.read_bytes().splitlines()]
    logs+=read(work/'verification/backend_identity.json')['client']
    match_logs(logs,v['server'],set())
    assert len(logs)==v['matched'] and s['requests_verified']==v['receipts']
    rows=defaultdict(list)
    for p in work.glob('smoke-*/*/accepted.json'):
        for x in read(p.parent/read(p)['file'])['rows']:
            rows[p.parents[1].name.split('-')[1],x['arm']].append(x)
    assert sum(map(len,rows.values()))==116
    for g in s['groups']:
        block=rows[g['phase'],g['arm']]
        assert len(block)==g['n']
        total=sum(x['wall']for x in block)
        assert abs(g['wall_ms']-total)<.01
        calls=[c for x in block for role in ('target','competing')if role in x
               for c in x[role]['timing']['gpu04']if c['tool'] in ('sql','rag')]
        assert len(calls)==g['calls']
        assert abs(sum(c['client_ms']for c in calls)-g['backend_ms'])<.01
    assert s['packet_count']==60 and not s['formal']
    assert not list(work.rglob('*.sqlite'))
    result=dict(files=hashes,archive=candidate.sha(archive),blocks=29,rows=116,
             packets=60,raw_matched=len(logs),empty_review_import=True,independent_totals=True)
    save(work/'reproduction.json',result)
    print('Verified',len(hashes),'tables and',len(logs),'client/server pairs')


if __name__=='__main__':
    if not __debug__:
        raise RuntimeError('Assertions required')
    recover(Path(sys.argv[1]),Path(sys.argv[2]))
