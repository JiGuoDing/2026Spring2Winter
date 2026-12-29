"""Check whether a seemingly matching latest body also has a continuous page-specific history."""
for f,k in [(f'refresh{n}/revised.parquet','updated'),(f'refresh{n}/review.parquet','revised_review'),
    ('heldIdentity72/held.parquet','held'),(f'population/xml{n}_months18.parquet','current')]:
    assert digest(Path(f))==arg[k]
files=[]
for m in ['2024-12','2025-01']:
    pin,=ROOT.glob('UPLOAD_SHA256_*_events_'+m+'.txt')
    path='partitions/events/'+m+'.parquet'
    assert digest(Path(path))+'  '+ROOT.name+'/'+path in pin.read_text().splitlines()
    files.append(path)
c.execute(f"""create temp table u as select h.page_id,h.route,h.prior_code,h.dec_rev,h.jan_rev,h.jan_title,
    h.dec_title=h.jan_title and h.dec_ns=0 and h.jan_ns=0 and not h.jan_redirect and not h.dec_redirect as same_role,
    h.jan_size,x.rev,x.ts,x.parent,x.digest,x.nbytes,x.ties,x.kind,x.quality
    from 'refresh{n}/review.parquet' r join 'heldIdentity72/held.parquet' h using(page_id)
    left join 'population/xml{n}_months18.parquet' x using(page_id) where r.finding='unresolved';
 create temp table eligible as select * from u where same_role and rev=jan_rev and jan_size=nbytes
   and quality='ok' and kind='no_directive' and ties=1;
 create temp table ev as select * from read_parquet({files!r}) where ts>='2024-12-01' and ts<'2025-02-01'
   and (page_id in (select page_id from eligible) or title in (select jan_title from eligible)
   or rev in (select rev from eligible));
 create temp table chain as with recursive walk(pid,rev,depth,ts) as (
   select page_id,rev,0,ts from eligible
   union all select w.pid,e.parent,w.depth+1,e.ts from walk w join ev e on e.rev=w.rev and e.page_id=w.pid
   join eligible a on w.pid=a.page_id where e.entity='revision' and e.parent>0 and e.ts<=w.ts and w.depth<2000
   and w.rev<>a.dec_rev and e.title=a.jan_title and e.ns=0)
   select w.pid page_id,min(w.depth)filter(w.rev=a.dec_rev) hops,max(w.depth) depth from walk w
    join eligible a on w.pid=a.page_id group by 1;
 create temp table findings as select a.page_id,a.rev,a.route,a.prior_code,c.hops,c.depth,
    exists(select 1 from ev e where e.rev=a.rev and e.entity='revision' and e.page_id=a.page_id and e.ts=a.ts
      and e.nbytes=a.nbytes and e.content_hash=a.digest and coalesce(e.parent,0)=a.parent) head_matches,
    exists(select 1 from ev e where e.page_id=a.page_id and (e.entity='page' or e.ts>a.ts or e.created>e.ts
      or e.ns is distinct from 0 or e.title is distinct from a.jan_title)) lifecycle_flag,
    exists(select 1 from ev e where e.page_id is distinct from a.page_id and
      ((e.title=a.jan_title and e.ns=0) or (e.entity='revision' and e.rev=a.rev))) other_claim,
    exists(select 1 from 'refresh{n}/revised.parquet' p where p.title=a.jan_title or p.rev=a.rev) in_pool
    from eligible a join chain c using(page_id)""")
pending=one(f"select count(*) from 'refresh{n}/review.parquet' where finding='unresolved'")[0]
assert one('select count(*),count(distinct page_id) from u')==(pending,pending)
assert one('select count(*) from findings where depth=2000')==(0,)
obj=dict(held=pending,xml=one("select count(rev) from u")[0],
    kind=rows("select kind,quality,ties,count(*) from u where rev is not null group by all order by 1,2,3"),
    regular=one("select count(*) from u where kind='no_directive' and quality='ok' and ties=1")[0],
    agreed=one("select count(*) from eligible")[0],
    columns='linked head_matches lifecycle_flag other_claim in_pool pages',
    paths=rows('select hops is not null,head_matches,lifecycle_flag,other_claim,in_pool,count(*) from findings group by all order by all'),
    linked=one('select count(hops) from findings')[0],
    next_review=one('select count(*) from findings where hops is not null and head_matches and not lifecycle_flag and not other_claim and not in_pool')[0],
    membership_changed=False,draw_allowed=False)
out.mkdir()
dst=out/'remaining.parquet'
c.execute(f"copy findings to '{dst}' (format parquet,compression zstd)")
obj['sha256']=digest(dst)
publish(obj,'对未决页逐项区分普通正文、双名册身份、父修订连续性与生命周期风险，不修改成员资格',[dst])
