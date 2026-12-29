"""Align a provisional 108-archive list to all 60 days. Re-scan changes and test retained controls."""
for k,f in {'scope':'scope72/candidates.parquet','review':'terminal108/review.parquet',
    'held':'heldIdentity72/held.parquet','delta':'terminal108/delta.parquet',
    'ruled':'guard108/decisions.parquet','subset':'deltaDaily60/slice.parquet',
    'previous':'scopeWindow60/scores.parquet'}.items():
    assert digest(Path(f))==arg[k]
from datetime import date,timedelta
calendar=[(date(2024,12,2)+timedelta(days=i)).strftime('%Y%m%d') for i in range(60)]
prev=read('scopeWindow60/audit.json')
sub=read('deltaDaily60/audit.json')
assert calendar==prev['days']==list(sub['inputs']['days']) and prev['inputs']['scope']==arg['scope']
assert prev['complete_calendar'] and sub['inputs']['delta']==arg['delta']
for key in calendar:
    info=read('scopeDays72/'+key+'.json')
    assert info['sha256']==prev['day_hashes'][key] and info['source']==sub['inputs']['days'][key]
for key in ('2024-12','2025-01'):
    pin,=ROOT.glob('UPLOAD_SHA256_*_events_'+key+'.txt')
    path='partitions/events/'+key+'.parquet'
    assert digest(Path(path))+'  '+ROOT.name+'/'+path in pin.read_text().splitlines()
c.execute("""create view base as from 'scope72/candidates.parquet';
 create view prev as from 'scopeWindow60/scores.parquet';
 create view delta as from 'terminal108/delta.parquet';
 create view h as from 'heldIdentity72/held.parquet';
 create view ruled as from 'guard108/decisions.parquet';
 create view raw as from 'deltaDaily60/slice.parquet';
 create temp table removed as from delta where not new_claim and assessment<>'text_checked';
 create temp table added as
    select h.page_id,h.proposed_title title,h.proposed_rev rev,h.proposed_size nbytes,'tied' cohort,h.route,
    'text_checked' body,null::timestamp changed from h join delta using(page_id) where delta.new_claim
    union all select page_id,title,rev,nbytes,'guard',reason,body,changed from ruled where decision='candidate';
 create temp table fullhist as select page_id,title,ns,entity,ts,created
    from read_parquet(['partitions/events/2024-12.parquet','partitions/events/2025-01.parquet'])
    where ts>='2024-12-01' and ts<'2025-02-01' and (page_id in (select page_id from added) or title in (select title from added));
 create temp table risk as select page_id,max(dt) last_risk from (
    select a.page_id,v.ts::date dt from added a join fullhist v using(page_id)
       where v.entity='page' or v.ns is distinct from 0 or v.title is distinct from a.title or v.created>v.ts
    union all select a.page_id,v.ts::date from added a join fullhist v using(title)
        where v.ns=0 and v.page_id is distinct from a.page_id
    union all select page_id,changed::date from added where changed is not null) group by 1;
 create temp table extra as with active as (
    select a.*,r.last_risk,case when r.last_risk>=date '2024-12-02' then r.last_risk end last_day,
       h.dec_ns,h.dec_title,h.dec_rev,h.dec_size,h.dec_redirect
    from added a join h using(page_id) left join risk r using(page_id))
    select *,case when last_day is not null then 'partial'
      when dec_ns is distinct from 0 or dec_title is distinct from title or dec_redirect is distinct from false
      or dec_size is null or dec_size<=0 or (dec_rev=rev and dec_size<>nbytes) then 'anchor_uncertain'
      when last_risk is not null then 'prior_day_transition' else 'consistent' end finding from active;
 create temp table check_list as select page_id,title,last_day,finding,cohort from extra union all
    select b.page_id,b.title,b.last_day,p.finding,b.cohort from base b join prev p using(page_id)
     where b.cohort='reviewed' or b.page_id in (select page_id from removed);
 create temp table hit_id as select a.page_id,sum(v.visits)::bigint visits,
     sum(if(a.title=v.title,v.visits,0))::bigint same_title,
     count(distinct day_utc) filter(v.visits>0) active_days
   from check_list a join raw v using(page_id) where last_day is null or day_utc>last_day group by 1;
 create temp table hit_title as select a.page_id,sum(if(v.page_id is null,v.visits,0))::bigint absent_id,
   sum(if(v.page_id is not null,v.visits,0))::bigint other_id
   from check_list a join raw v using(title) where v.page_id is distinct from a.page_id and
     (last_day is null or day_utc>last_day) group by 1;
 create macro band(x) as case when x=0 then 0 when x<60 then 1 when x<600 then 2 when x<6000 then 3 else 4 end;
 create temp table rescored as with tally as (
   select a.* exclude(title),coalesce(i.visits,0) visits,coalesce(i.same_title,0) same_title,
      coalesce(t.absent_id,0) absent_id,coalesce(t.other_id,0) other_id,coalesce(i.active_days,0) active_days,
      greatest(0,date '2025-01-30'-coalesce(last_day,date '2024-12-01')) observed_days
    from check_list a left join hit_id i using(page_id) left join hit_title t using(page_id))
   select *,case when last_day is not null then 'partial' when finding<>'consistent' then 'anchor_uncertain'
       when other_id>0 then 'title_conflict' when band(visits)<>band(same_title) or band(visits+absent_id)<>band(visits)
       then 'sensitive' else 'robust' end evidence,
       case when last_day is null and finding='consistent' and other_id=0 then band(visits) end heat_band from tally;
 create temp table reference_rows as from prev semi join check_list using(page_id)""")
assert one("select count(*),count(distinct page_id) from check_list")== (1829,1829)
assert one("select count(*) from reference_rows")== (1738,)
cols=['visits','same_title','absent_id','other_id','active_days','observed_days','evidence','heat_band']
diff=' or '.join(f'p.{key} is distinct from z.{key}' for key in cols)
assert one(f"""select count(*),count(distinct p.page_id),count(*) filter({diff})
    from reference_rows p join rescored z on p.page_id=z.page_id""")== (1738,1738,0)
c.execute("""create temp table revised as select b.page_id,b.title,b.rev,b.nbytes,b.cohort,b.route,
   coalesce(d.assessment,b.body) body,p.last_day,p.finding,p.visits,p.same_title,p.absent_id,p.other_id,
   p.active_days,p.observed_days,p.evidence,p.heat_band from base b join prev p using(page_id) left join delta d using(page_id)
   where d.assessment is null or d.assessment='text_checked'
   union all select a.page_id,a.title,a.rev,a.nbytes,a.cohort,a.route,a.body,p.last_day,p.finding,
      p.visits,p.same_title,p.absent_id,p.other_id,p.active_days,p.observed_days,p.evidence,p.heat_band
     from extra a join rescored p using(page_id);
 create temp table resolution as select t.page_id,t.finding as previous_state,
    case when g.decision='outside' then 'outside' when g.decision='candidate' then g.body else t.finding end finding
    from 'terminal108/review.parquet' t left join ruled g using(page_id)""")
nr=prev['rows']-360+91
assert one("select count(*),count(distinct page_id),count(distinct rev),count(distinct title) from revised")== (nr,)*4
assert one("""select count(*) from revised where body not in ('not_covered','text_checked') or body is null
  or same_title>visits or active_days>observed_days or observed_days not between 0 and 60
  or (heat_band is not null)<>(evidence in ('robust','sensitive'))""")== (0,)
assert one("select count(*),count(distinct page_id) from resolution")== (4994,4994)
assert one("""select count(*) from resolution r left join revised a using(page_id) where
     (r.finding in ('text_checked','not_covered') and r.finding is distinct from a.body) or
     (r.finding in ('outside','unresolved') and a.page_id is not null)""")== (0,)
subtract=one("select sum(visits),sum(same_title) from prev semi join removed using(page_id)")
plus=one("select sum(visits),sum(same_title) from rescored semi join extra using(page_id)")
total=one('select sum(visits),sum(same_title) from revised')
assert total==(prev['recorded_id_visits']-subtract[0]+plus[0],prev['same_title']-subtract[1]+plus[1])
obj=dict(days=60,rows=nr,counts=counts('select finding,count(*) from resolution group by 1'),
    bodies=counts('select body,count(*) from revised group by 1'),previous=prev['rows'],restored=91,removed=360,
    control_rechecked=1738,removed_traffic=subtract,new_traffic=plus,traffic=total,
    new_groups=rows("select route,evidence,count(*),sum(visits) from revised where cohort in ('guard','tied') group by 1,2 order by 1,2"),
    exposure=counts('select finding,count(*) from revised group by 1'),
    quality=counts('select evidence,count(*) from revised group by 1'),
    by_band=rows("""select heat_band,count(*),sum(visits),count(*)filter(evidence='robust'),
       count(*)filter(body='text_checked') from revised group by 1 order by 1"""),
    disagreement=one("""select count(*) filter(band(visits)<>band(same_title)),
       count(*) filter(band(visits)<>band(visits+absent_id)),
       count(*) filter(band(visits)<>band(same_title) and band(visits)<>band(visits+absent_id))
       from revised where heat_band is not null"""),
    omitted=one("""with x as (select page_id,sum(visits) v from raw group by 1)
      select count(*),count(*)filter(v>0),sum(v) from resolution left join x using(page_id) where finding='unresolved'"""),
    zero_days=one('select count(*) from revised where observed_days=0')[0],
    draw_allowed=False,full_history=False)
out.mkdir()
p=out/'provisional.parquet';f=out/'review.parquet'
c.execute(f"copy revised to '{p}' (format parquet,compression zstd)")
c.execute(f"copy resolution to '{f}' (format parquet,compression zstd)")
obj.update(sha256=digest(p),review_hash=digest(f))
publish(obj,'按 108 包与操作日志复核结果重算变动页，核对旧名单交集的 60 日统计，保留可比性标记，未抽样',[p,f])
