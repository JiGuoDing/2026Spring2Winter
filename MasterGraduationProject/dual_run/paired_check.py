"""One diagnostic round only, with 33 paired tasks. Independent of formal outputs."""
from pathlib import Path
import sys
import time
import datetime
from . import candidate, isolated, protocol, model
from .dependencies import Gate
from .runtime import (Client, Engine, TransportError, ROOT, EXP, digest, read, save,
                      clock, elapsed, eng)

def schedule():
    pairs=[(f'E{n:02d}',eng.ARMS_ALL[0]) for n in range(1,19)]
    pairs.extend((key,arm) for key in protocol.SMOKE for arm in eng.ARMS_ALL[1:])
    assert len(set(pairs))==len(pairs)==33
    return [dict(event=eid,arm=arm,modes=[bool(idx%2),not idx%2])
            for idx,(eid,arm) in enumerate(pairs)]

def fingerprint(root,api,client):
    data=root/'candidate'
    manifest=read(data/'MANIFEST.json')
    for rel,desc in manifest['files'].items():
        if candidate.sha(data/rel).upper()!=desc['sha256']:
            raise ValueError('Candidate drift '+rel)
    files=[ROOT/'dual_run'/(f+'.py') for f in ('candidate','dependencies','runtime','protocol','model','regression','isolated','paired_check')]
    files.extend([EXP/f for f in ['exp3_engine.py','run_exp3_multiscene.py','gpu04_client.py']])
    host=max(root.glob('model-*.json'),key=lambda p:p.stat().st_mtime_ns)
    service=read(host)
    assert service['reasoning_parser'] and service['cards']==client.cards
    stable_model={k:v for k,v in service.items() if k not in ('folder','ready_seconds')}
    endpoints={m:{k:v for k,v in server.items() if k not in ('port','pid','path')}
               for m,server in read(root/'endpoints.json').items()}
    for mode in ('light','scale'):
        s=read(root/('checks-'+mode)/'summary.json')
        assert len(s['rows'])==18 and not s['errors'] and len(s['checks'])==6 and all(x['passed'] for x in s['checks'])
    assert s['status']==api.status
    assert [x['thought_present'] for x in read(root/'health.json')]==[False,True]
    for flag in (False,True):
        probe=read(root/f'rank{client.output_limit}'/f'{flag}.json')['target']
        assert probe['sql_results'] and probe['rag_results'] and probe['answer_text']
        assert any(t['thought_present'] for t in probe['timing']['inference'])==flag
    return dict(kind='diagnostic',pairs=schedule(),max_tokens=client.output_limit,
                temperature=0,max_steps=16,model=stable_model,backend=api.status,
                endpoints=endpoints,public_schema=candidate.sha(root/'schema/scale.json'),
                manifest=candidate.sha(data/'MANIFEST.json'),
                code={p.relative_to(ROOT).as_posix():candidate.sha(p) for p in files})

def run(root):
    folder=root/'paired'
    folder.mkdir(exist_ok=True)
    contract,docs,changes,events=candidate.load(root/'candidate')
    api=isolated.connect(root,folder,'scale')
    try:
        client=Client(root)
        ex=Engine(contract=contract,docs_v0=docs,docs_by_eid=changes,retriever=api,llm_client=client)
        ex.gate_factory=Gate
        lock=fingerprint(root,api,client)
        lockfile=folder/'lock.json'
        if lockfile.exists():
            assert read(lockfile)==lock,'use a fresh batch for configuration changes'
        else:
            save(lockfile,lock)
        stamp=digest(lock)
        for i,pair in enumerate(lock['pairs'],1):
            eid,arm=pair['event'],pair['arm']
            path=folder/f'{i:02d}-{eid}-{arm}'
            path.mkdir(exist_ok=True)
            accepted=path/'accepted.json'
            if accepted.exists():
                ref=read(accepted)
                assert ref['lock']==stamp and digest(read(path/ref['file']))==ref['digest']
                continue
            trial=path/str(time.time_ns())
            trial.mkdir()
            save(trial/'session.json',dict(endpoints=read(root/'endpoints.json'),
                 model=read(max(root.glob('model-*.json'),key=lambda p:p.stat().st_mtime_ns))))
            rows=[]
            offset=len(api.calls)
            for mode in pair['modes']:
                tick=clock()
                client.thinking=mode
                row=protocol.one_event(ex,events[eid],arm)
                if elapsed(tick)+2 < row['inclusive']:
                    raise TransportError('Timings disagree')
                row.update(event=eid,thinking=mode,lock=stamp)
                save(trial/f'{mode}.json',row)
                rows.append(row)
                t=row['target']['timing']['inference']
                print(datetime.datetime.now().isoformat(timespec='seconds'),i,eid,arm,mode,
                      'steps',row['steps'],'turns',len(t),'ms',round(row['wall']),
                      'truncated',any(x.get('choice',{}).get('finish_reason')=='length' for x in t),flush=True)
            starts={r['target']['timing']['inference'][0].get('input_hash') for r in rows}
            if len(starts)!=1 or None in starts:
                raise TransportError('First prompts differ')
            records=isolated.verify(root,'scale',api.calls[offset:])
            result=dict(rows=rows,server=records)
            save(trial/'result.json',result)
            save(accepted,dict(lock=stamp,file=trial.name+'/result.json',digest=digest(result)))
        assert lock==fingerprint(root,api,client)
        save(folder/'complete.json',dict(lock=stamp,pairs=33,rows=66))
    finally:
        api.close()

if __name__=='__main__':
    run(Path(sys.argv[1]).resolve())
