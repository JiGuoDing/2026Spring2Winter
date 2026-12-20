"""Paired trials. Every attempt is immutable. Commit one complete four-way block at a time."""
import argparse
import datetime
import hashlib
import json
import subprocess
import time
from pathlib import Path
from .runtime import (EXP, ROOT, TransportError, append, clock, digest, elapsed, eng,
                      engine, old, read, save, verify_logs)

SMOKE = ['E01','E06','E11','E15','E18']
COMP = {'T1':'E01','T2':'E04','T5':'E13','T6':'E16'}
STRATEGIES = ('independent','path','unified_gdsf_cover','unified_gdsf_avoided')


def rotate(arms, i):
    return arms[i%len(arms):]+arms[:i%len(arms)]


def facts(ex, ev, base=False):
    ov, eo = ev['online_visible'], ev['eval_only']
    docs = eng.build_active_docs(ex.docs_v0, [] if base else ex.docs_by_eid.get(ov['event_id'],[]))
    expected = ({s['step_id']:[d['doc_id'] for d in docs
                              if ex.retriever.matches_filter(d,s['rag_filters'])]
                 for s in ov['rag_steps']} if base else eo['expected_doc_hits_target'])
    assert all(expected.values())
    ids = {d for step in expected.values() for d in step}
    return dict(question=ov['question'],sql=eo['truth_v0' if base else 'truth_target'],
                queries=ov['sql_steps'] if base else eo['target_sql_steps'],
                branches=eo['expected_branches_v0' if base else 'expected_branches_target'],
                documents={d['doc_id']:d for d in docs if d['doc_id'] in ids},expected=expected)


def grade(ex, ev, record, base=False):
    rubric = facts(ex,ev,base)
    ov = ev['online_visible']
    sc = old._score_run(record,ev['eval_only'],use_base_truth=base,
                        base_rag_expected=rubric['expected'] if base else None)
    docs = eng.build_active_docs(ex.docs_v0, [] if base else ex.docs_by_eid.get(ov['event_id'],[]))
    by_id = {d['doc_id']:d for d in docs}
    for result in record['rag_results'].values():
        for item in result['items']:
            doc = by_id.get(item['doc_id'])
            allowed = eng.PRIV_MAP[item['permission']] <= eng.PRIV_MAP[ov['permission']]
            valid = (item['version']==doc['version'] and
                     any(c['chunk_id']==item['chunk_id'] and c['text']==item['text']
                         for c in doc['chunks'])) if doc else (
                     item.get('source')=='reference' and item['version']==1)
            if not allowed or not valid:
                raise TransportError('permission or evidence version violation')
    sc['quality_pass'] = sc['quality_pass'] and 'model_failure' not in record['log']
    record['score'] = sc
    return sc['quality_pass']


def one_event(ex, ev, arm):
    ov = ev['online_visible']
    state, warm = ex.prepare(ov,arm)
    delivery = ex.deliver(ov,state)
    passed = grade(ex,ev,delivery)
    calls = delivery['timing']['gpu04']
    return dict(task=ov['task_id'],structure=ov['structure_type'],arm=arm,target=delivery,
                warm=warm,steps=passed,wall=delivery['timing']['wall_ms'],
                inclusive=delivery['timing']['wall_ms']+warm['wall_ms'],
                calls=sum(c['tool'] in ('rag','sql') for c in calls))


def fingerprint(ex, events, root, short):
    files = [*EXP.glob('*.py'), *EXP.glob('*.json'), *EXP.glob('events/*.json'),
             *EXP.glob('docs/*.jsonl'), *ROOT.glob('sim/*.py'),ROOT/'dataset/costs/deployment_profiles.json',
             ROOT/'dataset/db/executor.py', root/'requirements.lock']
    names = ['runtime','protocol','model']
    if short:
        names.append('retention')
        files.append(root/'precalibration/lock.json')
    files += [Path(__file__).with_name(n+'.py') for n in names]
    return dict(backend=ex.retriever.status, model='gemma-4-26b-a4b',dtype='BF16',tp=2,cards=ex.llm_client.cards,
                prefix=False,thinking=False,temperature=0,max_tokens=ex.llm_client.output_limit,max_steps=16,context=32768,
                strategies=STRATEGIES if short else eng.ARMS_ALL,
                files={p.relative_to(ROOT).as_posix():hashlib.sha256(p.read_bytes()).hexdigest()
                       for p in files},rubric={eid+suffix:facts(ex,ev,base)
                       for eid,ev in events.items() for suffix,base in [('',False),('/v0',True)]})


def block(ex, events, folder, subject, idx, arms, stamp, fn):
    work = folder/f'{subject}_r{idx+1}'
    work.mkdir(exist_ok=True)
    commit = work/'accepted.json'
    if commit.exists():
        accepted = read(commit)
        if accepted['lock']!=stamp or digest(read(work/accepted['file']))!=accepted['sha256']:
            raise ValueError('Corrupt prior block')
        return
    trial = work/str(time.time_ns())
    trial.mkdir()
    rows = []
    start = len(ex.retriever.calls)
    for pos,arm in enumerate(rotate(arms,idx)):
        tick = clock()
        row = fn(arm)
        row.update(subject=subject,round=idx+1,position=pos+1,lock=stamp)
        save(trial/f'{pos+1}.json',row)
        rows.append(row)
        print(datetime.datetime.now().isoformat(timespec='seconds'),subject,idx+1,arm,
              'steps',row['steps'],'calls',row['calls'],'ms',round(row['wall']),flush=True)
        if elapsed(tick) < row['wall']-2:
            raise TransportError('timer mismatch')
    if arms == eng.ARMS_ALL:
        hashes = {r['target']['timing']['inference'][0].get('input_hash') for r in rows}
        if len(hashes)!=1:
            raise TransportError('inconsistent first prompt')
    server = verify_logs(ex.retriever.calls[start:])
    result = dict(rows=rows,server=server)
    save(trial/'result.json',result)
    save(commit,dict(lock=stamp,file=trial.name+'/result.json',sha256=digest(result)))


def run(root, phase, short):
    folder = root/phase
    folder.mkdir(parents=True,exist_ok=True)
    formal = phase.startswith('formal')
    for retry in range(4):
        ex, events = engine(root,folder)
        try:
            smoke = not formal
            lock = fingerprint(ex,events,root,short)
            lock.update(phase=phase, rounds=1 if smoke else 4)
            stamp = digest(lock)
            if (folder/'lock.json').exists():
                if digest(read(folder/'lock.json'))!=stamp:
                    raise ValueError('configuration drift; use a fresh phase')
            else:
                save(folder/'lock.json',lock)
            ex.llm_client.chat(messages=[{'role':'user','content':'仅回答就绪'}],max_tokens=16)
            if short:
                from .retention import one_short
                cal = read(root/'precalibration/lock.json')
                if cal['backend']!=ex.retriever.status:
                    raise TransportError('calibration backend changed')
                cases = {s['stream_id']:s for s in read(EXP/'short_streams.json')['streams']}
                arms = STRATEGIES
            else:
                cases = {k:events[k] for k in (SMOKE if smoke else sorted(events))}
                arms = eng.ARMS_ALL
            for subject,case in cases.items():
                for idx in range(lock['rounds']):
                    def execute(arm):
                        if short:
                            return one_short(ex,events,case,arm,cal)
                        return one_event(ex,case,arm)
                    block(ex,events,folder,subject,idx,arms,stamp,execute)
            save(folder/'complete.json',dict(lock=stamp,rows=len(cases)*4*lock['rounds']))
            return
        except (TransportError,OSError,subprocess.SubprocessError) as exc:
            append(folder/'interruptions.jsonl',dict(time=time.time(),reason=str(exc)))
            if retry==3 or 'violation' in str(exc) or 'inconsistent' in str(exc):
                raise
            time.sleep(10)
        finally:
            ex.retriever.close()


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('root',type=Path)
    parser.add_argument('phase')
    args=parser.parse_args()
    run(args.root.resolve(),args.phase,'short' in args.phase)
