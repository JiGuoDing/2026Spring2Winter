"""Report potential selection effects on the held subset. No ranking or recruiting pages via observed activity."""
for path,k in [(f'childguard{n}/held_all.parquet','queue'),(f'childguard{n}/combined.parquet','guard'),
    (f'bridgegap{n}/decisions.parquet','decisions'),(f'checkgap{n}/comparison.parquet','post'),
    ('integrate228/reviewed.parquet','fixed'),('deltaDaily60/slice.parquet','subset'),
    (f'childguard{n}/reviewed.parquet','reviewed'),('heldIdentity72/held.parquet','held'),
    ('incident156/evidence.parquet','history')]:
    assert digest(Path(path))==arg[k]
c.execute(f"""create view t as from 'childguard{n}/held_all.parquet';
create view b as from 'childguard{n}/combined.parquet';
create view raw as from 'deltaDaily60/slice.parquet';
create temp table v as select h.page_id,h.last_event,h.last_title,h.last_space,coalesce(d.prior,'subsequent') as prior,
    p.role_seen from 'heldIdentity72/held.parquet' h join t using(page_id)
    join 'integrate228/reviewed.parquet' r using(page_id)
    left join 'bridgegap{n}/decisions.parquet' d using(page_id)
    left join 'checkgap{n}/comparison.parquet' p using(page_id) where r.finding='unresolved';
create temp table hits as select v.page_id,v.prior,v.last_event,v.last_space,v.role_seen,
 coalesce(sum(a.visits),0) hits,coalesce(sum(a.visits)filter(a.title=v.last_title),0) same_name
 from v left join raw a using(page_id) group by all;
create temp table isolated as select v.page_id,v.prior,v.last_space,v.last_event,i.old_id,i.no_redirect,i.lone_create,
 coalesce(sum(a.visits)filter(a.page_id<>v.page_id and a.day_utc>v.last_event::date),0) after_other,
 coalesce(sum(a.visits)filter(a.page_id=v.page_id),0) own
 from v join 'incident156/evidence.parquet' i using(page_id) left join raw a on a.title=v.last_title
 where v.prior in ('delete_peer_only','move_peer_only') group by all""")
assert one("select count(*) from b join t using(page_id)")== (0,)
assert one("select count(*),count(distinct page_id) from hits")== (one('select count(*) from v')[0],)*2
assert one("select count(distinct day_utc),min(day_utc)::varchar,max(day_utc)::varchar from raw")== (60,'2024-12-02','2025-01-30')
assert one("select count(*) from isolated where not lone_create or (prior='delete_peer_only' and (old_id is null or old_id=page_id)) or (prior='move_peer_only' and no_redirect<>1)")== (0,)
size=one('select count(*) from hits')[0]
obj=dict(held=size,other_held=one('select count(*) from t')[0]-size,
    columns=['origin','held','last_main','last_in_bridge','any_id_visits','id_visits','same_name_visits','max_id_visits'],
    details=rows("""select prior,count(*),countif(last_space=0),countif(last_event>='2025-01-22'),countif(hits>0),
      sum(hits),sum(same_name),max(hits) from hits group by 1 order by 1"""),
    post_only=rows("select role_seen,count(*) from hits group by 1 order by 1"),
    isolated_columns=['origin','rows','main','main_with_later_days','main_with_other_id_after','self_by_name'],
    isolated=rows("""select prior,count(*),countif(last_space=0),countif(last_space=0 and last_event<'2025-01-30'),
    countif(last_space=0 and after_other>0),countif(own>0) from isolated group by 1 order by 1"""),
    concentration=one("""select sum(hits),sum(hits)filter(rn<=10),sum(hits)filter(rn<=100),
      countif(hits>=6000),countif(last_space=0 and hits>=6000) from
      (select *,row_number() over(order by hits desc,page_id) rn from hits)"""),
    membership_changed=False,used_for_selection=False,draw_allowed=False)
publish(obj,'汇总固定未定队列的原始访问痕迹和同名异号风险，不能当作可归属访问量，不调整资格')
