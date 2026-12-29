"""Compare the full 289-month last observations against the published candidate frame and roster evidence."""
for f,k in [('exclusion324/todo_safe.parquet','todo'),('exclusion324/reviewed_safe.parquet','held'),
 ('childguard324/combined.parquet','combined'),('population/xml324_months18.parquet','source')]:
    assert digest(Path(f))==arg[k]
months=[f'{2001+i//12:04}-{i%12+1:02}' for i in range(288,-1,-1)]
root=ROOT/'history289/latest'
seen={}
for key in arg['groups']:
    for line in (ROOT.parent/key).read_text().splitlines():
        h,f=line.split('  ',1)
        p=ROOT.parent/f
        assert p.parent==root and p.name not in seen and digest(p)==h
        seen[p.name]=h
assert len(seen)==578
total=0
for m in months:
    rec=read(root/(m+'.json'))
    assert rec['newer_ids']==total and rec['month']==m and rec['sha256']==seen[m+'.parquet']
    total+=rec['added_ids']
    assert total==rec['total_ids']
assert total==arg['total']==75840583
stubs=[]
for i in range(1,28):
    path=f'stubmain/part{i:02}.parquet'
    assert digest(Path(path))==arg['stubs'][str(i)]['sha256']
    stubs.append(path)
c.execute(f"""create view latest as from read_parquet('history289/latest/*.parquet',union_by_name=true);
create view b as from 'childguard324/combined.parquet';
create view h as from 'exclusion324/todo_safe.parquet';
create view stubs as from read_parquet({stubs!r});
create view x as from 'population/xml324_months18.parquet'""")
assert one("""select count(*),count(distinct page_id),countif(page_id<1 or ts is null or ts>='2025-02-01') from latest""")== (total,total,0)
c.execute("""create temp table cmp as select b.page_id,b.rev,b.body,b.cohort,b.evidence,
 l.observation,l.ts,l.rev as observed_rev,l.ns,l.edits,l.n_at_last,
 case when l.page_id is null then 'no_event_id'
      when l.rev=b.rev and l.ns=0 and l.title=b.title then 'same_id_version_title'
      when l.rev=b.rev then 'same_version_other_identity'
      when l.rev is null then 'no_single_revision'
      when l.ns is distinct from 0 or l.title is distinct from b.title then 'different_identity'
      else 'different_version' end as match_state
 from b left join latest l using(page_id);
create temp table exceptions as select d.*,s.rev as jan_rev,s.ts as jan_ts,
 s.rev=d.rev and s.wiki and not s.redirect and s.nbytes=b.nbytes as jan_support,
 x.rev=d.rev and x.nbytes=b.nbytes and x.quality='ok' and x.kind='no_directive' and x.ties=1 as xml_support,
 x.ties as xml_ties from cmp d join b using(page_id) left join stubs s using(page_id)
 left join x using(page_id) where match_state<>'same_id_version_title';
create temp table absent as select l.page_id,l.rev,l.ts,l.title from latest l anti join r using(page_id)
 anti join b using(page_id) anti join h using(page_id)
 where l.observation='observed_main' and l.ts<'2023-08-01';
create temp table missing_review as select a.page_id,a.rev,a.ts,s.rev jan_rev,s.wiki,s.redirect,
 x.rev xml_rev,x.kind,x.quality,x.ties from absent a left join stubs s using(page_id)
 left join x using(page_id) where s.page_id is not null or x.page_id is not null""")
assert one("select count(*),count(distinct page_id) from cmp")== (6955807,6955807)
assert one("select count(*) from exceptions")==one("select count(*) from cmp where match_state<>'same_id_version_title'")
obj=dict(months=len(months),observations=total,candidates=one('select count(*) from cmp')[0],
 states=counts('select match_state,count(*) from cmp group by 1'),
 years=rows("""select year(ts),count(*),countif(match_state='same_id_version_title') from cmp group by 1 order by 1"""),
 evidence=rows("""select match_state,count(*),countif(jan_support),countif(xml_support),countif(coalesce(jan_support,false) or coalesce(xml_support,false)),countif(body='text_checked') from exceptions group by 1 order by 1"""),
 absent=one('select count(*) from absent')[0],
 leads=one("""select count(*),countif(jan_rev=rev and wiki and not redirect),countif(xml_rev=rev and kind='no_directive' and quality='ok' and ties=1) from missing_review"""),
 held=rows("""select l.observation,count(*),countif(h.in_fixed) from h left join latest l using(page_id) group by 1 order by 1"""),
 draw_allowed=False,used_for_selection=False)
out.mkdir()
files=[]
for tab in ['exceptions','missing_review','absent']:
    dst=out/(tab+'.parquet')
    c.execute(f"copy (from {tab} order by page_id) to '{dst}' (format parquet,compression zstd)")
    obj[tab+'_sha256']=digest(dst)
    files.append(dst)
publish(obj,'全289个月末次观察与候选对照，另查旧观察中的遗漏线索。末次观察不能直接确认期初存续',files)
