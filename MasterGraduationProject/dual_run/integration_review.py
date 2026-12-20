"""Verify, package and reconstruct the one-round engineering checks only."""
import argparse
from collections import Counter
import csv
import hashlib
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED
from . import experiment3 as trial,release,trial_audit,trial_report,trial_evidence
from .runtime import ROOT,read,save,digest
from .candidate import sha


def unpack(archive,folder):
    folder.mkdir(parents=True,exist_ok=False)
    with ZipFile(archive) as z:
        assert z.testzip() is None
        checks=z.read('evidence.sha256').decode().splitlines()
        assert len(z.namelist())==len(set(z.namelist()))==len(checks)+1
        for line in checks:
            h,name=line.split('  ',1)
            p=folder/name
            assert p.resolve().is_relative_to(folder.resolve())
            payload=z.read(name)
            assert hashlib.sha256(payload).hexdigest()==h
            assert not trial_evidence.SECRET.search(payload)
            p.parent.mkdir(parents=True,exist_ok=True)
            with p.open('xb') as fp:
                fp.write(payload)
    return len(checks)


def audit(root,dest):
    spec=release.verify(root,False)
    assert not list(root.glob('formal-*'))
    heavy=spec['mode']=='heavy'
    phases=[('autonomous','scale')] if heavy else [('controlled','light'),('controlled','scale'),
                ('autonomous','scale'),('targeted','scale'),('short','scale')]
    seen=set()
    groups={}
    requests=Counter()
    arms=[]
    paired=0
    for kind,backend in phases:
        lock,_,rows=trial_audit.read_phase(root,kind,backend,False,seen)
        key=kind+'-'+backend
        assert not lock['formal'] and lock['release']==digest(spec)
        assert lock['status']['query_only'] and lock['status']['write_blocked']
        assert lock['status']['sql_timeout']==spec['profile']['timeout']
        assert lock['status']['snapshots']==len(spec['snapshots'])
        if backend=='scale':
            assert lock['status']['background']==90910
        if kind!='controlled':
            assert lock['model']['model']==trial.model.NAME and lock['model']['tp']==2
            assert lock['model']['precision']=='BF16' and lock['context']==32768
            assert not lock['thinking'] and not lock['temperature'] and not lock['model']['prefix_cache']
            assert lock['max_tokens']==16384 and lock['max_steps']==16
            arms.append(lock['model'])
        folder=trial.folder_for(root,kind,backend,False)
        for pf in folder.glob('preflight_*.json'):
            for c in read(pf)['server']:
                requests['preflight']+=1
        for r in rows:
            requests['initial']+=len(r['warm']['gpu04'])
            for _,_,t in trial_audit.deliveries(r):
                requests.update(c['tool'] for c in t['timing']['gpu04'])
        groups[key]=len(rows)
        assert len(rows)==4*len(lock['cases'])
        if kind=='controlled':
            assert len(rows)==72 and all(r['steps'] for r in rows)
            assert sum(b['passed'] for b in lock['boundaries'])==6
        paired+=len(rows)
    assert all(item==arms[0] for item in arms)
    if not heavy:
        cal=read(root/'precalibration/lock.json')
        assert len(cal['bank'])==6
        requests['calibration']=len(cal['server'])
        for record in cal['bank'].values():
            assert record['inference']['choice']['finish_reason']=='stop'
            assert record['inference']['choice']['message']['content']==record['answer']
            assert not record['inference']['thought_present'] and record['inference']['max_tokens']==16384
    assert sum(requests.values())==len(seen)
    assert paired==(4 if heavy else 192)
    sums=trial_report.build(root,dest)
    assert sums['requests_verified']==len(seen)
    assert sums['packet_count']==(4 if heavy else 64)
    assert not sums['formal']
    with (dest/'deliveries.csv').open(encoding='utf-8-sig',newline='')as f:
        rows=list(csv.DictReader(f))
    assert sum(int(r['calls']) for r in rows)==requests['sql']+requests['rag']
    counts=Counter()
    by_phase={}
    for r in rows:
        feed=by_phase.setdefault(r['phase']+'-'+r['backend'],Counter())
        feed.update(deliveries=1,steps=int(r['steps']=='True'),complete=int(r['complete']=='True'),
                    calls=int(r['calls']),reuses=int(r['verified']),truncated=int(r['truncated']=='True'))
        if r['currency_verified']:
            counts['financial_deliveries']+=1
            counts['valid_evidence']+=int(r['currency_verified']=='True')
            counts['additional_reads']+=int(r['cny_calls'])
            counts['review_flags']+=int(bool(r['finance_flags']) and r['finance_flags']!='[]')
            assert int(r['cny_calls'])<=int(r['sql'])
            assert float(r['cny_client_ms'])<=float(r['sql_ms'])+.001
            if r['hit']=='True':
                assert not int(r['calls']) and not int(r['model_turns'])
    for packet in read(dest/'anonymous.json'):
        assert not set(packet).intersection({'arm','position','round','event','lock'})
    return dict(profile=spec['mode'],manifest=spec['manifest'],formal=False,model=arms[0],
        rows=paired,groups=groups,delivery_counts=by_phase,finance=counts,requests=requests,
        total_requests=len(seen),answer_pending=sums['answer_pending'],unsafe=sums['unsafe'],
        unverified=sums['unverified'],locks=sums['locks']),seen


def tables(path):
    return {p.name:sha(p) for p in path.iterdir() if p.is_file()}


def process(directory,dest,restore=False):
    dest.mkdir(parents=True,exist_ok=False)
    seen=set()
    reports={}
    for name in ['normal','heavy']:
        if restore:
            root=dest/'inputs'/release.BATCH/name
            unpack(directory/(name+'.zip'),root)
        else:
            root=directory/name
            release.verify(root,False)
            trial_evidence.evidence(root,dest/(name+'.zip'))
        info,ids=audit(root,dest/name)
        assert not ids.intersection(seen)
        seen.update(ids)
        reports[name]=info
        if restore:
            assert tables(directory/name)==tables(dest/name)
    assert reports['normal']['model']==reports['heavy']['model']
    if restore:
        assert reports==read(directory/'acceptance.json')
    save(dest/'acceptance.json',reports)
    print('checked',len(seen),'requests, independent main and heavy reports')


def source_snapshot(dest):
    paths=set(trial.source_hashes('short'))
    paths.update('dual_run/'+name+'.py' for name in ('__init__','integration_review','test_release',
                 'replay_previous','check_recovery','policy_receipts','answer_run',
                 'overview_review','test_overview_delivery'))
    paths.update('dataset/darp_eval/exp3_multiscene/'+n+'.py' for n in
                 ('build_exp3_multiscene','verify_exp3_multiscene'))
    with ZipFile(dest,'x',compression=ZIP_DEFLATED)as z:
        for name in sorted(paths):
            payload=(ROOT/name).read_bytes()
            # Header construction in the client source uses variables, never literal keys.
            code=payload.replace(b'"Authorization": self.auth',b'').replace(
                                b'"Authorization": f"Bearer {self.api_key}"',b'')
            assert not trial_evidence.SECRET.search(code)
            z.writestr(name,payload)


if __name__=='__main__':
    assert __debug__
    parser=argparse.ArgumentParser()
    parser.add_argument('mode',choices=['export','verify'])
    parser.add_argument('directory',type=Path)
    parser.add_argument('destination',type=Path)
    args=parser.parse_args()
    process(args.directory.resolve(),args.destination.resolve(),args.mode=='verify')
    if args.mode=='export':
        source_snapshot(args.destination/'source.zip')
