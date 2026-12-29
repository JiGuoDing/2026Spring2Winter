"""Check the 60-day input coverage for the 7 earlier holds. Never select on visits."""
from identity_bracket29 import HOME,source,execute,PINS
from jan_ranges import read,save,encoded,digest
from base import D,R,sha
import json,gzip,sys
from collections import Counter
from datetime import date,timedelta
OUT=R/'identity_seven29.json'
SRC=HOME/'identity_seven29_source.json.gz'
QUERY=r"""
sys.path[:0]=['runtime/python313']
import duckdb
for name,h in args['files'].items():assert digest(root/name)==h
q=duckdb.connect(config={'threads':1,'memory_limit':'2GB','temp_directory':''}).execute
q('''create temp table h as select page_id,jan_title as title,jan_rev as rev,jan_size as nbytes,prior_code,
 route,decision,historical_match,dec_state,dec_title,dec_rev,dec_size,dec_ns,dec_redirect
 from 'heldIdentity72/held.parquet' where page_id in (select unnest(?)::bigint)''',[args['ids']])
q('''create temp table ev as select page_id,ts,ns,title,entity,created
 from read_parquet(['partitions/events/2024-12.parquet','partitions/events/2025-01.parquet'])
 where ts>='2024-12-01' and ts<'2025-02-01' and (page_id in (select page_id from h) or title in (select title from h));
 create temp table conflict as select page_id,max(dt) last_risk from (
 select h.page_id,e.ts dt from h join ev e using(page_id)
 where e.entity='page' or e.ns is distinct from 0 or e.title is distinct from h.title or e.created>e.ts
 union all select h.page_id,e.ts from h join ev e using(title)
 where e.ns=0 and e.page_id is distinct from h.page_id) group by 1;
 create view s as from 'deltaDaily60/slice.parquet' ''')
cur=q('''with days as (select unnest(generate_series(date '2024-12-02',date '2025-01-30',interval 1 day))::date d),
 direct as (select h.page_id,s.day_utc,sum(s.visits)::bigint visits,sum(if(h.title=s.title,s.visits,0))::bigint same_title
 from h join s using(page_id) group by 1,2),
 other as (select h.page_id,s.day_utc,sum(if(s.page_id is null,s.visits,0))::bigint absent_id,
 sum(if(s.page_id is not null,s.visits,0))::bigint other_id from h join s using(title)
 where s.page_id is distinct from h.page_id group by 1,2)
 select h.*,cast(c.last_risk as varchar) as risk,cast(days.d as varchar) as day_utc,
 coalesce(a.visits,0) as visits,coalesce(a.same_title,0) as same_title,coalesce(o.absent_id,0) as absent_id,coalesce(o.other_id,0) as other_id
 from h cross join days left join conflict c on c.page_id=h.page_id
 left join direct a on a.page_id=h.page_id and a.day_utc=days.d
 left join other o on o.page_id=h.page_id and o.day_utc=days.d order by h.page_id,days.d''')
cols=[x[0] for x in cur.description]
print(json.dumps([dict(zip(cols,r)) for r in cur.fetchall()]))
"""
def run(write):
    assert __debug__ and sha(R/'identity_heat29.json')=='d65261cfdf3ca6215d047f215daec6a543c4b5788d0ba709fdde447f3f5ab9b6'
    assert sha(R/'deltaDaily60.json')=='8b56ceeae27c164d1fcfd6cb22e06f2a1e498b59131fedbb020e4eae13fb3daf'
    assert sha(R/'queue_map29.json')==PINS['queue_map29']
    selected=source('identity_heat29','identity_heat29.jsonl.gz')
    ids=sorted(k for k,x in selected.items() if x['assessment']=='earlier_hold')
    assert len(ids)==7
    refs=source('queue_map29','queue_map29.jsonl.gz','data_sha256')
    daily=read(R/'deltaDaily60.json')['report']
    dates=[date(2024,12,2)+timedelta(days=i) for i in range(60)]
    assert sorted(daily['inputs']['days'])==[d.strftime('%Y%m%d') for d in dates]
    files={'deltaDaily60/slice.parquet':daily['sha256'],'heldIdentity72/held.parquet':daily['inputs']['held']}
    for month in ('2024-12','2025-01'):
        name='partitions/events/'+month+'.parquet'
        files[name]=read(R/'queue_map29.json')['sources'][name]
    args=dict(files=files,ids=ids)
    cfg=dict(arguments=args,query=digest(QUERY.encode()))
    if not SRC.exists():
        assert write
        save(SRC,gzip.compress(encoded(dict(config=cfg,rows=execute('gpu04',QUERY,args))),mtime=0))
    src=json.loads(gzip.decompress(SRC.read_bytes()));assert src['config']==cfg
    assert len(src['rows'])==420
    checks=[]
    for k in ids:
        series=[x for x in src['rows'] if x['page_id']==k]
        assert [x['day_utc'] for x in series]==[str(v) for v in dates]
        first=series[0]
        for x in series:
            assert all(x[z]==refs[k][z] for z in ('dec_rev','page_id'))
            assert x['title']==refs[k]['jan_title'] and x['rev']==refs[k]['jan_rev'] and x['nbytes']==refs[k]['jan_bytes']
            assert 0<=x['same_title']<=x['visits'] and min(x['other_id'],x['absent_id'])>=0
        stable=(first['dec_title']==first['title'] and first['dec_rev']==first['rev'] and first['dec_size']==first['nbytes']
                and first['dec_ns']==0 and first['dec_redirect'] is False and not first['risk'])
        totals={f:sum(x[f] for x in series) for f in ('visits','same_title','absent_id','other_id')}
        checks.append(dict(page_id=k,rev=first['rev'],observed_basis=stable,days=len(series),prior=first['route'],
            no_other_id=totals['other_id']==0,prior_hold=True,**totals))
    doc=dict(checked=7,dates=60,inputs=files,rows=checks,basis=sum(x['observed_basis'] for x in checks),
        comparable=sum(x['observed_basis'] and x['no_other_id'] for x in checks),
        prior=Counter(x['prior'] for x in checks),source=sha(SRC),script=sha(D/'identity_seven29.py'),
        integrated=False,draw_allowed=False,membership_changed=False,
        limitations='Pre-opening traffic from an audited raw slice for held IDs and titles. Raw totals do not lift prior holds. No quota assigned.')
    if write:save(OUT,encoded(doc))
    assert OUT.read_bytes()==encoded(doc)
    print(doc['prior'],doc['basis'],doc['comparable'],sha(OUT))
if __name__=='__main__':run(sys.argv[1:]==['--save'])
