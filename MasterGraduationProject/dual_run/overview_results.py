"""Offline per-request verification and paired summaries for the overview diagnostic."""
from collections import Counter
import csv
import io
import json
from pathlib import Path
import sys
from zipfile import ZipFile, ZIP_DEFLATED
from . import candidate, review_results as result
from .overview_check import BASE, EVENTS, setup, check_inputs
from .overview_gate import FixedOverviewGate
from .overview_policy import OverviewGate
from .overview_followup import notice_lock
from .diagnostic_archive import verify_program
from .dependencies import Gate
from .runtime import read, save, digest, eng


def baseline():
    with ZipFile(BASE) as z:
        rows=csv.DictReader(io.StringIO(z.read('tasks.csv').decode('utf-8-sig')))
        return {(x['event'],x['arm'],x['thinking']=='True'):x for x in rows if x['event'] in EVENTS}


def ordering(r,v,policy_class):
    gate,legacy=policy_class(v,{}),Gate(v,{})
    t=r['target']
    seen=iter(t['log']['ordering'])
    freed=[]
    for turn,msg in enumerate(t['timing']['inference'],1):
        for call in msg['choice']['message'].get('tool_calls') or []:
            fn=call['function']
            try:
                args=json.loads(fn['arguments'])
            except (ValueError,TypeError):
                continue
            entry=next(seen)
            for policy in gate,legacy:
                policy.done=set(entry['ready'])
                policy.turn=turn
                policy.defer(fn['name'],args)
            assert gate.log['ordering'][-1]==entry
            if legacy.log['ordering'][-1]['wait'] and not entry['wait']:
                assert gate.fixed(fn['name'],args) or (isinstance(gate,OverviewGate)
                       and gate._original_dynamic(fn['name'],args)
                       and gate.controls-gate.done=={'ops/warehouse_exception'})
                freed.append(entry['step'])
    assert next(seen,None) is None
    assert gate.log['deferred']==t['log']['deferred']
    assert gate.log.get('fixed_before_control',[])==t['log'].get('fixed_before_control',[])
    return dict(early=' '.join(freed),held=' '.join(x['step'] for x in t['log']['ordering'] if x['wait']),
                controls_missing=' '.join(t['log'].get('missing_controls',())))


def collect(root,partial=False):
    folder=root/'overview'
    lock=read(folder/'lock.json')
    followup=lock['kind']=='overview_notice'
    if lock['max_tokens']==4096:
        # Read the pre-upgrade receipt, without applying it to any new run.
        name='notice' if followup else 'fixed'
        ref=BASE.parent.parent/'exp3_overview_20261219'/name/'evidence.zip'
        expected={'notice':'628631874ebc08843a41bb652dcdb4557a81e65e910644fc2ca7c24832553882',
                  'fixed':'3e5ae413887f5402970559275555c6b4906c5cbec0864e6dbfc2360158771835'}
        assert candidate.sha(ref)==expected[name]
        with ZipFile(ref) as z:
            assert lock==json.loads(z.read('overview/lock.json'))
        verify_program(lock)
        assert candidate.sha(root/'candidate/MANIFEST.json')==lock['manifest']
        for name,meta in read(root/'candidate/MANIFEST.json')['files'].items():
            assert candidate.sha(root/'candidate'/name).upper()==meta['sha256']
    else:
        assert lock==(notice_lock(root,lock['event']) if followup else check_inputs(root,setup()))
    assert candidate.sha(folder/'schema.json')==lock['public_schema']
    assert [t['thought_present'] for t in read(folder/'probe.json')]==[False,True]
    events=candidate.load(root/'candidate')[-1]
    old=baseline()
    rows,pairs,matched,files=[],[],[],[]
    calls=set()
    for i,job in enumerate(lock['pairs'],1):
        e,arm=job['event'],job['arm']
        receipt=folder/f'{i:02d}-{e}-{arm}'/'accepted.json'
        if partial and not receipt.exists():
            continue
        ref=read(receipt)
        path=receipt.parent/ref['file']
        data=read(path)
        session=read(path.parent/'session.json')
        assert all(session['model'][k]==v for k,v in lock['model'].items())
        for m,meta in lock['endpoints'].items():
            assert all(session['endpoints'][m][k]==v for k,v in meta.items())
        assert ref['digest']==digest(data) and ref['lock']==digest(lock)
        assert [r['thinking'] for r in data['rows']]==job['modes']
        files.extend([receipt,path,path.parent/'session.json'])
        remote={}
        mode={}
        for r in data['rows']:
            flag=r['thinking']
            assert (e,arm,ref['lock'])==(r['event'],r['arm'],r['lock'])
            assert read(path.parent/(str(flag)+'.json'))==r
            for segment in (r['warm'],r['target']['timing']):
                for c in segment['gpu04']:
                    assert c['id'] not in calls
                    calls.add(c['id'])
                    remote[c['id']]=(c['tool'],c['service_ms'])
            x=result.flat(r,events[e])
            x.update(ordering(r,events[e]['online_visible'],OverviewGate if followup else FixedOverviewGate))
            x['finish']=r['target']['timing']['inference'][-1]['choice']['finish_reason']
            x['complete_steps']=bool(x['steps'] and not x['truncated'] and x['finish']=='stop'
                                     and r['target']['answer_text'].strip())
            x['answer_hash']=digest(r['target']['answer_text'])
            assert x['input_hash']==old[e,'Full-Reexec',flag]['input_hash']
            if not flag:
                assert not x['reasoning_signal']
            mode[flag]=x
        assert len(data['server'])==len(remote)
        assert remote=={c['id']:(c['tool'],c['service_ms']) for c in data['server']}
        rows.extend([mode[False],mode[True]])
        pairs.append(result.compare(mode[False],mode[True]))
        for flag in [False,True]:
            if (e,arm,flag) not in old:
                continue
            a,b=old[e,arm,flag],mode[flag]
            m=dict(event=e,arm=arm,thinking=flag,before=a['steps']=='True',after=b['steps'],
                   old_gap=a['sql_gap'],new_gap=b['sql_gap'])
            for k in ('deferred','calls','model_s','wall_s','turns'):
                m[k+'_old']=float(a[k])
                m[k+'_new']=b[k]
                m[k+'_delta']=b[k]-float(a[k])
            matched.append(m)
    if not partial:
        count=4 if followup else 12
        assert read(folder/'complete.json')==dict(lock=digest(lock),pairs=count,rows=count*2)
        expected=sum(2 for p in lock['pairs'] if (p['event'],p['arm'],False) in old)
        assert len(matched)==expected and len(pairs)==count and len(rows)==count*2
    return rows,pairs,matched,files,len(calls)


def summarize(rows,pairs,n):
    groups={'all':pairs}
    for e in EVENTS:
        if any(p['event']==e for p in pairs):
            groups[e]=[p for p in pairs if p['event']==e]
    for a in eng.ARMS_ALL:
        groups[a]=[p for p in pairs if p['arm']==a]
    summary=dict(verified_calls=n,groups={k:dict(all=result.stats(g),
        both=result.stats([p for p in g if p['off_pass'] and p['on_pass']])) for k,g in groups.items()})
    summary['modes']={}
    for mode in (False,True):
        subset=[r for r in rows if r['thinking']==mode]
        summary['modes'][str(mode)]=dict(steps=sum(r['steps'] for r in subset),
            complete_steps=sum(r['complete_steps'] for r in subset),
            signals=sum(bool(r['reasoning_signal']) for r in subset),
            truncated=sum(r['truncated'] for r in subset),
            calls=sum(r['calls'] for r in subset),held=sum(r['deferred'] for r in subset),
            earlier=Counter(k for r in subset for k in r['early'].split()))
    return summary


def report(root,dest):
    assert __debug__
    rows,pairs,matched,files,n=collect(root)
    summary=summarize(rows,pairs,n)
    dest.mkdir(exist_ok=False,parents=True)
    for stem,table in [('tasks',rows),('pairs',pairs),('before_after',matched)]:
        result.export(dest/(stem+'.csv'),table)
    save(dest/'summary.json',summary)
    files.extend(root/'overview'/f for f in ('lock.json','complete.json','schema.json','probe.json'))
    files.extend([root/'candidate/MANIFEST.json',root/'audit.json'])
    payload={p.relative_to(root).as_posix():p.read_bytes() for p in files}
    payload.update({p.name:p.read_bytes() for p in dest.iterdir()})
    for data in payload.values():
        assert not any(s in data for s in (b'Bearer ',b'VLLM_API_KEY',b'"reasoning":',b'"reasoning_content":',b'<|channel>thought',b'<think>'))
    with ZipFile(dest/'evidence.zip','x',compression=ZIP_DEFLATED,compresslevel=9) as z:
        for name,data in payload.items():
            z.writestr(name,data)
    with ZipFile(dest/'evidence.zip') as z:
        assert z.testzip() is None and all(z.read(k)==v for k,v in payload.items())
    print(summary['modes'],n,candidate.sha(dest/'evidence.zip'))


def combined(first,second,dest):
    """Replace the entire multi-control stratum, regardless of its scores."""
    assert __debug__
    stages=[collect(first),collect(second)]
    locks=[read(w/'overview/lock.json') for w in (first,second)]
    assert all(locks[0][k]==locks[1][k] for k in ('model','max_tokens','max_steps','temperature',
                                                  'backend','public_schema','manifest'))
    assert all(p['event']=='E13' for p in locks[1]['pairs'])
    assert len(stages[0][0])==24 and len(stages[1][0])==8
    view=candidate.load(first/'candidate')[-1]
    assert all(view[e]['online_visible']['task_id']=='T5' for e in EVENTS)
    affected={e for e in EVENTS if 'ops/warehouse_exception' in
              OverviewGate(view[e]['online_visible'],{}).controls}
    assert affected=={'E13'}
    selected=[]
    responses=set()
    for i,(tasks,_,_,files,_) in enumerate(stages):
        for f in files:
            if f.name!='result.json':
                continue
            for r in read(f)['rows']:
                if (r['event'] in affected) != bool(i):
                    continue
                # For single-control cases the final gate must reproduce
                # all actual scheduling decisions, including deferrals.
                decision=ordering(r,view[r['event']]['online_visible'],OverviewGate)
                x=next(x for x in tasks if (x['event'],x['arm'],x['thinking'])==
                       (r['event'],r['arm'],r['thinking']))
                assert all(x[k]==v for k,v in decision.items())
                selected.append(dict(x,stage=('fixed','notice')[i]))
                for segment in (r['warm'],r['target']['timing']):
                    for call in segment['gpu04']:
                        assert call['id'] not in responses
                        responses.add(call['id'])
    assert len(selected)==len({(x['event'],x['arm'],x['thinking']) for x in selected})==24
    selected.sort(key=lambda x:(x['event'],eng.ARMS_ALL.index(x['arm']),x['thinking']))
    pairs=[result.compare(a,b) for a,b in zip(selected[::2],selected[1::2],strict=True)]
    summary=summarize(selected,pairs,len(responses))
    dest.mkdir(exist_ok=False,parents=True)
    result.export(dest/'tasks.csv',selected)
    result.export(dest/'pairs.csv',pairs)
    save(dest/'summary.json',summary)
    for directory,stage in zip((first,second),('fixed','notice'),strict=True):
        report(directory,dest/stage)


if __name__=='__main__':
    if not __debug__:
        raise RuntimeError('Assertions required')
    if len(sys.argv)==4:
        combined(*map(Path,sys.argv[1:]))
    else:
        report(Path(sys.argv[1]),Path(sys.argv[2]))
