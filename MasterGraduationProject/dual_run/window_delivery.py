"""Export physical provenance and reconcile all calls, including probes outside signed blocks."""
from pathlib import Path
import json
import shutil
import sys
from . import candidate,isolated,experiment3
from .runtime import save,read,digest,ROOT
from .trial_report import csv_table
from .trial_audit import match_logs,read_phase,Audit
from .window_analysis import PHASES
from .window_candidate import proof

def stage(root,rep):
    c=root/'candidate'
    manifest=experiment3.verify_data(root)
    db,oracle=proof(c)
    data=rep/'manifests'
    v=rep/'verification'
    for folder in (data/'event_deltas',data/'resources',v/'truth'):
        folder.mkdir(exist_ok=False,parents=True)
    for name in ['workload_lock.json','db_manifest.json','dimensions.json','MANIFEST.json']:
        shutil.copyfile(c/name,data/name)
    for name in ['build.log','recheck.log','proof.log','refine.log','plans.log','small.log','medium.log','large.log']:
        shutil.copyfile(root/name,data/'resources'/name)
    timing={}
    for p in root.glob('full_window_*.json'):
        item=read(p)
        timing[item['task']]=dict(seconds=item['seconds'],rss_sampled_KiB=max(r[1] for r in item['samples']),
                    min_free_bytes=min(r[2]for r in item['samples']),returncode=item['code'])
        shutil.copyfile(p,data/'resources'/p.name)
    save(data/'resources/summary.json',timing)
    cfg=read(c/'dimensions.json')
    save(data/'generator_config.json',dict(batch=root.name,dates='2024-04 and Jan-Apr for returns/invoices',
            selected=read(c/'workload_lock.json'),windows=cfg['windows'],stores=400,
            source_sql='agent_scale_20261216/app/darp_eval/exp3_multiscene/db/base_v0.sqlite',
            scripts={p.name:candidate.sha(p) for p in sorted((ROOT/'dual_run').glob('window_*.py'))}))
    for p in (root/'full').glob('E*.json'):
        shutil.copyfile(p,data/'event_deltas'/p.name)
    csv_table(data/'index_inventory.csv',[dict(name=k,sql=s)for k,s in read(root/'full/index_inventory.json')])
    audit=read(root/'audit.json')
    save(v/'version_audit.json',audit['events'])
    save(v/'schema_contract.json',read(c/'SCHEMA_CONTRACT.json'))
    shutil.copyfile(c/'oracle.json',v/'oracle.json')
    shutil.copyfile(root/'verification/backend_identity.json',v/'backend_identity.json')
    a=Audit(root)
    assert digest(a.facts)==audit['facts']
    rows=[]
    for e,r in audit['events'].items():
        ev=a.events[e]
        entry=ev['online_visible']
        for suffix,label in [('/v0','base'),('','target')]:
            k=entry[label+'_db']
            facts=a.facts[e+suffix]
            for q,t in zip(facts['queries'],facts['sql'],strict=True):
                x=oracle[k]['results'][t['step_id']]
                assert x['columns']==t['columns'] and x['rows']==t['rows'] and x['sql']==q['sql']
            save(v/'truth'/f'{e}_{label}.json',dict(facts=facts,snapshot=k,sha256=db[k]['sha256'],
                    permission=entry['permission'],version=entry[label+'_version_catalog'],
                    queries=[dict(step=s['step_id'],sql_sha=digest(s['sql']),types=[
                       [type(v).__name__ for v in row]for row in z['rows']]) for s,z in zip(facts['queries'],facts['sql'],strict=True)]))
        rows.append(dict(event=e,task=entry['task_id'],permission=entry['permission'],question=entry['question'],
                    changed_tables=r['delta']['changed'],partitions=r['delta']['partitions'],
                    base_branches=a.facts[e+'/v0']['branches'],target_branches=r['branches'],evidence=r['evidence'],**r['sql']))
    csv_table(v/'event_matrix.csv',rows)
    save(rep/'status.json',dict(read(rep/'status.json'),finished=['baseline','pilot','snapshots','truth'],
                manifest=manifest,next='controlled'))


def close(root):
    all_calls=[]
    seen=set()
    counts={}
    fails=[]
    v=root/'verification'
    for phase in PHASES:
        lock,facts,rows=read_phase(root,phase,'scale',False,seen)
        assert lock['program']==experiment3.source_hashes(phase)
        counts[phase]=len(rows)
        f=experiment3.folder_for(root,phase,'scale',False)
        for sub in f.glob('*_r*'):
            if not sub.is_dir():continue
            current=read(sub/'accepted.json')['file'].split('/')[0]
            for p in sub.iterdir():
                if p.is_dir() and p.name!=current:
                    fails.append(p.relative_to(root).as_posix())
    assert list(counts.values())==[72,20,8,16]
    folders=[experiment3.folder_for(root,k,'scale',False)for k in PHASES]+[root/'precalibration',v]
    for folder in folders:
        for p in folder.glob('gpu04*jsonl'):
            all_calls.extend(json.loads(line)for line in p.read_bytes().splitlines())
    server=isolated.verify(root,'scale',all_calls)
    match_logs(all_calls,server,set())
    ids={c['id'] for c in all_calls}
    assert seen<=ids
    extra=[x for x in all_calls if x['id']not in seen]
    diagnostics={c['id'] for c in read(v/'backend_identity.json')['client']}
    unexplained=[c for c in extra if c['tool']!='health' and c['id'] not in diagnostics]
    record=dict(counts=counts,matched=len(ids),receipts=len(seen),extra=extra,
           unexplained=unexplained,unaccepted=fails,server=server)
    save(v/'reconciliation.json',record)
    print(counts,len(ids),len(seen),len(extra),len(unexplained),fails)
    assert not unexplained


if __name__=='__main__':
    if sys.argv[2]=='stage':
        stage(Path(sys.argv[1]),Path(sys.argv[3]))
    elif sys.argv[2]=='close':
        close(Path(sys.argv[1]))
    else:
        raise ValueError('Unknown step')
