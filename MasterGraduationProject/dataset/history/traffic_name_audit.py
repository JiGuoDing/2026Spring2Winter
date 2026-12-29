"""Explain why a title mismatch is not necessarily a page-ID error. Diagnostics, no assignment."""
from land import *
def run():
    key='20241202'
    current=json.loads((R/'priorHistory01.json').read_bytes())['days'][key]
    script="""import sys,json
sys.path[:0]=['runtime/python313','control']
import duckdb
c=duckdb.connect(config={'threads':2,'memory_limit':'6GB','preserve_insertion_order':False})
c.execute('''create temp table target as select page_id,title from 'openingHistory01/opening.parquet'
             where outcome in ('stable_main','replayed_main');
create temp table history as select page_id,ns,title,ts,entity,created
    from read_parquet(['partitions/events/2024-12.parquet','partitions/events/2025-01.parquet'])
    where ts>='2024-12-02' and ts<'2025-02-01';
create temp table uncertain as select t.page_id from history h join target t using(page_id)
   where h.entity='page' or h.ns is distinct from 0 or h.title is distinct from t.title or h.created>h.ts
   union select t.page_id from history h join target t using(title) where h.ns=0 and h.page_id is distinct from t.page_id;
create temp table diff as select v.title,v.page_id,v.client,v.visits from 'partitions/views/20241202.parquet' v
    join target t using(page_id) anti join uncertain u on v.page_id=u.page_id where t.title is distinct from v.title;
create temp table alias as select j.title,j.page_id,j.is_redirect from 'rosters/jan23/pages_*.parquet' j semi join diff using(title) where j.ns=0;
create temp table changes as select distinct title from history where entity='page' and ns=0;
create temp table classified as select d.client,d.page_id,d.visits,case when a.page_id is null then 'no_title'
       when a.is_redirect and ch.title is null then 'redirect_no_observed_transition'
       when a.is_redirect then 'redirect_with_transition'
       else 'other_main' end bucket from diff d left join alias a using(title) left join changes ch using(title)''')
print(json.dumps(c.execute('select client,bucket,count(*),sum(visits),count(distinct page_id) from classified group by 1,2 order by 1,2').fetchall()))
"""
    a=json.loads(remote('gpu04',f'cd {ROOT} && nice -n 15 /data1/jgd/software/miniconda3/bin/python -B -',input=script.encode(),stdout=subprocess.PIPE).stdout)
    assert [sum(r[i] for r in a) for i in (2,3)]==current['categories']['name_mismatch']
    report=dict(day=key,utc=now(),fields=['client','january_title_status','rows','visits','distinct_ids_within_cell'],values=a,
        mismatch_visits=sum(r[3] for r in a),redirect_title_visits=sum(r[3] for r in a if r[1].startswith('redirect_')),
        target_verified=False,used_for_sampling=False)
    js(R/'traffic_name_audit.json',report)
    print(report)
if __name__=='__main__':run()
