"""Test uniqueness against all page events. Keep destination revisions separate from operation owners."""
for name in ['matched','pairs']:
    path=Path(f'lifecross{n}/{name}.parquet')
    assert digest(path)==arg['tables'][name]
    c.execute(f"create view {name} as from '{path}'")
paths=[]
for m,h in arg['months'].items():
    path=Path(f'partitions/events/{m}.parquet')
    assert digest(path)==h
    paths.append(str(path))
assert digest(Path('log27/log.jsonl.gz'))==arg['ops']
c.execute(f"""create temp table logs as select log_id,src,dst,at_utc t from read_json_auto('log27/log.jsonl.gz',sample_size=-1)
 semi join matched using(log_id);
 create temp table e as select page_id,entity,ts,title,ns,action,rev,parent from read_parquet({paths!r})
 where ts>='2024-12-01' and ts<'2025-02-01';
 create temp table hits as select a.log_id,count(*) hit_count,countif(v.page_id=a.page_id) same_owner
 from matched a join logs l using(log_id) join e v on l.t=v.ts and v.entity='page' and v.ns=0
 and a.action=v.action and (v.title=l.src or v.title=l.dst) group by a.log_id;
 create temp table audit as select a.page_id,a.ts,a.log_id,a.action,l.src,l.dst,h.hit_count,h.same_owner,
 a.associated,a.linked_id,a.linked_ts,a.same_src,a.same_dst,
 v.title=l.dst and v.ns=0 as revision_at_dest,v.title=l.src and v.ns=0 as revision_at_source,
 v.parent=0 or v.parent is null as no_parent,case when a.linked_id is null then 'not_linked'
 when a.linked_id=a.page_id and a.ts=a.linked_ts then 'same_id_time'
 when a.linked_id=a.page_id then 'same_id_time_diff'
 when a.ts=a.linked_ts then 'different_id_same_time' else 'different_id_time_diff' end link_type
 from matched a join hits h using(log_id) join logs l using(log_id)
 left join e v on v.rev=a.associated and v.entity='revision'""")
assert one("select count(*),count(distinct log_id),countif(same_owner<>1) from audit")== (sum(x[2] for x in arg['matched_counts']),)*2+(0,)
assert one("select count(*) from audit where ts>='2025-02-01'")== (0,)
obj=dict(operations=rows("select action,count(*),countif(hit_count=1),countif(hit_count>1) from audit group by 1 order by 1"),
 moves=rows("""select link_type,count(*),countif(hit_count=1),countif(revision_at_source),
 countif(revision_at_dest),countif(no_parent) from audit where action='move' group by 1 order by 1"""),
 paired=one("""select count(*),countif(d.hit_count=1 and r.hit_count=1),
 countif(d.hit_count=1 and r.hit_count=1 and p.elapsed<=60),
 countif(d.hit_count=1 and r.hit_count=1 and p.elapsed<=60 and p.page_id=77727880)
 from pairs p join audit d on d.log_id=p.deletion join audit r on r.log_id=p.restoration
 where p.same_title and d.page_id=r.page_id and p.page_id=d.page_id"""),
 draw_allowed=False,eligibility_changed=False)
out.mkdir()
dest=out/'cross_links.parquet'
c.execute(f"""copy (select * exclude(src,dst) from audit where action='move' order by log_id)
 to '{dest}' (format parquet,compression zstd)""")
obj['sha256']=digest(dest)
publish(obj,'按全站主空间事件复核争议页操作匹配的唯一性和移动关联修订目标，禁止移交所有权',[dest])
