"""Match page-ID events to title logs without inheriting identities through a name."""
for key,f in [('safe',f'exclusion{n}/reviewed_safe'),('prior_safe',f'exclusion{n-24}/reviewed_safe'),
              ('queue',f'exclusion{n}/todo_safe'),('previous',f'exclusion{n-24}/todo_safe'),
              ('head',f'population/xml{n}_months18'),('h','heldIdentity72/held'),
              ('ledger','queuehistory564/selected')]:
    path=Path(f+'.parquet')
    assert digest(path)==arg[{'head':'archive','h':'held72'}.get(key,key)]
    c.execute(f"create view {key} as from '{path}'")
paths=[]
for m,h in arg['months'].items():
    path=Path(f'partitions/events/{m}.parquet')
    assert digest(path)==h
    paths.append(str(path))
assert digest(Path('log27/log.jsonl.gz'))==arg['ops']
c.execute(f"""create temp table ids as select s.page_id,s.raw_finding,h.jan_title,h.dec_title,h.jan_ns,h.dec_ns,
 h.jan_rev,h.dec_rev,h.last_title,h.last_space,x.rev,x.ts,x.quality,x.kind,x.ties
 from safe s left join h using(page_id) left join head x using(page_id)
 where s.in_fixed and s.finding='unresolved';
 create temp table ops as select log_id,at_utc::timestamp t,kind,op,src,dst,associated
 from read_json_auto('log27/log.jsonl.gz',sample_size=-1);
 create temp table e as select page_id,ts,ns,title,rev,parent,entity,action
 from read_parquet({paths!r}) where ts>='2024-12-01' and ts<'2025-02-01';
 create temp table local_events as from e semi join ids using(page_id);
 create temp table page_ops as select page_id,ts,title,action,count(*) multiplicity
 from local_events where entity='page' and ns=0 and action in ('delete','restore','move','merge')
 group by all;
 create temp table candidates as select x.*,o.log_id,o.associated,
 o.src=x.title as same_src,o.dst=x.title as same_dst
 from page_ops x join ops o on x.ts=o.t and (o.src=x.title or o.dst=x.title)
 and ((x.action='move' and o.kind='move') or (x.action='merge' and o.kind='merge')
 or (x.action='delete' and o.kind='delete' and o.op in ('delete','delete_redir','delete_redir2'))
 or (x.action='restore' and o.kind='delete' and o.op='restore'));
 create temp table hits as select a.*,count(*) over(partition by log_id) same_log,
 count(*) over(partition by page_id,ts,title,action) same_event from candidates a;
 create temp table matched as select h.*,v.page_id linked_id,v.ts linked_ts
 from hits h left join e v on v.entity='revision' and v.rev=h.associated
 where multiplicity=1 and same_log=1 and same_event=1;
 create temp table pairs as
 with ordered as (select *,lag(action) over w prior_action,lag(ts) over w prior_ts,
 lag(title) over w prior_title,count(*) over(partition by page_id,ts) concurrent
 from local_events where entity='page' window w as (partition by page_id order by ts,action))
 select r.page_id,r.ts,r.prior_ts,date_diff('second',r.prior_ts,r.ts) elapsed,
 a.log_id deletion,b.log_id restoration, r.title=r.prior_title same_title, r.concurrent
 from ordered r left join matched a on r.page_id=a.page_id and a.ts=r.prior_ts and a.action='delete'
 and a.title=r.prior_title left join matched b on r.page_id=b.page_id and b.ts=r.ts and b.action='restore' and b.title=r.title
 where r.action='restore' and prior_action='delete' and r.ts>r.prior_ts;
 create temp table linkage as select i.page_id,i.rev,i.quality,i.kind,i.ties,
 countif(l.page_id=i.page_id) own_children, countif(l.page_id<>i.page_id) foreign_children
 from ids i left join e l on i.rev=l.parent and l.entity='revision' and i.rev>0 group by all""")
total=arg['fixed_counts']['unresolved']
assert one('select count(*),count(distinct page_id) from ids')==(total,total)
assert one('select count(*) from ids anti join queue using(page_id)')==(0,)
assert one("select count(*) from ops where t is null or t<'2024-12-01' or t>='2025-02-01'")== (0,)
assert one("select count(*)-count(distinct log_id) from matched")== (0,)
assert one("select count(*) from ledger where ts>='2025-02-01'")== (0,)
c.execute("""create temp table flags as
 select i.page_id,i.rev,i.quality,i.kind,i.ties,i.own_children,i.foreign_children,
 (select count(*) from matched m where m.page_id=i.page_id and m.action='move') moves,
 (select count(*) from pairs p where p.page_id=i.page_id and p.deletion is not null and p.restoration is not null) paired_logs,
 (select count(*) from local_events e where e.page_id=i.page_id and e.entity='revision') edits,
 (select count(*) from ledger e where e.page_id=i.page_id and e.entity='revision') history_edits
 from linkage i""")
obj=dict(fixed=total,draw_allowed=False,eligibility_changed=False,
    entered=one('select count(*) from queue anti join previous using(page_id)')[0],
    left=one('select count(*) from previous anti join queue using(page_id)')[0],
    transition=rows("""select p.finding,s.finding,count(*) from prior_safe p join safe s using(page_id)
        where s.in_fixed and p.finding<>s.finding group by all order by all"""),
    xml=rows("select coalesce(quality,'no_xml'),count(*),countif(ties>1),countif(foreign_children>0) from flags group by 1 order by 1"),
    operations=rows("""select x.action,sum(x.multiplicity),count(m.log_id),count(distinct m.page_id),
      countif(m.linked_id=x.page_id and m.linked_ts=m.ts),countif(m.linked_id<>x.page_id)
      from page_ops x left join matched m using(page_id,ts,title,action) group by 1 order by 1"""),
    pairs=one("""select count(*),count(distinct page_id),countif(same_title and deletion is not null and restoration is not null),
      countif(elapsed<=60 and same_title and deletion is not null and restoration is not null) from pairs"""),
    example=rows("select page_id,elapsed,same_title,deletion is not null,restoration is not null from pairs where page_id=77727880"),
    owners=one("select countif(own_children>0),countif(foreign_children>0),countif(edits>0) from flags"),
    baseline=one("select count(*) from ids semi join ledger using(page_id)"))
out.mkdir()
paths=[]
obj['tables']={}
for name in ['flags','matched','pairs']:
    dest=out/(name+'.parquet')
    c.execute(f"copy (from {name} order by page_id) to '{dest}' (format parquet,compression zstd)")
    obj['tables'][name]=digest(dest)
    paths.append(dest)
publish(obj,'核对争议页号的期初前主空间操作、同秒日志、关联修订与跨号后继，保留未定身份',paths)
