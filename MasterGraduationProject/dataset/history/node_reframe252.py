"""The continuous archive now includes p229 and p230. Validate equality and do not add them again."""
import sqlite3
for f,k in [(f'adjust{n}/combined.parquet','combined'),(f'adjust{n}/reviewed.parquet','reviewed'),
 ('heldIdentity72/held.parquet','held'),('population/jan22_31.parquet','events'),
 ('closeout156/resolved.parquet','closeout'),('closeout156/reviewed.parquet','prior_review'),
 ('closeout156/changes.parquet','changes'),('deltaDaily60/slice.parquet','subset'),
 ('log27/log.jsonl.gz','log'),('aligned108/provisional.parquet','aligned'),('strata108/strata.parquet','strata'),
 ('dispute_inputs/actions.parquet','actions')]:
    assert digest(Path(f))==arg[k]
design=arg['design']
assert design['target']==1000000 and design['age_days']==[1,7,30,90] and design['bytes']==[4096,65536]
assert design['views']==[1,60,600,6000] and design['snapshot']=='2025-02-01T00:00:00Z'
c.execute(f"""create view b as from 'adjust{n}/combined.parquet';
 create view u as from 'adjust{n}/reviewed.parquet';
 create view closed as from 'closeout156/resolved.parquet';
 create view decisions as from 'closeout156/reviewed.parquet';
 create temp table targets as select a.page_id,a.rev,a.digest,a.nbytes,a.ts,a.kind,l.dst,a.destination_edit
  from closed a join read_json_auto('log27/log.jsonl.gz',sample_size=-1) l on l.log_id=a.movement
  where reason='check_version' and a.kind in ('direct','qualified') and last_event=ts+interval 1 second
    and l.kind='move' and l.no_redirect=0 and l.at_utc::timestamp=last_event and l.dst is not null
    and a.rev=a.edit_rev and a.rev=a.head_rev and a.ts=a.edit_ts and a.digest=a.edit_hash
    and a.nbytes=a.edit_size and a.parent=a.edit_parent and a.parent=0 and edits=1
    and a.same_name and a.at_head=1 and a.ties=1 and a.edit_ns=a.last_space and a.later=0 and a.quality='ok';
 create temp table px(page_id bigint,rev bigint,ts timestamp,parent bigint,nbytes bigint,quality varchar,digest varchar,kind varchar)""")
idx=Path('shards/p229/index.sqlite')
proof=arg['priority']['shards/p229/opening.tsv.gz']['manifest']
assert digest(idx)+'  '+ROOT.name+'/'+str(idx) in Path(proof).read_text().splitlines()
db=sqlite3.connect(idx.resolve().as_uri()+'?mode=ro&immutable=1',uri=True)
confirmed=[]
for pid,rev,h,size,ts,kind,dst in rows('select * exclude(destination_edit) from targets'):
    actual=db.execute("""select rev,digest,bytes,ts,kind,target,status,parent from revision
       where page=? and ts<'2025-02-01'""",(pid,)).fetchall()
    if actual==[(rev,h,size,str(ts),kind,dst,'ok',0)]:confirmed.append([pid])
db.close()
c.execute("create temp table confirmed(page_id bigint primary key)")
if confirmed:c.executemany("insert into confirmed values (?)",confirmed)
assert one("select count(*) from closed join u using(page_id) where finding='unresolved'")== (2994,)
assert one("select finding from u where page_id=4289456")== ('unresolved',)
for path,f in arg['priority'].items():
    assert digest(Path(path))==f['sha256']
    c.execute(f"""copy px from '{path}' (format csv,header false,compression gzip,delim '\t',quote '',escape '')""")
assert one("select count(*)-count(distinct rev),countif(ts>='2025-02-01') from px")== (0,0)
assert n in (252,276,300) and digest(Path(f'population/xml{n}_months18.parquet'))==arg['current']
c.execute(f"""create temp table subset_check as select *,count(*) over(partition by page_id) as ties from px
   qualify row_number() over(partition by page_id order by rev)=1;
 create temp table resumed as select page_id,rev,ts,parent,nbytes,quality,digest,kind,ties
    from 'population/xml{n}_months18.parquet' where page_id between 78844483 and 79079523;
 create temp table x as from subset_check anti join resumed using(page_id);
 create temp table tests as select b.page_id,b.rev,b.body,b.cohort,b.visits,b.same_title,
   case when x.ties<>1 then 'tied'
      when x.rev is distinct from b.rev or x.nbytes is distinct from b.nbytes then 'mismatch'
      when x.quality<>'ok' or x.digest is null then 'bad_xml'
      when x.ts>='2025-01-22' and (e.ts is distinct from x.ts or coalesce(e.parent,0)<>x.parent
        or e.nbytes is distinct from x.nbytes or e.content_hash is distinct from x.digest) then 'event_conflict'
      when b.cohort='reviewed' and (h.proposed_hash is distinct from x.digest or h.proposed_ts is distinct from x.ts
        or h.proposed_parent is distinct from x.parent) then 'review_conflict'
      when b.cohort='restored' and (a.content_hash is distinct from x.digest or a.ts is distinct from x.ts
        or coalesce(a.parent,0)<>x.parent) then 'restore_conflict'
      when x.kind in ('direct','qualified') then 'redirect'
      when x.kind='no_directive' then 'text_checked' else 'uncertain' end assessment
   from b join x using(page_id)
   left join 'population/jan22_31.parquet' e on e.page_id=x.page_id and e.rev=x.rev and e.entity='revision'
   left join 'heldIdentity72/held.parquet' h on h.page_id=x.page_id
   left join 'dispute_inputs/actions.parquet' a on a.page_id=x.page_id and a.rev=x.rev and a.entity='revision';
 create temp table detail as select c.page_id,c.route,c.rev,c.nbytes,case when f.page_id is not null
    then 'move_target_redirect' else c.reason end reason from closed c left join confirmed f using(page_id);
 create temp table reviewed as select u.page_id,u.finding previous,
   case when f.page_id is not null then 'outside'
    when d.previous='unresolved' and d.finding<>'unresolved' then d.finding
    when t.assessment='text_checked' then 'text_checked' when t.assessment='redirect' then 'outside'
    when t.page_id is not null then 'unresolved' else u.finding end finding
   from u join decisions d using(page_id) left join confirmed f using(page_id) left join tests t using(page_id);
 create temp table added as with src as (from 'closeout156/changes.parquet'), v as (from 'deltaDaily60/slice.parquet'),
   idhits as (select a.page_id,sum(v.visits)::bigint visits,sum(if(v.title=a.title,v.visits,0))::bigint same_title,
     count(distinct day_utc)filter(v.visits>0) active_days from src a join v using(page_id) where day_utc>a.last_day group by 1),
   names as (select a.page_id,sum(if(v.page_id is null,v.visits,0))::bigint absent_id,
     sum(if(v.page_id is not null,v.visits,0))::bigint other_id from src a join v using(title)
     where day_utc>a.last_day and v.page_id is distinct from a.page_id group by 1)
   select a.page_id,a.title,a.rev,a.nbytes,'reviewed' cohort,'move_source_rewritten' route,
    'text_checked' body,last_day,'partial' finding,coalesce(i.visits,0) visits,coalesce(i.same_title,0) same_title,
    coalesce(t.absent_id,0) absent_id,coalesce(t.other_id,0) other_id,coalesce(i.active_days,0) active_days,
    greatest(0,date '2025-01-30'-last_day) observed_days,'partial' evidence,null::integer heat_band,
    case when ts>='2025-01-31' then '01_le1' when ts>='2025-01-25' then '02_1to7'
     when ts>='2025-01-02' then '03_7to30' when ts>='2024-11-03' then '04_30to90' else '05_gt90' end recency,
    case when nbytes<4096 then 1 when nbytes<65536 then 2 else 3 end size_bin from src a left join idhits i using(page_id)
    left join names t using(page_id)
   union all by name select p.* replace('text_checked' as body),s.recency,s.size_bin from 'aligned108/provisional.parquet' p
    join 'strata108/strata.parquet' s using(page_id,rev) where p.page_id=4289456 and p.rev=1272976405;
 create temp table combined as select b.* replace(coalesce(t.assessment,b.body) as body)
    from b left join tests t using(page_id) where t.page_id is null or t.assessment='text_checked'
    union all by name select * from added""")
assert one('select count(*) from (from subset_check except all from resumed)')==(0,)
assert one('select count(*) from (from resumed except all from subset_check)')==(0,)
assert one('select count(*) from tests')==(0,)
assert one("select count(*) from tests where body<>'not_covered' or cohort not in ('original','restored','reviewed')")== (0,)
assert one("select count(*) from added")== (1+one("select count(*) from detail where reason='moved_then_text'")[0],)
assert one("select count(*),count(distinct page_id) from reviewed")== (4994,4994)
assert one("""select count(*) from reviewed v left join combined c using(page_id) where
    (v.finding in ('not_covered','text_checked') and c.body is distinct from v.finding)
    or (v.finding in ('unresolved','outside') and c.page_id is not null)""")== (0,)
before,removed,added=one("select (select count(*) from b),(select count(*) from tests where assessment<>'text_checked'),(select count(*) from added)")
total=before-removed+added
assert one('select count(*),count(distinct page_id),count(distinct title),count(distinct rev) from combined')==(total,)*4
assert one("""select count(*) from combined where recency is null or recency='unknown' or active_days>observed_days
 or same_title>visits or ((heat_band is null)<>(evidence not in ('robust','sensitive')))""")== (0,)
def traffic(tbl):return one('select sum(visits),sum(same_title) from '+tbl)
loss=(0,0)
assert tuple(x-y+z for x,y,z in zip(traffic('b'),loss,traffic('added')))==traffic('combined')
cells=rows("""select recency,size_bin,coalesce(heat_band,-1),count(*),count(*)filter(body='text_checked'),
   count(*)filter(evidence='sensitive'),sum(visits) from combined group by 1,2,3 order by 1,2,3""")
left=design['target']-len(cells)
quota=[1+left*g[3]//total for g in cells]
for i in sorted(range(len(cells)),key=lambda j:(-(left*cells[j][3]%total),j)):
    if sum(quota)>=design['target']:break
    if quota[i]<cells[i][3]:quota[i]+=1
assert sum(quota)==design['target'] and all(q<=g[3] for q,g in zip(quota,cells))
projected=[list(g)+[q] for g,q in zip(cells,quota)]
obj=dict(baseline=before,rows=total,added=added,removed=removed,disputes=counts('select finding,count(*) from reviewed group by 1'),
    checks={'text_checked':0},loss=loss,already_counted=one('select count(*) from resumed')[0],
    detail=counts("select reason,count(*) from detail group by 1"),target_checks=len(confirmed),
    target_with_destination=one("select count(*) from confirmed join targets using(page_id) where destination_edit")[0],
    held_extra=rows("select previous,finding,count(*) from reviewed where previous<>finding group by all order by 1,2"),
    bodies=counts('select body,count(*) from combined group by 1'),days=60,traffic=traffic('combined'),
    added_visits=traffic('added'),quality=counts('select evidence,count(*) from combined group by 1'),
    age=counts('select recency,count(*) from combined group by 1'),groups=len(cells),quota_sum=sum(quota),
    heat_unassigned_preview=sum(g[-1] for g in projected if g[2]==-1),
    expected_checked_if_uniform=sum(g[-1]*g[4]/g[3] for g in projected),
    columns=['recency','size_bin','heat_or_minus_one','pages','text_checked','sensitive','visits','preview_quota'],
    preview=projected,preliminary=True,full_history=False,draw_allowed=False)
out.mkdir()
paths=[]
for table in ['combined','reviewed','detail','tests','added']:
    dst=out/(table+'.parquet')
    c.execute(f"copy {table} to '{dst}' (format parquet,compression zstd)")
    obj[table+'_sha256']=digest(dst)
    paths.append(dst)
publish(obj,'核对连续目录中的两个先行分卷，避免重复记账，应用已核查的身份变动，未抽样',paths)
