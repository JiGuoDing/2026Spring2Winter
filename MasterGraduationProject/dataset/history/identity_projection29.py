"""Read both opening projections on the fixed outside queue, plus unresolved candidates."""
from queue_map29 import OUT,TABLE,execute
from jan_ranges import P,D,R,encoded,read,save,digest,sha
import gzip,json,sys
from collections import Counter

HOME=P/'tail3108'
EXTRA=HOME/'identity_projection29.json.gz'
ABSENT=HOME/'absent_identity29_projection.json.gz'
SUMMARY=R/'identity_projection29.json'
SOURCE='8ad244351aa3252ff3bd3615bf84bffa554bba347bf19049a104c511c51ef8e8'
QUERY=r"""
sys.path.insert(0,'runtime/python313')
import duckdb
for path,h in args['files'].items():assert digest(root/path)==h
q=duckdb.connect(config={'threads':2,'memory_limit':'5GB','temp_directory':''}).execute
q('create temp table ids as select unnest(?)::bigint page_id',[args['ids']])
q('''create temp table x as
 select page_id,rev,parent,ts,nbytes,digest,quality,kind,ties,'regular' as archive
 from 'population/xml3108_months18.parquet' semi join ids using(page_id)
 union all select page_id,rev,parent,ts,nbytes,digest,quality,kind,ties,'tail' as archive
 from 'tail_projection29/opening.parquet' semi join ids using(page_id) where is_representative''')
cur=q('select * from x order by page_id')
fields=[r[0] for r in cur.description]
print(json.dumps(dict(fields=fields,rows=cur.fetchall()),default=str))
"""

def run(check=False):
    assert __debug__ and sha(OUT)==SOURCE and sha(TABLE)==read(OUT)['data_sha256']
    with gzip.open(TABLE,'rb') as f:external={r['page_id']:r for r in map(json.loads,f)}
    assert sha(R/'opening_roles29.json')=='e02abc958928dfd67778e5dbf31163a03d173c07f46955ea55354a14028a63a0'
    role=HOME/'opening_roles29.jsonl.gz'
    assert sha(role)==read(R/'opening_roles29.json')['details_sha256']
    with gzip.open(role,'rb') as f:pending={r['page_id']:r for r in map(json.loads,f) if r['role']=='unresolved'}
    ids=sorted(external.keys()|pending.keys())
    assert len(ids)==4300
    files={k:h for k,h in read(OUT)['sources'].items() if k.startswith(('population/','tail_projection29/'))}
    assert len(files)==2
    data=execute('gpu04',QUERY,dict(ids=ids,files=files))
    rows=[dict(zip(data['fields'],r,strict=True)) for r in data['rows']]
    ix={r['page_id']:r for r in rows}
    assert len(rows)==len(ix) and ix.keys()<=set(ids)
    for pid,x in external.items():assert ix.get(pid,{}).get('rev')==x['opening_rev']
    absent=[ix[p] for p in sorted(external) if external[p]['next_check']=='missing_january_roster' and p in ix]
    summary=dict(code=sha(D/'identity_projection29.py'),files=files,source=SOURCE,queue=len(external),
        found=len(ix.keys()&external.keys()),absent_group=len(absent),pending=len(pending),pending_found=len(ix.keys()&pending.keys()),
        draw_allowed=False,integrated=False)
    for path,content in [(EXTRA,rows),(ABSENT,absent)]:
        raw=gzip.compress(encoded(content),mtime=0)
        if not check:save(path,raw)
        assert path.read_bytes()==raw
        summary[path.name]=digest(raw)
    if not check:save(SUMMARY,encoded(summary))
    assert SUMMARY.read_bytes()==encoded(summary)
    print(summary)
if __name__=='__main__':run(sys.argv[1:]==['--check'])
