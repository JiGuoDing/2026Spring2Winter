"""Null-safe independent verification of every candidate tip, isolating metadata from accessible text."""
for k,f in [('gaps','gapowners588/missing'),('frame588','childguard588/combined')]:
    assert digest(Path(f+'.parquet'))==arg[k]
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
c.execute(f"""create temp table target as select m.page_id,m.rev,m.nbytes,m.last_revision,m.classification,
 f.title,f.heat_band from 'gapowners588/missing.parquet' m join 'childguard588/combined.parquet' f
 using(page_id,rev,nbytes) where m.category='pending';
 create temp table recomputed as select g.page_id,g.rev,g.heat_band,g.classification,e.page_id owner_id,
 e.ns=0 and e.title=g.title as matching_name,e.ts=g.last_revision as latest_time,e.nbytes=g.nbytes as same_length,
 e.content_hash is not null as hash_present,case when e.rev is null then 'no_event'
 when e.page_id is null or e.page_id<=0 then 'no_owner'
 when e.page_id<>g.page_id then 'other'
 when e.ts is distinct from g.last_revision or e.nbytes is distinct from g.nbytes or e.nbytes is null then 'check'
 else 'matched' end result from target g left join read_parquet({paths!r},union_by_name=true) e
 on e.rev=g.rev and e.entity='revision' and e.ts<'2025-02-01'""")
assert one("select count(*),count(distinct page_id),count(distinct rev) from recomputed")== (11926,11926,11926)
obj=dict(months=289,groups=rows("""select result,classification,count(*),countif(matching_name),
 countif(hash_present),countif(matching_name and hash_present)
 from recomputed group by all order by 1,2"""),
 heat=rows("select result,heat_band,count(*) from recomputed group by all order by 1,2"),
 eligibility_changed=False,draw_allowed=False)
out.mkdir()
p=out/'check.parquet'
c.execute(f"copy (from recomputed order by page_id) to '{p}' (format parquet,compression zstd)")
obj['sha256']=digest(p)
publish(obj,'重查缺失正文对应的全站修订号，区分页号、时间、长度、名称和内容摘要可用性，不补写正文',[p])
