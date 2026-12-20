"""Bind small local metadata and frozen truth to signed-off remote snapshot digests."""
import copy
from pathlib import Path
import shutil
import sys
from types import SimpleNamespace
from . import candidate
from .candidate import verify,sha
from .runtime import ROOT,read,save,digest,eng
from .trial_engine import rubric


def proof(folder):
    db=read(folder/'db_manifest.json')
    oracle=read(folder/'oracle.json')
    choice=read(folder/'workload_lock.json')
    assert db['n']==int(choice['selected']) and len(db['snapshots'])==9
    assert oracle['sql_manifest']==sha(folder/'db_manifest.json')
    assert oracle['templates']==sha(folder/'templates.json')==choice['template_sha']
    assert oracle['positions']==176 and db['sources']['window_db.py']==choice['builder']
    for snapshot,entry in db['snapshots'].items():
        assert entry['sha256']==oracle['snapshots'][snapshot]['sha256']
        assert len(entry['tables'])==60 and entry['integrity']=='ok' and entry['indexes']==234
        for x in oracle['snapshots'][snapshot]['results'].values():
            assert x['independent']==x['rows'] and x['rows'] and x['columns']
    return db['snapshots'],oracle['snapshots']


def changes(event,db):
    v=event['online_visible']
    n=v['notification']
    old=db[v['base_db']]['tables']
    new=db[v['target_db']]['tables']
    assert set(old)==set(new)==set(v['base_version_catalog']['tables'])
    changed=sorted(k for k in old if old[k]['hash']!=new[k]['hash'])
    assert changed==sorted(n['changed_tables'])
    catalog=copy.deepcopy(v['base_version_catalog'])
    parts=[]
    for k in changed:
        catalog['tables'][k]+=1
        a,b=old[k]['partitions'],new[k]['partitions']
        assert a.keys()==b.keys()
        for p in sorted(a):
            if a[p]!=b[p]:
                parts.append(dict(table=k,partition_val=p))
                catalog['partitions'][k][p]+=1
    assert n['snapshot_bumped']==(v['event_id']=='E03')
    if n['snapshot_bumped']:
        assert len(changed)==60
        catalog['snapshot']='v1'
    else:
        assert parts==sorted(n['changed_partitions'],key=lambda p:(p['table'],p['partition_val']))
        assert v['target_version_catalog']==catalog
    n['changed_partitions']=parts
    v['target_version_catalog']=catalog
    return dict(changed=changed,partitions=parts,snapshot=catalog['snapshot'],
                base=db[v['base_db']]['sha256'],target=db[v['target_db']]['sha256'])


def rebuild(ev,oracle,templates,contract):
    v,o=ev['online_visible'],ev['eval_only']
    assert set(contract['online_visible_required_keys'])<=set(v)
    assert set(contract['eval_only_required_keys'])<=set(o)
    eng.assert_online_clean(v,set(contract['forbidden_online_keys']))
    ref=o['reference_call_counts']
    assert ref['darp']<=ref['depgraph_strong']<=ref['depgraph_base']
    for name,steps,field in [('base',v['sql_steps'],'truth_v0'),('target',o['target_sql_steps'],'truth_target')]:
        snapshot=v[name+'_db']
        assert templates[name]==dict(snapshot=snapshot,queries={s['step_id']:s['sql']for s in steps})
        for st,z in zip(steps,o[field],strict=True):
            x=oracle[snapshot]['results'][st['step_id']]
            assert st['sql']==x['sql'] and z['step_id']==st['step_id'] and x['columns']==z['columns']
            z.update(rows=x['rows'],row_count=len(x['rows']),result_hash=eng.sha256_json(dict(columns=x['columns'],rows=x['rows'])))
            if name=='target' and st['partition'] is not None:
                assert verify.statically_provable_single_partition(st['sql'],st['partition'],contract,
                        v['base_version_catalog'],v['target_version_catalog'],v['notification'])
    return {k:{x['step_id']:x['rows']for x in o[k]} for k in ('truth_v0','truth_target')}


def semantics(e,rows,oracle):
    base,after=rows['truth_v0'],rows['truth_target']
    shared=set(base)&set(after)
    diff={k for k in shared if base[k]!=after[k]}
    expected={'E02':['sql_refunds'],'E03':['sql_sales','sql_refunds','sql_inv'],
        'E07':['sql_store_rank'],'E08':['sql_store_rank'],'E09':['sql_store_rank'],
        'E10':['sql_region_rank','sql_inv_RG01'],'E11':['sql_region_rank'],'E16':['sql_inv_2024-04']}
    assert diff==set(expected.get(e,[])),(e,diff)
    if e=='E05':
        assert after['sql_refund_30d'][0][0]>base['sql_refund_7d'][0][0]
    if e=='E06':
        for k in ('sql_refund_all_caliber','sql_returns_all_caliber'):
            for bad in ('deleted','currency'):
                assert after[k]!=oracle['db/base_v0.sqlite']['checks'][k+'_'+bad]
    if 'sql_store_rank' in base:
        k='sql_store_rank'
        top=[101,102,103]
        assert [r[0]for r in base[k]]==top and base[k][0][1]<.27
        assert [r[0]for r in after[k]]=={'E07':top,'E08':[102,103,104],'E09':[105,103,104]}[e]
        assert (after[k][0][1]>=.27)==(e=='E09')
    if 'sql_region_rank' in base:
        k='sql_region_rank'
        top=['RG01','RG02','RG03']
        assert [r[0]for r in base[k]]==top
        assert [r[0]for r in after[k]]==(['RG02','RG03','RG04'] if e=='E11' else top)
    if e=='E17':
        assert 500000<base['sql_contracts_pending'][0][1]<3000000 and 'sql_contracts_pending' not in after
    if e=='E18':
        assert after['sql_payments_cancel'][0][0]>0 and 'sql_contracts_pending' not in after
    return dict(changed=sorted(diff),preserved=sorted(shared-diff),retired=sorted(base.keys()-after.keys()),
                added=sorted(after.keys()-base.keys()),base=len(base),target=len(after))


def build(root):
    src=root/'seed/candidate'
    dest=root/'candidate'
    if dest.exists():
        raise FileExistsError(dest)
    inp=root/'full'
    manifest=read(src/'MANIFEST.json')
    for key,v in manifest['files'].items():
        assert sha(src/key).upper()==v['sha256']
    contract,docs,changes_by_id,events=candidate.load(src)
    templates=read(root/'templates.json')
    assert len(events)==18
    for name,p in [('db_manifest.json',inp),('oracle.json',inp),('dimensions.json',inp),
                   ('templates.json',root),('workload_lock.json',root)]:
        assert (p/name).is_file()
    # Validate everything in a side folder. Only a fully checked overlay can acquire a manifest.
    check=root/'proof'
    check.mkdir(exist_ok=True)
    for p in [inp/'db_manifest.json',inp/'oracle.json',inp/'dimensions.json',root/'templates.json',root/'workload_lock.json']:
        if (check/p.name).exists():
            assert sha(p)==sha(check/p.name)
        else:
            shutil.copyfile(p,check/p.name)
    db,oracle=proof(check)
    assert read(check/'dimensions.json')['manifest']==sha(check/'db_manifest.json')
    assert read(check/'oracle.json')['program']==sha(ROOT/'dual_run/window_oracle.py')
    for name,h in read(check/'db_manifest.json')['sources'].items():
        assert sha(ROOT/'dual_run'/name)==h
    details={}
    for code,ev in events.items():
        v,o=ev['online_visible'],ev['eval_only']
        delta=changes(ev,db)
        assert set(delta['changed'])==(set(read(inp/(code+'.json')))if delta['changed'] else set())
        rows=rebuild(ev,oracle,templates[code],contract)
        data=semantics(code,rows,oracle)
        active=eng.build_active_docs(docs,changes_by_id.get(code,[]))
        for st in o['target_rag_steps']:
            hits=sorted(d['doc_id']for d in active if verify.match_doc(d,st['rag_filters']))
            assert hits==o['expected_doc_hits_target'][st['step_id']] and hits
        details[code]=dict(delta=delta,sql=data,branches=o['expected_branches_target'],evidence=o['expected_doc_hits_target'])
    assert [sum(x['sql'][k]for x in details.values()) for k in ('base','target')]==[87,89]
    ex=SimpleNamespace(docs_v0=docs,docs_by_eid=changes_by_id,retriever=eng.MetadataFilteredRetriever)
    facts=rubric(ex,events)
    assert len(facts)==36
    dest.mkdir()
    (dest/'events').mkdir()
    for name in manifest['files']:
        if name.startswith(('db/','events/')) or name.endswith('.py') or name=='README.md':
            continue
        (dest/name).parent.mkdir(parents=True,exist_ok=True)
        shutil.copyfile(src/name,dest/name)
    for file in check.glob('*.json'):
        shutil.copyfile(file,dest/file.name)
    for code,ev in events.items():
        save(dest/'events'/(code+'.json'),ev)
    files={p.relative_to(dest).as_posix():dict(sha256=sha(p).upper(),bytes=p.stat().st_size)
           for p in dest.rglob('*') if p.is_file()}
    save(dest/'MANIFEST.json',dict(dataset_id=root.name,files=files,file_count=len(files),seed=20261220,
            source_candidate=sha(src/'MANIFEST.json'),overlay_sha256=sha(ROOT/'dual_run/candidate.py'),
            compiler=sha(Path(__file__)),remote=sha(dest/'db_manifest.json')))
    save(root/'audit.json',dict(events=details,review=read(src.parent/'audit.json'),facts=digest(facts)))
    print('checked',len(facts),'facts',sha(dest/'MANIFEST.json'))


if __name__=='__main__':
    build(Path(sys.argv[1]))
