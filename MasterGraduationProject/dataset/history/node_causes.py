"""Investigate exceptional revision paths without folding them into the population decision."""
for f,k in [(f'boundaries{n}/review.parquet','boundary'),(f'superseded{n}/changes.parquet','changed'),
           ('population/jan22_31.parquet','events'),('log27/log.jsonl.gz','log')]:
    assert digest(Path(f))==arg[k]
c.execute(f"""create temp table v as from 'boundaries{n}/review.parquet';
 create temp table e as from 'population/jan22_31.parquet' semi join v using(page_id);
 create temp table moments as select v.page_id,count(*) rows_seen,count(*)filter(e.rev=d.m_parent) base_parent
    from v join 'superseded{n}/changes.parquet' d using(page_id,rev) join e on e.page_id=v.page_id
    where v.verdict='other_revisions' and e.entity='revision' and e.ts=d.m_ts and e.rev<>d.m_rev group by 1;
 create temp table b as select v.page_id,max(e.created) last_creation,
    count(*)filter(e.rev=v.rev and (e.content_hash is null or e.nbytes is null)) bad_head,
    count(*)filter(e.content_hash is null or e.nbytes is null) missing_metadata
    from v join e using(page_id) where e.entity='revision' group by 1;
 create temp table logs as select *,at_utc::timestamp t from read_json_auto('log27/log.jsonl.gz',format='newline_delimited',sample_size=-1)
    where kind='move' and at_utc::timestamp>='2025-01-22' and at_utc::timestamp<'2025-02-01';
 create temp table final_move as select v.page_id,e.ts from v join e using(page_id)
    where e.entity='page' and e.action='move' and e.ns=0 and e.title=v.title group by v.page_id,e.ts
    qualify row_number() over(partition by v.page_id order by e.ts desc)=1;
 create temp table hit as select v.page_id,count(distinct l.log_id) confirmed
    from v join final_move f using(page_id) join logs l on l.dst=v.title and l.t=f.ts
    join e on e.rev=l.associated and e.page_id=v.page_id and e.entity='revision' group by 1;
 create temp table result as select v.page_id,v.verdict,v.extra_flags,v.body,v.heat_band,b.bad_head,b.missing_metadata,
    coalesce(h.confirmed,0) confirmed,b.last_creation,case
     when v.verdict='other_revisions' and k.rows_seen=k.base_parent and k.rows_seen=v.off_path then 'same_second_parent'
     when v.verdict='missing_intermediate' and v.off_path=0 and (v.j_rev=v.missing or v.roster_observed) and h.confirmed=1
       then 'anchored_move'
     when v.extra_flags=2 and h.confirmed=1 then 'move_evidence'
     when v.extra_flags=4 and b.last_creation>='2025-02-01' then 'later_creation'
     when (v.extra_flags & 1)=1 then 'metadata_missing'
     else 'inspect' end reason
    from v join b using(page_id) left join hit h using(page_id) left join moments k using(page_id)""")
assert one("select count(*),count(distinct page_id) from result")== (one('select count(*) from v')[0],)*2
obj=dict(rows=one('select count(*) from result')[0],reasons=counts('select reason,count(*) from result group by 1'),
    bad_head=one('select sum(bad_head) from result')[0],
    details=rows("""select reason,verdict,count(*),count(heat_band),count(*)filter(body='text_checked')
      from result group by all order by 1,2"""),full_history=False,changed_population=False)
out.mkdir()
dest=out/'causes.parquet'
c.execute(f"copy result to '{dest}' (format parquet,compression zstd)")
obj['sha256']=digest(dest)
publish(obj,'查验同秒父修订、末次移动日志关联和缺失元数据所在位置，保留生命周期异常和原始分类',[dest])
