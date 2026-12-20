"""Rebuild experiment-three tables and anonymous review packets from checked receipts."""
import argparse
import csv
from collections import Counter, defaultdict
from pathlib import Path
import re
from statistics import fmean, median
from . import experiment3 as trial, protocol
from .runtime import eng, digest, read, save
from .trial_audit import Audit, read_phase, deliveries, canonical

COSTS=('calls','sql','rag','backend_ms','sql_ms','rag_ms','sql_server_ms','rag_server_ms',
       'model_ms','other_ms','wall_ms','inclusive_ms','warm_ms','warm_other_ms',
       'update_ms','selection_ms','metadata_bytes','model_turns','output_tokens')
COMPARE=[(a,'DARP') for a in eng.ARMS_ALL[:-1]]+[('DepGraph-Base','DepGraph-Strong')]
SHORT=[('unified_gdsf_cover','unified_gdsf_avoided'),('independent','path')]


def ratio(value,total):
    return value/total if total else None


def csv_table(path,rows):
    columns=list(dict.fromkeys(k for row in rows for k in row))
    with path.open('x',encoding='utf-8-sig',newline='') as fp:
        writer=csv.DictWriter(fp,fieldnames=columns)
        writer.writeheader()
        writer.writerows(rows)


def review_packet(r,role,facts,t):
    turns=t['timing']['inference']
    answer=t.get('answer_text') or ''
    truncated=any(x.get('choice',{}).get('finish_reason')=='length' for x in turns)
    complete=bool(answer.strip()) and not truncated and 'model_failure' not in t['log']
    plain=answer.replace(',','').replace('，',' ').replace('*','')
    actual=re.findall(r'(-?\d+(?:\.\d+)?)\s*([%％]?)',plain)
    numbers={float(n) for n,percent in actual if not percent}
    rates={float(n) for n,percent in actual if percent}
    absent=[]
    for x in facts['sql']:
        for row in x['rows']:
            for field,v in zip(x.get('columns',['']*len(row)),row):
                if not isinstance(v,(float,int)) or v in numbers:
                    continue
                # Displaying 0.266667 as 26.67% does not mean the value was omitted.
                if field.endswith('_rate') and any(abs(v*100-p)<=.0051 for p in rates):
                    continue
                absent.append(str(v))
    units=[]
    for sql in facts['sql']:
        if sql.get('columns')==['cnt','qty_total']:
            for count,quantity in sql['rows']:
                if re.search(r'(?<![\d.])'+str(count)+r'\s*(?:件|个|台)',answer.replace('*','').replace(',','')):
                    units.append(dict(check='记录数被标为实物单位',records=count,quantity=quantity))
    identity=digest([r['lock'],r['event'],r['round'],r['position'],role,digest(answer)])[:24]
    return dict(id=identity,reference=facts,answer=answer,complete=complete,truncated=truncated,
                unmatched_values=absent,unit_flags=units,submitted_sql=[a['args']['sql'] for a in t['trace'] if a['kind']=='sql'],
                retrieved_docs=sorted({d for doc in t['rag_results'].values() for d in doc['doc_ids']}))


def decisions(path):
    out={}
    if path:
        for row in read(path):
            if row['id'] in out or row['answer'] not in ('pass','fail','pending'):
                raise ValueError('Bad or duplicate review')
            if row['scope'] not in ('pass','fail','pending'):
                raise ValueError('Invalid scope decision')
            if (row['answer'],row['scope'])!=('pending','pending') and not (
                    row['reviewer'].strip() and row['basis'].strip()):
                raise ValueError('Attribution and evidence required')
            out[row['id']]=row
    return out


def measured(t):
    time=t['timing']
    calls=time['gpu04']
    m={'wall_ms':time['wall_ms'],'model_ms':time['model_client_ms'],
       'update_ms':time.get('update_ms_included',0),'schema':sum(x['tool']=='schema' for x in calls),
       'model_turns':len(time['inference']),'output_tokens':sum(x.get('generated',0) for x in time['inference']),
       'fallbacks':t['log'].get('fallbacks',0),'deferred':t['log'].get('deferred',0),
       'failed_sql':len(t['log'].get('failed_sql',[]))}
    for k in ('sql','rag'):
        group=[x for x in calls if x['tool']==k]
        m.update({k:len(group),k+'_ms':sum(x['client_ms'] for x in group),
                  k+'_server_ms':sum(x['service_ms'] for x in group)})
    m['calls']=m['sql']+m['rag']
    m['backend_ms']=m['sql_ms']+m['rag_ms']
    m['other_ms']=m['wall_ms']-m['model_ms']-m['backend_ms']
    assert m['other_ms']>=-.1
    return m


def flatten(audit,lock,r,packets,votes,parts):
    controlled=lock['kind']=='controlled'
    event=audit.events[r.get('target_event',r['event'])]
    meta=dict(phase=lock['kind'],backend=lock['backend'],event=r['event'],task=r['task'],
              structure=event['online_visible']['structure_type'],impact=event['eval_only']['impact_type'],
              arm=r['arm'],round=r['round'],position=r['position'])
    summ=Counter()
    slices=[]
    for role,e,t in deliveries(r):
        hit=role=='competing' and r['competing_resp_hit']
        ev=audit.check(e,t,lock,hit)
        facts=audit.facts[e]
        complete=truncated=passed=dual=pending=empty=scope_pending=None
        token=None
        finance={}
        if not controlled:
            financial='release' in lock and audit.events[e.split('/')[0]]['online_visible']['task_id']=='T6'
            if financial:
                from .finance_review import reference,assess
                facts=reference(facts,read(audit.root/'verification/currency.json'))
            p=review_packet(r,role,facts,t)
            if financial:
                finance=assess(audit.root,e,t,p,hit)
            token=p['id']
            assert token not in packets
            packets[token]=p
            complete,truncated,empty=p['complete'],p['truncated'],not p['answer'].strip()
            vote=votes.get(token,dict(answer='pending',scope='pending'))
            pending=complete and vote['answer']=='pending'
            passed=complete and vote['answer']=='pass'
            scope_pending=bool(ev['flags']) and ev['matched'] and vote['scope']=='pending'
            if vote['scope']=='fail':
                ev['steps']=False
            if ev['flags']==['check_sql_scope'] and vote['scope']=='pass':
                ev['steps']=ev['matched'] and not ev['unsafe']
            if financial and not finance['currency_verified']:
                ev['steps']=False
                ev['flags'].append('invalid_financial_evidence')
            dual=passed and ev['steps'] and not ev['unverified']
        bill=measured(t)
        summ.update(bill)
        summ.update({k:ev[k] for k in ('verified','unverified','unsafe','within_request','historical')})
        supplement=int(finance.get('currency_required',False) and finance['currency_verified'])
        extra_sql=max(0,len(t['sql_results'])-t['score']['sql_matched']-supplement)
        extra_rag=max(0,len(t['rag_results'])-t['score']['rag_covered'])
        detail=dict(**meta,role=role,question=e,review=token,**ev,**bill,complete=complete,truncated=truncated,
                    empty=empty,answer=passed,dual=dual,pending=pending,scope_pending=scope_pending,hit=hit,
                    extra_sql=extra_sql,extra_rag=extra_rag,sql_matched=t['score']['sql_matched']+supplement,**finance,
                    rag_covered=t['score']['rag_covered'],inherited=len(t['log'].get('inherited_branch',[])),
                    unit_flags=len(p['unit_flags']) if not controlled else None)
        slices.append(detail)
        parts.append(detail)
    assert summ['calls']==r['calls']
    row=dict(**meta,**summ,warm_ms=r['warm']['wall_ms'],warm_other_ms=r['warm']['non_remote_ms'],
             metadata_bytes=r['warm']['metadata_bytes'],inclusive_ms=r['inclusive'],selection_ms=r.get('selection_ms',0),
             used_bytes=r.get('used_bytes'),budget_bytes=r.get('budget_bytes'),full_bytes=r.get('full_bytes'),
             resp_hit=r.get('competing_resp_hit'),matched=r['steps'],steps=all(x['steps'] for x in slices))
    for k in ('complete','answer','dual','pending','truncated','empty','scope_pending'):
        row[k]=None if controlled else (any if k in ('pending','truncated','empty','scope_pending') else all)(x[k] for x in slices)
    return row


def grouping(rows,*keys):
    result=defaultdict(list)
    for row in rows:
        result[tuple(row[k] for k in keys)].append(row)
    return result


def summarize(rows):
    out=[]
    for (phase,backend,arm),batch in grouping(rows,'phase','backend','arm').items():
        s=dict(phase=phase,backend=backend,arm=arm,n=len(batch))
        for k in ('matched','steps','complete','answer','dual','pending','scope_pending','empty','truncated',
                  'resp_hit','verified','unverified','unsafe','historical','within_request',
                  'fallbacks','failed_sql','deferred','schema'):
            s[k]=sum(r[k] for r in batch) if batch[0][k] is not None else None
        for k in ('steps','answer','dual'):
            s[k+'_rate']=ratio(s[k],s['n']) if s[k] is not None else None
        s['unsafe_rate']=ratio(s['unsafe'],s['unsafe']+s['verified']+s['unverified'])
        for k in COSTS:
            s[k]=sum(r[k] for r in batch)
        s['wall_ms_p50']=median(r['wall_ms'] for r in batch)
        s['backend_ms_p50']=median(r['backend_ms'] for r in batch)
        s['answer_finalized']=phase!='controlled' and not s['pending'] and not s['scope_pending']
        s['failed_step_ms']=sum(r['wall_ms'] for r in batch if not r['steps'])
        s['failed_delivery_ms']=None if phase=='controlled' else sum(
            r['wall_ms'] for r in batch if not r['steps'] or not r['complete'] or (not r['pending'] and not r['answer']))
        out.append(s)
    return out

def paired(rows,formal):
    totals,events,diffs=[],[],[]
    for (phase,backend),batch in grouping(rows,'phase','backend').items():
        for base,test in SHORT if phase=='short' else COMPARE:
            pairs=[]
            meta=dict(phase=phase,backend=backend,baseline=base,method=test)
            for (event,round_id),block in grouping(batch,'event','round').items():
                arms={r['arm']:r for r in block}
                assert len(arms)==4
                b,t=arms[base],arms[test]
                p=dict(**meta,event=event,round=round_id,task=t['task'],all_runs=True,
                       structure=t.get('structure'),impact=t.get('impact'))
                for k in ('steps','dual'):
                    p['both_'+k]=all(r[k] for r in (b,t))
                    p['four_'+k]=all(r[k] for r in block)
                p['excluded']=','.join(f"{x['arm']}=" + (
                    'steps' if not x['steps'] else 'review' if x['pending'] else 'answer')
                    for x in block if not x['steps'] or (phase!='controlled' and not x['dual']))
                for k in COSTS:
                    p['base_'+k]=b[k]
                    p[k]=b[k]-t[k]
                pairs.append(p)
                diffs.append(p)
            for _,group in grouping(pairs,'event').items():
                for g in ('both','four'):
                    valid=formal and len(group)==4 and all(p[g+'_dual'] for p in group)
                    for p in group:
                        p[g+'_all_rounds']=valid
            windows=['all_runs','both_steps','four_steps']
            if phase!='controlled':
                windows.extend(['both_dual','four_dual'])
                if formal:
                    windows.extend(['both_all_rounds','four_all_rounds'])
            for window in windows:
                eligible=[p for p in pairs if p[window]]
                per=[]
                for (event,),group in grouping(eligible,'event').items():
                    detail=dict(**meta,subset=window,event=event,n=len(group),task=group[0]['task'],
                                structure=group[0]['structure'],impact=group[0]['impact'])
                    for k in COSTS:
                        detail[k]=median(p[k] for p in group)
                    threshold=max(20,.03*median(p['base_wall_ms'] for p in group))
                    detail['descriptive_tie']=all(p['calls']==0 for p in group) and abs(detail['wall_ms'])<=threshold
                    per.append(detail)
                    events.append(detail)
                s=dict(**meta,subset=window,n=len(eligible),events=len(per),excluded=len(pairs)-len(eligible))
                for k in COSTS:
                    saved=sum(p[k] for p in eligible)
                    denominator=sum(p['base_'+k] for p in eligible)
                    s[k]=fmean(x[k] for x in per) if per else None
                    s[k+'_total_saved']=saved if eligible else None
                    s[k+'_fraction']=ratio(saved,denominator)
                totals.append(s)
    return totals,events,diffs


def sensitivity(events):
    results=[]
    labels=('phase','backend','baseline','method','subset')
    for group,rows in grouping(events,*labels).items():
        meta=dict(zip(labels,group))
        for key in ('task','structure','impact','exclude_task'):
            name='task' if key=='exclude_task' else key
            for category in sorted({r[name] for r in rows}):
                pick=[r for r in rows if (r[name]==category)!=(key=='exclude_task')]
                if not pick:
                    continue
                mean={k:fmean(r[k] for r in pick) for k in COSTS}
                results.append(dict(**meta,dimension=key,value=category,events=len(pick),**mean))
    return results


def attribution(rows,lock,facts):
    out=[]
    for (event,rnd),block in grouping(rows,'event','round').items():
        methods={r['arm']:r for r in block}
        for base,test in SHORT if lock['kind']=='short' else COMPARE:
            for (role,e,b),(_,_,t) in zip(deliveries(methods[base]),deliveries(methods[test]),strict=True):
                def actual(record):
                    return [x for x in record['trace'] for _ in x['calls']]
                old,new=actual(b),actual(t)
                hits=[x for x in t['trace'] if x['action']=='reuse']
                def take(actions,step):
                    for i,x in enumerate(actions):
                        if canonical(x['args'])==canonical(step['args']):
                            return actions.pop(i)
                removed=[x for x in old if take(new,x) is None]
                assert len(removed)-len(new)==len(actual(b))-len(actual(t))
                for change,items in [(1,removed),(-1,new)]:
                    for x in items:
                        hit=take(hits,x) if change==1 else None
                        if hit:
                            reason='equivalent_branch' if hit['branch']!=hit['origin_branch'] else (
                                'same_request' if hit['origin_generation']==hit['current_generation'] and role=='target'
                                else 'valid_scope')
                        elif role=='competing' and methods[test if change==1 else base]['competing_resp_hit']:
                            reason='answer_hit'
                        elif (lock['kind']=='controlled' and change==1 and base=='Full-Reexec'
                              and x['step']=='rag_t5_wh_exc' and x['step'] not in facts[e]['expected']):
                            reason='control_probe'
                        elif lock['kind']=='controlled' and change==1 and x['branch'] not in facts[e]['branches'] and x['step'] in b['marked'][x['kind']]:
                            reason='retired_branch'
                        elif lock['kind']=='controlled' and change<0 and any(
                                canonical(x['args'])==canonical(y) for y in facts[e]['queries']):
                            reason='required_read'
                        else:
                            reason='different_plan' if lock['kind']!='controlled' else 'unresolved'
                        out.append(dict(phase=lock['kind'],backend=lock['backend'],event=event,round=rnd,
                            baseline=base,method=test,role=role,delta=change,tool=x['kind'],step=x['step'],
                            branch=x['branch'],reason=reason,origin=hit and hit['origin'],key=digest(x['args']),
                            query=x['args'].get('sql',x['args'].get('query_text')),request=x['calls'][0]))
    return out


def build(root,dest,formal=False,reviews=None):
    if not __debug__:
        raise RuntimeError('Assertions required')
    phases=[('controlled','scale'),('autonomous','scale'),('short','scale')]
    integrated=(root/'release.json').is_file()
    if integrated:
        trial.release.verify(root,formal)
    if integrated and root.name=='heavy':
        phases=[('autonomous','scale')]
    elif not formal:
        if (root/'candidate/db_manifest.json').is_file():
            phases.insert(2,('targeted','scale'))
            if integrated:
                phases.insert(0,('controlled','light'))
        else:
            phases.insert(0,('controlled','light'))
    data,details,attrs=[],[],[]
    packets,seen={},set()
    if integrated and root.name=='heavy':
        from .policy_run import PolicyAudit
        audit=PolicyAudit(root)
    else:
        audit=Audit(root)
    votes=decisions(reviews)
    locks={}
    for kind,backend in phases:
        lock,facts,rows=read_phase(root,kind,backend,formal,seen)
        assert digest(facts)==digest(audit.facts)
        if backend=='scale' and locks:
            ref=locks.get('controlled-scale')
            if ref:
                assert all(lock[k]==ref[k] for k in ('schema','status','manifest','endpoint','rubric'))
                assert all(lock['program'][k]==v for k,v in ref['program'].items())
                if kind in ('short','targeted'):
                    assert lock['model']==locks['autonomous-scale']['model']
        locks[kind+'-'+backend]=lock
        data.extend(flatten(audit,lock,r,packets,votes,details) for r in rows)
        attrs.extend(attribution(rows,lock,facts))
    if votes.keys()-packets.keys():
        raise ValueError('Unrecognized review ID')
    sums=summarize(data)
    totals,events,diffs=paired(data,formal)
    dest.mkdir(parents=True,exist_ok=False)
    for name,records in [('groups',sums),('tasks',data),('deliveries',details),('comparisons',totals),
                         ('event_medians',events),('pairs',diffs),('attribution',attrs),
                         ('sensitivity',sensitivity(events))]:
        csv_table(dest/(name+'.csv'),records)
    save(dest/'anonymous.json',[packets[k] for k in sorted(packets)])
    save(dest/'review_template.json',[dict(id=k,scope='pending',answer='pending',reviewer='',basis='',
         omissions='',errors='',unsupported='') for k in sorted(packets)])
    summary=dict(formal=formal,requests_verified=len(seen),locks={k:digest(v) for k,v in locks.items()},
                 reviews=digest(votes),packet_count=len(packets),answer_pending=sum(bool(p['pending']) for p in details),
                 unsafe=sum(x['unsafe'] for x in data),unverified=sum(x['unverified'] for x in data),groups=sums)
    save(dest/'summary.json',summary)
    print('Receipts',len(data),'requests',len(seen),'answers',len(packets),'unsafe',summary['unsafe'],
          'unverified',summary['unverified'])
    if summary['unsafe']:
        raise ValueError('Unsafe reuse detected')
    return summary


if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('root',type=Path)
    p.add_argument('destination',type=Path)
    p.add_argument('--formal',action='store_true')
    p.add_argument('--reviews',type=Path)
    args=p.parse_args()
    build(args.root,args.destination,args.formal,args.reviews)
