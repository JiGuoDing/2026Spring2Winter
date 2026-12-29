"""Freeze one local inventory and build a durable SQL catalog. Relative binding through this loader."""
from base import *
def freeze(identifier):
    import re
    if not re.fullmatch('[a-z0-9_]+',identifier):raise ValueError(identifier)
    dest=P/'db'/(identifier+'.duckdb')
    if dest.exists():raise FileExistsError(dest)
    build=dest.with_suffix('.building')
    if build.exists():raise FileExistsError(build)
    ensure_space()
    events=[];traffic=[]
    prior=R/(identifier+'_parts.csv')
    locked={r['input']:r['sha256'] for r in rows(prior)} if prior.exists() else {}
    for folder,out in [('events',events),('views',traffic)]:
        for meta in sorted((P/folder).glob('*.json')):
            record=json.loads(meta.read_bytes())
            if locked and record['input'] not in locked:continue
            if locked:assert record['sha256']==locked[record['input']]
            data=meta.with_suffix('.parquet')
            assert record['bytes']==data.stat().st_size
            out.append((data,record))
    assert len(events)==4 and len(traffic)>=1
    if identifier=='full_days':assert len(traffic)==97
    joint=[]
    if identifier=='week' or any(k.startswith('joint/') for k in locked) or identifier=='joined_days':
        if identifier=='week':
            traffic=[(p,r) for p,r in traffic if '20250217'<=p.stem<='20250223']
        assert len(traffic)==(7 if identifier=='week' else 97)
        for p,r in traffic:
            jp=P/'joint'/p.name
            rec=json.loads(jp.with_suffix('.json').read_bytes())
            origin=next(e for _,e in events if e['input'].split('.')[2]==rec['day'][:7])
            assert rec['event_hash']==origin['sha256'] and rec['traffic_hash']==r['sha256']
            assert rec['ready']==r['ready'] and rec['repeated_keys']==0 and rec['day'].replace('-','')==p.stem
            assert rec['bytes']==jp.stat().st_size and rec['sha256']==sha(jp)
            rec.update(input='joint/'+jp.name,rows=rec['revision_ids'])
            if locked:assert locked[rec['input']]==rec['sha256']
            joint.append((jp,rec))
    c=db(build,threads=1,limit='520MB')
    c.execute(f"attach '{(P/'db/finance.duckdb').as_posix()}' as reports (read_only)")
    for table in ['filing','fact','question_ref','amendment','numeric_fact']:
        c.execute(f'create table {table} as select * from reports.{table}')
    c.execute('detach reports')
    meta=[]
    for table,items in [('wiki_event',events),('pageview',traffic),('edited_day',joint)]:
        if not items:continue
        paths=[p.as_posix() for p,r in items]
        c.execute(f'create view {table} as select * from read_parquet({paths!r})')
        for p,r in items:
            meta.append(dict(kind=table,part=p.stem,input=r['input'],sha256=r['sha256'],rows=r['rows'],bytes=r['bytes'],
                        ready=r.get('ready','')))
    c.execute("""create table part(kind varchar,part varchar,source_file varchar,input_sha256 varchar,rows_in bigint,bytes_in bigint, ready timestamp)""")
    c.executemany("insert into part values(?,?,?,?,?,?,try_cast(? as timestamp))",[list(x.values()) for x in meta])
    c.execute("""create table daily(day_utc date,revision_rows bigint,page_rows bigint,view_ready timestamp,
                view_present boolean,sec_total integer)""")
    loaded={p.stem for p,r in traffic}
    c.executemany("insert into daily values(?,?,?,?,?,?)",[(x['day_utc'],int(x['revision_rows']),int(x['page_rows']),
        x['view_assumed_release_utc'],x['day_utc'].replace('-','') in loaded,int(x['sec_assumed_total'])) for x in rows(T/'results/calendar.csv')])
    # Roles are controlled experimental policies. No access for unknown identities.
    c.execute("""create table policy(tenant varchar,scope varchar,valid_from timestamp,valid_until timestamp);
         insert into policy values
         ('alpha','wiki','2025-02-01','2025-03-08'),('alpha','filings','2025-02-01','2025-03-08'),
         ('beta','wiki','2025-02-01','2025-03-08'),('beta','filings','2025-02-01','2025-02-22'),
         ('gamma','filings','2025-02-01','2025-03-08')""")
    c.execute("""create table document(rev bigint,page bigint,ts timestamp,parent bigint,nbytes bigint,
         status varchar,digest varchar,refs bigint);
         create table relation(rev bigint,kind varchar,target varchar,pos bigint)""")
    for f in sorted((P/'text').glob('*.7z.tsv.gz')):
        name=f.name[:-7]
        if locked and name not in locked:continue
        ref=next(r for r in inventory() if r['file']==name)
        info=json.loads((f.parent/(name+'.json')).read_bytes())
        assert ref['official_sha256']==info['sha256']
        if locked:assert info['sha256']==locked[name]
        for path,table in [(f,'document'),(f.parent/(name+'.rel.gz'),'relation')]:
            if path.stat().st_size>50:
                c.execute(f"""copy {table} from '{path.as_posix()}' (format csv,header false,compression gzip,delim '\\t',quote '',escape '')""")
        meta.append(dict(kind='document',part=name,input=name,sha256=info['sha256'],rows=info['counts']['total'],bytes=f.stat().st_size,ready=''))
    if locked:assert {x['input'] for x in meta}==set(locked)
    c.execute("""create table observed_page_event as
        select * from wiki_event where page_id in (select page from document);
        create view verified_document as
        select e.page_id,e.rev,e.ts,e.title,e.ns,e.content_hash,d.refs,d.status,d.nbytes
        from observed_page_event e join document d on e.rev=d.rev and e.ts=d.ts and e.page_id=d.page
        and coalesce(e.parent,0)=d.parent and e.nbytes=d.nbytes and e.content_hash=d.digest
        where d.status in ('ok','empty') and e.entity='revision'""")
    c.execute('create table release_info(id varchar,created varchar)')
    c.execute('insert into release_info values(?,?)',[identifier,now()])
    c.execute('checkpoint')
    c.close()
    build.replace(dest)
    if not locked:save(prior,meta)
    print(dest,len(events),len(traffic),len(meta),flush=True)
if __name__=='__main__':freeze(sys.argv[1])
