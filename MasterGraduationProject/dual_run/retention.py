"""Two-request retention experiment. The online selector sees only base objects."""
import statistics
import re
import sys
from pathlib import Path
from . import experiment3 as trial, isolated, protocol, overview_delivery
from .runtime import base_view, clock, digest, elapsed, encode, read, save, timing, eng
from .trial_engine import warm_metrics


def group(sql):
    if re.search(r'\bJOIN\b',sql,re.I):
        return 'join'
    if re.search(r'\bGROUP\s+BY\b|\(\s*SELECT\b',sql,re.I):
        return 'nested_agg'
    return 'single_table'


def payload(state):
    return {kind+'_results':{s.step_id:s.result for s in getattr(state,kind+'_by_slot').values()}
            for kind in ('rag','sql')}


def public(state):
    return dict(sql={s.step_id:[s.canonical_key[3],s.result['columns'],s.result['rows']]
                     for s in state.sql_by_slot.values()},
                rag={s.step_id:[{k:r[k] for k in ('doc_id','version','chunk_id','text','permission','source')}
                                for r in s.result['items']] for s in state.rag_by_slot.values()})


def calibrate(root):
    """Before any paired trials, generate v0 answers using actual v0 I/O only."""
    spec=trial.release.verify(root)
    folder=root/'precalibration'
    folder.mkdir(exist_ok=True)
    if (folder/'lock.json').exists():
        raise FileExistsError('Calibration already frozen')
    manifest=trial.verify_data(root)
    program=trial.source_hashes('short')
    ex,events=trial.connect(root,folder,'scale',True)
    api,client=ex.retriever,ex.llm_client
    try:
        info=read(max(root.glob('model-*.json'),key=lambda p:p.stat().st_mtime_ns))
        assert info['cards']==client.cards and info['model']==trial.model.NAME
        assert info['precision']=='BF16' and info['tp']==2 and info['context']==32768
        assert info['reasoning_parser'] and not info['prefix_cache'] and not client.thinking
        assert client.output_limit==16384
        samples={k:[] for k in ('sql','rag','response','hit')}
        bank={}
        tasks={v['target_task']:v['source_event'] for v in trial.streams(root).values()}
        tasks.update(protocol.COMP)
        for task,eid in sorted(tasks.items()):
            ov=base_view(events[eid]['online_visible'])
            assert task==ov['task_id']
            state,warm=ex.prepare(ov,'DARP')
            sqls=iter(state.sql_by_slot.values())
            for call in warm['gpu04']:
                samples[call['tool']].append(call['client_ms'])
                if call['tool']=='sql':
                    name=group(next(sqls).canonical_key[3])
                    samples.setdefault(name,[]).append(call['client_ms'])
            assert next(sqls,None) is None
            data=public(state)
            if task=='T5':
                result=overview_delivery.historical(client,ov['question'],data)
                samples['response'].append(sum(t['latency_ms'] for t in result['overview_turns']))
                bank[task]=dict(event=eid,question=ov['question'],evidence=digest(data),warm=warm,**result)
                trial.log(task,'calibrated',len(result['answer']),'cacheable',result['cacheable'])
                continue
            extra={}
            if task=='T6':
                # Base report only. This read belongs to creating the historical answer.
                # It is not a separately admitted intermediate or a hit-time SQL.
                sql=next(s['sql'] for s in ov['sql_steps'] if s['step_id']=='sql_contracts_pending')
                sql=sql.rstrip(';')+" AND currency_code = 'CNY'"
                start=clock()
                value=api.request('sql',snapshot=ov['base_db'],permission=ov['permission'],sql=sql)
                call=api.calls[-1]
                assert not value.get('error') and value['columns']==['cnt','amt'] and len(value['rows'])==1
                warm=timing(warm['gpu04']+[call],[],warm['wall_ms']+elapsed(start))
                for key in ('sql',group(sql)):
                    samples[key].append(call['client_ms'])
                extra['supplement']=dict(sql=sql,columns=value['columns'],rows=value['rows'],call=call['id'])
            prompt=[dict(role='user',content='请依据以下已经执行的查询与当前有效文档回答问题。注意数值单位、时间窗、币种与政策，勿将资料库背景当作当前规则。\n'+ov['question']+'\n'+encode(data).decode())]
            if extra:
                prompt[0]['content']+=(
                    '\n总账按月分别列示人民币笔数和金额。合同专项单列全币种原值合计，注明未折算，不能标为人民币。'
                    '只用以下人民币子集判断人民币门槛，逐项列出笔数、金额和依据。不声称已完成明细核查。\n'
                    +encode({k:v for k,v in extra['supplement'].items() if k!='call'}).decode())
            response=client.chat(messages=prompt,max_tokens=eng.AGENT_OUTPUT_LIMIT)
            text=response['choice']['message']['content']
            assert text.strip() and response['choice']['finish_reason']=='stop'
            samples['response'].append(response['latency_ms'])
            bank[task]=dict(event=eid,question=ov['question'],answer=text,evidence=digest(data),
                            warm=warm,inference=client.turns[-1],**extra)
            trial.log(task,'calibrated',len(text))
        for i in range(5):
            start=clock()
            for _ in range(10000):
                _=bank[task]['answer']
            samples['hit'].append(elapsed(start)/10000)
        costs={k:statistics.fmean(v) for k,v in samples.items()}
        backend=read(root/'endpoints.json')['scale']
        server=isolated.verify(root,'scale',api.calls)
        assert program==trial.source_hashes('short') and manifest==trial.verify_data(root)
        historical=dict(zip(('response','rag','sql'),eng._load_p3_retention_costs()))
        assert len(bank)==6 and spec==trial.release.verify(root)
        save(folder/'lock.json',dict(release=digest(spec),manifest=manifest,program=program,bank=bank,server=server,historical=historical,
             costs=costs,samples=samples,status=api.status,endpoint={k:backend[k] for k in
             ('sources','contract','catalogs')},cards=client.cards,limit=client.output_limit))
    finally:
        api.close()


def objects(states,bank):
    result={}
    for task,state in states.items():
        base=bank[task]
        view=public(state)
        if digest(view)!=base['evidence']:
            raise ValueError('Initial evidence changed '+task)
        docs,tables=set(),set()
        n=0
        for kind in ('rag','sql'):
            for s in getattr(state,kind+'_by_slot').values():
                key=task+'/'+kind+'/'+s.step_id
                n+=1
                blocks={}
                if kind=='rag':
                    docs.update(s.cited_doc_ids)
                    risk=len(s.cited_doc_ids)
                    blocks={digest(item):len(encode(item)) for item in view['rag'][s.step_id]}
                    size=256+len(encode([s.canonical_key,list(blocks)]))
                    cost_group=kind
                else:
                    tables.update(s.tables)
                    risk=len(s.tables)
                    size=192+len(encode(view['sql'][s.step_id]))
                    cost_group=group(s.canonical_key[3])
                result[key]=dict(kind=kind,task=task,size=size,blocks=blocks,group=cost_group,
                                 clean=1/(1+.15*max(1,risk)))
        if not base.get('cacheable',True):
            continue
        result[task+'/resp']=dict(kind='resp',task=task,blocks={},group='response',
            size=len(encode([base['question'],base['answer']]))+128*(n+int('supplement' in base)),
            clean=1/(1+.15*max(1,len(docs)+len(tables))))
    return result


def used(entries):
    chunks={k:size for obj in entries.values() for k,size in obj['blocks'].items()}
    return sum(x['size'] for x in entries.values())+sum(chunks.values())


def gain(key,arm,items,kept,cost):
    obj=items[key]
    resp=obj['task']+'/resp'
    def stage(x):
        if arm=='unified_gdsf_avoided':
            return cost.get(x['group'],cost['sql'])
        return cost[x['kind']]
    if obj['kind']=='resp':
        work={k:x for k,x in items.items() if x['task']==obj['task'] and k!=resp}
        if arm=='unified_gdsf_avoided':
            return max(0,cost['response']-cost['hit']+sum(
                cost['hit'] if k in kept else stage(x) for k,x in work.items()))
        total=cost['response']+sum(stage(x) for x in work.values())
        if arm=='unified_gdsf_cover':
            return max(0,total-cost['hit'])
        if arm=='path':
            total-=sum(x['clean']*stage(x) for k,x in work.items() if k in kept)
        return obj['clean']*max(0,total)
    if arm.startswith('unified_gdsf_'):
        return max(0,stage(obj)-cost['hit'])
    factor=1-items[resp]['clean'] if arm=='path' and resp in kept else 1
    return factor*obj['clean']*stage(obj)

def select(items,arm,cost):
    if arm not in protocol.STRATEGIES:
        raise ValueError(arm)
    total=used(items)
    budget=total*65//100
    history=[]
    age=0
    if arm in ('independent','path'):
        kept=items.copy()
        while used(kept)>budget:
            scores={k:gain(k,arm,items,kept,cost)/used({k:x}) for k,x in kept.items()}
            victim=min(kept,key=lambda k:(scores[k],-used({k:kept[k]}),k))
            kept.pop(victim)
            history.append(dict(removed=[victim],score=scores[victim],used=used(kept)))
    else:
        # One initial admission per object (F=1). Reject atomically like sim.gdsf.
        kept,scores={},{}
        for rank,(key,x) in enumerate(items.items()):
            size=used({key:x})
            score=age+gain(key,arm,items,kept,cost)/size
            trial_set={**kept,key:x}
            victims=[]
            commit=size<=budget
            if commit:
                for victim in sorted(kept,key=scores.get):
                    if used(trial_set)<=budget:
                        break
                    if scores[victim][0]>score:
                        commit=False
                        break
                    trial_set.pop(victim)
                    victims.append(victim)
            if commit:
                for k in victims:
                    age=scores.pop(k)[0]
                kept=trial_set
                scores[key]=(score,rank)
            history.append(dict(key=key,accepted=commit,removed=victims if commit else [],
                                score=score,age=age,used=used(kept)))
            assert used(kept)<=budget and all(v[0]>=age for v in scores.values())
    return dict(kept=sorted(kept),used_bytes=used(kept),budget_bytes=budget,
                full_bytes=total,decisions=history,objects=items)


def prune(states,kept):
    for task,state in states.items():
        for kind in ('sql','rag'):
            slots=getattr(state,kind+'_by_slot')
            canon=getattr(state,kind+'_by_canon')
            for slot,s in list(slots.items()):
                if task+'/'+kind+'/'+s.step_id not in kept:
                    slots.pop(slot)
            canon.clear()
            canon.update((s.canonical_key,s) for s in slots.values())


def run_pair(ex,events,spec,arm,cal):
    ev=events[spec['source_event']]
    a,b=spec['target_task'],spec['competing_task']
    other=events[protocol.COMP[b]]
    ov,base=ev['online_visible'],base_view(other['online_visible'])
    assert a==ov['task_id'] and b==base['task_id'] and a!=b
    target,w1=ex.prepare(ov,'DARP')
    comp,w2=ex.prepare(base,'DARP')
    states={a:target,b:comp}
    bank=cal['bank']
    assert bank[a]['question']==ov['question'] and bank[b]['question']==base['question']
    # Separate audit-only copy. No evicted result is passed back to the executor.
    proof=payload(comp)
    started=clock()
    items=objects(states,bank)
    selection=select(items,arm,cal['historical'] if arm in ('independent','path') else cal['costs'])
    kept=selection['kept']
    prune(states,kept)
    responses={task:bank[task]['answer'] for task in states if task+'/resp' in kept}
    selection_ms=elapsed(started)
    warm=warm_metrics(timing(w1['gpu04']+w2['gpu04'],[],w1['wall_ms']+w2['wall_ms']))
    warm['metadata_bytes']=w1['metadata_bytes']+w2['metadata_bytes']
    initial=digest([items,{k:[bank[k]['evidence'],bank[k]['answer']] for k in states}])
    # An update always invalidates the target answer. Only v0 can hit directly.
    responses.pop(a,None)
    first=ex.deliver(ov,target)
    pending={a+'/'+kind+'/'+step for kind,steps in first['marked'].items() for step in steps}
    valid=sorted(set(kept)-pending-{a+'/resp'})
    start=clock()
    text=responses.get(b)
    hit_ms=elapsed(start)
    if text is not None:
        second=dict(answer_text=text,timing=timing([],[],hit_ms),trace=[],marked={},**proof,
                    log=dict(sql_executed=[],rag_executed=[],sql_reused=[],rag_reused=[],
                             fallbacks=0,llm_calls=0))
        if 'supplement' in bank[b]:
            second['calibration_proof']=bank[b]['supplement']
    else:
        second=ex.deliver(base,comp,base=True)
        second['timing']['wall_ms']+=hit_ms
        second['timing']['local_residual_ms']+=hit_ms
    passed=protocol.grade(ex,ev,first)
    other_passed=protocol.grade(ex,other,second,base=True)
    wall=first['timing']['wall_ms']+second['timing']['wall_ms']
    calls=sum(c['tool'] in ('sql','rag') for r in (first,second) for c in r['timing']['gpu04'])
    return dict(task=a,second_task=b,arm=arm,target=first,competing=second,competing_resp_hit=text is not None,
                target_event=spec['source_event'],competing_event=protocol.COMP[b]+'/v0',
                initial_hash=initial,valid_after_update=valid,selection_ms=selection_ms,warm=warm,steps=passed and other_passed,
                calls=calls,wall=wall,inclusive=wall+warm['wall_ms']+selection_ms,**selection)


def loader(root,lock):
    cal=read(root/'precalibration/lock.json')
    if lock.get('release')!=cal.get('release'):
        raise ValueError('Incompatible calibration release')
    for key in ('program','manifest','status','endpoint'):
        if cal[key]!=lock[key]:
            raise ValueError('Incompatible calibration '+key)
    assert lock['model']['cards']==cal['cards'] and lock['max_tokens']==cal['limit']
    return lambda *args:run_pair(*args,cal),digest(cal)


if __name__=='__main__':
    if not __debug__:
        raise RuntimeError('Assertions required')
    calibrate(Path(sys.argv[1]).resolve())
