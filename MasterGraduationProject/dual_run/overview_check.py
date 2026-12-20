"""Single diagnostic pass over the three overview events. No formal entry point."""
import json
from pathlib import Path
import sys
import time
from zipfile import ZipFile
from . import candidate, isolated, model, protocol
from .overview_gate import FixedOverviewGate
from .diagnostic_archive import verify_program
from .resume_check import log, start, ready
from .runtime import Client, Engine, ROOT, eng, digest, read, save

BASE = ROOT/'docs/operations/exp3_review_20261219/evidence.zip'
EVENTS = ('E13','E14','E15')

def setup():
    assert candidate.sha(BASE)=='98fbb66d2a61e6d8b6013cf70295b6d602d87e8853261d405263590ebe824dd5'
    with ZipFile(BASE) as z:
        old=json.loads(z.read('paired/lock.json'))
    verify_program(old)
    # Reuse recorded inputs and backend settings, never the archived token
    # budget or historical hashes as the fingerprint of a new execution.
    current={name:candidate.sha(ROOT/name) for name in old['code']}
    changed={name for name,h in old['code'].items() if current[name]!=h}
    allowed={'dual_run/paired_check.py','dual_run/protocol.py','dual_run/runtime.py',
             'dataset/darp_eval/exp3_multiscene/exp3_engine.py',
             'dataset/darp_eval/exp3_multiscene/run_exp3_multiscene.py'}
    if changed-allowed:
        raise ValueError('Unexpected changes from reference: '+str(changed-allowed))
    return dict(old,code=current,max_tokens=eng.AGENT_OUTPUT_LIMIT,timeout_s=eng.AGENT_TIMEOUT_S)

def plan(old):
    # Preserve all six historical pairs and their mode order first.
    pairs=[p for p in old['pairs'] if p['event'] in EVENTS]
    for e in EVENTS[:2]:
        for arm in eng.ARMS_ALL[1:]:
            mode=bool(len(pairs)%2)
            pairs.append(dict(event=e,arm=arm,modes=[mode,not mode]))
    assert len(pairs)==12 and len({(p['event'],p['arm']) for p in pairs})==12
    return pairs

def check_inputs(root,old):
    manifest=root/'candidate/MANIFEST.json'
    assert candidate.sha(manifest)==old['manifest']
    for name,meta in read(manifest)['files'].items():
        assert candidate.sha(root/'candidate'/name).upper()==meta['sha256']
    return dict(old,kind='overview_diagnostic',pairs=plan(old),baseline=candidate.sha(BASE),
                code={**old['code'],**{'dual_run/'+f:candidate.sha(ROOT/'dual_run'/f)
                    for f in ('overview_gate.py','overview_check.py')}})

def run(root):
    if not __debug__:
        raise RuntimeError('Assertions required')
    old=setup()
    lock=check_inputs(root,old)
    folder=root/'overview'
    folder.mkdir(exist_ok=True)
    if (folder/'complete.json').exists():
        raise ValueError('Complete batch')
    if (folder/'lock.json').exists():
        assert read(folder/'lock.json')==lock
    else:
        save(folder/'lock.json',lock)
    c,docs,changes,events=candidate.load(root/'candidate')
    cards=old['model']['cards']
    if model.profile(root).exists() or any((root/f).exists() for f in ('stop-tools','stop-model')):
        raise ValueError('Use a fresh service directory')
    if not set(cards)<=set(model.available()):
        raise RuntimeError('Busy GPU')
    children=[]
    api=None
    try:
        children.append(start('model',root,'--cards',*map(str,cards),'--reasoning'))
        children.append(start('isolated',root))
        ready(root,children)
        service=read(next(root.glob('model-*.json')))
        for k,v in old['model'].items():
            assert service[k]==v,k
        endpoints=read(root/'endpoints.json')
        for mode,fields in old['endpoints'].items():
            assert all(endpoints[mode][k]==v for k,v in fields.items())
        api=isolated.connect(root,folder,'scale')
        assert api.status==old['backend']
        tables=sorted(events['E13']['online_visible']['target_version_catalog']['tables'])
        save(folder/'schema.json',api.request('schema',tables=tables))
        assert candidate.sha(folder/'schema.json')==old['public_schema']
        client=Client(root)
        client.output_limit=old['max_tokens']
        for mode in [False,True]:
            client.thinking=mode
            client.chat(messages=[dict(role='user',content='17*23，只给数字。')],max_tokens=1536)
            assert client.turns[-1]['thought_present']==mode
        save(folder/'probe.json',[{k:v for k,v in t.items() if k!='choice'} for t in client.turns])
        log('Ready',api.status['backend'],cards)
        ex=Engine(contract=c,docs_v0=docs,docs_by_eid=changes,retriever=api,llm_client=client)
        ex.gate_factory=FixedOverviewGate
        for idx,job in enumerate(lock['pairs'],1):
            eid,arm=job['event'],job['arm']
            pair=folder/f'{idx:02d}-{eid}-{arm}'
            pair.mkdir(exist_ok=True)
            receipt=pair/'accepted.json'
            if receipt.exists():
                ref=read(receipt)
                assert ref['lock']==digest(lock) and digest(read(pair/ref['file']))==ref['digest']
                continue
            attempt=pair/str(time.time_ns())
            attempt.mkdir()
            save(attempt/'session.json',dict(model=service,endpoints=endpoints))
            rows=[]
            offset=len(api.calls)
            for flag in job['modes']:
                client.thinking=flag
                r=protocol.one_event(ex,events[eid],arm)
                r.update(event=eid,thinking=flag,lock=digest(lock))
                save(attempt/f'{flag}.json',r)
                rows.append(r)
                log(idx,eid,arm,flag,'pass',r['steps'],'wall',round(r['wall']/1000,2),
                    'held',r['target']['log'].get('deferred'), 'turns',len(r['target']['timing']['inference']))
            assert len({r['target']['timing']['inference'][0]['input_hash'] for r in rows})==1
            records=isolated.verify(root,'scale',api.calls[offset:])
            result=dict(rows=rows,server=records)
            save(attempt/'result.json',result)
            save(receipt,dict(lock=digest(lock),file=attempt.name+'/result.json',digest=digest(result)))
        assert check_inputs(root,setup())==lock
        save(folder/'complete.json',dict(lock=digest(lock),pairs=len(lock['pairs']),rows=2*len(lock['pairs'])))
        log('Completed all 12 pairs')
    finally:
        for flag in ('stop-model','stop-tools'):
            (root/flag).touch()
        if api:
            api.close()
        for child in children:
            log('Service exit',child.pid,child.wait(timeout=180))

if __name__=='__main__':
    run(Path(sys.argv[1]).resolve())
