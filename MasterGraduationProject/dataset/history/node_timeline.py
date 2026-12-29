"""Separate a verified rename without editing from changes to revision ownership."""
for path,k in [(f'refresh{n}/revised.parquet','updated'),(f'lineage{n}/dated.parquet','dated'),
               (f'ancestry{n}/ownership.parquet','ancestry'),('log27/log.jsonl.gz','log'),
               ('stub23/info.json','meta'),('population/jan22_31.parquet','events')]:
    assert digest(Path(path))==arg[k]
stubs=[]
for key,d in read('stub23/info.json')['parts'].items():
    path=Path('stub23')/key
    assert digest(path)==d['sha256']
    stubs.append(str(path))
assert len(stubs)==27
c.execute(f"""create temp table m as from read_json_auto({stubs!r},format='newline_delimited',sample_size=-1);
 create temp table j as from 'ancestry{n}/ownership.parquet';
 create view e as from 'population/jan22_31.parquet';
 create temp table later as select a.page_id original,e.* from j a join e on a.event_owner=e.page_id
    where e.ts>a.ts and e.ts<'2025-02-01' and e.entity='revision';
 create temp table evidence as with recursive descendants(pid,rev,ts,depth) as (
    select page_id,rev,ts,0 from j union all
    select d.pid,e.rev,e.ts,d.depth+1 from descendants d join later e
     on d.pid=e.original and d.rev=e.parent and d.ts<=e.ts and e.rev<>e.parent where d.depth<2000),
    links as (select pid,count(*)filter(depth>0) subsequent,max(depth) hops from descendants group by 1)
    select a.page_id,a.event_owner,a.rev,a.ts,m.rev stub_revision,m.ts stub_time,
    coalesce(y.n,0) later_records,l.subsequent,l.hops,
    e.rev is not null and e.nbytes=m.nbytes and e.ts=m.ts and e.parent=m.parent and e.content_hash=m.digest as later_match
    from j a join links l on l.pid=a.page_id join m on m.page_id=a.page_id
    left join (select original,count(*) n from later group by 1) y on y.original=a.page_id
    left join later e on e.original=a.page_id and e.rev=m.rev;
 create temp table different as select p.page_id,p.rev,p.title,p.last_day,m.title old_title,m.ts,
    m.ns=0 and not m.redirect and m.nbytes=p.nbytes and m.model='wikitext' and length(m.digest)=31 and m.ts<'2024-11-03' version_ok
    from 'refresh{n}/revised.parquet' p join 'lineage{n}/dated.parquet' d using(page_id,rev)
    join m using(page_id,rev) where d.assessment='attributes';
 create temp table logs as select *,at_utc::timestamp t from read_json_auto('log27/log.jsonl.gz',format='newline_delimited',sample_size=-1);
 create temp table moved as select a.*,l.t moved_at,l.log_id from different a join logs l on l.kind='move' and l.src=a.old_title and l.dst=a.title
    join e on e.page_id=a.page_id and e.action='move' and e.entity='page' and e.ts=l.t and e.title=l.dst and e.ns=0
    where a.version_ok and a.last_day=l.t::date and a.ts<l.t and l.t<'2025-02-01' and not exists(
      select 1 from e v where v.page_id=a.page_id and (v.ts>l.t or v.entity='revision'))""")
assert one("select count(*),count(distinct page_id),max(hops)<2000 from evidence")== (173,173,True)
assert one("select count(*) from evidence where subsequent>later_records")== (0,)
obj=dict(flags=173,original_ids_with_later_events=one('select count(*) from evidence where later_records>0')[0],
    linked_to_head=one('select count(*) from evidence where subsequent>0')[0],
    later_records=one('select sum(later_records),sum(subsequent) from evidence'),
    newer_in_stub=one('select count(*)filter(stub_time>ts),count(*)filter(later_match) from evidence'),
    verified_moves=one('select count(*) from moved')[0],date_only=True,adopted_cross_id=0,
    held_after_move=one("select count(*) from different anti join moved using(page_id)")[0]+173)
assert obj['verified_moves']==1 and obj['held_after_move']==173
out.mkdir()
paths=[]
for tab in ['evidence','moved']:
    dst=out/(tab+'.parquet')
    c.execute(f"copy {tab} to '{dst}' (format parquet,compression zstd)")
    obj[tab+'_sha256']=digest(dst)
    paths.append(dst)
publish(obj,'按操作日志核实同页改名，并检查归属有冲突的版本之后是否仍有子修订，保留冲突标记',paths)
