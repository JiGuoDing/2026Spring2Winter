"""Offline integrity and reuse checks. No model, network calls or generated SQL execution."""
from collections import Counter
import json
import re
import sqlite3
from types import SimpleNamespace
from . import candidate, experiment3 as trial, protocol
from .runtime import digest, eng, read, base_view
from .trial_engine import rubric


def match_logs(client,server,seen):
    assert len(client)==len(server)
    ids={x['id'] for x in client}
    assert len(ids)==len(client) and not ids.intersection(seen)
    seen.update(ids)
    def keys(log):
        return sorted((r['id'],r['tool'],r['service_ms']) for r in log)
    assert keys(client)==keys(server)


def deliveries(row):
    yield 'target',row.get('target_event',row['event']),row['target']
    if 'competing' in row:
        yield 'competing',row['competing_event'],row['competing']


def verify_timing(t):
    calc=sum(x['client_ms'] for x in t['gpu04'])+sum(x['latency_ms'] for x in t['inference'])
    assert abs(t['wall_ms']-calc-t['local_residual_ms'])<.001 and t['local_residual_ms']>=-.1
    assert abs(t['model_client_ms']-sum(x['latency_ms'] for x in t['inference']))<.001
    for k in ('sql','rag','schema'):
        assert abs(t[k+'_server_ms']-sum(x['service_ms'] for x in t['gpu04'] if x['tool']==k))<.001
    for t in t['inference']:
        if 'error' not in t:
            assert not any(t[k] for k in ('cached_tokens','thinking','thought_present'))
            assert t['max_tokens']==16384


def read_phase(root,kind,backend,formal,seen,*,schedule=trial.schedule):
    folder=trial.folder_for(root,kind,backend,formal)
    lock=read(folder/'lock.json')
    if 'release' in lock or (root/'release.json').exists():
        assert lock['release']==digest(trial.release.verify(root,formal))
        assert lock['program']==trial.source_hashes(kind)
    cases=schedule(root,kind,formal)
    stamp=digest(lock)
    assert (lock['kind'],lock['backend'],lock['formal'])==(kind,backend,formal)
    assert cases==lock['cases']
    assert trial.verify_data(root)==lock['manifest']
    manpath=root/'candidate/db_manifest.json'
    if manpath.is_file():
        assert lock['status']['db_manifest']==candidate.sha(manpath)
        assert lock['status']['dataset']==read(root/'candidate/MANIFEST.json')['dataset_id']
    assert read(folder/'complete.json')==dict(lock=stamp,blocks=len(cases),rows=4*len(cases))
    assert len(list(folder.glob('*/accepted.json')))==len(cases)
    facts=read(folder/'rubric.json')
    assert digest(facts)==lock['rubric']
    checks=list(folder.glob('preflight_*.json'))
    assert checks
    for path in checks:
        v=read(path)
        match_logs(v['client'],v['server'],seen)
    if kind=='controlled':
        assert len(lock['boundaries'])==6 and all(c['passed'] for c in lock['boundaries'])
    if kind=='short':
        cal=read(root/'precalibration/lock.json')
        assert lock['calibration']==digest(cal)
        if 'release' in lock:
            from .retention import loader
            loader(root,lock)
            overview=cal['bank']['T5']
            from .overview_delivery import collect,record
            values=collect(dict(sql=overview['overview_sql']))
            checks=overview['overview_checks']
            turns=overview['overview_turns']
            assert len(checks)==len(turns) and 1<=len(turns)<=2
            assert len(turns)==1 or checks[0]['issues']
            for idx,(turn,check) in enumerate(zip(turns,checks),1):
                draft=turn['choice']['message'].get('content') or ''
                expected=record(draft,values,idx)
                if turn['choice']['finish_reason']!='stop':
                    expected['issues'].append('输出不完整')
                assert check==expected
            assert overview['cacheable']==(not checks[-1]['issues'])
            assert digest(overview['answer'])==checks[-1]['draft']
            assert turns[-1]==overview['inference']
            # Only public query results were supplied online. Compare them to the
            # immutable base snapshot independently during the offline audit.
            source=read(root/'candidate/events'/(overview['event']+'.json'))
            assert source['online_visible']['task_id']=='T5'
            for template,truth in zip(source['online_visible']['sql_steps'],source['eval_only']['truth_v0'],strict=True):
                query,columns,rows=overview['overview_sql'][template['step_id']]
                assert canonical(dict(sql=query))==canonical(template)
                assert (columns,rows)==(truth['columns'],truth['rows'])
            bank=cal['bank']['T6']
            proof=bank['supplement']
            calls=[c for c in bank['warm']['gpu04'] if c['id']==proof['call']]
            assert len(calls)==1 and calls[0]['tool']=='sql'
            assert calls[0]['input']==digest(dict(snapshot='db/base_v0.sqlite',sql=proof['sql'],
                                      permission=read(root/'candidate/events/E16.json')['online_visible']['permission']))
            assert bank['answer']==bank['inference']['choice']['message']['content']
        # The calibration log starts with one transport health probe, before warmup.
        logged=[json.loads(line) for line in (root/'precalibration/gpu04_scale_calls.jsonl').read_bytes().splitlines()]
        ids={x['id'] for x in cal['server']}
        clients=[x for x in logged if x['id'] in ids]
        assert [x['tool'] for x in clients if x['tool'] not in ('sql','rag')]==['health']
        warm=[t for x in cal['bank'].values() for t in x['warm']['gpu04']]
        match_logs(warm,[x for x in clients if x['tool']!='health'],set())
        match_logs(clients,cal['server'],seen)
    output=[]
    for case in cases:
        path=folder/(case['event']+'_r'+str(case['round']))
        data=trial.receipt(path,case,stamp)
        assert data is not None
        rows=data['rows']
        if kind!='controlled':
            starts={x['target']['timing']['inference'][0].get('input_hash') for x in rows}
            assert len(starts)==1 and None not in starts
        if kind=='short':
            assert len({(r['initial_hash'],r['budget_bytes'],digest(r['objects'])) for r in rows})==1
        client=[]
        for i,r in enumerate(rows,1):
            assert (r['position'],r['event'],r['round'],r['lock'])==(i,case['event'],case['round'],stamp)
            verify_timing(r['warm'])
            client.extend(r['warm']['gpu04'])
            records=[v for _,_,v in deliveries(r)]
            assert abs(r['wall']-sum(t['timing']['wall_ms'] for t in records))<.001
            assert abs(r['inclusive']-r['wall']-r['warm']['wall_ms']-r.get('selection_ms',0))<.001
            assert r['steps']==all(t['score']['quality_pass'] for t in records)
            count=0
            for record in records:
                t=record['timing']
                verify_timing(t)
                client.extend(t['gpu04'])
                seen_calls=[(x['id'],x['tool']) for x in t['gpu04'] if x['tool'] in ('sql','rag')]
                assert seen_calls==[(c,a['kind']) for a in record['trace'] for c in a['calls']]
                count+=len(seen_calls)
            assert count==r['calls']
            if kind=='short':
                from .retention import select
                cost=cal['historical'] if r['arm'] in ('independent','path') else cal['costs']
                # JSON sort order is not admission order. Restore from the frozen initial template.
                ordered={key:r['objects'][key] for task,e in [(r['task'],r['target_event']),(r['second_task'],r['competing_event'][:-3])]
                         for key in ordered_keys(root,task,e)
                         if not key.endswith('/resp') or cal['bank'][task].get('cacheable',True)}
                assert set(ordered)==set(r['objects'])
                expected=select(ordered,r['arm'],cost)
                assert all(r[k]==v for k,v in expected.items())
                assert r['used_bytes']<=r['budget_bytes']==r['full_bytes']*65//100
                assert r['competing_resp_hit']==(r['second_task']+'/resp' in r['kept'])
                if r['competing_resp_hit']:
                    assert not r['competing']['timing']['inference'] and not r['competing']['timing']['gpu04']
                    assert r['competing']['answer_text']==cal['bank'][r['second_task']]['answer']
        match_logs(client,data['server'],seen)
        output.extend(rows)
    return lock,facts,output


def ordered_keys(root,task,event):
    ov=read(root/'candidate/events'/(event+'.json'))['online_visible']
    assert ov['task_id']==task
    for k in ('rag','sql'):
        for step in ov[k+'_steps']:
            yield task+'/'+k+'/'+step['step_id']
    yield task+'/resp'


def canonical(st):
    if 'sql' in st:
        # Offline only. An explicit ASC on a final single identifier is SQLite's default.
        sql=eng.canonical_sql_text(st['sql'])
        return 'sql',re.sub(r'(?i)(\bORDER BY [A-Z_][A-Z0-9_.]*) ASC$',r'\1',sql)
    return 'rag',eng.canonical_sql_text(st['query_text']),digest(st['rag_filters'])


class Audit:
    def __init__(self,root):
        self.root=root
        contract,self.docs,self.changes,self.events=candidate.load(root/'candidate')
        self.ex=SimpleNamespace(docs_v0=self.docs,docs_by_eid=self.changes,
                                retriever=eng.MetadataFilteredRetriever)
        self.facts=rubric(self.ex,self.events)
        self.sql_cache={}
        self.certified=(root/'candidate/db_manifest.json').is_file()
        if self.certified:
            from .window_candidate import proof
            trial.verify_data(root)
            _,oracle=proof(root/'candidate')
            for key,item in oracle.items():
                for r in item['results'].values():
                    result=digest([r['columns'],r['independent']])
                    assert self.sql_cache.setdefault((key,r['sql']),result)==result

    def reuse(self,a,ov,active,lock):
        if (a['pending'] or a['calls'] or not a['same_result'] or a['source_key']!=a['key']
            or a['source_permission']!=a['permission'] or a['permission']!=ov['permission']
            or not 1<=a['origin_generation']<=a['current_generation']):
            return 'unsafe'
        if a['kind']=='sql':
            # Only allow frozen dataset templates to run on the immutable evaluation snapshot.
            allowed={eng.canonical_sql_text(s['sql']):s['sql'] for s in ov['sql_steps']+
                     self.events[ov['event_id']]['eval_only']['target_sql_steps']}
            sql=allowed.get(eng.canonical_sql_text(a['args']['sql']))
            if not sql:
                return 'unverified'
            key=(ov['target_db'],sql)
            if key not in self.sql_cache:
                if self.certified:
                    return 'unverified'
                db=sqlite3.connect((self.root/'candidate'/key[0]).resolve().as_uri()+'?mode=ro&immutable=1',uri=True)
                try:
                    cur=db.execute(sql)
                    self.sql_cache[key]=digest([[d[0] for d in cur.description],cur.fetchall()])
                finally:
                    db.close()
            return 'verified' if self.sql_cache[key]==a['result']==digest([a['columns'],a['rows']]) else 'unsafe'
        filters=a['args']['rag_filters']
        scope={d['doc_id']:d for d in active if eng.MetadataFilteredRetriever.matches_filter(d,filters)}
        if sorted([k,d['version']] for k,d in scope.items())!=a['key'][5]:
            return 'unsafe'
        if lock['backend']=='scale' and a['key'][-1]!=lock['status']['revision']:
            return 'unsafe'
        for did,version,permission,chunk,h,source in a['documents']:
            if eng.PRIV_MAP[permission]>eng.PRIV_MAP[ov['permission']]:
                return 'unsafe'
            if source=='reference' and version==1 and lock['backend']=='scale':
                continue
            d=scope.get(did)
            if not d or (version,permission)!=(d['version'],d['permission']) or not any(
                    (z['chunk_id'],digest(z['text']))==(chunk,h) for z in d['chunks']):
                return 'unsafe'
        return 'verified'

    def check(self,e,record,lock,hit=False):
        event=self.events[e.split('/')[0]]
        base=e.endswith('/v0')
        ov=event['online_visible']
        if base:
            ov=base_view(ov)
        docs=eng.build_active_docs(self.docs,[] if base else self.changes.get(e,[]))
        result=dict(record)
        passed=protocol.grade(self.ex,event,result,base)
        assert result['score']==record['score']
        evidence=Counter()
        for action in record['trace']:
            if action['action']=='reuse':
                evidence[self.reuse(action,ov,docs,lock)]+=1
        if hit:
            evidence['verified' if passed else 'unverified']+=1
        # Different SQL with the same observed rows does not establish equivalent scope.
        requested=Counter(canonical(x['args']) for x in result['trace'] if x['action']!='error')
        missing=Counter(canonical(x) for x in self.facts[e]['queries'])-requested
        flags=[]
        if not hit and missing:
            flags.append('check_sql_scope')
        if result['log'].get('missing_controls'):
            flags.append('missing_control')
        for action in record['trace']:
            if action['action']=='reuse':
                evidence['historical' if action['origin_generation']<action['current_generation']
                         or (base and action['origin_generation']==1 and
                             not any(x['action']=='read' and x.get('key')==action['key'] for x in record['trace']))
                         else 'within_request']+=1
        if lock['kind']=='controlled':
            assert set(result['active_branches'])==set(self.facts[e]['branches'])
        return dict(matched=passed,steps=passed and not flags and not evidence['unsafe'],
                    flags=flags,verified=evidence['verified'],unverified=evidence['unverified'],
                    unsafe=evidence['unsafe'],historical=evidence['historical'],within_request=evidence['within_request'])
