"""Diagnostic of first-revision versus page-creation events in both pre-opening months."""
import json,gzip,sys
from jan_ranges import read,save,sha,encoded,digest,D,R,P
from tail_frame_store29 import execute
from reverse_opening29 import pins

OUT=R/'frame_birth29.json'
TABLE=P/'tail3108/birth_review29.jsonl.gz'
SQL=r"""
sys.path.insert(0,'runtime/python313')
import duckdb
for name,h in args.items():assert digest(root/name)==h,name
q=duckdb.connect(config={'threads':3,'memory_limit':'7GB','temp_directory':''}).execute
q('''create temp table raw as select page_id,entity,action,ns,ts,rev,parent,title,source_month,source_row
 from read_parquet(['partitions/events/2024-12.parquet','partitions/events/2025-01.parquet'])
 where ts>='2024-12-01' and ts<'2025-02-01'
 and ((entity='page' and action in ('create','create-page')) or
      (entity='revision' and action='create' and ns=0 and parent=0));
 create temp table counts as select ts,
    countif(entity='page' and action='create' and ns=0) as n_main,
    countif(entity='revision') as n_root,
    countif(entity='page' and action='create-page' and ns=118) as n_draft,
    countif(entity='page' and action='create-page' and ns=0) as n_created
 from raw group by ts;
 create temp table claims as
    select b.page_id,b.rev,b.title,b.route,r.rev as first_rev,r.ts,r.title as first_title,
           r.source_month,r.source_row as first_row,a.source_row as created_row,
           n_main,n_root,n_draft,n_created,
           exists(select 1 from raw e where e.page_id=b.page_id and e.ts=r.ts
                and e.entity='page' and e.action='create-page') as own_creation,
           exists(select 1 from raw e where e.page_id=b.page_id
                and e.entity='page' and e.action='create-page') as own_any_in_window
    from 'childguard3108/combined.parquet' b
    join raw r on r.page_id=b.page_id and r.entity='revision'
    join raw a on a.page_id=b.page_id and a.ts=r.ts and a.entity='page' and a.action='create' and a.ns=0
    join counts k on k.ts=r.ts;
 create temp table alerts as select t.*,d.page_id as draft_id,d.title as draft_title,d.source_row as draft_row,
    lower(t.first_title)=lower(d.title) as equal_lower_title,
    n_main=1 and n_root=1 and n_draft=1 as unique_in_second
 from claims t join raw d on t.ts=d.ts and d.action='create-page' and d.ns=118 and d.entity='page'
 where not t.own_creation and d.page_id<>t.page_id''')
stats=q('''select count(*),count(distinct page_id),count(distinct page_id) filter(not own_creation),
       count(distinct page_id) filter(not own_any_in_window) from claims''').fetchone()
categories=q('''select unique_in_second,own_any_in_window,equal_lower_title,count(*),count(distinct page_id)
    from alerts group by all order by 1,2,3''').fetchall()
x=q("select * exclude(ts),ts::varchar as stamp from alerts order by page_id,ts,first_row,created_row,draft_row")
fields=[f[0] for f in x.description]
print(json.dumps(dict(stats=stats,categories=categories,fields=fields,values=x.fetchall()),default=str))
"""

def collect(check):
    assert __debug__
    inputs={'childguard3108/combined.parquet':pins()['childguard3108/combined.parquet'],
          'partitions/events/2024-12.parquet':'88ceb428f7025e2111a85e5554d249c59d32b9892e91e24bcaa6840b90bc8761',
          'partitions/events/2025-01.parquet':'60222498cdd78d41425d27ae40522770a76f8f162d1a70cb2c181fa0185650b6'}
    d=execute('gpu04',SQL,inputs)
    rows=[dict(zip(d['fields'],r,strict=True)) for r in d.pop('values')]
    assert len(rows)==sum(r[3] for r in d['categories'])
    assert all('2024-12-01'<=r['stamp']<'2025-02-01' and not r['own_creation'] and r['page_id']!=r['draft_id'] for r in rows)
    content=gzip.compress(b''.join(encoded(r) for r in rows),mtime=0)
    info=dict(**d,inputs=inputs,code=sha(D/'frame_birth29.py'),source_population=6945523,
        stats_fields=['joined_pairs','distinct_pages','without_create_page_same_second','without_create_page_both_months'],
        categories_fields=['unique_in_second','own_any_in_window','equal_lower_title','pairs','distinct_pages'],
        distinct_flagged=len({r['page_id'] for r in rows}),unique_pair_pages=len({r['page_id'] for r in rows if r['unique_in_second']}),
        details_sha256=digest(content),eligibility_changed=False,draw_allowed=False,
        limits='Post hoc diagnostic designed after a later roster discrepancy. Creation coincidences do not establish ownership or permit exclusions. Only December and January input events were queried.')
    if check:assert OUT.read_bytes()==encoded(info) and TABLE.read_bytes()==content
    else:save(TABLE,content);save(OUT,encoded(info))
    print(info['stats'],info['distinct_flagged'],info['unique_pair_pages'],info['categories'],sha(OUT))

if __name__=='__main__':collect(sys.argv[1:]==['--check'])
