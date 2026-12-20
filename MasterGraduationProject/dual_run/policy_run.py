"""Single-round repair and invoice integration. No formal mode."""
from pathlib import Path
import json
import platform
import sys
import time
from types import SimpleNamespace
from . import candidate,model,isolated,experiment3 as trial
from .runtime import ROOT,EXP,Client,eng,save,read,digest
from .trial_engine import TrialEngine,rubric
from .policy_guard import PolicyGate
from .trial_audit import Audit,read_phase


def load(folder):
    docs=[json.loads(s)for s in (folder/'docs/docs_v0.jsonl').read_bytes().splitlines()]
    changes={}
    for line in (folder/'docs/docs_events.jsonl').read_bytes().splitlines():
        x=json.loads(line)
        changes.setdefault(x['event_id'],[]).append(x)
    events={p.stem:read(p)for p in sorted((folder/'events').glob('E??.json'))}
    return read(folder/'SCHEMA_CONTRACT.json'),docs,changes,events


def schedule(root,kind,formal=False):
    assert not formal and kind in ('controlled','autonomous')
    cases=['E16'] if root.name=='heavy' or kind=='controlled' else ['E04','E05','E06','E16','E17','E18']
    return [dict(event=e,round=1,order=list(eng.ARMS_ALL))for e in cases]


def program(kind):
    paths=[ROOT/'dual_run'/(n+'.py')for n in ['policy_guard','policy_run','trial_audit']]
    paths.extend([EXP/'gpu04_service.py',ROOT/'dataset/db/executor.py'])
    return {**trial.source_hashes(kind),**{p.relative_to(ROOT).as_posix():candidate.sha(p) for p in paths}}


class PolicyAudit(Audit):
    def __init__(self,root):
        self.root=root
        trial.verify_data(root)
        c=root/'candidate'
        contract,self.docs,self.changes,self.events=load(c)
        self.ex=SimpleNamespace(docs_v0=self.docs,docs_by_eid=self.changes,retriever=eng.MetadataFilteredRetriever)
        self.facts=rubric(self.ex,self.events)
        self.certified=True
        self.sql_cache={}
        m=read(c/'db_manifest.json')
        o=read(c/'oracle.json')
        assert o['sql_manifest']==candidate.sha(c/'db_manifest.json')
        assert set(o['snapshots'])==set(m['snapshots'])
        for k,entry in m['snapshots'].items():
            src=o['snapshots'][k]
            assert entry['sha256']==src['sha256']
            for key,item in src['results'].items():
                assert item['rows']==item['independent'] and item['rows']
                self.sql_cache[k,item['sql']]=digest([item['columns'],item['independent']])
        for ev in self.events.values():
            v,z=ev['online_visible'],ev['eval_only']
            eng.assert_online_clean(v,set(contract['forbidden_online_keys']))
            for k,steps,facts in [(v['base_db'],v['sql_steps'],z['truth_v0']),
                                  (v['target_db'],z['target_sql_steps'],z['truth_target'])]:
                for s,t in zip(steps,facts,strict=True):
                    assert t['step_id']==s['step_id']
                    assert self.sql_cache[k,s['sql']]==digest([t['columns'],t['rows']])
                    assert t['result_hash']==eng.sha256_json(dict(columns=t['columns'],rows=t['rows']))


def audit(root,kind,seen):
    a=PolicyAudit(root)
    lock,f,rows=read_phase(root,kind,'scale',False,seen,schedule=schedule)
    assert digest(f)==digest(a.facts)
    assert lock['profile']==read(root/'policy_profile.json')
    assert lock['plan']==candidate.sha(root.parent/'policy_plan.json')
    assert lock['status']['profile']==root.name and lock['status']['sql_timeout']==lock['profile']['timeout']
    for r in rows:
        result=a.check(r['event'],r['target'],lock)
        assert not result['unsafe'] and not result['unverified'],result
        for t in (r['warm'],r['target']['timing']):
            for x in t['gpu04']:
                if x['tool']=='sql':
                    assert 0<=x['database_ms']<=x['service_ms']+0.1
    return a,lock,rows


def run(root,kind):
    assert __debug__ and root.name in ('normal','heavy')
    cases=schedule(root,kind)
    parent=root.parent
    folder=trial.folder_for(root,kind,'scale',False)
    folder.mkdir(parents=True,exist_ok=True)
    manifest=trial.verify_data(root)
    audit_data=PolicyAudit(root)
    assert all(s['event'] in audit_data.events for s in cases)
    profile=isolated.policy_source(root)
    current=program(kind)
    contract,docs,ch,events=load(root/'candidate')
    api=isolated.connect(root,folder,'scale')
    try:
        st=api.status
        endpoint=read(root/'endpoints.json')['scale']
        active={eng.sha256_json(docs)}|{eng.sha256_json(eng.build_active_docs(docs,x))for x in ch.values()}
        assert set(endpoint['catalogs'])==active
        assert candidate.sha(root/'candidate/SCHEMA_CONTRACT.json')==endpoint['contract']
        client=Client(parent) if kind=='autonomous' else None
        ex=TrialEngine(contract=contract,docs_v0=docs,docs_by_eid=ch,retriever=api,llm_client=client)
        ex.gate_factory=PolicyGate
        facts=rubric(ex,events)
        trial.freeze(folder/'rubric.json',facts)
        schema=api.request('schema',tables=sorted(events['E16']['online_visible']['base_version_catalog']['tables']))
        checks={'readonly':st['query_only'],'reject_write':st['write_blocked'],
                'engine':st['executor_sha']==candidate.sha(ROOT/'dataset/db/executor.py'),
                'enums':set(schema['public_enums']['currency_code'])=={'CNY','EUR','HKD','USD'},
                'timeout':st['sql_timeout']==(15 if root.name=='heavy' else 5),
                'manifest':st['db_manifest']==candidate.sha(root/'candidate/db_manifest.json')}
        assert all(checks.values())
        lock=dict(profile=profile,kind=kind,formal=False,backend='scale',status=st,schema=digest(schema),
                  plan=candidate.sha(parent/'policy_plan.json'),manifest=manifest,program=current,cases=cases,
                  python=platform.python_version(),rubric=digest(facts),endpoint={k:endpoint[k] for k in ('sources','contract','catalogs')},
                  boundaries=[dict(check_id=k,passed=v)for k,v in checks.items()])
        if client:
            meta=read(max(parent.glob('model-*.json'),key=lambda p:p.stat().st_mtime_ns))
            assert meta['tp']==2 and meta['precision']=='BF16' and meta['cards']==client.cards
            assert not meta['prefix_cache'] and meta['reasoning_parser'] and not client.thinking
            assert meta['context']==32768 and client.output_limit==16384 and meta['model']==model.NAME
            client.chat(messages=[dict(role='user',content='只回答就绪')],max_tokens=16)
            lock.update(model={k:v for k,v in meta.items()if k not in ('folder','ready_seconds')},
                        temperature=0,thinking=False,max_tokens=client.output_limit,max_steps=16)
        server=isolated.verify(root,'scale',api.calls)
        save(folder/f'preflight_{time.time_ns()}.json',dict(server=server,client=api.calls))
        trial.freeze(folder/'lock.json',lock)
        for case in cases:
            trial.block(root,folder,lock,case,ex,events,None)
        assert manifest==trial.verify_data(root) and current==program(kind)
        trial.freeze(folder/'complete.json',dict(lock=digest(lock),blocks=len(cases),rows=len(cases)*4))
    finally:
        api.close()
    _,_,rows=audit(root,kind,set())
    print('verified',root.name,kind,len(rows),sum(x['steps']for x in rows))


if __name__=='__main__':
    path=Path(sys.argv[1]).resolve()/sys.argv[2]
    if sys.argv[3]=='serve':
        isolated.start(path,load)
    else:
        run(path,sys.argv[3])
