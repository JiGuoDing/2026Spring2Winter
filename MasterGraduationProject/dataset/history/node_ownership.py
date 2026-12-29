"""Independent join by revision number, never assume matching revision numbers imply matching owners."""
for f,k in [('aligned108/provisional.parquet','aligned'),('strata108/strata.parquet','strata'),
    ('population/xml108_months18.parquet','xml'),('aligned108/review.parquet','review')]:
    assert digest(Path(f))==arg[k]
files=[]
for month in ('2024-11','2024-12','2025-01'):
    name='nov24' if month=='2024-11' else 'events_'+month
    proof,=ROOT.glob('UPLOAD_SHA256_*_'+name+'.txt')
    p='partitions/events/'+month+'.parquet'
    assert digest(Path(p))+'  '+ROOT.name+'/'+p in proof.read_text().splitlines()
    files.append(p)
c.execute(f"""create view p as from 'aligned108/provisional.parquet';
 create view s as from 'strata108/strata.parquet';
 create temp table mismatched as select a.page_id,e.page_id event_owner,a.rev,a.nbytes,e.nbytes event_bytes,e.ts,e.ns,
    a.body,a.cohort,a.evidence,a.visits,a.title=e.title same_title,e.content_hash
    from read_parquet({files!r}) e join p a using(rev)
    where e.entity='revision' and e.ts>=timestamp '2024-11-03' and e.ts<timestamp '2025-02-01'
      and e.page_id is distinct from a.page_id;
 create temp table differences as select m.*,s.source_type,x.ts=m.ts and x.nbytes=m.event_bytes and x.digest=m.content_hash xml_match,
    b.page_id is not null also_in_pool,v.page_id is not null in_review
    from mismatched m join s using(page_id,rev)
    left join 'population/xml108_months18.parquet' x using(page_id,rev)
    left join p b on m.event_owner=b.page_id left join 'aligned108/review.parquet' v on m.page_id=v.page_id""")
assert one("select count(*),count(distinct page_id),count(distinct rev) from differences")== (173,173,173)
assert one("select count(*) from differences where source_type not in ('no_date','recent_gap')")== (0,)
obj=dict(rows=one("select count(*) from p")[0],revision_owner_flags=one('select count(*) from differences')[0],
    observations=one("""select count(*)filter(event_owner is null),count(*)filter(same_title),count(*)filter(event_bytes=nbytes),
        count(*)filter(xml_match),count(*)filter(also_in_pool),count(*)filter(in_review),sum(visits) from differences"""),
    distribution=rows("select cohort,body,source_type,count(*) from differences group by 1,2,3 order by 1,2,3"),
    unknown_without_hit=one("select count(*) from s anti join differences using(page_id) where recency='unknown'")[0],
    heat_and_date_missing=one("select count(*) from s where recency='unknown' and heat_band is null")[0],
    ownership_unflagged_text=one("select count(*) from p anti join differences using(page_id) where body='text_checked'")[0],
    pending_only=True,draw_allowed=False)
out.mkdir()
p=out/'review_needed.parquet'
c.execute(f"copy (from differences order by page_id) to '{p}' (format parquet,compression zstd)")
obj['sha256']=digest(p)
publish(obj,'从期初前九十天独立按修订号回查所属页号，保留归属冲突，不据此强行合并或抽样',[p])
