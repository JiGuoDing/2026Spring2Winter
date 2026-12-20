"""Reconcile all client and server receipts including preflight and warmup."""
import json
from pathlib import Path
import sys
from .runtime import read,save,digest
from .trial_audit import match_logs
from . import isolated,policy_run


def lines(path):
    return [json.loads(s)for s in path.read_bytes().splitlines()]


def check(v,online=False):
    seen=set()
    data={}
    logs=[]
    for phase in ('controlled','autonomous'):
        folder=v/f'smoke-{phase}-scale'
        a,lock,rows=policy_run.audit(v,phase,seen)
        assert lock['program']==policy_run.program(phase)
        if not online:
            assert lock['plan']==policy_run.candidate.sha(v.parent/'policy_plan.json')
        for ack in folder.glob('*/accepted.json'):
            paths=[p for p in ack.parent.iterdir() if p.is_dir()]
            assert len(paths)==1 and paths[0].name==Path(read(ack)['file']).parent.name
            for j,r in enumerate(read(ack.parent/read(ack)['file'])['rows'],1):
                assert read(paths[0]/f'{j}.json')==r
        logs.extend(lines(folder/'gpu04_scale_calls.jsonl'))
        data[phase]=a,lock,rows
    assert seen=={x['id']for x in logs}
    path=v/'reconcile.json'
    if online:
        server=isolated.verify(v,'scale',logs)
    else:
        server=read(path)['server']
    match_logs(logs,server,set())
    proof=dict(server=server,n=len(server),client_digest=digest(logs))
    if online:
        save(path,proof)
    else:
        assert proof==read(path)
    return data,seen


if __name__=='__main__':
    folder=Path(sys.argv[1])/sys.argv[2]
    assert __debug__ and folder.name in ('normal','heavy')
    data,seen=check(folder,online=True)
    print(folder.name,len(seen),[(k,len(rows),sum(r['steps'] for r in rows))for k,(_,_,rows) in data.items()])
