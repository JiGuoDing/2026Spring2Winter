"""Expose overlaps between identity, missing/unclear XML and legacy review lists, never relabel as ineligible."""
for f,k in [(f'childguard{n}/held_all.parquet','queue'),(f'childguard{n}/combined.parquet','combined'),
  (f'refresh{n}/hit.parquet','checks'),('ownership108/review_needed.parquet','owners'),
  (f'guarddelta{n}/removed.parquet','delta'),(f'population/xml{n}_months18.parquet','current'),
  ('integrate228/reviewed.parquet','fixed')]:
    assert digest(Path(f))==arg[k]
c.execute(f"""create view b as from 'childguard{n}/combined.parquet';
 create view held as from 'childguard{n}/held_all.parquet';
 create view owner_review as from 'ownership108/review_needed.parquet';
 create view raw as select page_id,assessment from 'refresh{n}/hit.parquet' where assessment not in ('text_checked','redirect');
 create view changes as from 'guarddelta{n}/removed.parquet' where reason<>'redirect';
 create temp table ids as select page_id from held union select page_id from owner_review
 union select page_id from raw union select page_id from changes;
 create temp table todo as select i.page_id,h.page_id is not null as identity_check,
    o.page_id is not null as owner_check,raw.assessment,c.reason as recent,x.quality,c.rev=x.rev same_revision,
    f.finding='unresolved' as in_fixed
    from ids i anti join b using(page_id) left join held h using(page_id)
    left join owner_review o using(page_id) left join raw using(page_id) left join changes c using(page_id)
    left join 'population/xml{n}_months18.parquet' x using(page_id)
    left join 'integrate228/reviewed.parquet' f using(page_id)""")
assert one('select count(*)-count(distinct page_id) from todo')==(0,)
assert one('select count(*) from held anti join todo using(page_id)')==(0,)
assert one('select count(*) from changes anti join todo using(page_id)')==(0,)
obj=dict(total=one('select count(*) from todo')[0],in_fixed=one('select count(*) from todo where in_fixed')[0],
   overlap=rows("select identity_check,owner_check,assessment,count(*) from todo group by all order by all"),
   recent=rows("select recent,quality,same_revision,identity_check,count(*) from todo where recent is not null group by all order by all"),
   changed=False,draw_allowed=False)
out.mkdir()
p=out/'todo.parquet'
c.execute(f"copy todo to '{p}' (format parquet,compression zstd)")
obj['sha256']=digest(p)
publish(obj,'对照身份、版本归属、正文异常清单，保留独立原因并去重，不调整总体',[p])
