"""Assemble the union of the 28 rolling arrival snapshots; keep release timestamps, never fill absent dates."""
from datetime import date,datetime,timedelta
pg=Path('bizsource420/pages.parquet')
assert digest(pg)==arg['facts']['pages']['sha256']
c.execute(f"create temp table pages as from '{pg}'")
assert one('select count(*),count(distinct page_id),count(distinct title) from pages')==(12596,12596,12596)
dates=[date(2025,1,17)+timedelta(days=i) for i in range(41)]
assert sorted(arg['days'])==[d.strftime('%Y%m%d') for d in dates]
c.execute("create temp table traffic(page_id bigint,day_utc date,ready timestamp,visits bigint)")
stats=[]
for d in dates:
    key=d.strftime('%Y%m%d')
    m=arg['days'][key]
    p=Path('partitions/views')/(key+'.parquet')
    assert digest(p)==m['sha256']
    release=datetime.fromisoformat(m['ready'].replace('Z','+00:00')).replace(tzinfo=None)
    assert release==datetime.combine(d+timedelta(days=2),datetime.min.time())
    c.execute(f"create or replace view traffic_day as from '{p}'")
    actual=one("select count(*),sum(visits),min(day_utc),max(day_utc),min(ready),max(ready),countif(day_utc is null or ready is null or visits is null or visits<0) from traffic_day")
    assert actual==(m['rows'],m['visits'],d,d,release,release,0)
    c.execute("""insert into traffic select p.page_id,v.day_utc,v.ready,sum(v.visits)
        from traffic_day v join pages p on p.page_id=v.page_id and p.title=v.title group by all""")
    cnt,vol=c.execute("select count(*),sum(visits) from traffic where day_utc=?",[d]).fetchone()
    stats.append([key,m['ready'],cnt,vol])
assert one("select count(distinct day_utc),count(*)-count(distinct (page_id,day_utc)) from traffic")==(41,0)
c.execute("create temp table edits(page_id bigint,rev bigint,ts timestamp,parent bigint)")
for month,field in [('2025-01','jan'),('2025-02','feb')]:
    p=Path('partitions/events')/(month+'.parquet')
    assert digest(p)==arg[field]
    c.execute(f"""insert into edits select a.page_id,a.rev,a.ts,a.parent from '{p}' a
      join pages p on p.page_id=a.page_id and p.title=a.title where a.entity='revision' and a.ns=0
      and a.ts>=timestamp '2025-01-17' and a.ts<timestamp '2025-02-27'""")
assert one("select count(*)=count(distinct rev) from edits")[0]
obj=dict(dates=stats,tables={},draw_allowed=False,production=False)
files=[]
for name,cond,sort in [('traffic',"day_utc<'2025-01-31'",'day_utc,page_id'),('edits',"ts<'2025-01-31'",'ts,rev')]:
    prior=Path('bizsource420')/(name+'.parquet')
    assert digest(prior)==arg['facts'][name]['sha256']
    assert one(f"""with a as (from {name} where {cond}), b as (from '{prior}')
    select (select count(*) from (from a except all from b))+(select count(*) from (from b except all from a))""")[0]==0
    if not out.exists():out.mkdir()
    dest=out/(name+'.parquet')
    c.execute(f"copy (from {name} order by {sort}) to '{dest}' (format parquet,compression zstd)")
    files.append(dest)
    obj['tables'][name]=dict(sha256=digest(dest),rows=one('select count(*) from '+name)[0])
publish(obj,'固定页段连续41个统计日，核对28个到达快照所需的访问与修订事实。缺项不补零',files)
