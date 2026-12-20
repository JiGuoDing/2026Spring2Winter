"""Offline checks for financial evidence. Never imported by the model client."""
import re
from .runtime import read, digest
from .trial_audit import canonical


def reference(facts,truth):
    """Extend only the contract branch, leaving the original fixed-plan rubric intact."""
    contract=next((q for q in facts['queries'] if q['step_id']=='sql_contracts_pending'),None)
    if not contract:
        return facts
    _,n,cents,_=next(r for r in truth['rows'] if r[0]=='CNY')
    q=dict(contract,step_id='contract_cny_check',sql=contract['sql'].rstrip(';')+" AND currency_code = 'CNY'")
    value=dict(step_id=q['step_id'],columns=['cnt','amt'],rows=[[n,cents/100]],row_count=1)
    return dict(facts,queries=[*facts['queries'],q],sql=[*facts['sql'],value],
                threshold_basis='人民币子集与 50,000 元比较。全币种原值不折算。')


def assess(root,event,t,packet,hit):
    from .answer_audit import supplemental,verify_text
    truth=read(root/'verification/currency.json')
    ref=packet['reference']
    contract='threshold_basis' in ref
    history=None
    if hit and contract:
        history=read(root/'precalibration/lock.json')['bank']['T6']['supplement']
        assert history==t['calibration_proof']
        packet['submitted_sql'].append(history['sql'])
    traces=[a for a in t['trace'] if a['kind']=='sql' and 'fact_contracts' in a['args']['sql'].lower()]
    selected=[x for x in traces if 'currency_code' in x['args']['sql'].lower()]
    if contract:
        if hit:
            good=(canonical(history)==canonical(ref['queries'][-1]) and
                  history['rows']==ref['sql'][-1]['rows'] and history['columns']==['cnt','amt'])
        else:
            cny,mixed,_=supplemental(t,truth)
            good=cny and mixed
    else:
        good=not traces
    ids={i for a in selected for i in a['calls']}
    calls=[c for c in t['timing']['gpu04'] if c['id'] in ids]
    assert len(calls)==len(ids) and all(c['tool']=='sql' for c in calls)
    flags=[] if event.endswith('/v0') else verify_text(event,t['answer_text'],truth,packet)
    if not good:
        flags.append('missing_or_invalid_currency_evidence' if contract else 'retired_contract_query')
    packet['finance_checks']=dict(evidence_ok=good,review_flags=flags)
    return dict(currency_required=contract,currency_verified=good,
                cny_calls=len(calls),cny_client_ms=sum(c['client_ms'] for c in calls),
                finance_flags=flags)
