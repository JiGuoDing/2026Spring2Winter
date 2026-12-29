"""Send only completed checkpoints and their evidence, under new paths."""
from land import *
from routing import collect,load_json
def publish():
    catalog=collect()
    assert len(catalog['routes'])==14
    assert load_json(R/'coverage_gap.json')['gap_sha256']==sha(P/'sample/xml_without_annual_claim.parquet')
    assert load_json(R/'expanded_opening.json')['expanded_sha256']==sha(P/'sample/expanded_opening.parquet')
    files={'routing/'+k:R/k for k in ['node_shards.json','annual_archive_routes.csv','annual_archive_summary.json','shard_catalog.json']}
    for host in ['gpu04','gpu05']:
        label='routing_v1'
        log=P/'logs'/(host+'_'+label+'.json')
        if not log.exists():send(host,label,files)
        assert load_json(log)['hashes']=={'phase2_20261225/'+k:sha(v) for k,v in files.items()}
    extra={'population/'+x:P/'sample'/x for x in ['expanded_opening.parquet','xml_without_annual_claim.parquet']}
    for k in ['sampling_design.json','expanded_opening.json','coverage_gap.json','quota_preview.csv','quota_preview.json']:
        extra['population/'+k]=R/k
    for k in ['SAMPLING.md','sample_design.py','routing.py','coverage_gap.py','enrich.py','body_events.py','population.py',
             'identity_input.py','base.py','test_sample_design.py','inspect_node.py','archive_routes.py']:
        extra['method/'+k]=D/k
    if not (P/'logs/gpu04_screen_v1.json').exists():send('gpu04','screen_v1',extra)
    assert load_json(P/'logs/gpu04_screen_v1.json')['hashes']=={'phase2_20261225/'+k:sha(v) for k,v in extra.items()}
    receipts=[]
    for host,label in [('gpu04','core_checkpoints'),('gpu04','annual'),('gpu04','routing_v1'),('gpu05','routing_v1'),
                       ('gpu05','legacy'),('gpu04','screen_v1')]:
        receipts.append(load_json(P/'logs'/(host+'_'+label+'.json')))
    for r in load_json(R/'node_shards.json')['shards']:
        receipts.extend([load_json(P/'logs'/(r['host']+'_source_'+r['job']+'.json')),
                         load_json(P/'expansion'/(r['job']+'.done'))['ack']])
    stats={}
    for host in ['gpu04','gpu05']:
        items=[x for x in receipts if x['host']==host]
        paths=[p for x in items for p in x['hashes']]
        assert len(paths)==len(set(paths))==sum(x['files'] for x in items)
        manifests=[x['manifest'] for x in items]
        cmd='cd '+ROOT.rsplit('/',1)[0]+' && nice -n 15 sha256sum --quiet -c '+shlex.join(manifests)
        remote(host,cmd,timeout=300)
        stats[host]=dict(files=len(paths),bytes=sum(x['bytes'] for x in items),manifests=manifests)
        print(host,stats[host]['files'],stats[host]['bytes'],flush=True)
    js(R/'storage_verified.json',dict(utc=now(),root=ROOT,verified=stats,
        physical_bytes=sum(x['bytes'] for x in stats.values()),includes_replicated_catalog=True,
        complete_migration=False,archives=14))
if __name__=='__main__':publish()
