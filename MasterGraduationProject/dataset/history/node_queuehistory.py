"""Cross-check page activity, XML tip ownership and children before the opening cutoff."""
for f,k in [('exclusion564/todo_safe','todo'),('population/xml564_months18','xml564')]:
    assert digest(Path(f+'.parquet'))==arg[k]
c.execute("""create temp table focus as select t.page_id,x.rev,x.parent,x.ts
 from 'exclusion564/todo_safe.parquet' t left join 'population/xml564_months18.parquet' x using(page_id);
 create temp table ids as select rev from focus where rev>0 union select parent from focus where parent>0""")
assert one("select count(*),count(distinct page_id),count(distinct rev) from focus")== (2514,2514,1020)
files={Path('partitions/events/'+m+'.parquet'):h for m,h in arg['base'].items()}
for g in arg['groups']:
    for line in (ROOT.parent/g).read_text().splitlines():
        h,rel=line.split('  ',1)
        if not rel.endswith('.parquet'):continue
        path=Path(rel).relative_to(ROOT.name)
        assert path.parent==Path('history289/events') and path not in files
        files[path]=h
assert sorted(p.stem for p in files)==[f'{2001+i//12:04}-{1+i%12:02}' for i in range(289)]
for p,h in files.items():
    assert digest(p)==h
paths=[str(p) for p in sorted(files)]
c.execute(f"""create temp table selected as select page_id,entity,action,ts,ns,rev,parent,nbytes,content_hash
 from read_parquet({paths!r},union_by_name=true)
 where ts<'2025-02-01' and (page_id in (from focus select page_id) or
 (entity='revision' and (rev in (from ids) or parent in (from focus select rev where rev>0))))""")
assert one("select count(*) from selected where ts is null or ts>='2025-02-01'")== (0,)
obj=dict(months=len(paths),tables={},draw_allowed=False,eligibility_changed=False,
    activity=rows("select entity,action,count(*) from selected semi join focus using(page_id) group by all order by all"))
out.mkdir()
dest=out/'selected.parquet'
c.execute(f"copy (from selected order by page_id,ts,rev) to '{dest}' (format parquet,compression zstd)")
obj['tables']['selected']=dict(sha256=digest(dest),rows=one('select count(*) from selected')[0])
publish(obj,'全期初前公开事件按待核页号、XML 版本、父版本和直接子版本取证，不改变总体',[dest])
