"""Reconcile just the affected overview tasks and their paired short streams."""
import argparse
from collections import Counter
from decimal import Decimal
from pathlib import Path
import re
from zipfile import ZipFile
from . import experiment3 as trial, integration_review, trial_audit, trial_evidence, trial_report
from . import overview_delivery, release
from .runtime import ROOT, read, save, digest
from .candidate import sha


LABELS={'sql_t5_sales':'销售','sql_t5_inv':'库存','sql_t5_refund':'退款'}


def screen(text,facts):
    """Independent read of frozen result columns, with no model or cache intervention."""
    lines=re.sub(r'(?<=\d)[,，](?=\d{3}(?:\D|$))','',text.replace('*','')).splitlines()
    values={}
    problems=[]
    for r in facts['sql']:
        name=LABELS.get(r['step_id'])
        if not name:
            continue
        n,x=r['rows'][0]
        values[name]=[n,x]
        # Check the two quantities within the same labeled item.
        def pair(line):
            numbers=[Decimal(v) for v in re.findall(r'(?<![0-9.+-])[+-]?\d+(?:\.\d+)?',line)]
            return any(a==n and b==Decimal(str(x)) for a,b in zip(numbers,numbers[1:]))
        # Older reports may split a section title, count and total over three rows.
        sections=[]
        for i,line in enumerate(lines):
            if name not in line:
                continue
            rows=[line]
            for more in lines[i+1:i+3]:
                if any(other in more for other in LABELS.values() if other!=name):
                    break
                rows.append(more)
            sections.append(' '.join(rows))
        if not any(pair(section) for section in sections):
            problems.append(name+'缺项或数值未对应')
    assert set(values)==set(LABELS.values())
    return values,problems


def historical():
    folder=ROOT/'docs/operations/exp3_integration_20261220_1442/evidence'
    assert sha(folder/'normal.zip')=='43b8c06d08c9a416cac480d829b0caf787a73e6817230533436fc04254132893'
    out=[]
    with ZipFile(folder/'normal.zip')as z:
        import json
        for kind,e,role in [('autonomous','E15','target'),('short','SS04','target'),('short','SS02','competing')]:
            p=f'smoke-{kind}-scale/{e}_r1/'
            ref=json.loads(z.read(p+'accepted.json'))
            block=json.loads(z.read(p+ref['file']))
            assert digest(block)==ref['digest']
            facts=json.loads(z.read(f'smoke-{kind}-scale/rubric.json'))
            for r in block['rows']:
                key=r.get(role+'_event',r['event'])
                text=r[role]['answer_text']
                values,missing=screen(text,facts[key])
                out.append(dict(kind=kind,trial=e,role=role,question=key,method=r['arm'],
                    draft=digest(text),missing=missing,issues=overview_delivery.issues(text,values)))
    return out


def build(root,dest):
    assert root.name=='normal'
    spec=release.verify(root,False)
    assert not list(root.glob('formal-*'))
    aud=trial_audit.Audit(root)
    seen=set()
    parts=[]
    packets={}
    tasks=[]
    evidence=[]
    locks=[]
    phases={}
    counts=Counter()
    calibration=read(root/'precalibration/lock.json')
    base=calibration['bank']['T5']
    counts['calibration']=len(calibration['server'])
    for kind in ['autonomous','short']:
        lock,facts,rows=trial_audit.read_phase(root,kind,'scale',False,seen,schedule=trial.overview_schedule)
        assert lock['diagnostic']=='operating_overview' and not lock['formal']
        assert lock['status']['snapshots']==9 and lock['status']['background']==90910
        assert lock['status']['query_only'] and lock['status']['write_blocked']
        assert lock['model']['model']==trial.model.NAME and lock['model']['tp']==2
        assert not lock['thinking'] and not lock['model']['prefix_cache'] and not lock['temperature']
        assert lock['model']['precision']=='BF16' and lock['max_tokens']==16384
        assert lock['context']==32768 and lock['max_steps']==16 and facts==aud.facts
        locks.append(lock)
        phases[kind]=digest(lock)
        for probe in (root/('smoke-'+kind+'-scale')).glob('preflight_*.json'):
            counts['preflight']+=len(read(probe)['server'])
        for r in rows:
            task=trial_report.flatten(aud,lock,r,packets,{},parts)
            tasks.append(task)
            counts['initial']+=len(r['warm']['gpu04'])
            for role,e,t in trial_audit.deliveries(r):
                counts.update(c['tool'] for c in t['timing']['gpu04'])
                if aud.events[e.split('/')[0]]['online_visible']['task_id']!='T5':
                    continue
                hit=role=='competing' and r['competing_resp_hit']
                checks=base['overview_checks'] if hit else t['log'].get('answer_checks',[])
                text=t.get('answer_text','')
                values,missing=screen(text,facts[e])
                flags=overview_delivery.issues(text,values)
                if hit:
                    assert base['cacheable'] and text==base['answer']
                else:
                    for check in checks:
                        draft=t['timing']['inference'][check['turn']-1]['choice']['message']['content'] or ''
                        assert check==overview_delivery.record(draft,check['values'],check['turn'])
                if text:
                    assert checks and digest(text)==checks[-1]['draft']
                ok=bool(checks and checks[-1]['values']==values and not checks[-1]['issues']
                        and not missing and not flags and text)
                evidence.append(dict(kind=kind,trial=r['event'],role=role,question=e,method=r['arm'],
                    answer_sha=digest(text),hit=hit,passed=ok,missing=missing,flags=flags,
                    corrections=0 if hit else len(t['log']['policy_checks']['feedback']),
                    current_calls=sum(c['tool'] in ('sql','rag')for c in t['timing']['gpu04']),
                    model_turns=len(t['timing']['inference'])))
    assert len(tasks)==20 and len(parts)==len(packets)==28 and len(evidence)==20
    assert all(locks[0][k]==locks[1][k] for k in ('manifest','model','status','endpoint','rubric','schema'))
    assert sum(counts.values())==len(seen)
    assert sum(r['calls']for r in tasks)==counts['sql']+counts['rag']
    assert not any(set(p).intersection({'arm','position','round','event'}) for p in packets.values())
    old=historical()
    stats=dict(formal=False,release=digest(spec),model=locks[0]['model'],locks=phases,
               previous_records=len(old),previous_texts=len({r['draft']for r in old}),
               previous_alerts=sum(bool(r['issues'])for r in old),
               executions=len(tasks),deliveries=len(parts),steps=sum(p['steps']for p in parts),
               complete=sum(p['complete']for p in parts),truncated=sum(p['truncated']for p in parts),
               pending=sum(p['pending']for p in parts),overview=len(evidence),
               overview_texts=len({r['answer_sha']for r in evidence}),
               overview_passed=sum(r['passed']for r in evidence),overview_hits=sum(r['hit']for r in evidence),
               feedback=sum(r['corrections']for r in evidence),base_turns=len(base['overview_turns']),
               base_cacheable=base['cacheable'],verified_requests=len(seen),requests=counts,
               **{k:sum(p[k]for p in parts)for k in ('verified','unsafe','unverified')})
    dest.mkdir(parents=True,exist_ok=False)
    for name,data in [('previous',old),('overview',evidence),('deliveries',parts),('tasks',tasks)]:
        trial_report.csv_table(dest/(name+'.csv'),data)
    save(dest/'anonymous.json',[packets[k]for k in sorted(packets)])
    save(dest/'review_template.json',[dict(id=k,scope='pending',answer='pending',reviewer='',basis='',
             omissions='',errors='',unsupported='')for k in sorted(packets)])
    save(dest/'results.json',stats)
    print(stats)
    return stats


if __name__=='__main__':
    assert __debug__
    p=argparse.ArgumentParser()
    p.add_argument('action',choices=('export','verify'))
    p.add_argument('source',type=Path)
    p.add_argument('destination',type=Path)
    args=p.parse_args()
    source=args.source.resolve()
    dest=args.destination.resolve()
    if args.action=='export':
        dest.mkdir(parents=True,exist_ok=False)
        trial_evidence.evidence(source,dest/'receipts.zip',overview_only=True)
        build(source,dest/'tables')
        integration_review.source_snapshot(dest/'source.zip')
    else:
        root=dest/release.BATCH/'normal'
        integration_review.unpack(source/'receipts.zip',root)
        build(root,dest/'tables')
        assert integration_review.tables(source/'tables')==integration_review.tables(dest/'tables')
        print('All seven outputs are identical.')
