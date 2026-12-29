"""Check all pre-opening event months for missing XML page IDs, and locate candidate revision IDs globally."""
assert digest(Path('childguard588/combined.parquet'))==arg['frame588']
assert digest(Path('routegaps588/fixed.parquet'))==arg['fixed_table']
pieces=','.join(map(str,arg['split_ids']))
c.execute("create temp table intervals(lo bigint,hi bigint)")
c.executemany("insert into intervals values (?,?)",arg['route_intervals'])
c.execute(f"""create temp table gap as
 select page_id,'pending' category,rev,nbytes from (
 select f.page_id,f.rev,f.nbytes,i.hi from 'childguard588/combined.parquet' f
 asof left join intervals i on f.page_id>=i.lo where f.body='not_covered')
 where page_id<=hi and page_id not in ({pieces})
 union all select page_id,'fixed',null,null from 'routegaps588/fixed.parquet'
 where status='integrated' and not has_tip""")
assert counts("select category,count(*) from gap group by 1")==arg['expected']
assert one("select count(distinct page_id),count(distinct rev) from gap")== (12835,11926)
files={Path('partitions/events/'+m+'.parquet'):h for m,h in arg['base'].items()}
for g in arg['groups']:
    for line in (ROOT.parent/g).read_text().splitlines():
        h,rel=line.split('  ',1)
        if not rel.endswith('.parquet'):continue
        p=Path(rel).relative_to(ROOT.name)
        assert p.parent==Path('history289/events') and p not in files
        files[p]=h
assert sorted(p.stem for p in files)==[f'{2001+i//12:04}-{1+i%12:02}' for i in range(289)]
for path,h in files.items():assert digest(path)==h
paths=[str(p) for p in sorted(files)]
c.execute(f"""create temp table events as select page_id,entity,action,ts,rev,nbytes
 from read_parquet({paths!r},union_by_name=true)
 where ts<'2025-02-01' and (page_id in (select page_id from gap) or
 (entity='revision' and rev in (select rev from gap where rev>0)));
 create temp table clocks as select page_id,count(*) total,countif(entity='revision') revisions,
 countif(entity='page' and action='create') births,max(ts) last_seen,
 max(ts) filter(entity='revision') last_revision from events group by page_id;
 create temp table linkage as select g.page_id,count(*) matches_n,countif(g.page_id=e.page_id) own,
 countif(g.page_id=e.page_id and g.nbytes=e.nbytes) same_size,
 countif(g.page_id=e.page_id and e.ts=a.last_revision) latest
 from gap g join events e on g.rev=e.rev and e.entity='revision'
 left join clocks a on a.page_id=g.page_id group by g.page_id;
 create temp table classified as select g.*,a.total,a.revisions,a.births,a.last_seen,a.last_revision,
 case when g.category='fixed' then case when a.total=1 and a.births=1 then 'creation_only'
     when a.revisions>0 then 'has_revisions' else 'no_visible_revision' end
 when l.matches_n is null then 'not_found' when l.matches_n<>1 then 'ambiguous'
 when l.own<>1 then 'other_or_unknown_id' when l.same_size<>1 then 'size_diff_or_unknown'
 when l.latest<>1 then 'later_visible_edit' else 'same_latest_time_and_size' end as classification
 from gap g left join clocks a using(page_id) left join linkage l using(page_id)""")
assert one("select count(*),count(distinct page_id) from classified")== (12835,12835)
obj=dict(months=289,groups=rows("""select category,classification,count(*) from classified
 group by 1,2 order by 1,2"""),draw_allowed=False,eligibility_changed=False)
out.mkdir()
p=out/'missing.parquet'
c.execute(f"copy (from classified order by page_id) to '{p}' (format parquet,compression zstd)")
obj['sha256']=digest(p)
publish(obj,'对已处理范围内无期初索引的候选和争议页，按全站修订号和原页号复核历史事件，不恢复正文或改变资格',[p])
