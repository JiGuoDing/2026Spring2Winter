"""Publish a reversible population revision with the full archived metadata check. No sample."""
for f,k in [(f'refresh{n}/revised.parquet','updated'),(f'refresh{n}/review.parquet','revised_review'),
    ('strata108/strata.parquet','strata'),(f'lineage{n}/dated.parquet','dated'),(f'paircheck{n}/decisions.parquet','pair'),
    (f'superseded{n}/changes.parquet','changed'),(f'timeline{n}/moved.parquet','timeline'),
    ('deltaDaily60/slice.parquet','subset'),(f'population/xml{n}_months18.parquet','current')]:
    assert digest(Path(f))==arg[k]
files=[]
for i in range(1,28):
    path=f'stubmain/part{i:02}.parquet'
    assert digest(Path(path))==arg['files'][str(i)]['sha256']
    files.append(path)
design=arg['design']
for f,k in [('aligned108/provisional.parquet','aligned'),('heldIdentity72/held.parquet','held'),
            ('population/jan22_31.parquet','events'),('ownership108/review_needed.parquet','flags')]:
    assert digest(Path(f))==arg[k]
resolved=[]
c.execute("create temp table accepted(page_id bigint,rev bigint)")
for key,raw in arg['ties'].items():
    pid=int(key)
    rev,ts,parent,size,h,rival,route=one(f"""select proposed_rev,proposed_ts,proposed_parent,proposed_size,
        proposed_hash,rival_claim,route from 'heldIdentity72/held.parquet' where page_id={pid}""")
    assert not rival and route=='candidate_anchor_chain'
    original=raw['entries']
    assert len(original)==2 and all(len(x)==8 and int(x[0])==pid and x[5]=='ok' and x[7]=='no_directive' for x in original)
    pairs=[(int(x[1]),x[2],int(x[3]),int(x[4]),x[6]) for x in original]
    observed=rows(f"""select rev,cast(ts as varchar),parent,nbytes,content_hash from 'population/jan22_31.parquet'
       where page_id={pid} and entity='revision' and ts>=timestamp '{ts}'""")
    assert sorted(observed)==sorted(pairs) and all(x[1]==str(ts) for x in pairs)
    assert (rev,str(ts),parent,size,h) in pairs
    first,=[x for x in pairs if x[0]==parent]
    assert first[2] not in (parent,rev) and parent!=rev
    assert one(f"select ties from 'population/xml{n}_months18.parquet' where page_id={pid}")== (2,)
    assert one(f"select finding from 'refresh{n}/review.parquet' where page_id={pid}")==('unresolved',)
    assert one(f"select count(*) from 'ownership108/review_needed.parquet' where page_id={pid}")== (0,)
    c.execute('insert into accepted values (?,?)',[pid,rev])
    resolved.append([pid,parent,rev])
assert design['target']==1000000 and design['age_days']==[1,7,30,90] and design['bytes']==[4096,65536]
assert design['views']==[1,60,600,6000] and design['snapshot']=='2025-02-01T00:00:00Z'
c.execute(f"""create view p as from 'refresh{n}/revised.parquet';
 create view x as from 'population/xml{n}_months18.parquet';
 create view diffs as from 'superseded{n}/changes.parquet';
 create temp table addenda as from 'paircheck{n}/decisions.parquet' where decision='verified';
 create view visits_raw as from 'deltaDaily60/slice.parquet';
 create temp table redirects as select page_id,rev from diffs where finding='role_or_length'
      and redirect and wiki and m_rev=rev and m_bytes=nbytes and ts=m_ts;
 create temp table validation as select x.kind,x.quality,x.ties,r.outcome,count(*) pages from x
    join read_parquet({files!r}) m using(page_id,rev) left join r using(page_id,rev)
    where m.redirect and m.ts=x.ts and m.nbytes=x.nbytes and m.wiki group by all;
 create temp table excluded as select p.page_id,p.rev,p.title,p.visits,p.same_title,p.body,
    case when p.owner_flag then 'owner_quarantine' else 'redirect_at_same_revision' end reason
    from p left join redirects q using(page_id,rev) where p.owner_flag or q.page_id is not null;
 create macro band(v) as case when v=0 then 0 when v<60 then 1 when v<600 then 2 when v<6000 then 3 else 4 end;
 create temp table additions as with idhits as (
   select a.page_id,sum(v.visits)::bigint visits,sum(if(a.title=v.title,v.visits,0))::bigint same_title,
   count(distinct day_utc)filter(v.visits>0) active_days from addenda a join visits_raw v using(page_id) group by 1),
   names as (select a.page_id,sum(if(v.page_id is null,v.visits,0))::bigint absent_id,
   sum(if(v.page_id is not null,v.visits,0))::bigint other_id from addenda a join visits_raw v using(title)
    where v.page_id is distinct from a.page_id group by 1),
   tally as (select a.page_id,a.title,a.rev,a.nbytes,'paired' cohort,'verified_collision' route,a.body,
    null::date last_day,'consistent' finding,coalesce(i.visits,0) visits,coalesce(i.same_title,0) same_title,
    coalesce(t.absent_id,0) absent_id,coalesce(t.other_id,0) other_id,coalesce(i.active_days,0) active_days,
    60 observed_days,a.ts from addenda a left join idhits i using(page_id) left join names t using(page_id))
   select * exclude(ts),case when other_id>0 then 'title_conflict'
    when band(visits)<>band(same_title) or band(visits)<>band(visits+absent_id) then 'sensitive' else 'robust' end evidence,
    case when other_id=0 then band(visits) end heat_band,
    case when ts>='2025-01-31' then '01_le1' when ts>='2025-01-25' then '02_1to7'
     when ts>='2025-01-02' then '03_7to30' when ts>='2024-11-03' then '04_30to90' else '05_gt90' end recency,
    case when nbytes<4096 then 1 when nbytes<65536 then 2 else 3 end size_bin from tally
    union all by name select b.* replace('text_checked' as body),s.recency,s.size_bin
    from 'aligned108/provisional.parquet' b join accepted using(page_id,rev)
    join 'strata108/strata.parquet' s using(page_id,rev) where b.body='not_covered' and b.cohort='reviewed';
 create temp table combined as select p.* exclude(owner_flag),
    case when d.assessment='older_exact' or t.page_id is not null then '05_gt90' else s.recency end recency,s.size_bin
    from p join 'strata108/strata.parquet' s using(page_id,rev) left join 'lineage{n}/dated.parquet' d using(page_id,rev)
    left join 'timeline{n}/moved.parquet' t using(page_id,rev) anti join excluded z using(page_id)
    union all by name select * from additions;
 create temp table reviewed as select v.page_id,v.finding previous,case when a.page_id is not null then a.body
    when z.reason='redirect_at_same_revision' then 'outside' when z.page_id is not null then 'unresolved'
    else v.finding end finding from 'refresh{n}/review.parquet' v left join additions a using(page_id)
    left join excluded z using(page_id)""")
assert one("select count(*) from diffs where finding='role_or_length'")==one("select count(*) from redirects")
assert one("select count(*) from validation where quality='ok' and ties=1 and kind='no_directive'")== (0,)
assert one("select count(*) from p join redirects using(page_id,rev) where body='text_checked' or owner_flag")== (0,)
assert one("select count(*) from diffs where finding='stub_later' and not owner_flag")== (0,)
assert one("select count(*) from addenda where ts is null or ts>='2025-02-01' or nbytes<=0")== (0,)
assert one("select count(distinct day_utc),min(day_utc)::varchar,max(day_utc)::varchar from visits_raw")== (60,'2024-12-02','2025-01-30')
assert one("select count(*) from reviewed")== (4994,)
assert one("""select count(*) from reviewed v left join combined c using(page_id) where
    (v.finding in ('not_covered','text_checked') and c.body is distinct from v.finding)
    or (v.finding in ('unresolved','outside') and c.page_id is not null)""")== (0,)
before,removed,added=one('select (select count(*) from p),(select count(*) from excluded),(select count(*) from additions)')
total=before-removed+added
assert added==one('select count(*) from addenda')[0]+len(resolved)
assert one('select count(*),count(distinct page_id),count(distinct title),count(distinct rev) from combined')==(total,)*4
assert one("""select count(*) from combined where recency is null or recency='unknown' or active_days>observed_days
 or same_title>visits or ((heat_band is null)<>(evidence not in ('robust','sensitive')))""")== (0,)
def traffic(tbl):return one('select sum(visits),sum(same_title) from '+tbl)
assert tuple(x-y+z for x,y,z in zip(traffic('p'),traffic('excluded'),traffic('additions')))==traffic('combined')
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
    excluded=rows('select reason,count(*),sum(visits),count(*)filter(body=\'text_checked\') from excluded group by 1 order by 1'),
    redirect_check=rows('select kind,quality,ties,sum(pages),sum(pages)filter(outcome=\'replayed_main\') from validation group by all order by 1'),
    bodies=counts('select body,count(*) from combined group by 1'),days=60,traffic=traffic('combined'),
    added_visits=traffic('additions'),quality=counts('select evidence,count(*) from combined group by 1'),
    age=counts('select recency,count(*) from combined group by 1'),groups=len(cells),quota_sum=sum(quota),
    heat_unassigned_preview=sum(g[-1] for g in projected if g[2]==-1),
    expected_checked_if_uniform=sum(g[-1]*g[4]/g[3] for g in projected),
    columns=['recency','size_bin','heat_or_minus_one','pages','text_checked','sensitive','visits','preview_quota'],
    preview=projected,preliminary=True,full_history=False,draw_allowed=False)
obj['resolved']=resolved
out.mkdir()
paths=[]
for table in ['combined','excluded','reviewed']:
    dst=out/(table+'.parquet')
    c.execute(f"copy {table} to '{dst}' (format parquet,compression zstd)")
    obj[table+'_sha256']=digest(dst)
    paths.append(dst)
publish(obj,'合并同名历史复核，隔离页号争议并剔除同一修订的重定向，重算六十天指标及试算配额，未抽样',paths)
