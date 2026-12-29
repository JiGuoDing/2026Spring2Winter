"""Find revision IDs without the owner restriction used for tracing, without reassigning pages."""
assert digest(Path('archivelinks72/traced.parquet'))==arg['traced']
assert digest(Path('exclusion420/reviewed_safe.parquet'))==arg['safe']
c.execute("""create view traced as from 'archivelinks72/traced.parquet';
    create view fixed as select page_id,finding from 'exclusion420/reviewed_safe.parquet' where in_fixed""")
ids=[x[0] for x in rows("select distinct stop_id from traced where endpoint='not_observed' order by 1")]
assert len(ids)==10 and min(ids)>0
c.execute("create temp table matches (rev bigint,owner bigint,parent bigint,stamp timestamp,src varchar)")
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
    c.execute(f"""insert into matches select rev,page_id,parent,ts,'{p.stem}' from '{p}'
        where rev in ({','.join(map(str,ids))}) and entity='revision' """)
c.execute("""create temp table audit as
 select t.page_id, t.stop_id, m.owner,m.parent,m.stamp,m.src, f.finding,
 case when count(m.rev) over (partition by t.page_id)>1 then 'ambiguous'
 when m.rev is null then 'absent' when m.owner is null or m.owner<=0 then 'no_owner'
 when m.owner=t.page_id then 'same_owner' else 'other_owner' end as result
 from traced t left join matches m on t.stop_id=m.rev left join fixed f using(page_id)
 where t.endpoint='not_observed'""")
assert one('select count(distinct page_id) from audit')[0]==10
obj=dict(months=289,matched=one('select count(distinct rev) from matches')[0],
    findings=counts('select result,count(distinct page_id) from audit group by 1'),
    status=rows("select t.endpoint,f.finding,count(*) from traced t left join fixed f using(page_id) group by all order by all"),
    eligibility_changed=False,draw_allowed=False)
out.mkdir()
dest=out/'lookup.parquet'
c.execute(f"copy (select * from audit order by page_id,stamp,owner) to '{dest}' (format parquet,compression zstd)")
obj['sha256']=digest(dest)
publish(obj,'按十个缺口的修订号在289个月内跨页号重查。保留不同归属，不转移资格和热度',[dest])
