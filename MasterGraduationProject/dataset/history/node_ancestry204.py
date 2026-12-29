"""Audit the December-to-January revision path independently of the later event-owner assignment."""
for path,key in [(f'refresh{n}/revised.parquet','updated'),('ownership108/review_needed.parquet','flags'),
                 (f'population/xml{n}_months18.parquet','current')]:
    assert digest(Path(path))==arg[key]
assert digest(Path('aligned108/provisional.parquet'))==arg['aligned']
c.execute(f"""create temp table o as select v.*,p.title from 'ownership108/review_needed.parquet' v
 join 'aligned108/provisional.parquet' p using(page_id,rev);
 create temp table ids as select page_id from o union select event_owner from o""")
live=one(f"select count(*) from 'refresh{n}/revised.parquet' where owner_flag")[0]
excluded=rows(f"""select o.page_id,o.rev,x.rev from o anti join 'refresh{n}/revised.parquet' p using(page_id,rev)
    join 'population/xml{n}_months18.parquet' x using(page_id)
    where x.rev is distinct from o.rev or x.ties<>1 or x.quality<>'ok' or x.kind<>'no_directive' or x.nbytes<>o.nbytes
    order by o.page_id""")
assert live+len(excluded)==173
assert one(f"select count(*) from 'refresh{n}/revised.parquet' p anti join o using(page_id,rev) where owner_flag")== (0,)
for code,alias in [('dec01','d'),('jan23','j')]:
    pin=Path('rosters')/code/'roster_verified.json'
    assert digest(pin)==arg['rosters'][code] and read(pin)['complete']
    files=[]
    for name,h in read(pin)['parts'].items():
        f=pin.parent/name
        assert digest(f)==h
        files.append(str(f))
    c.execute(f"create temp table {alias} as from read_parquet({files!r}) semi join ids using(page_id)")
files=[]
for month in ('2024-11','2024-12','2025-01'):
    name='nov24' if month=='2024-11' else 'events_'+month
    pin,=ROOT.glob('UPLOAD_SHA256_*_'+name+'.txt')
    path='partitions/events/'+month+'.parquet'
    assert digest(Path(path))+'  '+ROOT.name+'/'+path in pin.read_text().splitlines()
    files.append(path)
c.execute(f"""create temp table ev as from read_parquet({files!r}) where entity='revision'
 and ts>='2024-11-01' and ts<'2025-02-01' and rev is not null;
 create temp table links as with recursive trace(pid,rev,depth,ts,owner) as (
   select o.page_id,o.rev,0,o.ts,o.event_owner from o
   union all select t.pid,e.parent,t.depth+1,e.ts,t.owner from trace t join ev e on t.rev=e.rev
   join d on d.page_id=t.pid where t.rev<>d.rev and e.ts<=t.ts and e.page_id=t.owner and e.parent>0 and t.depth<2000)
   select t.pid page_id,min(depth)filter(t.rev=d.rev) hops,max(depth) traversed from trace t
   join d on d.page_id=t.pid group by 1;
 create temp table owners as select o.page_id,o.title,o.rev,o.nbytes,o.event_owner,o.content_hash,o.ts,
   e.parent,e.created,e.ns event_ns,e.title event_title,d.rev dec_rev,d.title dec_title,d.ns dec_ns,
   d.is_redirect dec_redirect,j.rev jan_rev,j.title jan_title,j.ns jan_ns,j.is_redirect jan_redirect,
   j.nbytes jan_bytes,y.rev rival_jan,y.is_redirect rival_redirect,z.rev rival_dec,l.hops,l.traversed,
   x.page_id xml_owner,x.digest=o.content_hash and x.ts=o.ts and x.nbytes=o.nbytes and x.parent=e.parent xml_same,
   case when l.hops=0 then 'same_revision' when l.hops=1 then 'direct_parent' when l.hops>1 then 'earlier_ancestor'
   else 'unlinked' end path_class
   from o join ev e on e.rev=o.rev and e.page_id=o.event_owner
   join d on d.page_id=o.page_id join j on j.page_id=o.page_id
   join links l on l.page_id=o.page_id
   left join j y on y.page_id=o.event_owner left join d z on z.page_id=o.event_owner
   left join 'population/xml{n}_months18.parquet' x on x.rev=o.rev""")
assert one("select count(*),count(distinct page_id),count(distinct rev),count(distinct event_owner) from owners")== (173,)*4
assert one("select count(*) from owners where jan_rev is distinct from rev or jan_bytes is distinct from nbytes or jan_redirect or traversed=2000")== (0,)
assert one("select count(*) from ev semi join o using(page_id)")== (0,)
obj=dict(rows=173,december_path=counts('select path_class,count(*) from owners group by 1'),
    january_namespace=counts('select jan_ns::varchar,count(*) from owners group by 1'),
    max_traversed=one('select max(traversed) from owners')[0],
    same_title=one('select count(*)filter(jan_title=title),count(*)filter(dec_title=title),count(*)filter(event_title=title) from owners'),
    dec_regular=one("select count(*) from owners where dec_ns=0 and not dec_redirect")[0],
    rival=one('select count(rival_jan),count(*)filter(rival_redirect),count(*)filter(rival_jan=rev),count(*)filter(rival_dec=rev) from owners'),
    event_birth_after_opening=one("select count(*) from owners where created>='2025-02-01'")[0],
    event_other_namespace=one("select count(*) from owners where event_ns<>0")[0],
    xml=rows("""select case when xml_owner=page_id then 'roster' when xml_owner=event_owner then 'event'
        when xml_owner is null then 'unseen' else 'other' end,xml_same,count(*) from owners group by all order by 1"""),
    assigned=0,draw_allowed=False,still_in_review=live,already_removed=excluded)
out.mkdir()
dst=out/'ownership.parquet'
c.execute(f"copy owners to '{dst}' (format parquet,compression zstd)")
obj['sha256']=digest(dst)
publish(obj,'按父修订回溯 173 个页号冲突，区分两份名册与事件的归属，未拼接跨页号热度或修订史',[dst])
