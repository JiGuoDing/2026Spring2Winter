"""Recompute the benchmark from local signed records. No network or production writes."""
from datetime import datetime
import json

from benchmark_merge import BATCHES,check_parts,verify_ack,dump,m


def elapsed(a,b):
    return round((datetime.fromisoformat(b)-datetime.fromisoformat(a)).total_seconds(),3)


def timing(old,stage,local,reread):
    assert old['seconds_between_receipts']>=old['seconds_unique_to_receipt']>0
    assert stage>0 and reread>0 and local['inputs_s']>=0 and local['ledger_s']>0
    margin=old['seconds_unique_to_receipt']-stage
    reserve=local['inputs_s']+local['ledger_s']
    return dict(post_check_wall_s=stage,old_minus_new_s=round(margin,3),
                additional_reserve_s=round(reserve,3),after_reserve_s=round(margin-reserve,3),
                after_reserve_and_control_s=round(margin-reserve-reread,3),
                illustrative_interval_s=round(old['seconds_between_receipts']-margin+reserve,3))


def summarize(n,prior):
    assert n in BATCHES
    label=f'benchmark_merge{n}'
    name=f'xml{n}_months18'
    folder='phase2_20261225/'+label+'/'
    ref,manifest=m.signed(n)
    anchor,older=m.signed(n-24)
    baseline=m.result(name+'_storage')
    old,=[row for row in prior['batches'] if row['end']==n]
    mark=prior['signed'][str(n)]
    assert mark['sha256']==m.sha(m.R/(name+'_storage.json'))
    assert elapsed(old['verified_ids'],mark['utc'])==old['seconds_unique_to_receipt']
    assert elapsed(prior['signed'][str(n-24)]['utc'],mark['utc'])==old['seconds_between_receipts']
    row=m.result(label+'_merge')
    merge=row['merge']
    report=merge['report']
    spec=row['spec']
    local=row['local']
    cat=m.result(label+'_catalog')
    catalogs=cat['catalogs']
    read=m.result(label+'_readback')
    reread=read['readback']
    assert cat['end']==read['end']==spec['end']==n
    assert not merge['recovered'] and spec['benchmark'] and not spec['shadow']
    assert spec['reference']==ref['opening_sha256'] and spec['reference_manifest']==manifest
    assert spec['prior']==anchor['opening_sha256'] and spec['prior_manifest']==older
    assert spec['node_sha256']==m.sha(m.D/'remote_merge_node.py')
    assert spec['shim_sha256']==m.sha(m.D/'benchmark_merge_node.py')
    assert spec['queue']==m.sha(m.R/f'ranges_{n-23}_{n}.json')
    assert spec['audit_code']==m.sha(m.D/'node_audit.py')
    assert spec['anchor']==m.result('prefix_018')['frame_sha256']
    assert local['seed_source']==m.sha(m.R/'ties1452_sources.json')
    assert local['ledger_parts']>0 and local['ledger_parent']
    assert report['binding']==m.digest(json.dumps(spec,sort_keys=True,separators=(',',':')).encode())
    assert old['opening_rows']==ref['counts']['opening_rows']==local['ledger_total']==report['opening_rows']
    assert report['opening_ids']==ref['opening_ids']==anchor['opening_ids']+report['added']
    assert report['opening_groups']==ref['opening_groups']
    check_parts(report['checked'],ref['opening_ids'])
    check_parts(reread['partitions'],ref['opening_ids'])
    assert report['checked']==reread['partitions']
    verify_ack(merge['ack'],'gpu04',label,{folder+name+'.parquet':report['opening_sha256']},report['bytes'])
    meta=(m.R/(name+'.json')).read_bytes().replace(spec['reference'].encode(),report['opening_sha256'].encode())
    files={name+'.json':meta,'catalog_'+name+'.json':(m.R/('catalog_'+name+'.json')).read_bytes()}
    assert list(catalogs)==['gpu04','gpu05']
    for i,(host,value) in enumerate(catalogs.items()):
        assert baseline[i]['bytes']==sum(map(len,files.values()))
        verify_ack(value['ack'],host,label+'_catalog',
                   {folder+'routing/'+p:m.digest(b) for p,b in files.items()},baseline[i]['bytes'])
    post=elapsed(row['started'],cat['finished'])
    assert post+0.005>=merge['client_s']+sum(x['client_s'] for x in catalogs.values())
    assert elapsed(cat['finished'],read['finished'])+0.005>=reread['client_s']
    assert merge['seconds']>=sum(report['seconds'].values())-0.005
    return dict(end=n,opening_ids=ref['opening_ids'],added=report['added'],opening_rows=old['opening_rows'],
                baseline_interval_s=old['seconds_between_receipts'],baseline_proofs_to_unique_s=old['seconds_proofs_to_unique'],
                baseline_post_check_s=old['seconds_unique_to_receipt'],inputs_s=local['inputs_s'],ledger_s=local['ledger_s'],
                core_s=report['seconds'],server_merge_s=merge['seconds'],client_merge_s=merge['client_s'],
                catalogs_s=[v['client_s'] for v in catalogs.values()],reread_s=reread['client_s'],
                old_payload_bytes=sum(row['bytes'] for row in baseline),old_snapshot_bytes=baseline[2]['bytes'],
                merge_stdin_bytes=merge['stdin_bytes'],new_snapshot_bytes=report['bytes'],
                merged_payload_bytes=merge['stdin_bytes']+sum(x['stdin_bytes'] for x in catalogs.values()),
                hashes={f:m.sha(m.R/f'{label}_{f}.json') for f in ('merge','catalog','readback')},
                **timing(old,post,local,reread['client_s']))


def build():
    prior=m.result('receipt_timing1524')
    rows=[summarize(n,prior) for n in BATCHES]
    totals={k:round(sum(r[k] for r in rows),3) for k in rows[0] if k not in
            ('end','catalogs_s','core_s','hashes','opening_rows')}
    return dict(baseline_sha256=m.sha(m.R/'receipt_timing1524.json'),
                analysis_client_sha256=m.sha(m.D/'benchmark_merge.py'),production_sha256=m.sha(m.D/'remote_merge.py'),
                shared_seed_s=m.result('benchmark_merge1476_merge')['local']['shared_seed_s'],
                independent_batches=False,production_publish=False,production_ledger_write=False,
                batches=rows,totals=totals)


if __name__=='__main__':
    result=build()
    file=m.R/'benchmark_merge_summary.json'
    if file.exists():assert m.read(file)==result
    else:dump('_summary',result)
    print(json.dumps(result,indent=2))
