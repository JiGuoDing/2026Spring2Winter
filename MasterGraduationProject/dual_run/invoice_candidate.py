"""Bind the unchanged invoice question, permission and plan to the new snapshots."""
from pathlib import Path
import sys
from . import candidate,policy_run
from .runtime import ROOT,eng,read,save


def prepare(root):
    c=root/'normal/candidate'
    d=root/'heavy/candidate'
    src=policy_run.trial.verify_data(root/'normal')
    plan=read(root/'policy_plan.json')
    assert src==plan['parent']['manifest']
    full=root/'full'
    m=read(full/'db_manifest.json')
    assert m['parent']==plan['parent'] and m['lock']==candidate.sha(root/'invoice_lock.json')
    assert m['tier']==read(root/'invoice_lock.json')['selected']
    assert m['generator']==candidate.sha(ROOT/'dual_run/invoice_data.py')
    assert m['verifier']==candidate.sha(ROOT/'dual_run/invoice_full.py')
    o=read(full/'oracle.json')
    assert o['sql_manifest']==candidate.sha(full/'db_manifest.json')
    e=read(c/'events/E16.json')
    v,z=e['online_visible'],e['eval_only']
    assert v['permission']==plan['permission']
    assert z['expected_branches_target']==z['expected_branches_v0']==['fixed','control','dynamic_contract']
    note=v['notification']
    assert note['changed_partitions']==[dict(table='fact_invoices',partition_val='2024-04')]
    assert [(x['doc_id'],x['new_ver'])for x in note['changed_docs']]==[('doc_audit_detail',2)]
    for path,steps,tag in [(v['base_db'],v['sql_steps'],'truth_v0'),
                           (v['target_db'],z['target_sql_steps'],'truth_target')]:
        facts=o['snapshots'][path]['results']
        assert len(facts)==len(steps)==len(z[tag])==7
        for s,t in zip(steps,z[tag],strict=True):
            key=s['step_id']
            entry=facts[key]
            assert key==t['step_id'] and s['sql']==entry['sql'] and t['columns']==entry['columns']
            assert entry['rows']==entry['independent'] and entry['rows']
            if not key.startswith('sql_inv_'):
                assert entry['rows']==t['rows']
            t.update(rows=entry['rows'],row_count=len(entry['rows']),
                     result_hash=eng.sha256_json(dict(columns=entry['columns'],rows=entry['rows'])))
    assert [a['step_id']for a,b in zip(z['truth_v0'],z['truth_target'])if a!=b]==['sql_inv_2024-04']
    d.mkdir(exist_ok=False)
    for orig,name in [(full,'db_manifest.json'),(full,'oracle.json'),(root,'invoice_lock.json'),
                     (c,'SCHEMA_CONTRACT.json'),(c,'docs/docs_v0.jsonl'),(c,'docs/docs_events.jsonl')]:
        p=d/name
        p.parent.mkdir(exist_ok=True)
        with p.open('xb') as f:
            f.write((orig/name).read_bytes())
    (d/'events').mkdir()
    save(d/'events/E16.json',e)
    files={p.relative_to(d).as_posix():dict(sha256=candidate.sha(p).upper(),bytes=p.stat().st_size)
           for p in d.rglob('*') if p.is_file()}
    save(d/'MANIFEST.json',dict(dataset_id=root.name,source_candidate=src,files=files,file_count=len(files),
        overlay_sha256=candidate.sha(ROOT/'dual_run/candidate.py'),remote=candidate.sha(d/'db_manifest.json'),
        compiler=candidate.sha(Path(__file__)),seed=plan['seed']))
    policy_run.PolicyAudit(d.parent)
    print('candidate',m['tier'],candidate.sha(d/'MANIFEST.json'))


if __name__=='__main__':
    assert __debug__
    prepare(Path(sys.argv[1]))
