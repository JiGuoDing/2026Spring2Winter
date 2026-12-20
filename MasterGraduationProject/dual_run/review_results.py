"""Reconcile the isolated paired run and export per-task / per-pair evidence."""
from collections import Counter
import csv
import json
from pathlib import Path
import statistics
import sys
from .runtime import read,save,digest,ROOT,old,eng
from . import candidate,protocol,paired_check

METRICS=('model_s','first_s','wall_s','tool_s','turns','generated')

def flat(r,ev):
    record=r['target']
    timing,log=record['timing'],record['log']
    turns=timing['inference']
    assert abs(sum(x['latency_ms'] for x in turns)-timing['model_client_ms'])<.01
    assert abs(timing['wall_ms']-r['wall'])<.01
    assert all(x.get('cached_tokens',0)==0 and x.get('thinking',r['thinking'])==r['thinking'] for x in turns)
    assert not any(set(x.get('choice',{}).get('message',{})) & {'reasoning','reasoning_content'} for x in turns)
    assert digest(old._score_run(record,ev['eval_only']))==digest(record['score']) or 'model_failure' in log
    score=record['score']
    missing=' '.join(score['sql_missing']+score['sql_mismatched'])
    trunc=any(t.get('choice',{}).get('finish_reason')=='length' for t in turns)
    issues=[]
    if missing: issues.append('SQL')
    if score['rag_covered']!=score['rag_total']: issues.append('RAG')
    if log.get('missing_controls'): issues.append('control')
    if 'model_failure' in log: issues.append('model')
    if trunc: issues.append('length')
    if not (record.get('answer_text') or '').strip(): issues.append('empty')
    if log.get('fallbacks'): issues.append('fallback')
    steps=score['quality_pass']
    assert bool(steps)==r['steps']
    return dict(event=r['event'],arm=r['arm'],thinking=r['thinking'],steps=steps,
                issues=' '.join(issues),sql_gap=missing,rag_covered=score['rag_covered'],
                rag_total=score['rag_total'],sql_matched=score['sql_matched'],sql_total=score['sql_total'],
                reasoning_signal=sum(bool(x.get('thought_present')) for x in turns),
                turns=len(turns),generated=sum(x.get('generated',0) for x in turns),
                truncated=trunc,deferred=log.get('deferred',0),calls=r['calls'],
                warm_s=r['warm']['wall_ms']/1000,first_s=turns[0]['latency_ms']/1000,
                model_s=timing['model_client_ms']/1000,wall_s=r['wall']/1000,
                tool_s=sum(x['client_ms'] for x in timing['gpu04'])/1000,
                input_hash=turns[0]['input_hash'])

def compare(a,b):
    assert (a['event'],a['arm'],a['input_hash'],a['thinking'],b['thinking'])==(
            b['event'],b['arm'],b['input_hash'],False,True)
    result=dict(event=a['event'],arm=a['arm'],off_pass=a['steps'],on_pass=b['steps'])
    for k in METRICS:
        result.update({k+'_off':a[k],k+'_on':b[k],k+'_delta':b[k]-a[k],
                       k+'_pct':(100*(b[k]-a[k])/a[k]) if a[k] else None})
    return result

def stats(pairs):
    if not pairs:
        return {'pairs':0}
    out=dict(pairs=len(pairs),off=sum(p['off_pass'] for p in pairs),on=sum(p['on_pass'] for p in pairs),
             improved=sum(p['on_pass'] and not p['off_pass'] for p in pairs),
             regressed=sum(not p['on_pass'] and p['off_pass'] for p in pairs))
    for key in METRICS:
        out[key]={}
        for suffix in ('off','on','delta','pct'):
            values=[r[key+'_'+suffix] for r in pairs if r[key+'_'+suffix] is not None]
            out[key][suffix]=round(statistics.median(values),4) if values else None
    return out

def export(path,rows):
    with path.open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)

def collect(root,partial=False):
    folder=root/'paired'
    lock=read(folder/'lock.json')
    stamp=digest(lock)
    assert lock['pairs']==paired_check.schedule()
    assert candidate.sha(root/'candidate'/'MANIFEST.json')==lock['manifest']
    events=candidate.load(root/'candidate')[-1]
    rows,pairs,seen=[],[],set()
    for idx,case in enumerate(lock['pairs'],1):
        key,arm=case['event'],case['arm']
        path=folder/f'{idx:02d}-{key}-{arm}'
        if partial and not (path/'accepted.json').exists():
            continue
        ref=read(path/'accepted.json')
        data=read(path/ref['file'])
        assert digest(data)==ref['digest'] and ref['lock']==stamp
        assert [x['thinking'] for x in data['rows']]==case['modes']
        calls={}
        pair={}
        for r in data['rows']:
            assert r['arm']==arm and r['event']==key and r['lock']==stamp
            for segment in (r['warm'],r['target']['timing']):
                for x in segment['gpu04']:
                    assert x['id'] not in seen
                    seen.add(x['id'])
                    calls[x['id']]=(x['tool'],x['service_ms'])
            pair[r['thinking']]=flat(r,events[key])
        assert len(calls)==len(data['server']) and calls=={x['id']:(x['tool'],x['service_ms']) for x in data['server']}
        rows.extend((pair[False],pair[True]))
        pairs.append(compare(pair[False],pair[True]))
    return rows,pairs,len(seen)

def report(root):
    rows,pairs,n=collect(root)
    assert len(rows)==66 and len(pairs)==33 and read(root/'paired/complete.json')['pairs']==33
    groups={'full18':pairs[:18]}
    for arm in eng.ARMS_ALL:
        groups[arm]=[p for p in pairs if p['arm']==arm and p['event'] in protocol.SMOKE]
        assert len(groups[arm])==5
    summary={'trace_count':n,'groups':{},'modes':{}}
    for k,v in groups.items():
        both=[r for r in v if r['on_pass'] and r['off_pass']]
        summary['groups'][k]=dict(all=stats(v),both=stats(both))
    for mode in (False,True):
        subset=[x for x in rows if x['thinking']==mode]
        summary['modes'][str(mode)]=dict(steps=sum(x['steps'] for x in subset),
             truncated=sum(x['truncated'] for x in subset),signal=sum(x['reasoning_signal']>0 for x in subset),
             deferred=sum(x['deferred'] for x in subset),requests=sum(x['turns'] for x in subset),
             issues=dict(Counter(k for r in subset for k in r['issues'].split())))
    export(root/'tasks.csv',rows)
    export(root/'pairs.csv',pairs)
    save(root/'summary.json',summary)
    print('verified',n,summary['modes'],summary['groups']['full18'])

if __name__=='__main__':
    report(Path(sys.argv[1]))
