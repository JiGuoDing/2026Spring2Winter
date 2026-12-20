"""One paired answer-quality check on existing immutable policy snapshots."""
import platform
import sys
import time
from pathlib import Path

from . import candidate,experiment3 as trial,isolated,model,policy_run
from .answer_delivery import GroundedGate,EvidenceClient
from .runtime import ROOT,eng,digest,read,save
from .trial_audit import read_phase
from .trial_engine import TrialEngine,rubric


def schedule(folder,kind,formal=False):
    if formal or kind!='autonomous' or folder.name not in ('normal','heavy'):
        raise ValueError('Only one autonomous integration round is available')
    events=['E16','E17','E18'] if folder.name=='normal' else ['E16']
    assert events==read(folder.parent/'scope.json')[folder.name]
    return [dict(event=e,round=1,order=list(eng.ARMS_ALL))for e in events]


def sources():
    return {**policy_run.program('autonomous'),**{name:candidate.sha(ROOT/name)
            for name in ('dual_run/answer_run.py','dual_run/answer_guard.py','dual_run/answer_delivery.py')}}


def verify(folder,seen):
    a=policy_run.PolicyAudit(folder)
    lock,facts,rows=read_phase(folder,'autonomous','scale',False,seen,schedule=schedule)
    assert lock['program']==sources() and lock['scope']==read(folder.parent/'scope.json')
    assert facts==a.facts and lock['profile']==read(folder/'policy_profile.json')
    assert all(lock['checks'].values())
    for r in rows:
        a.check(r['event'],r['target'],lock)
    return a,lock,rows


def run(folder):
    assert __debug__
    parent=folder.parent
    kind='autonomous'
    cases=schedule(folder,kind)
    out=trial.folder_for(folder,kind,'scale',False)
    out.mkdir(exist_ok=False)
    audit=policy_run.PolicyAudit(folder)
    manifest=trial.verify_data(folder)
    profile=isolated.policy_source(folder)
    contract,docs,ch,events=policy_run.load(folder/'candidate')
    api=isolated.connect(folder,out,'scale')
    try:
        client=EvidenceClient(parent)
        meta=read(next(parent.glob('model-*.json')))
        endpoint=read(folder/'endpoints.json')['scale']
        active={eng.sha256_json(docs)}|{eng.sha256_json(eng.build_active_docs(docs,x))for x in ch.values()}
        ex=TrialEngine(contract=contract,docs_v0=docs,docs_by_eid=ch,retriever=api,llm_client=client)
        ex.gate_factory=lambda online,log:GroundedGate(online,log,client)
        facts=rubric(ex,events)
        assert audit.facts==facts
        schema=api.request('schema',tables=sorted(events[cases[0]['event']]['online_visible']['base_version_catalog']['tables']))
        st=api.status
        checks=dict(documents=set(endpoint['catalogs'])==active,contract=endpoint['contract']==candidate.sha(folder/'candidate/SCHEMA_CONTRACT.json'),
                    readonly=st['query_only'] and st['write_blocked'],engine=st['executor_sha']==candidate.sha(ROOT/'dataset/db/executor.py'),
                    currency=set(schema['public_enums']['currency_code'])=={'CNY','EUR','HKD','USD'},
                    timeout=st['sql_timeout']==(15 if folder.name=='heavy' else 5),
                    model=meta['model']==model.NAME and meta['tp']==2 and meta['precision']=='BF16' and meta['cards']==client.cards,
                    generation=not meta['prefix_cache'] and meta['reasoning_parser'] and not client.thinking
                               and meta['context']==32768 and client.output_limit==16384)
        assert all(checks.values()),checks
        test=client.chat(messages=[dict(role='user',content='只回答就绪')],max_tokens=16)
        assert test['choice']['message']['content'].strip()
        lock=dict(kind=kind,backend='scale',formal=False,profile=profile,scope=read(parent/'scope.json'),
                  status=st,schema=digest(schema),manifest=manifest,program=sources(),cases=cases,python=platform.python_version(),
                  checks=checks,rubric=digest(facts),temperature=0,thinking=False,max_tokens=client.output_limit,max_steps=16,
                  model={k:v for k,v in meta.items()if k not in ('folder','ready_seconds')})
        save(out/'rubric.json',facts)
        save(out/'lock.json',lock)
        server=isolated.verify(folder,'scale',api.calls)
        save(out/f'preflight_{time.time_ns()}.json',dict(server=server,client=api.calls))
        for case in cases:
            trial.block(folder,out,lock,case,ex,events,None)
        assert lock['program']==sources() and trial.verify_data(folder)==manifest
        save(out/'complete.json',dict(lock=digest(lock),blocks=len(cases),rows=len(cases)*4))
    finally:
        api.close()
    _,_,rows=verify(folder,set())
    print(folder.name,len(rows),sum(r['steps']for r in rows))


if __name__=='__main__':
    run(Path(sys.argv[1]).resolve()/sys.argv[2])
