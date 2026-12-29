"""Test whether a same-second title operation names an event on the disputed ID or a peer."""
assert n==636
for table in ['detail','peers','across','owner_checks']:
    p=Path('missingtrace612')/(table+'.parquet')
    assert digest(p)==arg['root_trace'][table]
    c.execute(f"create view {table} as from '{p}'")
for view,key,name in [('route','routed','routegaps636/fixed'),('ledger','ledger','queuehistory564/selected'),
                      ('xml','current','population/xml636_months18')]:
    assert digest(Path(name+'.parquet'))==arg[key]
    c.execute(f"create view {view} as from '{name}.parquet'")
assert digest(Path('log27/log.jsonl.gz'))==arg['ops']
paths=[]
for m,h in arg['months'].items():
    p=Path(f'partitions/events/{m}.parquet')
    assert digest(p)==h
    paths.append(str(p))
c.execute(f"""create temp table missing as from route where status='integrated' and not has_tip;
 create temp table added as from missing anti join detail using(page_id);
 create temp table logs as select log_id,at_utc::timestamp t,src,dst,kind,op,associated
 from read_json_auto('log27/log.jsonl.gz',sample_size=-1);
 create temp table events as select page_id,ts,ns,title,entity,action,rev from read_parquet({paths!r})
 where ts>='2024-12-01' and ts<'2025-02-01';
 create temp table births as select e.page_id,e.title,e.ns,e.ts,l.src,l.dst,l.log_id,l.kind,l.op,l.associated
 from events e join peers p on p.page_id=e.page_id join logs l on p.log_id=l.log_id and l.t=e.ts
 where e.entity='page' and e.action='create';
 create temp table at_source as select b.page_id,e.page_id other_id,b.kind,b.log_id,
 b.ts,e.action,e.ns,e.title,e.ns=b.ns and e.title=b.title source_match,
 (case e.ns when 0 then '' when 1 then 'Talk:' when 2 then 'User:' when 3 then 'User_talk:'
 when 4 then 'Wikipedia:' when 5 then 'Wikipedia_talk:' when 6 then 'File:' when 7 then 'File_talk:'
 when 10 then 'Template:' when 11 then 'Template_talk:' when 12 then 'Help:' when 13 then 'Help_talk:'
 when 14 then 'Category:' when 15 then 'Category_talk:' when 100 then 'Portal:' when 101 then 'Portal_talk:'
 when 118 then 'Draft:' when 119 then 'Draft_talk:' when 828 then 'Module:' when 829 then 'Module_talk:' end)||e.title=b.dst dest_match
 from births b join events e on b.ts=e.ts and b.kind=e.action and e.entity='page';
 create temp table linked as select *,count(*) over(partition by page_id) per_birth,
 count(*) over(partition by other_id,ts,action,ns,title) per_event
 from at_source where source_match or (kind='move' and dest_match);
 create temp table unique_peer as from linked where per_birth=1 and per_event=1;
 create temp table checks as select b.page_id,b.ts,b.log_id,b.kind,b.ns,b.associated,
 u.other_id,u.source_match,u.dest_match,
 (select count(*) from linked l where l.page_id=b.page_id) candidate_events,
 (select count(*) from logs l where l.t>b.ts and (l.src=b.src or l.dst=b.src)) later_title_logs,
 (select count(*) from events e where e.entity='revision' and e.rev=b.associated and e.page_id=u.other_id) revision_at_peer,
 (select count(*) from events e where e.entity='revision' and e.rev=b.associated and e.page_id=b.page_id) revision_at_birth
 from births b left join unique_peer u using(page_id);
 create temp table conflicts as select d.page_id,d.evidence_group,d.main_seen,
 max(o.foreign_n=1 and o.linked=1) filter(o.period_id='jan') jan_other,
 max(o.foreign_n=1 and o.linked=1) filter(o.period_id='dec') dec_other,
 countif(a.metadata_match)>0 xml_other
 from detail d left join owner_checks o using(page_id) left join across a using(page_id) group by all""")
assert one("select count(*),count(distinct page_id) from missing")== (916,916)
assert one("select count(*) from detail anti join missing using(page_id)")== (0,)
assert one("select count(*) from missing join xml using(page_id)")== (0,)
assert one("select count(*),count(distinct page_id),count(distinct log_id),countif(other_id=page_id) from checks")== (600,600,600,0)
assert one("select count(*),countif(jan_other),countif(dec_other),countif(xml_other) from conflicts")== (914,38,24,12)
new_ids=[v[0] for v in rows("select page_id from added order by 1")]
assert len(new_ids)==2
allfiles={Path('partitions/events/'+m+'.parquet'):h for m,h in arg['base'].items()}
for name in arg['groups']:
    for line in (ROOT.parent/name).read_text().splitlines():
        h,rel=line.split('  ',1)
        if not rel.endswith('.parquet'):continue
        p=Path(rel).relative_to(ROOT.name)
        assert p.parent==Path('history289/events') and p not in allfiles
        allfiles[p]=h
assert sorted(p.stem for p in allfiles)==[f'{2001+i//12:04}-{1+i%12:02}' for i in range(289)]
for p,h in allfiles.items():assert digest(p)==h
sources=[str(p) for p in sorted(allfiles)]
c.execute(f"""create temp table additional_events as select page_id,entity,action,ts,ns,rev from
 read_parquet({sources!r},union_by_name=true) where ts<'2025-02-01' and page_id in ({','.join(map(str,new_ids))})""")
obj=dict(eligibility_changed=False,draw_allowed=False,original=914,current_missing=916,retained=914,
         additions=rows("""select a.page_id,count(e.page_id),countif(e.entity='page' and e.action='create'),
         countif(e.entity='revision'),countif(e.ns=0),countif(e.ns is null) from added a left join additional_events e using(page_id)
         group by a.page_id order by 1"""),
         operations=rows("""select kind,ns=0,count(*),count(other_id),countif(candidate_events=0),
         countif(candidate_events>1),countif(revision_at_peer=1),countif(revision_at_birth>0),
         countif(later_title_logs>0) from checks group by 1,2 order by 1,2"""),
         distinct_peers=one("""select count(other_id),count(distinct other_id),countif(source_match),countif(dest_match)
         from checks"""),
         conflicts=one("""select countif(jan_other or dec_other),countif(jan_other and dec_other),
         countif(jan_other or dec_other or xml_other),countif(jan_other and xml_other) from conflicts"""))
out.mkdir()
obj['tables']={}
files=[]
for table in ('checks','conflicts','added','additional_events'):
    p=out/(table+'.parquet')
    c.execute(f"copy (from {table} order by all) to '{p}' (format parquet,compression zstd)")
    obj['tables'][table]=digest(p)
    files.append(p)
publish(obj,'将孤立建页与全站同秒操作按命名空间、来源标题或移动目标双向核对，不从同名推断身份',files)
