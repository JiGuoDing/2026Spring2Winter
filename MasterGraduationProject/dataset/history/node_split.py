"""Temporal split, conditional on presence in the provisional opening roster. No future views in predictors."""
from datetime import date,timedelta
f=f'adjust{n}/combined.parquet'
assert digest(Path(f'causes{n}/causes.parquet'))==arg['causes']
assert digest(Path('deltaDaily60/slice.parquet'))==arg['slice']
assert digest(Path(f))==arg['combined']
files=[]
for m in ['2024-12','2025-01']:
    pin,=ROOT.glob('UPLOAD_SHA256_*_events_'+m+'.txt')
    path='partitions/events/'+m+'.parquet'
    assert digest(Path(path))+'  '+ROOT.name+'/'+path in pin.read_text().splitlines()
    files.append(path)
days=[(date(2024,12,2)+timedelta(days=i)).strftime('%Y%m%d') for i in range(60)]
assert sorted(arg['daily'])==days
early=[]
for k in days[:30]:
    path=f'scopeDays72/{k}.parquet'
    assert digest(Path(path))==arg['daily'][k]
    early.append(path)
c.execute(f"""create temp table p as select page_id,title,visits,evidence,heat_band,body,cohort,
   case when nbytes<4096 then 1 when nbytes<65536 then 2 else 3 end opening_size
 from '{f}' where finding='consistent' and last_day is null and observed_days=60;
 create macro band30(v) as case when v=0 then 0 when v<30 then 1 when v<300 then 2 when v<3000 then 3 else 4 end;
 create temp table first_views as select page_id,sum(id_visits)::bigint v,sum(same_title)::bigint exact_v,
    sum(absent_id)::bigint missing_v,sum(other_id)::bigint rival_v from read_parquet({early!r}) anti join
    (select page_id from p where cohort in ('guard','tied','paired')) using(page_id) group by 1;
 create temp table added as select page_id,title from p where cohort in ('guard','tied','paired');
 create temp table raw as from 'deltaDaily60/slice.parquet' where day_utc>='2024-12-02' and day_utc<'2025-01-01';
 insert into first_views with i as (select a.page_id,sum(r.visits) v,sum(if(a.title=r.title,r.visits,0)) same_title
     from added a join raw r using(page_id) group by 1),
     t as (select a.page_id,sum(if(r.page_id is null,r.visits,0)) missing,sum(if(r.page_id is not null,r.visits,0)) rival
       from added a join raw r using(title) where r.page_id is distinct from a.page_id group by 1)
     select a.page_id,coalesce(i.v,0),coalesce(i.same_title,0),coalesce(t.missing,0),coalesce(t.rival,0)
     from added a left join i using(page_id) left join t using(page_id);
 create temp table risks as select page_id from 'causes{n}/causes.parquet' where reason in ('later_creation','metadata_missing');
 create temp table edits as select e.page_id,e.rev,e.ts::date dt,e.ns=0 and e.title=p.title as matched
    from read_parquet({files!r}) e join p using(page_id) where e.entity='revision'
    and e.ts>='2024-12-02' and e.ts<'2025-01-31';
 create temp table history as select page_id,count(*) edits60,count(*)filter(matched) matched60,
    count(distinct dt)filter(dt<'2025-01-01') first_days,
    count(*)filter(dt>='2025-01-01') later,count(*)filter(dt>='2025-01-01' and matched) matched_later,
    count(distinct dt)filter(dt>='2025-01-01') later_days from edits group by 1;
 create temp table data as select p.* exclude(title),coalesce(f.v,0) v30,
    band30(coalesce(f.v,0)) b30,
    coalesce(f.rival_v=0 and band30(f.v)=band30(f.exact_v) and band30(f.v)=band30(f.v+f.missing_v),true) stable30,
    coalesce(h.edits60,0) edits60,coalesce(h.matched60,0) matched60,coalesce(h.first_days,0) first_days,
    coalesce(h.later,0) later,coalesce(h.matched_later,0) matched_later,coalesce(h.later_days,0) later_days
 from p left join first_views f using(page_id) left join history h using(page_id)""")
assert one("select count(*)-count(distinct rev) from edits")== (0,)
assert one("select count(*) from data where v30>visits or first_days>30 or later_days>30 or matched_later>later")== (0,)
assert one("select count(*),count(distinct page_id) from data")==one("select count(*),count(*) from p")
def concurrent(condition):
    return rows(f"""select heat_band,count(*),count(*)filter(edits60>0),sum(edits60),
      count(*)filter(matched60>0) from data where {condition} group by 1 order by 1""")
def lag(condition,by='b30'):
    return rows(f"""select {by},count(*),count(*)filter(later>0),sum(later),
    count(*)filter(matched_later>0),sum(later_days),count(*)filter(later_days>=2)
    from data where ({condition}) group by all order by all""")
obj=dict(opening_conditioned=True,eligible=one('select count(*) from p')[0],
    included_additions=one("select count(*) from added")[0],
    no_history_flags=lag("stable30 and page_id not in (select page_id from risks)"),
    concurrent_columns='band pages edited revisions edited_same_title',
    robust60=concurrent("evidence='robust'"),all60=concurrent("heat_band is not null"),
    xml60=concurrent("body='text_checked' and evidence='robust'"),
    lagged_columns='band pages edited revisions edited_same_title edit_days edited_multiple_days',
    prior_days=days[:30],later_days=days[30:],all30=lag('true'),robust30=lag('stable30'),
    xml30=lag("body='text_checked' and stable30"),
    prior_activity=lag('stable30','b30,least(first_days,2)'),
    draw_allowed=False)
assert sum(x[1] for x in obj['all30'])==obj['eligible']
assert sum(x[2] for x in obj['prior_activity'])==sum(x[1] for x in obj['robust30'])
assert sum(x[3] for x in obj['prior_activity'])==sum(x[2] for x in obj['robust30'])
publish(obj,'在修正后的总体上纳入恢复页并独立排除历史证据缺口做敏感性核对，时序关系不解释为缓存命中')
