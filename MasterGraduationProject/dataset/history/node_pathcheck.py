"""Test observed parent continuity from the archived head to the opening version. Ordered by links, never revision numbers."""
from itertools import groupby
for f,k in [(f'adjust{n}/combined.parquet','combined'),(f'superseded{n}/changes.parquet','changed'),
            ('population/jan22_31.parquet','events')]:
    assert digest(Path(f))==arg[k]
c.execute(f"""create view ev as from 'population/jan22_31.parquet';
 create temp table a as select p.page_id,p.rev,p.nbytes,p.title,p.heat_band,p.body,d.ts,d.finding,d.m_rev,d.m_ts
    from 'adjust{n}/combined.parquet' p join 'superseded{n}/changes.parquet' d using(page_id,rev)
    where d.finding in ('missing_main','candidate_later');
 create temp table changes as select a.page_id,a.rev head_rev,a.m_rev base_rev,e.rev,coalesce(e.parent,0) parent,
    e.ts,e.nbytes,e.content_hash is not null hash_seen,e.ns=0 and e.title=a.title same_name,e.created>e.ts clock_issue,
    e.ts=a.ts and e.nbytes=a.nbytes head_ok
    from a join ev e using(page_id) where entity='revision' and (a.m_ts is null or e.ts>=a.m_ts) and e.rev is distinct from a.m_rev;
 create temp table trace(page_id bigint,reason varchar,hops integer,off_path integer,extra_flags integer)""")
assert one("select count(*),count(distinct rev),min(ts)>='2025-01-22',max(ts)<'2025-02-01' from changes")[2:]==(True,True)
assert one("select count(*)-count(distinct rev) from changes")== (0,)
assert one("select count(*) from a anti join changes on a.page_id=changes.page_id and a.rev=changes.rev")== (0,)
def trace(pid,group):
    node={}
    for _,head,root,rev,parent,ts,b,h,title,clock,correct in group:
        node[rev]=(parent,ts,b,h,title,clock,correct)
    cursor=head
    seen=set()
    limit=None
    flags=0
    reason='linked' if root else 'root_seen'
    while cursor!=(root or 0):
        if cursor in seen:reason='cycle';break
        if cursor not in node:
            reason='missing_intermediate' if cursor else 'different_root'
            break
        parent,t,b,h,title,clock,correct=node[cursor]
        if limit is not None and t>limit:reason='time_order';break
        if cursor==head and not correct:reason='wrong_head';break
        if b is None or not h:flags|=1
        if not title:flags|=2
        if clock:flags|=4
        seen.add(cursor)
        cursor=parent
        limit=t
    extra=len(node)-len(seen)
    return (pid,reason,len(seen),extra,flags)
def stream():
    # Temporary tables are connection-local. Use a single cursor for the fetch.
    query=c.execute("select * from changes order by page_id")
    while batch:=query.fetchmany(32768):yield from batch
values=[trace(pid,group) for pid,group in groupby(stream(),lambda row:row[0])]
for offset in range(0,len(values),30000):
    c.execute("""insert into trace select value->>0,value->>1,value->>2,value->>3,value->>4
        from json_each(?)""",[json.dumps(values[offset:offset+30000])])
assert one('select count(*),count(distinct page_id) from trace')==(len(values),)*2
assert len(values)==one('select count(*) from a')[0]
c.execute("""create temp table result as select t.*,a.finding,a.rev,a.base_stub,a.body,
 case when reason not in ('linked','root_seen') then reason when off_path>0 then 'other_revisions'
      when extra_flags>0 then 'metadata_flag' else reason end verdict
 from trace t join (select *,m_rev base_stub from a) a using(page_id)""")
obj=dict(pages=len(values),events=one("select count(*) from changes")[0],
    links=rows("select finding,reason,count(*),max(hops) from result group by all order by 1,2"),
    reviewed=rows("select finding,verdict,count(*),count(*)filter(body='text_checked') from result group by all order by 1,2"),
    flags=rows("select extra_flags,count(*) from result group by 1 order by 1"),
    affected=one("select count(*) from result where verdict not in ('linked','root_seen')")[0],
    changed_population=False,verified_full_history=False)
out.mkdir()
dst=out/'traces.parquet'
c.execute(f"copy result to '{dst}' (format parquet,compression zstd)")
obj['sha256']=digest(dst)
publish(obj,'沿父修订检查一月导出后较新版本和新增页，单列断链、额外事件与元数据异常，不修改总体',[dst])
