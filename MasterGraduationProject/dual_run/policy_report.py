"""Read-only audit of the policy integration, with rebuilding from portable receipts."""
from pathlib import Path
from collections import Counter
import re
import sys
from . import policy_calibration,policy_history,policy_receipts
from .runtime import read,save,digest
from .trial_audit import canonical
from .trial_report import flatten,summarize,paired,attribution,csv_table,grouping,COMPARE
from .window_analysis import contrast


def answer_flags(facts,p):
    notes=[]
    text=p['answer'].replace(',','').replace('*','')
    if p['unit_flags']:
        notes.append('record_unit')
    if p['unmatched_values']:
        notes.append('number_format_or_missing')
    if '全币种' in facts['question']:
        for statement in facts['sql']:
            if statement['step_id'] not in ('sql_contracts_pending','sql_payments_cancel'):
                continue
            value=statement['rows'][0][1]
            if re.search(re.escape(str(value))+r'\s*(?:CNY|人民币)',text,re.I):
                notes.append('currency_label')
    if '交叉复核' in text or '逐笔' in text or '逐一匹配' in text:
        notes.append('check_linkage_claim')
    return notes


def business(info,a,r):
    t=r['target']
    fact=a.facts[r['event']]
    log=t['log'].get('policy_checks',{})
    needs={k for ids in fact['expected'].values()for k in ids}
    expected={(k,fact['documents'][k]['version']) for k in needs}
    delivered=set()
    for v in t['rag_results'].values():
        for d in v['items']:
            if d.get('source')!='current':
                continue
            if d['doc_id'] in needs:
                doc=fact['documents'][d['doc_id']]
                assert any(c['text']==d['text']for c in doc['chunks'])
            delivered.add((d['doc_id'],d['version']))
    auto=info['phase']=='autonomous'
    observed={(x[3],x[4])for x in log.get('observed',[])} if auto else delivered
    assert observed<=delivered
    reasons=log.get('feedback',[])
    turns=t['timing']['inference']
    start=min((f['turn']for f in reasons),default=len(turns))
    sql=[x['args']['sql']for x in t['trace']if x['kind']=='sql']
    branches={x['branch']for x in t['trace']}
    evidence=expected<=observed
    # Compare the tools actually consumed, separately from internal prefetch and branch labels.
    expected_sql=Counter(canonical(s) for s in fact['queries'] if 'sql'in s)
    used=Counter(canonical(x['args'])for x in t['trace']
                 if x['kind']=='sql' and x['step'] in t['sql_results'] and x['action']!='error')
    # A baseline may proactively revalidate an invalidated slot and later serve it again.
    consumed=set(used)==set(expected_sql) and observed==expected
    success=bool(info['steps'] and evidence and consumed and not log.get('unresolved')
                 and (info['complete'] if auto else True))
    info.update(evidence=evidence,execution_pass=success,feedback_items=len(reasons),
        corrections=int(bool(reasons) and start<len(turns)),turns_after_feedback=len(turns)-start,
        inference_after_feedback_ms=sum(x['latency_ms']for x in turns[start:]),
        initial_success=success and not reasons if auto else None,corrected_success=bool(reasons) and success if auto else None,
        ambiguous=len(log.get('ambiguous',[])),sql_native_ms=sum(x['database_ms']for x in t['timing']['gpu04']if x['tool']=='sql'),
        prompt_tokens=sum(x.get('prompt',0)for x in turns),dependency_bytes=t['timing']['dependency_bytes'],
        local_residual_ms=t['timing']['local_residual_ms'])
    calls=policy_history.model_calls(t)
    return dict(profile=info['backend'],phase=info['phase'],event=r['event'],arm=r['arm'],
        sql_matched=t['score']['sql_matched'],sql_total=t['score']['sql_total'],evidence_matched=len(expected & observed),
        evidence_total=len(expected),versions=sorted(observed),observed_scope_exact=consumed,raw_branch_tags=sorted(branches),
        raw_tags_match=branches==set(fact['branches']),prefetch=t['log'].get('before_planning',{}),
        requested_sql=[[x[1].get('sql')for x in turn if x[0]=='sql_query']for turn in calls],
        executed_or_reused=sql,feedback=reasons,ambiguous=log.get('ambiguous',[]),failure=t['log'].get('model_failure'))


def pairs(rows,phase,profile):
    for (event,),block in grouping(rows,'event').items():
        arms={r['arm']:r for r in block}
        for baseline,method in COMPARE:
            b,t=arms[baseline],arms[method]
            actual=list(contrast(phase,b,t))
            assert sum(bool(p['before_id'])for p in actual)==b['calls']
            assert sum(bool(p['after_id'])for p in actual)==t['calls']
            for tool in ('sql','rag'):
                parts=[p for p in actual if p['tool']==tool]
                removed=[p for p in parts if p['category']=='removed']
                added=[p for p in parts if p['category']=='added']
                shared=[p for p in parts if p['category']=='shared']
                delta=sum(p['delta_ms']for p in parts)
                saved=sum(p['before_ms']for p in removed)
                extra=sum(p['after_ms']for p in added)
                noise=sum(p['delta_ms']for p in shared)
                assert abs(delta-(saved-extra+noise))<1e-5
                yield [dict(backend=profile,**x)for x in parts],dict(backend=profile,phase=phase,event=event,
                    baseline=baseline,method=method,tool=tool,matched=len(shared),removed=len(removed),added=len(added),
                    skipped_steps=[x['step']for x in removed],removed_ms=saved,added_ms=extra,shared_delta_ms=noise,net_delta_ms=delta)


def prior_table(root,rows,evidence):
    baseline={(r['event'],r['arm']):r for r in read(root/'history/prior.json')}
    out=[]
    for info,observed in zip(rows,evidence,strict=True):
        if (info['backend'],info['phase'])!=('normal','autonomous'):
            continue
        k=info['event'],info['arm']
        x=baseline.get(k)
        old={} if not x else dict(source=x['kind'],receipt=x['receipt'],prior_steps=x['steps'],
            prior_calls=x['calls'],prior_wall_ms=x['wall'],prior_model_ms=x['model_ms'],prior_turns=x['turns'],
            prior_sql_matched=x['score']['sql_matched'],prior_rag_covered=x['score']['rag_covered'],prior_sql=x['sql'],
            prior_docs=x['docs'],delta_model_ms=info['model_ms']-x['model_ms'],delta_turns=info['model_turns']-x['turns'],
            delta_wall_ms=info['wall_ms']-x['wall'],delta_calls=info['calls']-x['calls'])
        out.append(dict(event=k[0],arm=k[1],has_prior=x is not None,**old,after_steps=info['steps'],
            initial_success=info['initial_success'],corrected_success=info['corrected_success'],
            model_ms=info['model_ms'],calls=info['calls'],wall_ms=info['wall_ms'],turns=info['model_turns'],
            observed=observed['versions'],after_sql=observed['executed_or_reused'],feedback=observed['feedback']))
    return out

def compile_rows(root,profiles):
    rows,details,trace,comparison,raw,attributed,evidence,screen=[],[],[],[],[],[],[],[]
    packets={}
    seen=set()
    locks={}
    for profile in profiles:
        d=root/profile
        phases,ids=policy_receipts.check(d)
        assert not seen.intersection(ids)
        seen.update(ids)
        for phase,(a,lock,items)in phases.items():
            locks[f'{profile}_{phase}']=digest(lock)
            for r in items:
                info=flatten(a,lock,r,packets,{},details)
                info['backend']=details[-1]['backend']=profile
                meta=dict(backend=profile,phase=phase,arm=r['arm'],event=r['event'])
                evidence.append(business(info,a,r))
                token=details[-1]['review']
                if token:
                    p=packets[token]
                    flags=answer_flags(a.facts[r['event']],p)
                    screen.append(dict(**meta,id=token,answer_hash=digest(p['answer']),complete=p['complete'],
                        flags=flags,unmatched=p['unmatched_values'],independent_decision='pending'))
                rows.append(info)
                t=r['target']
                timing=t['timing']['gpu04']
                by_id={x['id']:x for x in timing}
                for x in t['trace']:
                    for key in x['calls']or[None]:
                        c=by_id.get(key,{})
                        trace.append(dict(**meta,kind=x['kind'],branch=x['branch'],step=x['step'],action=x['action'],
                            origin=x.get('origin'),permission=x.get('permission'),id=key,sql=x['args'].get('sql'),
                            query=x['args'].get('query_text'),native_ms=c.get('database_ms'),
                            service_ms=c.get('service_ms'),client_ms=c.get('client_ms')))
            for parts,summary in pairs(items,phase,profile):
                raw.extend(parts)
                comparison.append(summary)
            attributed.extend(dict(x,backend=profile)for x in attribution(items,lock,a.facts))
    totals,events,diffs=paired(rows,False)
    tables=dict(runs=rows,deliveries=details,summary=summarize(rows),pairs=diffs,effects=totals,by_event=events,
        changes=attributed,actions=trace,call_pairs=raw,work_delta=comparison,evidence=evidence,
        before_after=prior_table(root,rows,evidence),answer_screen=screen)
    return tables,packets,seen,locks


def build(root,dest):
    assert __debug__
    tables,packets,seen,locks=compile_rows(root,['normal','heavy'])
    n=len(seen)
    tables['calibration'],tables['samples']=policy_calibration.audit(root,seen)
    assert len(tables['runs'])==36 and len(packets)==28
    assert not any(root.glob('*/formal-*'))
    dest.mkdir(parents=True,exist_ok=False)
    for name,items in tables.items():
        csv_table(dest/(name+'.csv'),items)
    save(dest/'review.json',[packets[k]for k in sorted(packets)])
    info=dict(locks=locks,formal=False,requests=n,calibration_requests=len(seen)-n,events=len(tables['runs']),
        answers=len(packets),pending=sum(r['pending']or 0 for r in tables['runs']),
        executed=sum(r['execution_pass']for r in tables['runs']),
        verified=sum(r['verified']for r in tables['runs']),unsafe=sum(r['unsafe']for r in tables['runs']),
        unverified=sum(r['unverified']for r in tables['runs']),tier=read(root/'invoice_lock.json')['selected'],
        full_eligible=all(s['eligible'] for s in tables['calibration'] if s['mode']=='full'))
    save(dest/'status.json',info)
    print({k:v for k,v in info.items()if k!='locks'})


if __name__=='__main__':
    build(Path(sys.argv[1]),Path(sys.argv[2]))
