"""For every unresolved candidate revision owner, re-query the global archive without a page-ID predicate."""
for k,f in [('gaps','gapowners588/missing'),('frame588','childguard588/combined'),('xml612','population/xml612_months18')]:
    assert digest(Path(f+'.parquet'))==arg[k]
c.execute("""create temp table gaps as select page_id,rev,nbytes from 'gapowners588/missing.parquet'
 where category='pending' and classification='other_or_unknown_id';
 create temp table events(rev bigint,event_id bigint,ns int,ts timestamp,bytes_n bigint,has_digest boolean);
 create view f as from 'childguard588/combined.parquet';
 create view x as from 'population/xml612_months18.parquet'""")
revs=[r[0] for r in rows('select rev from gaps order by rev')]
assert len(set(revs))==len(revs)==52
files={Path('partitions/events/'+m+'.parquet'):h for m,h in arg['base'].items()}
for g in arg['groups']:
    for line in (ROOT.parent/g).read_text().splitlines():
        h,rel=line.split('  ',1)
        if not rel.endswith('.parquet'):continue
        p=Path(rel).relative_to(ROOT.name)
        assert p.parent==Path('history289/events') and p not in files
        files[p]=h
assert sorted(p.stem for p in files)==[f'{2001+i//12:04}-{1+i%12:02}' for i in range(289)]
for path,h in files.items():
    assert digest(path)==h
    c.execute(f"""insert into events select rev,page_id,ns,ts,nbytes,content_hash is not null from '{path}'
        where entity='revision' and rev in ({','.join(map(str,revs))}) and ts<'2025-02-01'""")
assert one("select count(*),count(distinct rev) from events")== (52,52)
c.execute("""create temp table review as select g.page_id,g.rev,g.nbytes,e.event_id,e.ns,e.ts,e.bytes_n,e.has_digest,
 case when e.event_id is null or e.event_id<=0 then 'unknown' when e.event_id=g.page_id then 'same' else 'other' end owner_status,
 f.heat_band,f.evidence,f.cohort,f.route,o.page_id is not null as other_in_frame,x.page_id as xml_owner
 from gaps g join events e using(rev) join f using(page_id,rev)
 left join f o on o.page_id=e.event_id left join x on x.rev=g.rev""")
assert one("select count(*),countif(owner_status='same') from review")== (52,0)
obj=dict(months=289,summary=rows("""select owner_status,count(*),count(distinct event_id),countif(nbytes=bytes_n),
 countif(has_digest),countif(other_in_frame),count(xml_owner),countif(xml_owner=event_id)
 from review group by 1 order by 1"""),
 groups=rows("select cohort,route,count(*) from review group by all order by all"),
 heat=rows("select heat_band,count(*) from review group by 1 order by 1"),
 eligibility_changed=False,draw_allowed=False)
out.mkdir()
p=out/'review.parquet'
c.execute(f"copy (from review order by page_id) to '{p}' (format parquet,compression zstd)")
obj['sha256']=digest(p)
publish(obj,'按修订号独立重查期初正文缺项中的归属分歧，保留复核行，未自动转移身份',[p])
