"""Check live identity, version isolation and key evidence before any cache trials."""
import copy
from pathlib import Path
import sys
from . import candidate,experiment3,isolated
from .runtime import ROOT,eng,read,save,digest
from .trial_audit import match_logs
from .window_candidate import proof,semantics,changes,verify


def counterexamples(root):
    folder=root/'candidate'
    contract,docs,events_by_id,events=candidate.load(folder)
    db,oracle=proof(folder)
    bad=[]
    def rejected(label,check):
        try:
            check()
        except (AssertionError,eng.OnlineIsolationError):
            bad.append(label)
        else:
            raise AssertionError('Unexpected acceptance '+label)
    wrong=copy.deepcopy(events['E16'])
    wrong['online_visible']['target_version_catalog']['partitions']['fact_invoices']['2024-04']=1
    rejected('stale_partition',lambda:changes(wrong,db))
    wrong=copy.deepcopy(events['E10'])
    wrong['online_visible']['target_db']='db/events/E11.sqlite'
    rejected('wrong_snapshot',lambda:changes(wrong,db))
    wrong=copy.deepcopy(events['E11'])
    wrong['online_visible']['notification']['changed_partitions']=[]
    rejected('incomplete_notification',lambda:changes(wrong,db))
    rejected('online_truth',lambda:eng.assert_online_clean({'truth_target':[]},set(contract['forbidden_online_keys'])))
    steps=events['E16']['eval_only']['target_sql_steps']
    assert not verify.statically_provable_single_partition(steps[0]['sql'].replace('20240131','20240229'),steps[0]['partition'],contract)
    bad.append('cross_month')
    assert not eng.MetadataFilteredRetriever.matches_filter({'permission':'restricted'},{'permission':'staff'})
    bad.append('privilege')
    old=read(root/'seed/candidate/events/E01.json')['eval_only']['truth_target']
    new=events['E01']['eval_only']['truth_target']
    assert all(x['result_hash']!=y['result_hash']for x,y in zip(new,old,strict=True))
    bad.append('old_rubric')
    o=events['E06']['eval_only']
    r={t:{s['step_id']:s['rows']for s in o[t]}for t in ('truth_v0','truth_target')}
    for key in ('sql_returns_all_caliber','sql_refund_all_caliber'):
        for mark in ('currency','deleted'):
            invalid=copy.deepcopy(r)
            label=key+'_'+mark
            invalid['truth_target'][key]=oracle['db/base_v0.sqlite']['checks'][label]
            rejected(label,lambda:semantics('E06',invalid,oracle))
    return bad


def live(root):
    folder=root/'candidate'
    manifest=experiment3.verify_data(root)
    negative=counterexamples(root)
    contract,docs,history,events=candidate.load(folder)
    db,oracle=proof(folder)
    output=root/'verification'
    output.mkdir(exist_ok=True)
    api=isolated.connect(root,output,'scale')
    try:
        st=api.status
        assert st['executor_sha']==candidate.sha(ROOT/'dataset/db/executor.py')
        assert st['query_only'] and st['write_blocked'] and st['sql_timeout']==5
        schema=api.request('schema',tables=sorted(events['E01']['online_visible']['base_version_catalog']['tables']))
        probes={}
        original=read(root/'queries.json')
        for key in ('sql_sales','sql_region_rank','sql_inv_2024-04'):
            k='db/base_v0.sqlite'
            q=oracle[k]['results'][key]
            ref=original[key]
            res=api.request('sql',snapshot=k,sql=ref['sql'],permission=ref['permission'])
            assert q['sql']==ref['sql'] and not res['error'] and not res['truncated']
            assert q['columns']==res['columns'] and q['rows']==res['rows']!=ref['rows']
            probes[key]=dict(old=ref['rows'],selected=res['rows'],request=api.calls[-1]['id'])
        ev=events['E01']
        active=eng.build_active_docs(docs,history['E01'])
        for step in ev['eval_only']['target_rag_steps']:
            k=step['step_id']
            hits=api.retrieve(docs_store=active,query_text=step['query_text'],rag_filters=step['rag_filters'])
            needed=ev['eval_only']['expected_doc_hits_target'][k]
            assert set(needed)<=set(hits['doc_ids'])
            for d in active:
                if d['doc_id'] in needed:
                    assert any(i['doc_id']==d['doc_id'] and i['version']==d['version']for i in hits['items'])
            probes[k]=dict(needed=needed,observed=hits['doc_ids'],request=api.calls[-1]['id'])
        server=isolated.verify(root,'scale',api.calls)
        match_logs(api.calls,server,set())
        save(output/'backend_identity.json',dict(manifest=manifest,status=st,probes=probes,schema=digest(schema),
             negative=negative,client=api.calls,server=server))
        print(len(probes),'business probes and',len(negative),'negative checks passed')
    finally:
        api.close()


if __name__=='__main__':
    live(Path(sys.argv[1]))
