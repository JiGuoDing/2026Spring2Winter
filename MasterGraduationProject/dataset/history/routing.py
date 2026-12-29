"""Publish physical locations of verified archives only. Missing split pieces are explicit."""
from land import *
def load_json(p):return json.loads(p.read_bytes())
def collect():
    report=load_json(R/'node_shards.json')
    assert report['verified_packs']==report['total_packs']==12
    known={r['file']:r for r in rows(R/'annual_archive_routes.csv')}
    paths={}
    def add(name,host,path,storage,proofs):
        r=known[name]
        assert r['kind']=='range' and name not in paths
        paths[name]=dict(file=name,lo=int(r['start_page']),hi=int(r['end_page']),host=host,
               directory=ROOT+'/'+path,storage=storage,source_sha256=r['sha256'],manifests=proofs)
    legacy=load_json(P/'logs/gpu05_legacy.json')
    for name,digest in legacy['hashes'].items():
        if name.endswith('.7z'):
            key=Path(name).name
            assert digest==known[key]['sha256']
            add(key,'gpu05','legacy','sqlite+zlib',[legacy['manifest']])
    for s in report['shards']:
        host,job=s['host'],s['job']
        a=load_json(P/'logs'/(host+'_source_'+job+'.json'))
        done=load_json(P/'expansion'/(job+'.done'))
        b=done['ack']
        assert a['host']==b['host']==host and done['summary']==s['counts']
        assert a['hashes']['phase2_20261225/inputs/'+s['file']]==known[s['file']]['sha256']==s['sha256']
        assert b['hashes'][f'phase2_20261225/shards/{job}/opening.tsv.gz']==sha(P/'expansion'/(job+'.tsv.gz'))
        assert b['bytes']==s['shard_bytes'] and Path(b['manifest']).name==s['receipt']
        add(s['file'],host,'shards/'+job,'sqlite+zstd',[a['manifest'],b['manifest']])
    assert len(paths)==14
    split_ids=sorted(set(int(x['start_page']) for x in known.values() if x['kind']=='revision_piece'))
    info=dict(root=ROOT,primary='gpu04',complete=False,revision_pieces_pending=split_ids,
         archive_manifest_sha256=sha(R/'annual_archive_routes.csv'),routes=sorted(paths.values(),key=lambda x:x['lo']))
    js(R/'shard_catalog.json',info)
    return info
def locate(catalog,pid):
    if pid in catalog['revision_pieces_pending']:raise LookupError('revision pieces pending')
    hits=[x for x in catalog['routes'] if x['lo']<=pid<=x['hi']]
    if len(hits)!=1:raise LookupError('archive unavailable')
    return hits[0]
if __name__=='__main__':
    info=collect()
    for x in load_json(R/'node_shards.json')['shards']:
        assert locate(info,x['probe']['page'])['file']==x['file']
    print('verified',len(info['routes']))
