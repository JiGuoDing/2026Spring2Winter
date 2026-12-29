"""Verify quiet January snapshots separately from older event attribution. Do not read later roster or use traffic for admission."""
for f,k in [(f'exposure{n}/combined.parquet','combined'),(f'integrate{n}/reviewed.parquet','reviewed'),
 (f'integrate{n}/decisions.parquet','source'),('integrate228/reviewed.parquet','fixed'),
 ('heldIdentity72/held.parquet','held'),('deltaDaily60/slice.parquet','subset'),('incident156/evidence.parquet','history'),
 (f'population/xml{n}_months18.parquet','current'),('dispute_inputs/actions.parquet','actions'),
 ('dispute_inputs/extra.parquet','earlier'),('log27/log.jsonl.gz','log'),('stub23/info.json','meta'),
 ('ownership108/review_needed.parquet','flags'),('rosters/jan23/roster_verified.json','jan')]:
    assert digest(Path(f))==arg[k]
def checked(root,parts,key):
    result=[]
    for name,rec in parts.items():
        p=Path(root)/name
        assert digest(p)==(rec[key] if key else rec)
        result.append(str(p))
    return result
jan=read('rosters/jan23/roster_verified.json')
assert jan['complete'] and jan['dump_footer'].startswith('-- Dump completed on 2025-01-23')
jr=checked('rosters/jan23',jan['parts'],None)
mr=checked('stub23',read('stub23/info.json')['parts'],'sha256')
sr=checked('stubmain',{f'part{int(i):02}.parquet':r for i,r in arg['files'].items()},'sha256')
assert len(mr)==len(sr)==27
events=[]
for month in ['2024-12','2025-01']:
    pin,=ROOT.glob('UPLOAD_SHA256_*_events_'+month+'.txt')
    p='partitions/events/'+month+'.parquet'
    assert digest(Path(p))+'  '+ROOT.name+'/'+p in pin.read_text().splitlines()
    events.append(p)
design=arg['design']
assert design['target']==1000000 and design['age_days']==[1,7,30,90] and design['bytes']==[4096,65536]
assert design['views']==[1,60,600,6000] and design['snapshot']=='2025-02-01T00:00:00Z'
c.execute(f"""create view b as from 'exposure{n}/combined.parquet';
create view u as from 'integrate{n}/reviewed.parquet';
create view h as from 'heldIdentity72/held.parquet';
create temp table fixed as select page_id from 'integrate228/reviewed.parquet' where finding='unresolved';
create temp table g as select h.*,d.prior,d.reason why,d.row_count from 'integrate{n}/decisions.parquet' d
 join h using(page_id) where d.finding='unresolved';
create temp table j as from read_parquet({jr!r}) semi join g using(page_id);
create temp table m as from read_json_auto({mr!r},sample_size=-1) semi join g using(page_id);
create temp table s as from read_parquet({sr!r}) semi join g using(page_id);
create view bridge as from 'population/jan22_31.parquet';
create temp table v as from 'dispute_inputs/actions.parquet' semi join g using(page_id)
 union all by name from 'dispute_inputs/extra.parquet' semi join g using(page_id);
create temp table l as select *,at_utc::timestamp tm from read_json_auto('log27/log.jsonl.gz',sample_size=-1);
create temp table y as from 'population/xml{n}_months18.parquet' semi join g using(page_id);
create temp table competing as select distinct page_id from g where jan_title in (select title from b)
 or jan_rev in (select rev from b) or page_id in (select page_id from 'ownership108/review_needed.parquet'
 union select event_owner from 'ownership108/review_needed.parquet');
create temp table z as select src title,tm from l where tm>='2025-01-22' union all
 select dst,tm from l where tm>='2025-01-22' and dst is not null;
create temp table busy as select distinct g.page_id from g join bridge e using(page_id)
 union select g.page_id from g join bridge e on e.ns=0 and e.title=g.jan_title
 union select g.page_id from g join bridge e on e.rev=g.jan_rev
 union select g.page_id from g join z on z.title=g.jan_title""")
if n==228:
    c.execute("create temp table px(page_id bigint,rev bigint,ts timestamp,parent bigint,nbytes bigint,quality varchar,digest varchar,kind varchar)")
    for path,spec in arg['priority'].items():
        assert digest(Path(path))==spec['sha256']
        c.execute(f"""copy px from '{path}' (format csv,header false,compression gzip,delim '\t',quote '',escape '')""")
    c.execute("""insert into y by name select *,count(*) over(partition by page_id) as ties from px semi join g using(page_id)
        qualify row_number() over(partition by page_id order by rev)=1""")
for t in ('m','s','j','y','g'):
    assert one(f"select count(*)-count(distinct page_id) from {t}")== (0,)
for t,col in [('m','ts'),('l','tm'),('bridge','ts'),('v','ts'),('s','ts')]:
    assert one(f"select count(*) from {t} where {col} is null or {col}>='2025-02-01'")== (0,)
assert one("select count(*) from fixed")== (2348,)
assert one("select count(*) from g left join j using(page_id) where g.jan_rev is distinct from j.rev or g.jan_ns is distinct from j.ns or g.jan_title is distinct from j.title")== (0,)
assert one("select count(*) from g where (row_count is not null)<>(page_id in (select page_id from y))")== (0,)
c.execute("""create temp table anchors as
 select g.page_id,g.prior,g.why,g.row_count,j.title,j.rev,j.nbytes,m.ts,
   case when g.dec_ns=0 and g.dec_title=j.title and not g.dec_redirect and g.dec_rev=j.rev and g.dec_size=j.nbytes then 'two_rosters'
      else 'january_snapshot' end as route,
   case when y.page_id is null then 'not_covered'
     when y.ties=1 and y.rev=j.rev and y.ts=m.ts and y.digest=m.digest and y.parent=m.parent
      and y.nbytes=j.nbytes and y.quality='ok' and y.kind='no_directive' then 'text_checked'
     else 'xml_conflict' end as checked
 from g join j using(page_id) join m using(page_id) join s using(page_id)
 left join y using(page_id) anti join competing using(page_id) anti join busy using(page_id)
 where g.last_event<'2025-01-22' and j.ns=0 and j.is_wikitext and not j.is_redirect and j.nbytes>0
   and m.ns=0 and m.title=j.title and m.rev=j.rev and not m.redirect and m.model='wikitext'
   and m.digest is not null and m.nbytes=j.nbytes and m.ts<'2025-01-22'
   and s.wiki and not s.redirect and s.rev=m.rev and s.ts=m.ts and s.nbytes=m.nbytes and coalesce(s.parent,0)=m.parent
   and not exists(select 1 from v where v.page_id=g.page_id and v.entity='revision' and
       (v.ts>m.ts or (v.ts=m.ts and v.rev<>m.rev) or
        (v.rev=m.rev and (v.ts<>m.ts or v.nbytes is distinct from m.nbytes or
        v.content_hash is distinct from m.digest or coalesce(v.parent,0)<>m.parent))))
   and (exists(select 1 from v where v.page_id=g.page_id and v.entity='revision' and v.rev=m.rev)
    or (g.dec_ns=0 and g.dec_rev=j.rev and g.dec_size=j.nbytes and g.dec_title=j.title and not g.dec_redirect));
create temp table nonmain as select g.page_id from g join j using(page_id)
 join v on v.page_id=g.page_id and v.rev=g.edit_rev and v.entity='revision'
 where g.last_space>0 and g.last_space=j.ns and g.dec_ns=j.ns and g.period_changes=0 and g.period_main=0
  and g.last_event=v.ts and v.ts>='2025-01-22' and v.ns=j.ns and v.title=g.last_title
  and v.content_hash is not null and v.nbytes>0 and g.n_at_last=1
  and not exists(select 1 from bridge w where w.page_id=g.page_id and
    (w.entity='page' or w.ns is distinct from j.ns or w.title is distinct from g.last_title))
  and not exists(select 1 from z where ends_with(z.title,':'||g.last_title))
  and not exists(select 1 from s where s.page_id=g.page_id)
  and not exists(select 1 from m where m.page_id=g.page_id and m.ns<>j.ns)
  and not exists(select 1 from y where y.page_id=g.page_id and (y.rev<>v.rev or y.ties<>1));
create temp table decisions as select g.page_id,g.prior,g.why,g.row_count,a.title,a.rev,a.nbytes,a.ts,
 case when a.checked in ('not_covered','text_checked') then a.checked when nm.page_id is not null then 'outside'
    else 'unresolved' end finding,
 case when a.checked='xml_conflict' then a.checked when a.page_id is not null then a.route
    when nm.page_id is not null then 'nonmain_both_rosters' else g.why end reason,
 null::date last_day from g left join anchors a using(page_id) left join nonmain nm using(page_id);
create temp table reviewed as select u.page_id,u.finding previous,coalesce(d.finding,u.finding) finding
 from u left join decisions d using(page_id);
create temp table initial as from decisions where finding in ('not_covered','text_checked')""")
assert one("select count(*) from decisions")==one("select count(*) from u where finding='unresolved'")
assert one("select count(*) from initial where row_count is not null and finding<>'text_checked'")== (0,)
assert one("select count(*) from initial join busy using(page_id)")== (0,)
c.execute(f"""create temp table ev as select page_id,title,ns,entity,ts,created from read_parquet({events!r})
 where ts>='2024-12-01' and ts<'2025-02-01'
 and (page_id in (select page_id from initial) or title in (select title from initial));
create temp table risk as select page_id,max(dt) last_risk,bool_or(inverted) inverted from (
 select a.page_id,v.ts::date dt,coalesce(v.created>v.ts,false) inverted from initial a join ev v using(page_id)
 where v.entity='page' or v.ns is distinct from 0 or v.title is distinct from a.title or v.created>v.ts
 union all select a.page_id,v.ts::date,false from initial a join ev v using(title)
 where v.ns=0 and v.page_id is distinct from a.page_id
 union all select page_id,last_day,false from initial where last_day is not null) group by 1;
create temp table eligible as select d.* replace(case when last_risk>=date '2024-12-02' then last_risk end as last_day),
   case when last_risk>=date '2024-12-02' then 'partial'
    when h.dec_ns is distinct from 0 or h.dec_title is distinct from d.title or h.dec_redirect is distinct from false
    or h.dec_size is null or h.dec_size<=0 or (h.dec_rev=d.rev and h.dec_size<>d.nbytes) then 'anchor_uncertain'
    when last_risk is not null then 'prior_day_transition' else 'consistent' end anchor_grade
 from decisions d join initial i using(page_id) join h using(page_id) left join risk using(page_id);
create temp table added as with v as (from 'deltaDaily60/slice.parquet'),
  ids as (select a.page_id,sum(v.visits)::bigint visits,sum(if(a.title=v.title,v.visits,0))::bigint same_title,
    count(distinct day_utc)filter(v.visits>0) active_days from eligible a join v using(page_id)
    where a.last_day is null or v.day_utc>a.last_day group by 1),
  names as (select a.page_id,sum(if(v.page_id is null,v.visits,0))::bigint absent_id,
    sum(if(v.page_id is not null,v.visits,0))::bigint other_id from eligible a join v using(title)
    where v.page_id is distinct from a.page_id and (a.last_day is null or v.day_utc>a.last_day) group by 1),
  t as (select a.page_id,a.title,a.rev,a.nbytes,'reviewed' cohort,a.reason route,a.finding body,a.last_day,
     a.anchor_grade finding,coalesce(i.visits,0) visits,coalesce(i.same_title,0) same_title,
     coalesce(s.absent_id,0) absent_id,coalesce(s.other_id,0) other_id,coalesce(i.active_days,0) active_days,
     least(60,greatest(0,date '2025-01-30'-coalesce(a.last_day,date '2024-12-01'))) observed_days,
     case when ts>='2025-01-31' then '01_le1' when ts>='2025-01-25' then '02_1to7'
      when ts>='2025-01-02' then '03_7to30' when ts>='2024-11-03' then '04_30to90' else '05_gt90' end recency,
     case when nbytes<4096 then 1 when nbytes<65536 then 2 else 3 end size_bin from eligible a
     left join ids i using(page_id) left join names s using(page_id))
   select * from t;
create macro band(v) as case when v=0 then 0 when v<60 then 1 when v<600 then 2 when v<6000 then 3 else 4 end;
create temp table additions as select *,case when last_day is not null then 'partial' when finding<>'consistent' then 'anchor_uncertain' when other_id>0 then 'title_conflict'
    when band(visits)<>band(same_title) or band(visits)<>band(visits+absent_id) then 'sensitive' else 'robust' end evidence,
    case when last_day is null and finding='consistent' and other_id=0 then band(visits) end heat_band from added;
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
    changes=counts('select finding,count(*) from decisions group by 1'),
    bodies=counts('select body,count(*) from combined group by 1'),days=60,traffic=traffic('combined'),
    added_visits=traffic('added'),quality=counts('select evidence,count(*) from combined group by 1'),
    age=counts('select recency,count(*) from combined group by 1'),groups=len(cells),quota_sum=sum(quota),
    heat_unassigned_preview=sum(g[-1] for g in projected if g[2]==-1),
    expected_checked_if_uniform=sum(g[-1]*g[4]/g[3] for g in projected),
    columns=['recency','size_bin','heat_or_minus_one','pages','text_checked','sensitive','visits','preview_quota'],
    preview=projected,preliminary=True,full_history=False,draw_allowed=False)
obj.update(fixed=counts('select finding,count(*) from reviewed semi join fixed using(page_id) group by 1'),
    before_fixed=counts('select finding,count(*) from u semi join fixed using(page_id) group by 1'),
    added_quality=counts('select evidence,count(*) from additions group by 1'),
    isolated=rows("""select g.prior,count(*),countif(g.last_space=0),countif(i.lone_create),countif(i.later>0),
      countif(i.no_redirect=1 or i.old_id<>g.page_id),countif(g.page_id in (select page_id from j)),
      countif(g.page_id in (select page_id from m)) from g join 'incident156/evidence.parquet' i using(page_id)
      where g.prior in ('delete_peer_only','move_peer_only') group by 1 order by 1"""),
    before_opening_only=True)
assert sum(obj['fixed'].values())==2348
assert sum(obj['added_quality'].values())==added
out.mkdir()
paths=[]
for table in ['combined','risk','additions','decisions','reviewed']:
    dst=out/(table+'.parquet')
    c.execute(f"copy {table} to '{dst}' (format parquet,compression zstd)")
    obj[table+'_sha256']=digest(dst)
    paths.append(dst)
publish(obj,'一月名册、修订和操作逐条核验，单列固定队列，复算观察日和热度，未抽样',paths)
