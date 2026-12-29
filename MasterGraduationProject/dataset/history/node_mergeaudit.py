"""Recompute the opening classification on the complete snapshot, including inherited rows."""
for key,src in [('old',f'xml{n-24}_months18'),('new',f'xml{n}_months18'),('frame','prefix_018')]:
    path=Path('population')/(src+'.parquet')
    assert digest(path)==arg[key]
    c.execute(f"create view v_{key} as from '{path}'")
old,new,all_rows=arg['sizes']
assert one("select count(*) from v_old")== (old,)
assert one("""select count(*),count(distinct page_id),count(distinct rev),sum(ties),
    countif(ts is null or ts>='2025-02-01' or ties<1) from v_new""")== (new,new,new,all_rows,0)
# Compare every field, including nulls, without relying on row order.
assert one("""select count(*) from v_old a left join v_new b using(page_id)
 where b.page_id is null or (a.rev,a.ts,a.parent,a.nbytes,a.quality,a.digest,a.kind,a.ties,a.flag,a.outcome)
 is distinct from (b.rev,b.ts,b.parent,b.nbytes,b.quality,b.digest,b.kind,b.ties,b.flag,b.outcome)""")== (0,)
c.execute("""create temp table delta as from v_new anti join v_old using(page_id);
 create temp table ranges(job varchar,lo bigint,hi bigint,opening_rows bigint)""")
c.executemany('insert into ranges values (?,?,?,?)',arg['pieces'])
dist=rows("""select r.job,r.opening_rows,count(d.page_id),coalesce(sum(d.ties),0)
 from ranges r left join delta d on d.page_id between r.lo and r.hi group by all order by 1""")
assert len(dist)==24 and sum(x[2] for x in dist)==new-old and all(x[1]==x[3] for x in dist)
assert one("""with expected as (
 select v.page_id,v.outcome,v.flag,f.flag as actual,
 case when f.page_id is null or f.flag is null then 'no_event'
      when f.flag!='candidate' then f.flag
      when v.ties>1 then 'tied'
      when v.ts<>f.ts or v.rev<>f.rev then 'revision_conflict'
      when v.quality<>'ok' then 'bad_body'
      when v.kind in ('direct','qualified') then v.kind
      when v.kind='no_directive' then 'three_key_text'
      else 'uncertain' end label_expected
 from v_new v left join v_frame f using(page_id))
 select count(*),countif(outcome is distinct from label_expected or flag is distinct from actual) from expected""")== (new,0)
obj=dict(preserved=old,added=new-old,total=new,opening_rows=all_rows,pieces=dist,
    outcomes=counts("select outcome,count(*) from delta group by 1"),draw_allowed=False,eligibility_changed=False)
publish(obj,'复核增量合并，逐列核对全部旧页并按完整事件索引重新计算分类和新增分卷计数')
