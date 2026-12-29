"""Cross-batch reconciliation, including removals and changes to any previously accepted candidate."""
for batch,letter in [(n-24,'a'),(n,'b')]:
    for table,h in arg[str(batch)].items():
        path=Path(f'childguard{batch}/{table}.parquet')
        assert digest(path)==h
        c.execute(f"create view {letter}_{table} as from '{path}'")
assert digest(Path('integrate228/reviewed.parquet'))==arg['fixed']
assert digest(Path(f'population/xml{n}_months18.parquet'))==arg['current']
c.execute(f"""create temp table fixed as from 'integrate228/reviewed.parquet' where finding='unresolved';
create temp table transitions as select coalesce(a.page_id,b.page_id) page_id,a.body old_body,b.body new_body,
 a.title is distinct from b.title or a.rev is distinct from b.rev or a.nbytes is distinct from b.nbytes as changed_version,
 a.evidence is distinct from b.evidence or a.heat_band is distinct from b.heat_band or a.recency is distinct from b.recency
 or a.visits is distinct from b.visits or a.observed_days is distinct from b.observed_days changed_stratum
 from a_combined a full join b_combined b using(page_id);
create temp table removed as select a.page_id,a.rev,a.body,x.kind,x.quality,x.ties,x.rev new_rev,
 case when x.page_id is null then 'other_review'
 when x.ties<>1 then 'tied'
 when x.rev<>a.rev or x.nbytes is distinct from a.nbytes then 'revision_or_length'
 when x.quality<>'ok' then 'bad_text' when x.kind in ('direct','qualified') then 'redirect'
 else 'other_review' end reason from a_combined a anti join b_combined b using(page_id)
 left join 'population/xml{n}_months18.parquet' x using(page_id)""")
def size(tbl):return one('select count(*) from '+tbl)[0]
assert size('fixed')==2348
assert size('transitions')==size('b_combined')+size('removed')
assert one("select count(*) from transitions where old_body is not null and new_body is not null and (changed_version or changed_stratum)")== (0,)
assert one("select count(*) from transitions where old_body='text_checked' and new_body is distinct from old_body")== (0,)
obj=dict(rows=size('b_combined'),base=size('a_combined'),removed=size('removed'),
    changes=rows("select old_body,new_body,count(*) from transitions group by all order by all"),
    losses=counts("select reason,count(*) from removed group by 1"),
    fixed=rows("""select a.finding,b.finding,count(*) from a_reviewed a join b_reviewed b using(page_id)
      semi join fixed using(page_id) group by 1,2 order by 1,2"""),
    queue=rows("""select a.page_id is not null,b.page_id is not null,count(*) from a_held_all a
      full join b_held_all b using(page_id) group by 1,2 order by 1,2"""),
    newly_held=one("select count(*) from b_held_all b anti join a_held_all a using(page_id)")[0],
    unchanged_survivors=True,draw_allowed=False)
out.mkdir()
p=out/'removed.parquet'
c.execute(f"copy removed to '{p}' (format parquet,compression zstd)")
obj['sha256']=digest(p)
publish(obj,'相邻两批全连接，检查原有版本、热度、移出原因和固定队列转移，不改变成员',[p])
