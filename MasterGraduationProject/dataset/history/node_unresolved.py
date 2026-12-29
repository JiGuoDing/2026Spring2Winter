"""Measure exposure to identity uncertainty using unfiltered logged IDs. Never relabel an ID from traffic."""
assert digest(Path('review76/review.parquet'))==arg['review']
assert digest(Path('residual72/unresolved.parquet'))==arg['residual']
c.execute("""create temp table pending as select page_id,review_group from 'review76/review.parquet' a
   join 'residual72/unresolved.parquet' b using(page_id) where a.finding='unresolved' and b.kind='opening'""")
assert one('select count(*),count(distinct page_id) from pending')==(3243,3243)
assert len(arg['days'])==n==15
c.execute("create temp table trace(page_id bigint,dt varchar,visits bigint)")
for k,h in arg['days'].items():
    path=Path('partitions/views')/(k+'.parquet')
    assert digest(path)==h
    c.execute(f"""insert into trace select page_id,'{k}',sum(visits)::bigint from '{path}' semi join pending using(page_id)
      group by 1""")
c.execute("""create temp table total as select page_id,review_group,coalesce(sum(visits),0)::bigint visits,
  count(*) filter(visits>0) active from pending left join trace using(page_id) group by 1,2""")
assert one('select count(*),max(active)<=15,min(visits)>=0 from total')==(3243,True,True)
summary=dict(unfiltered_by_role=True,used_to_change_inclusion=False,
  counts=one("select count(*),count(*) filter(visits>0),sum(visits),max(visits) from total"),
  groups=rows("""select review_group,count(*),count(*) filter(visits>0),sum(visits),max(visits)
      from total group by 1 order by 4 desc"""))
out.mkdir()
p=out/'unattributed.parquet'
c.execute(f"copy total to '{p}' (format parquet,compression zstd)")
summary['sha256']=digest(p)
publish(summary,'固定争议名单后核对日志中同页号记录，不将其视为可归属正文访问量',[p])
