"""Trace unresolved historical parents on all currently verified whole months; never splice across IDs."""
from collections import defaultdict
for f,k in [('parentaudit324/linkage.parquet','parents'),('bridgegap252/decisions.parquet','decisions'),
 ('exclusion324/reviewed_safe.parquet','initial'),('chainaudit252/chains.parquet','chains')]:
    assert digest(Path(f))==arg[k]
old={}
for m,h in arg['base'].items():
    f=Path(f'partitions/events/{m}.parquet')
    assert digest(f)==h
    old[m]=str(f)
for name in arg['groups']:
    for line in (ROOT.parent/name).read_text().splitlines():
        h,rel=line.split('  ',1)
        p=ROOT.parent/rel
        assert p.parent==ROOT/'history289/events' and digest(p)==h
        if p.suffix=='.parquet':
            assert p.stem not in old and read(p.with_suffix('.json'))['parquet_sha256']==h
            old[p.stem]=str(p)
months=[f'{2001+i//12:04}-{1+i%12:02}' for i in range(288,-1,-1)][:3+4*n]
assert sorted(old,reverse=True)==months
c.execute(f"""create temp table iso as select page_id from 'bridgegap252/decisions.parquet' d
 semi join (select page_id from 'exclusion324/reviewed_safe.parquet' where in_fixed and finding='unresolved') using(page_id)
 where d.prior in ('delete_peer_only','move_peer_only');
 create view targets as from 'parentaudit324/linkage.parquet';
 create temp table ids as select page_id from iso union select page_id from targets union select owner_id from targets;
 create temp table ev as select page_id,ts,entity,action,rev,parent,nbytes,content_hash from read_parquet({list(old.values())!r},union_by_name=true)
 semi join ids using(page_id);
 create temp table activity as select i.page_id,count(e.ts) events,countif(e.entity='revision') edits,
 min(e.ts) first_seen,max(e.ts) last_seen,countif(e.entity='page' and e.action='create') births
 from iso i left join ev e using(page_id) group by 1""")
assert one("select count(*) from iso")== (604,)
assert one("select count(*) from ev where ts is null or ts>='2025-02-01'")== (0,)
byrev=defaultdict(list)
for owner,rev,parent,ts,size,known in rows("select page_id,rev,parent,ts,nbytes,content_hash is not null from ev where entity='revision'"):
    byrev[rev].append((owner,parent,ts,size,known))
def walk(pid,start,jan,dec):
    current=start
    chain=set()
    at=None
    hidden=0
    while current:
        if current in chain:return ('cycle',len(chain),hidden,current)
        if len(byrev[current])>1:return ('ambiguous',len(chain),hidden,current)
        if not byrev[current]:return ('not_observed',len(chain),hidden,current)
        owner,parent,when,size,known=byrev[current][0]
        if owner!=pid:return ('other_owner',len(chain),hidden,current)
        if at is not None and when>at:return ('time_order',len(chain),hidden,current)
        chain.add(current)
        hidden+=int(not known or not size)
        if current in (jan,dec):return ('roster',len(chain),hidden,current)
        current=parent
        at=when
    return ('root',len(chain),hidden,0)
traces=[]
for pid,start,owner,time,jan,dec in rows("""select a.page_id,a.stop_id,a.owner_id,a.tm,c.jan_rev,c.dec_rev
 from targets a join 'chainaudit252/chains.parquet' c using(page_id) order by a.page_id"""):
    if time.strftime('%Y-%m') in old:
        assert any(x[0]==owner and x[2]==time for x in byrev[start])
    traces.append((pid,start,owner,*walk(pid,start,jan,dec)))
assert len(traces)==58
c.execute('create temp table traced(page_id bigint,start_id bigint,owner_id bigint,endpoint varchar,visited bigint,incomplete bigint,stop_id bigint)')
c.executemany('insert into traced values (?,?,?,?,?,?,?)',traces)
obj=dict(months=len(months),earliest=months[-1],complete=len(months)==289,
    terminal=counts("select endpoint,count(*) from traced group by 1"),
    steps=rows("select endpoint,sum(visited),countif(incomplete>0) from traced group by 1 order by 1"),
    isolated=one("select count(*),countif(events=1 and births=1),countif(edits>0),countif(events>1) from activity"),
    draw_allowed=False,used_for_selection=False)
out.mkdir()
files=[]
for tab in ['traced','activity']:
    p=out/(tab+'.parquet')
    c.execute(f"copy (from {tab} order by page_id) to '{p}' (format parquet,compression zstd)")
    obj[tab+'_sha256']=digest(p)
    files.append(p)
publish(obj,'按完整已迁移月份追踪58个历史断点，独立复查604个孤立创建记录，未读取期初后事件',files)
