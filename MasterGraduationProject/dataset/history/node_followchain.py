"""Compare against the fixed 252 cohort. Do not change frame decisions with retrospective data."""
for f,k in [('chainaudit252/chains.parquet','chain'),('creationaudit252/diagnosis.parquet','creation'),
    ('childguard252/combined.parquet','prior'),('population/xml252_months18.parquet','before'),
    (f'population/xml{n}_months18.parquet','current')]:
    assert digest(Path(f))==arg[k]
c.execute(f"""create view base as from 'population/xml252_months18.parquet';
 create view next_xml as from 'population/xml{n}_months18.parquet';
 create temp table delta as from next_xml anti join base using(page_id);
 create view cohort as from 'chainaudit252/chains.parquet';
 create temp table joined as select g.page_id,g.followup,g.tip=x.rev matches,x.quality,x.kind,x.ties
 from cohort g join delta x using(page_id);
 create temp table screening as select x.page_id,b.body,case
 when x.ties<>1 then 'same_second'
 when x.rev<>b.rev or x.nbytes is distinct from b.nbytes then 'revision_or_length'
 when x.quality<>'ok' then 'source_quality'
 when x.kind in ('direct','qualified') then 'redirect'
 when x.kind='no_directive' then 'text_match' else 'unknown' end code
 from delta x join 'childguard252/combined.parquet' b using(page_id)""")
assert one('select count(*) from base anti join next_xml using(page_id)')==(0,)
assert one("select count(*) from screening where body<>'not_covered'")== (0,)
assert one("select count(*) from delta where ts>='2025-02-01'")== (0,)
assert one('select count(*) from joined join cohort using(page_id) where xml_present')==(0,)
obj=dict(added_ids=one("select count(*) from delta")[0],overlap=one("select count(*) from screening")[0],
  screen=counts("select code,count(*) from screening group by 1"),
  chains=one('select count(*),countif(matches),countif(matches and quality=\'ok\' and ties=1) from joined'),
  groups=rows("select followup,count(*),countif(matches) from joined group by 1 order by 1"),
  isolated=one("select count(*) from 'creationaudit252/diagnosis.parquet' join next_xml using(page_id)")[0],
  baseline=252,precheck_only=True,used_for_selection=False,draw_allowed=False)
assert sum(obj['screen'].values())==obj['overlap']
publish(obj,'第252包固定清单的增量投影核对。先检查同秒多版，再检查版本和长度，再区分正文和重定向。不调整成员。')
