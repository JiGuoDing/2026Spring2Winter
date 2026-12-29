"""Review January anchor conflicts, apply terminal move evidence, then recompute exposure without future data."""
for f,k in [(f'reframe{n}/combined.parquet','combined'),(f'reframe{n}/reviewed.parquet','reviewed'),
 (f'adjudicate{n}/results.parquet','audit'),('heldIdentity72/held.parquet','held'),('deltaDaily60/slice.parquet','subset'),
 ('dispute_inputs/actions.parquet','actions'),('log27/log.jsonl.gz','log')]:
    assert digest(Path(f))==arg[k]
design=arg['design']
assert design['target']==1000000 and design['age_days']==[1,7,30,90] and design['bytes']==[4096,65536]
assert design['views']==[1,60,600,6000] and design['snapshot']=='2025-02-01T00:00:00Z'
c.execute(f"""create view b as from 'reframe{n}/combined.parquet';
create view u as from 'reframe{n}/reviewed.parquet';
create view h as from 'heldIdentity72/held.parquet';
create view a as from 'adjudicate{n}/results.parquet';
create temp table v as from 'dispute_inputs/actions.parquet' semi join a using(page_id);
create temp table lg as select *,at_utc::timestamp tm from read_json_auto('log27/log.jsonl.gz',sample_size=-1);
create temp table terminal as select a.page_id,l.log_id,l.associated,l.tm,
    case when r.action='move' then 'last_nonmain_operation' else 'draft_move_linked' end outcome
 from a join h using(page_id) join v r on r.page_id=a.page_id and r.ts=h.last_event and r.entity='page'
 join lg l on l.tm=r.ts and l.kind='move'
   and ((r.action='move' and r.ns=h.last_space and r.title=h.last_title and l.dst=case r.ns
        when 118 then 'Draft:' when 119 then 'Draft_talk:' when 1 then 'Talk:' when 2 then 'User:'
        when 3 then 'User_talk:' when 4 then 'Wikipedia:' when 14 then 'Category:' end || r.title)
     or (r.action='create' and a.tie='linked' and a.row_count=2 and r.ns=0 and r.title=h.last_title
        and l.src=r.title and l.dst='Draft:'||r.title and l.no_redirect=1))
 join v z on z.page_id=r.page_id and z.rev=l.associated and z.entity='revision'
      and abs(epoch(z.ts-l.tm))<=1 and z.content_hash is not null
 where a.finding='unresolved' and l.tm>='2025-01-22' and l.tm<'2025-02-01'
   and (r.action='move' or (z.ts=r.ts and exists(select 1 from v child where child.page_id=r.page_id
     and child.entity='revision' and child.rev=a.rev and child.parent=z.rev and child.ts=r.ts)))
   and not exists(select 1 from v w where w.page_id=r.page_id and (w.ts>l.tm or
        (w.ts=l.tm and w.entity='page' and w.action<>r.action)))
   and not exists(select 1 from lg q where q.tm>=l.tm and q.log_id<>l.log_id and (q.src=l.dst or q.dst=l.dst))
   qualify count(*) over(partition by a.page_id)=1;
create temp table decisions as select a.* replace(
   case when t.page_id is not null then 'outside'
     when a.reason in ('anchored','created') and h.jan_rev is not null and
       (h.jan_ns is distinct from 0 or h.jan_title is distinct from a.title) then 'unresolved' else a.finding end as finding,
   case when t.page_id is not null then t.outcome
     when a.reason in ('anchored','created') and h.jan_rev is not null and
       (h.jan_ns is distinct from 0 or h.jan_title is distinct from a.title) then 'jan_name_conflict' else a.reason end as reason),
   t.log_id,t.associated from a join h using(page_id) left join terminal t using(page_id);
create temp table reviewed as select u.page_id,u.finding previous,coalesce(d.finding,u.finding) finding
   from u left join decisions d using(page_id);
create temp table eligible as select * from decisions where finding in ('text_checked','not_covered');
create temp table added as with v as (from 'deltaDaily60/slice.parquet'),
  ids as (select a.page_id,sum(v.visits)::bigint visits,sum(if(a.title=v.title,v.visits,0))::bigint same_title,
    count(distinct day_utc)filter(v.visits>0) active_days from eligible a join v using(page_id)
    where a.last_day is null or v.day_utc>a.last_day group by 1),
  names as (select a.page_id,sum(if(v.page_id is null,v.visits,0))::bigint absent_id,
    sum(if(v.page_id is not null,v.visits,0))::bigint other_id from eligible a join v using(title)
    where v.page_id is distinct from a.page_id and (a.last_day is null or v.day_utc>a.last_day) group by 1),
  t as (select a.page_id,a.title,a.rev,a.nbytes,'reviewed' cohort,a.reason route,a.finding body,a.last_day,
     if(a.last_day is null,'consistent','partial') finding,coalesce(i.visits,0) visits,coalesce(i.same_title,0) same_title,
     coalesce(s.absent_id,0) absent_id,coalesce(s.other_id,0) other_id,coalesce(i.active_days,0) active_days,
     least(60,greatest(0,date '2025-01-30'-coalesce(a.last_day,date '2024-12-01'))) observed_days,
     case when ts>='2025-01-31' then '01_le1' when ts>='2025-01-25' then '02_1to7'
      when ts>='2025-01-02' then '03_7to30' when ts>='2024-11-03' then '04_30to90' else '05_gt90' end recency,
     case when nbytes<4096 then 1 when nbytes<65536 then 2 else 3 end size_bin from eligible a
     left join ids i using(page_id) left join names s using(page_id))
   select * from t;
create macro band(v) as case when v=0 then 0 when v<60 then 1 when v<600 then 2 when v<6000 then 3 else 4 end;
create temp table additions as select *,case when last_day is not null then 'partial' when other_id>0 then 'title_conflict'
    when band(visits)<>band(same_title) or band(visits)<>band(visits+absent_id) then 'sensitive' else 'robust' end evidence,
    case when last_day is null and other_id=0 then band(visits) end heat_band from added;
create temp table combined as from b union all by name from additions""")
assert one("select count(*) from decisions join u using(page_id) where u.finding<>'unresolved'")== (0,)
assert one("select count(*),count(distinct page_id) from reviewed")== (4994,4994)
assert one("""select count(*) from reviewed v left join combined c using(page_id) where
    (v.finding in ('not_covered','text_checked') and c.body is distinct from v.finding)
    or (v.finding in ('unresolved','outside') and c.page_id is not null)""")== (0,)
assert one("select count(distinct day_utc),min(day_utc)::varchar,max(day_utc)::varchar from 'deltaDaily60/slice.parquet'")== (60,'2024-12-02','2025-01-30')
assert one("select count(*) from added a join h using(page_id) where a.title is distinct from h.jan_title and a.title is distinct from h.edit_title and a.title is distinct from h.proposed_title")== (0,)
before,added=one('select (select count(*) from b),(select count(*) from additions)')
total=before+added
assert one('select count(*),count(distinct page_id),count(distinct title),count(distinct rev) from combined')==(total,)*4
assert one("""select count(*) from combined where recency is null or recency='unknown' or active_days>observed_days
 or same_title>visits or ((heat_band is null)<>(evidence not in ('robust','sensitive')))""")== (0,)
def traffic(tbl):return one('select sum(visits),sum(same_title) from '+tbl)
assert tuple(x+y for x,y in zip(traffic('b'),traffic('added')))==traffic('combined')
cells=rows("""select recency,size_bin,coalesce(heat_band,-1),count(*),count(*)filter(body='text_checked'),
   count(*)filter(evidence='sensitive'),sum(visits) from combined group by 1,2,3 order by 1,2,3""")
left=design['target']-len(cells)
quota=[1+left*g[3]//total for g in cells]
for i in sorted(range(len(cells)),key=lambda j:(-(left*cells[j][3]%total),j)):
    if sum(quota)>=design['target']:break
    if quota[i]<cells[i][3]:quota[i]+=1
assert sum(quota)==design['target'] and all(q<=g[3] for q,g in zip(quota,cells))
projected=[list(g)+[q] for g,q in zip(cells,quota)]
obj=dict(baseline=before,rows=total,added=added,disputes=counts('select finding,count(*) from reviewed group by 1'),
    by_stage=rows('select prior,finding,count(*) from decisions group by all order by all'),
    reasons=rows('select finding,reason,count(*) from decisions group by all order by all'),
    ties=rows("select prior,tie,finding,reason,count(*) from decisions where row_count>1 group by all order by all"),
    changes=counts('select finding,count(*) from decisions group by 1'),
    bodies=counts('select body,count(*) from combined group by 1'),days=60,traffic=traffic('combined'),
    added_visits=traffic('added'),quality=counts('select evidence,count(*) from combined group by 1'),
    age=counts('select recency,count(*) from combined group by 1'),groups=len(cells),quota_sum=sum(quota),
    heat_unassigned_preview=sum(g[-1] for g in projected if g[2]==-1),
    expected_checked_if_uniform=sum(g[-1]*g[4]/g[3] for g in projected),
    columns=['recency','size_bin','heat_or_minus_one','pages','text_checked','sensitive','visits','preview_quota'],
    preview=projected,preliminary=True,full_history=False,draw_allowed=False)
out.mkdir()
paths=[]
for table in ['combined','reviewed','decisions','additions']:
    dst=out/(table+'.parquet')
    c.execute(f"copy {table} to '{dst}' (format parquet,compression zstd)")
    obj[table+'_sha256']=digest(dst)
    paths.append(dst)
publish(obj,'重核一月身份与最终移动，更新候选、逐页可见天数和试算配额，未抽样',paths)
