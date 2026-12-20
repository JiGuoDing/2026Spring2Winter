"""Frozen 4-way experiment. Smoke and formal runs use the same execution path."""
import argparse
import datetime
import platform
from pathlib import Path
import sys
import time
from . import candidate, isolated, protocol, model, release
from .answer_delivery import EvidenceClient, GroundedGate
from .runtime import ROOT, EXP, eng, old, read, save, digest, TransportError
from .trial_engine import TrialEngine,rubric

KINDS=('controlled','autonomous','targeted','short')
MODES=('light','scale')


def log(*args):
    print(datetime.datetime.now().isoformat(timespec='seconds'),*args,flush=True)


def streams(root):
    return {s['stream_id']:s for s in read(root/'candidate/short_streams.json')['streams']}


def schedule(root,kind,formal):
    if root is not None and root.name=='heavy' and (root/'release.json').exists():
        if formal or kind!='autonomous':
            raise ValueError('Heavy diagnostics cannot be merged into the main series')
        return [dict(event='E16',round=1,order=list(eng.ARMS_ALL))]
    subjects=list(streams(root)) if kind=='short' else (
        protocol.SMOKE if not formal and kind=='autonomous' else [f'E{i:02}' for i in range(1,19)])
    if kind=='targeted':
        if formal:
            raise ValueError('Targeted verification only')
        subjects=['E08','E16']
        if root is not None and (root/'release.json').is_file():
            subjects+=['E17']
    arms=protocol.STRATEGIES if kind=='short' else eng.ARMS_ALL
    return [dict(event=e,round=i+1,order=list(protocol.rotate(arms,i)))
            for e in subjects for i in range(4 if formal else 1)]


def overview_schedule(root,kind,formal=False):
    if formal or kind not in ('autonomous','short') or root.name!='normal':
        raise ValueError('Only one diagnostic round for the operating overview')
    if kind=='short':
        ids=[k for k,s in streams(root).items() if 'T5' in (s['target_task'],s['competing_task'])]
        arms=protocol.STRATEGIES
    else:
        ids=[p.stem for p in sorted((root/'candidate/events').glob('E??.json'))
             if read(p)['online_visible']['task_id']=='T5']
        arms=eng.ARMS_ALL
    return [dict(event=e,round=1,order=list(arms)) for e in ids]


def source_hashes(kind):
    names=['experiment3','trial_engine','runtime','candidate','protocol','model','isolated',
           'dependencies','overview_gate','overview_policy']
    names.extend(['window_db','window_snapshots','window_oracle','window_candidate'])
    names.extend(['release','policy_run','policy_guard','answer_delivery','answer_guard',
                  'trial_report','trial_audit','trial_evidence','answer_audit','finance_review','overview_delivery'])
    if kind=='short':
        names.append('retention')
    files=[ROOT/'dual_run'/f'{n}.py' for n in names]+[EXP/n for n in
        ('exp3_engine.py','run_exp3_multiscene.py','gpu04_client.py')]
    files.extend([EXP/'gpu04_service.py',ROOT/'dataset/db/executor.py'])
    return {p.relative_to(ROOT).as_posix():candidate.sha(p) for p in files}


def verify_data(root):
    man=root/'candidate/MANIFEST.json'
    desc=read(man)
    assert desc['overlay_sha256']==candidate.sha(ROOT/'dual_run/candidate.py')
    for name,meta in desc['files'].items():
        if candidate.sha(man.parent/name).upper()!=meta['sha256']:
            raise ValueError('Candidate drift '+name)
    return candidate.sha(man)


def model_root(root):
    return root.parent/'normal' if root.name=='heavy' else root


def connect(root,folder,backend,with_model):
    from .policy_run import load
    c,d,h,events=load(root/'candidate')
    api=isolated.connect(root,folder,backend)
    try:
        endpoint=read(root/'endpoints.json')[backend]
        active={eng.sha256_json(d)}|{eng.sha256_json(eng.build_active_docs(d,x)) for x in h.values()}
        assert set(endpoint['catalogs'])==active
        assert endpoint['contract']==candidate.sha(root/'candidate/SCHEMA_CONTRACT.json')
        if (root/'release.json').exists():
            st=api.status
            assert st['query_only'] and st['write_blocked']
            assert st['executor_sha']==candidate.sha(ROOT/'dataset/db/executor.py')
            assert st['service_sha']==candidate.sha(EXP/'gpu04_service.py')
        client=EvidenceClient(model_root(root)) if with_model else None
        ex=TrialEngine(contract=c,docs_v0=d,docs_by_eid=h,retriever=api,llm_client=client)
        if with_model:
            ex.gate_factory=lambda visible,log:GroundedGate(visible,log,client)
        return ex,events
    except BaseException:
        api.close()
        raise


def freeze(path,value):
    if path.exists():
        if digest(read(path))!=digest(value):
            raise ValueError('Configuration drift: '+str(path))
    else:
        save(path,value)


def receipt(folder,case,stamp):
    ack=folder/'accepted.json'
    if not ack.exists():
        return None
    ref=read(ack)
    data=read(folder/ref['file'])
    if (ref['lock']!=stamp or digest(data)!=ref['digest'] or data['case']!=case
            or [r['arm'] for r in data['rows']]!=case['order']):
        raise ValueError('Invalid receipt '+str(ack))
    return data


def folder_for(root,kind,backend,formal):
    return root/(('formal' if formal else 'smoke')+'-'+kind+'-'+backend)


def block(root,folder,lock,case,ex,events,short):
    dest=folder/(case['event']+'_r'+str(case['round']))
    stamp=digest(lock)
    if receipt(dest,case,stamp):
        return
    attempt=dest/str(time.time_ns())
    attempt.mkdir(parents=True)
    rows=[]
    api=ex.retriever
    offset=len(api.calls)
    for position,arm in enumerate(case['order'],1):
        e=case['event']
        if short:
            row=short(ex,events,streams(root)[e],arm)
        elif lock['kind']=='controlled':
            row=ex.controlled(events[e],arm)
        else:
            row=protocol.one_event(ex,events[e],arm)
        row.update(position=position,event=e,round=case['round'],lock=stamp)
        save(attempt/f'{position}.json',row)
        rows.append(row)
        log(e,case['round'],arm,row['steps'],row['calls'],round(row['wall']))
    if lock['kind']!='controlled':
        starts={x['target']['timing']['inference'][0].get('input_hash') for x in rows}
        if len(starts)!=1 or None in starts:
            raise TransportError('Inconsistent first model inputs')
    if short:
        assert len({(r['initial_hash'],r['budget_bytes']) for r in rows})==1
    server=isolated.verify(root,lock['backend'],api.calls[offset:])
    result=dict(case=case,rows=rows,server=server)
    save(attempt/'result.json',result)
    save(dest/'accepted.json',dict(lock=stamp,digest=digest(result),file=attempt.name+'/result.json'))


def run(root,kind,backend='scale',formal=False,*,overview_only=False):
    if not __debug__:
        raise RuntimeError('Assertions required')
    if kind not in KINDS or backend not in MODES or (backend=='light' and (formal or kind!='controlled')):
        raise ValueError('Unsupported design cell')
    spec=release.verify(root,formal)
    cases=(overview_schedule if overview_only else schedule)(root,kind,formal)
    folder=folder_for(root,kind,backend,formal)
    folder.mkdir(parents=True,exist_ok=True)
    manifest=verify_data(root)
    program=source_hashes(kind)
    ex,events=connect(root,folder,backend,kind!='controlled')
    api=ex.retriever
    short=None
    try:
        endpoint=read(root/'endpoints.json')[backend]
        facts=rubric(ex,events)
        freeze(folder/'rubric.json',facts)
        lock=dict(kind=kind,formal=formal,backend=backend,status=api.status,release=digest(spec),
                  endpoint={k:endpoint[k] for k in ('sources','contract','catalogs')},
                  manifest=manifest,program=program,python=platform.python_version(),
                  cases=cases,rubric=digest(facts))
        if overview_only:
            lock['diagnostic']='operating_overview'
        start=0  # Include the connection health check in the preflight receipt.
        tables=sorted(events['E16' if root.name=='heavy' else 'E14']['online_visible']['target_version_catalog']['tables'])
        schema=api.request('schema',tables=tables)
        assert set(schema['public_enums']['currency_code'])=={'CNY','USD','EUR','HKD'}
        lock['schema']=digest(schema)
        if kind=='controlled':
            checks=old._check_boundary_suite(ex,ex.contract,events)
            assert len(checks)==6 and all(x['passed'] for x in checks)
            lock['boundaries']=checks
        else:
            info=read(max(model_root(root).glob('model-*.json'),key=lambda p:p.stat().st_mtime_ns))
            client=ex.llm_client
            assert info['precision']=='BF16' and info['tp']==2 and info['cards']==client.cards
            assert not info['prefix_cache'] and info['reasoning_parser'] and not client.thinking
            assert info['model']==model.NAME and info['context']==32768 and client.output_limit==16384
            client.chat(messages=[dict(role='user',content='只回答就绪')],max_tokens=16)
            lock.update(model={k:v for k,v in info.items() if k not in ('folder','ready_seconds')},
                        temperature=0,thinking=False,max_tokens=client.output_limit,
                        context=info['context'],max_steps=16,timeout=eng.AGENT_TIMEOUT_S)
        if kind=='short':
            from .retention import loader
            short,lock['calibration']=loader(root,lock)
        check=isolated.verify(root,backend,api.calls[start:])
        save(folder/('preflight_'+str(time.time_ns())+'.json'),dict(server=check,client=api.calls[start:]))
        freeze(folder/'lock.json',lock)
        for case in cases:
            block(root,folder,lock,case,ex,events,short)
        assert spec==release.verify(root,formal) and manifest==verify_data(root) and program==source_hashes(kind)
        done=dict(lock=digest(lock),blocks=len(cases),rows=len(cases)*4)
        freeze(folder/'complete.json',done)
        log('Complete',folder.name,done)
    finally:
        api.close()


if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('root',type=Path)
    p.add_argument('kind',choices=KINDS)
    p.add_argument('--backend',choices=MODES,default='scale')
    p.add_argument('--formal',action='store_true',help='Four rounds, separate output. Default is smoke only.')
    p.add_argument('--overview-only',action='store_true',help='Single-round overview checks only')
    args=p.parse_args()
    run(args.root.resolve(),args.kind,args.backend,args.formal,overview_only=args.overview_only)
