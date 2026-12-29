"""Keep conflicts traceable across provisional frames, without rewriting any sampling inputs."""
for tag,src in [('audit_rows','gapstrict588/check'),('problem','revtransfer588/review'),
                ('comparison','population/xml612_months18'),('frame',f'childguard{n}/combined'),
                ('todo',f'exclusion{n}/todo_safe')]:
    path=Path(src+'.parquet')
    assert digest(path)==arg[tag]
    c.execute(f"create view {tag} as from '{path}'")
assert one("""select count(*) from problem p full join (from audit_rows where result='other') a using(page_id,rev)
 where p.page_id is null or a.page_id is null or p.event_id is distinct from a.owner_id""")== (0,)
c.execute("""create temp table review as
 select p.page_id,p.rev,p.event_id,p.ts,p.nbytes,f.heat_band,p.cohort,p.route,
 f.page_id is not null in_frame, f.body, f.rev=p.rev unchanged_rev, t.page_id is not null in_existing_queue,
 x.page_id is not null xml_seen,x.page_id=p.event_id xml_same_owner,
 x.ts=p.ts and x.nbytes=p.nbytes as xml_metadata_match,x.quality,x.ties,
 case when f.page_id is null then 'outside_frame' when f.rev<>p.rev then 'changed_revision'
 when f.body='text_checked' then 'checked_requires_review' else 'pending_requires_review' end as finding
 from problem p left join frame f using(page_id) left join todo t on t.page_id=p.page_id
 left join comparison x on x.rev=p.rev""")
assert one('select count(*),count(distinct page_id) from review')==(52,52)
obj=dict(summary=rows("""select finding,in_existing_queue,count(*),countif(xml_seen),
 countif(xml_same_owner),countif(xml_same_owner and xml_metadata_match),countif(xml_same_owner and ties>1)
 from review group by 1,2 order by 1,2"""),
 current=one("select count(*) from todo")[0],extra=one("select count(*) from review where in_frame and not in_existing_queue")[0],
 draw_allowed=False,eligibility_changed=False)
out.mkdir()
dest=out/'additional.parquet'
c.execute(f"copy (from review order by page_id) to '{dest}' (format parquet,compression zstd)")
obj['sha256']=digest(dest)
publish(obj,'将跨号修订冲突与既有复核队列比对，保留独立待核表；不移动正文、不变更抽样资格',[dest])
