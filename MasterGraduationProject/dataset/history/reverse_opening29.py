"""Read-only matching by revision across the two opening exports, without inferring identity."""
import gzip,json,sys
from collections import Counter
from tail_frame_store29 import execute
from jan_ranges import R,D,P,read,encoded,save,digest,sha
from feb_targets29 import AUDIT
from jan_reconcile29 import REFERENCE

OUT=R/'reverse_opening29.json'
TABLE=P/'tail3108/reverse_opening29.jsonl.gz'
QUERY=r"""
sys.path[:0]=['runtime/python313']
import duckdb
for path,h in args.items():
    assert digest(root/path)==h,path
c=duckdb.connect(config={'threads':3,'memory_limit':'7GB','temp_directory':''})
q=c.execute
q('''
create temp table p as select page_id,rev,nbytes from 'childguard3108/combined.parquet' where body='not_covered';
create temp table x as from read_json_auto('tail_frame29/tail_frame29.jsonl.gz',format='newline_delimited',sample_size=-1);
create temp table y as from read_json_auto('jan_joint29/jan_reconcile29.jsonl.gz',format='newline_delimited',sample_size=-1);
create temp table z as from read_json_auto('jan_event_link29/jan_event_link29.jsonl.gz',format='newline_delimited',sample_size=-1);
create temp table o as
 select rev,page_id,ts,parent,nbytes,quality,digest,kind,ties,'regular' src
 from 'population/xml3108_months18.parquet' semi join p using(rev)
 union all
 select rev,page_id,ts,parent,nbytes,quality,digest,kind,ties,'tail' src
 from 'tail_projection29/opening.parquet' semi join p using(rev);
create temp table mapped as
 select p.page_id,p.rev,coalesce(y.assessment,x.assessment) as assessment,
        x.scope,z.event_check,o.page_id as exported_page,
        o.ts::varchar as ts,o.parent,o.nbytes,o.quality,o.digest,o.kind,o.ties,o.src,
        o.nbytes=p.nbytes as length_matches, z.early_body_sha1=o.digest as january_digest_matches,
        case when o.page_id is null then 'not_in_opening_exports'
             when o.page_id=p.page_id then 'same_page' else 'other_page' end as association
 from p join x using(page_id,rev)
 left join y using(page_id,rev) left join z using(page_id,rev) left join o using(rev);
''')
assert q('select count(*),count(distinct page_id),count(distinct rev) from mapped').fetchone()==(195312,)*3
assert q('select count(*) from mapped where event_check is not null').fetchone()==(30997,)
assert q('select count(*) from mapped join read_parquet(?) using(page_id)',['childguard3108/held_all.parquet']).fetchone()==(0,)
assert q('select count(*) from y full join z using(page_id,rev) where y.assessment is distinct from z.prior').fetchone()==(0,)
assert q("select count(*) from mapped where ts>='2025-02-01'").fetchone()==(0,)
breakdown=q("select assessment,association,count(*) from mapped group by all order by all").fetchall()
events=q("select event_check,association,january_digest_matches,count(*) from mapped where event_check is not null group by all order by all").fetchall()
out=q("select * from mapped where association='other_page' order by page_id")
cols=[a[0] for a in out.description]
print(json.dumps(dict(columns=cols,rows=out.fetchall(),breakdown=breakdown,events=events)))
"""
def pins():
    for name,h in [('jan_joint29_storage',AUDIT),('tail_frame29',REFERENCE),
        ('jan_event_link29','0ca2363a0b2e5bc9dbdbed6737353a765f6e13c16e00031192d5c8261dd07d77'),
        ('tail_projection3108','5aee2ced7675f4e82060d6996c1340d40dcf39bf85838de9e9bd9bbc45cfc486'),
        ('review_status3108','2bf2f4b03e383736bfd15ec5e3a31ecf2c64d02571435da727afb9db81fd5973')]:
        assert sha(R/(name+'.json'))==h
    return {'childguard3108/combined.parquet':read(R/'review_status3108.json')['combined_sha256'],
        'childguard3108/held_all.parquet':'36c5a2ee4f277a68a41d510da0a978f5dc7fefe0ab997c388779e5bc84842366',
        'population/xml3108_months18.parquet':'2a55feec7ca8be0e8931610c0c734c670528029831a0041de397e375ab7976f8',
        'tail_projection29/opening.parquet':read(R/'tail_projection3108.json')['files']['opening']['sha256'],
        'tail_frame29/tail_frame29.jsonl.gz':read(R/'tail_frame29.json')['overlay_sha256'],
        'jan_joint29/jan_reconcile29.jsonl.gz':read(R/'jan_reconcile29.json')['details_sha256'],
        'jan_event_link29/jan_event_link29.jsonl.gz':read(R/'jan_event_link29.json')['details_sha256']}

def run(check):
    assert __debug__
    files=pins()
    d=execute('gpu04',QUERY,files)
    statuses=Counter();by_ref=Counter()
    for k,a,n in d['breakdown']:
        statuses[k]+=n;by_ref[a]+=n
    assert statuses==read(R/'jan_joint29_storage.json')['joined']['assessment']
    rows=[dict(zip(d['columns'],vals,strict=True)) for vals in d.pop('rows')]
    assert len(rows)==len({x['page_id'] for x in rows})==by_ref['other_page']
    assert all(x['page_id']!=x['exported_page'] and x['exported_page'] for x in rows)
    payload=gzip.compress(b''.join(encoded(r) for r in rows),mtime=0)
    info=dict(**d,script=sha(D/'reverse_opening29.py'),source=files,total=sum(statuses.values()),by_ref=by_ref,
        cross_page_sha256=digest(payload),draw_allowed=False,integrated=False,
        limits='Opening representatives of the original table plus all opening ties in the tail. Missing hits need not imply a missing revision. Never reassign page identity or visits here.')
    if check:assert read(OUT)==json.loads(encoded(info)) and TABLE.read_bytes()==payload
    else:save(TABLE,payload);save(OUT,encoded(info))
    print(by_ref,d['events'],sha(OUT))
if __name__=='__main__':run(sys.argv[1:]==['--check'])
