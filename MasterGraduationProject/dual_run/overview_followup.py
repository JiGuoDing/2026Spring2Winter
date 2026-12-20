"""Paired diagnostic on one overview event, covering all four methods."""
import argparse
from pathlib import Path
from . import candidate, isolated, model, protocol
from .overview_check import EVENTS,setup,check_inputs
from .overview_policy import OverviewGate
from .resume_check import log, start, ready
from .runtime import ROOT, Client, Engine, digest, read, save


def notice_lock(root,event='E13'):
    if event not in EVENTS:
        raise ValueError('Expected one overview event')
    lock=check_inputs(root,setup())
    pairs=[p for p in lock['pairs'] if p['event']==event]
    assert len(pairs)==4
    for name in ('overview_policy.py','overview_followup.py'):
        lock['code']['dual_run/'+name]=candidate.sha(ROOT/'dual_run'/name)
    return dict(lock,kind='overview_notice',event=event,pairs=pairs)


def run(root,event='E13'):
    if not __debug__:
        raise RuntimeError('Assertions required')
    lock=notice_lock(root,event)
    cards=lock['model']['cards']
    if model.profile(root).exists() or not set(cards)<=set(model.available()):
        raise RuntimeError('Unavailable service directory or cards')
    folder=root/'overview'
    folder.mkdir()
    save(folder/'lock.json',lock)
    c,docs,changes,events=candidate.load(root/'candidate')
    children=[]
    api=None
    try:
        children.append(start('model',root,'--cards',*map(str,cards),'--reasoning'))
        children.append(start('isolated',root))
        ready(root,children)
        service=read(next(root.glob('model-*.json')))
        endpoints=read(root/'endpoints.json')
        assert all(service[k]==v for k,v in lock['model'].items())
        for mode,fields in lock['endpoints'].items():
            assert all(endpoints[mode][k]==v for k,v in fields.items())
        api=isolated.connect(root,folder,'scale')
        assert api.status==lock['backend']
        tables=sorted(events[event]['online_visible']['target_version_catalog']['tables'])
        save(folder/'schema.json',api.request('schema',tables=tables))
        assert candidate.sha(folder/'schema.json')==lock['public_schema']
        client=Client(root)
        client.output_limit=lock['max_tokens']
        for flag in (False,True):
            client.thinking=flag
            client.chat(messages=[dict(role='user',content='17*23，只给数字。')],max_tokens=1536)
            assert client.turns[-1]['thought_present']==flag
        save(folder/'probe.json',[{k:v for k,v in t.items() if k!='choice'} for t in client.turns])
        ex=Engine(contract=c,docs_v0=docs,docs_by_eid=changes,retriever=api,llm_client=client)
        ex.gate_factory=OverviewGate
        log('Ready',api.status['backend'],cards)
        for i,case in enumerate(lock['pairs'],1):
            eid,arm=case['event'],case['arm']
            pair=folder/f'{i:02d}-{eid}-{arm}'
            trial=pair/'trial'
            trial.mkdir(parents=True)
            save(trial/'session.json',dict(model=service,endpoints=endpoints))
            offset=len(api.calls)
            rows=[]
            for flag in case['modes']:
                client.thinking=flag
                row=protocol.one_event(ex,events[eid],arm)
                assert all(t['max_tokens']==lock['max_tokens'] for t in row['target']['timing']['inference'])
                row.update(event=eid,thinking=flag,lock=digest(lock))
                save(trial/f'{flag}.json',row)
                rows.append(row)
                log(i,eid,arm,flag,'pass',row['steps'],'wall',round(row['wall']/1000,2))
            records=isolated.verify(root,'scale',api.calls[offset:])
            result=dict(rows=rows,server=records)
            save(trial/'result.json',result)
            save(pair/'accepted.json',dict(lock=digest(lock),file='trial/result.json',digest=digest(result)))
        assert lock==notice_lock(root,event)
        save(folder/'complete.json',dict(lock=digest(lock),pairs=4,rows=8))
        log('Completed all four pairs')
    finally:
        for flag in ('stop-model','stop-tools'):
            (root/flag).touch()
        if api:
            api.close()
        for child in children:
            log('Service exit',child.pid,child.wait(timeout=180))


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('root',type=Path)
    parser.add_argument('--event',choices=EVENTS,default='E13')
    args=parser.parse_args()
    run(args.root.resolve(),args.event)
