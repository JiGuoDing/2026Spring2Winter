"""Follow the exact 914 missing IDs. Keep page events, title peers and revision holders separate."""
assert n==612
for view,k,f in [('held','held','heldIdentity72/held'),('routed','routed','routegaps612/fixed'),
        ('prior','earlier','routegaps588/fixed'),('ledger','selected','queuehistory564/selected'),
        ('xml','current','population/xml612_months18'),('rivals','owner52','revtransfer588/review')]:
    assert digest(Path(f+'.parquet'))==arg[k]
    c.execute(f"create view {view} as from '{f}.parquet'")
assert digest(Path('log27/log.jsonl.gz'))==arg['ops']
c.execute("""create temp table focus as
 select h.page_id,h.dec_rev,h.jan_rev,h.dec_ns,h.jan_ns,h.jan_redirect,h.jan_size,h.dec_size,
 h.last_space,h.prior_code,h.last_event,g.history_edits,p.page_id is null as newly_routed
 from routed g join held h using(page_id)
 left join (from prior where status='integrated' and not has_tip) p using(page_id)
 where g.status='integrated' and not g.has_tip;
 create temp table oldfacts as from ledger semi join focus using(page_id);
 create temp table anchors as
 select page_id,'jan' period_id,jan_rev rev,jan_size nbytes from focus where jan_rev>0
 union all select page_id,'dec',dec_rev,dec_size from focus where dec_rev>0;
 create temp table seek as select rev from anchors union select rev from oldfacts where entity='revision' and rev>0""")
assert one("select count(*),count(distinct page_id),countif(newly_routed) from focus")== (914,914,5)
assert one("select count(*) from focus join xml using(page_id)")== (0,)
paths={Path('partitions/events/'+m+'.parquet'):h for m,h in arg['base'].items()}
for name in arg['groups']:
    for line in (ROOT.parent/name).read_text().splitlines():
        h,rel=line.split('  ',1)
        if not rel.endswith('.parquet'):continue
        p=Path(rel).relative_to(ROOT.name)
        assert p.parent==Path('history289/events') and p not in paths
        paths[p]=h
assert sorted(p.stem for p in paths)==[f'{2001+i//12:04}-{1+i%12:02}' for i in range(289)]
for p,h in paths.items():assert digest(p)==h
parts=[]
for i in range(1,28):
    p=Path(f'stubmain/part{i:02}.parquet')
    assert digest(p)==arg['files'][str(i)]['sha256']
    parts.append(str(p))
archives=[str(p) for p in sorted(paths)]
c.execute(f"""create temp table facts as select page_id,entity,action,ts,ns,rev,parent,nbytes,content_hash,title
 from read_parquet({archives!r},union_by_name=true) where ts<'2025-02-01' and
 (page_id in (from focus select page_id) or (entity='revision' and (rev in (from seek) or parent in (from seek))));
 create temp table ev as from facts semi join focus using(page_id);
 create temp table fresh as select * exclude(title) from ev;
 create temp table stub as from read_parquet({parts!r}) where page_id in (from focus select page_id) or rev in (from seek);
 create temp table lg as select log_id,at_utc::timestamp t,src,dst,kind,op,associated,no_redirect
 from read_json_auto('log27/log.jsonl.gz',sample_size=-1)""")
for left,right in [('fresh','oldfacts'),('oldfacts','fresh')]:
    assert one(f"select count(*) from (from {left} except all from {right})")== (0,)
assert one("select count(*) from lg where t is null or t<'2024-12-01' or t>='2025-02-01'")== (0,)
assert one("select count(*) from stub where ts is null or ts>='2025-02-01'")== (0,)
c.execute("""create temp table totals as select page_id,count(*) cnt,countif(entity='revision') edits,
 countif(entity='page' and action='create') births,countif(ns=0) main_seen,countif(ns is null) unknown_ns,
 countif(entity='page' and action in ('delete','restore','move','merge')) changes,
 max(ts) last_seen,max(ts) filter(entity='revision') last_edit from ev group by page_id;
 create temp table solo as select e.page_id,e.ts,e.ns,
 (case e.ns when 0 then '' when 1 then 'Talk:' when 2 then 'User:' when 3 then 'User_talk:'
 when 4 then 'Wikipedia:' when 5 then 'Wikipedia_talk:' when 6 then 'File:' when 7 then 'File_talk:'
 when 10 then 'Template:' when 11 then 'Template_talk:' when 14 then 'Category:' when 15 then 'Category_talk:'
 when 100 then 'Portal:' when 118 then 'Draft:' when 119 then 'Draft_talk:' end)||e.title as src
 from ev e join totals a using(page_id) where a.cnt=1 and a.births=1;
 create temp table peers as select s.page_id,l.log_id,l.kind,l.op,l.no_redirect,l.associated,
 count(*) over(partition by l.log_id) ids_per_log,count(*) over(partition by s.page_id) logs_per_id
 from solo s join lg l on s.ts=l.t and s.src=l.src;
 create temp table owner_checks as select a.page_id,a.period_id,a.rev,a.nbytes,
 count(e.rev) linked,countif(e.page_id=a.page_id) own,countif(e.page_id<>a.page_id) foreign_n,
 countif(e.nbytes=a.nbytes) same_size,min(e.page_id) holder_id
 from anchors a left join facts e on a.rev=e.rev and e.entity='revision' group by all;
 create temp table across as select e.page_id,e.rev,e.ts,x.page_id other_id,
 e.ts=t.last_edit is_last,e.ts=x.ts and e.nbytes=x.nbytes and e.content_hash=x.digest
 and coalesce(e.parent,0)=coalesce(x.parent,0) metadata_match
 from ev e join totals t using(page_id) join xml x using(rev) where e.entity='revision';
 create temp table kids as select a.page_id,a.rev,countif(b.page_id<>a.page_id) other_children,
 countif(b.page_id=a.page_id) local_children from ev a join totals t using(page_id)
 left join facts b on b.entity='revision' and b.parent=a.rev and b.ts>=a.ts
 where a.entity='revision' and a.ts=t.last_edit group by all;
 create temp table detail as select f.*,t.* exclude(page_id),
 case when t.cnt=1 and t.births=1 then 'creation_only' when t.edits>0 then 'has_revisions'
 else 'other_events' end evidence_group,
 (select count(*) from peers p where p.page_id=f.page_id) peer_count,
 (select count(*) from stub s where s.page_id=f.page_id) stub_rows,
 (select count(*) from owner_checks o where o.page_id=f.page_id and linked=1 and foreign_n=1) other_holders,
 (select count(*) from across a where a.page_id=f.page_id) xml_links,
 (select count(*) from kids k where k.page_id=f.page_id and k.other_children>0) foreign_parent_links
 from focus f join totals t using(page_id)""")
assert one("select count(*),countif(evidence_group='creation_only'),countif(edits>0),countif(cnt=0) from detail")==tuple(arg['expected'])
assert one("select count(*) from detail where history_edits<>edits or last_seen>='2025-02-01'")== (0,)
assert one("select count(*) from across where page_id=other_id")== (0,)
obj=dict(months=len(paths),rows=914,eligibility_changed=False,draw_allowed=False,
    event_rows=one("select count(*) from fresh")[0],
    groups=rows("""select evidence_group,count(*),countif(newly_routed),countif(main_seen>0),
      countif(unknown_ns>0),count(jan_rev),count(dec_rev),countif(stub_rows>0),countif(changes>0),
      countif(other_holders>0),countif(xml_links>0),countif(foreign_parent_links>0)
      from detail group by 1 order by 1"""),
    births=rows("""select ns=0,coalesce(kind,'no_match'),coalesce(op,'no_match'),count(distinct s.page_id),
      countif(ids_per_log=1 and logs_per_id=1),countif(no_redirect=1),countif(associated>0)
      from solo s left join peers using(page_id) group by all order by 1,2,3"""),
    isolated=one("""select count(*),countif(peer_count=1),countif(peer_count>1),countif(main_seen>0),
      countif(main_seen=0 and unknown_ns=0 and jan_rev is null and dec_rev is null and stub_rows=0)
      from detail where evidence_group='creation_only'"""),
    anchors=rows("""select period_id,count(*),countif(linked=0),countif(linked>1),
      countif(linked=1 and own=1),countif(linked=1 and foreign_n=1),countif(linked=1 and foreign_n=1 and same_size=1)
      from owner_checks group by 1 order by 1"""),
    other_xml=one("""select count(*),count(distinct page_id),countif(is_last),countif(metadata_match),
      countif(is_last and metadata_match) from across"""),
    overlap52=one("""select count(distinct d.page_id),count(distinct r.page_id)
      from detail d join rivals r on d.page_id=r.event_id or d.page_id=r.page_id"""))
out.mkdir()
obj['tables']={}
outputs=[]
for name in ('detail','owner_checks','peers','across','kids'):
    p=out/(name+'.parquet')
    c.execute(f"copy (from {name} order by all) to '{p}' (format parquet,compression zstd)")
    obj['tables'][name]=digest(p)
    outputs.append(p)
publish(obj,'逐号核验 914 个未见期初记录页号的 289 个月事件、名册版本、跨号修订和同秒操作。保留未定身份',outputs)
