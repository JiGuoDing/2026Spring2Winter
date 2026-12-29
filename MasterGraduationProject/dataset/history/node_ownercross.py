"""Read both sides and direct descendants of each cross-page revision, never transfer page identity."""
for file,key in [('parentaudit324/linkage.parquet','link'),('globalparents420/lookup.parquet','lookup'),
                 ('exclusion420/reviewed_safe.parquet','safe'),('archivelinks72/traced.parquet','traced')]:
    assert digest(Path(file))==arg[key]
c.execute("""create temp table pairs as
 select a.page_id,a.stop_id,a.owner_id as owner from 'parentaudit324/linkage.parquet' a where not same_owner
 union all select page_id,stop_id,owner from 'globalparents420/lookup.parquet' where result='other_owner'""")
assert one("select count(*),count(distinct stop_id),count(distinct page_id) from pairs")== (14,14,14)
files={Path('partitions/events/'+m+'.parquet'):h for m,h in arg['base'].items()}
for g in arg['groups']:
    for line in (ROOT.parent/g).read_text().splitlines():
        h,rel=line.split('  ',1)
        if rel.endswith('.parquet'):
            path=Path(rel).relative_to(ROOT.name)
            assert path.parent==Path('history289/events') and path not in files
            files[path]=h
assert sorted(p.stem for p in files)==[f'{2001+i//12:04}-{1+i%12:02}' for i in range(289)]
ids=','.join(str(x[0]) for x in rows('select stop_id from pairs'))
pages=','.join(str(x[0]) for x in rows('select page_id from pairs union select owner from pairs'))
c.execute("create temp table ev(pid bigint,ts timestamp,ns int,title varchar,entity varchar,action varchar,rev bigint,parent bigint)")
for p,h in files.items():
    assert digest(p)==h
    c.execute(f"""insert into ev select page_id,ts,ns,title,entity,action,rev,parent from '{p}'
     where rev in ({ids}) or parent in ({ids}) or (entity='page' and page_id in ({pages}))""")
assert one("select count(*) from ev where ts is null or ts>='2025-02-01'")== (0,)
c.execute("""create temp table edges as
 select t.page_id,t.stop_id,t.owner,f.finding,p.ts parent_ts,k.rev child_rev,k.ts child_ts,
 p.ns=k.ns same_ns,p.title=k.title same_title,k.ts>=p.ts ordered,
 (select count(*) from ev z where z.entity='revision' and z.parent=p.rev) children,
 (select count(*) from ev z where z.entity='page' and z.pid in(t.page_id,t.owner)
      and z.ts between p.ts and k.ts and z.action in ('move','restore','merge','delete')) nearby_actions,
 (select count(*) from ev z where z.entity='page' and z.pid in (t.page_id,t.owner) and z.action='merge') merge_logs
 from pairs t join ev p on p.rev=t.stop_id and p.pid=t.owner and p.entity='revision'
 left join ev k on k.parent=p.rev and k.pid=t.page_id and k.entity='revision'
 join 'exclusion420/reviewed_safe.parquet' f on t.page_id=f.page_id and f.in_fixed""")
assert one("select count(distinct page_id) from edges")== (14,)
obj=dict(total=14,summary=rows("""select finding,ordered,same_ns,same_title,children>1,nearby_actions>0,
 merge_logs>0,count(*) from edges group by all order by all"""),
 counts=one("""select count(*),count(distinct page_id) filter(child_rev is not null),countif(ordered),
 countif(same_ns and same_title),countif(children>1),countif(nearby_actions>0),countif(merge_logs>0)
 from edges"""),transferred=0,draw_allowed=False)
out.mkdir()
p=out/'edges.parquet'
c.execute(f"copy (from edges order by page_id,child_rev) to '{p}' (format parquet,compression zstd)")
obj['sha256']=digest(p)
publish(obj,'跨页修订双向核查，验证直接子修订、时序和同名性，仅存标记，不合并页号',[p])
