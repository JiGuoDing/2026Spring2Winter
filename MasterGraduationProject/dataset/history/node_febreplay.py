"""Replay actual source transitions. No request generator, admission policy, or hit rate."""
from collections import Counter,defaultdict
from datetime import datetime,timedelta,date
import hashlib,re
def fp(value):
    return hashlib.sha256(json.dumps(value,ensure_ascii=False,separators=(',',':')).encode()).hexdigest()
for group,metas in [('bizsource420',{k:arg['facts'][k] for k in ('pages','sources')}),('febdays540',arg['days'])]:
    for name,meta in metas.items():
        src=Path(group)/(name+'.parquet')
        assert digest(src)==meta['sha256']
        c.execute(f"create temp table raw_{name} as from '{src}'")
src=Path('febversions540/versions.parquet')
assert digest(src)==arg['versions']
c.execute(f"create temp table ledger as from '{src}'")
assert one('select count(*)-count(distinct (ts,page_id)) from ledger')[0]==0
c.execute('set threads=1')
c.execute("""create temp table state(page_id bigint primary key,rev bigint,nbytes bigint,ref_count int);
insert into state select page_id,rev,nbytes,ref_count from raw_pages left join raw_sources using(page_id,rev);
create view pages as select page_id,rev,nbytes from state;
create view sources as select page_id,rev,ref_count from state""")
keys={tag:set(re.findall(r'\$([a-z_]+)',sql)) for tag,sql in queries.items()}
def run(tag,p):return c.execute(queries[tag],{k:p[k] for k in keys[tag]}).fetchall()
states={r[0]:r[1:] for r in rows('from state')}
events=defaultdict(list)
for row in rows('select ts,page_id,rev,parent,nbytes,ref_count,state from ledger order by ts,rev'):
    events[row[0].date()].append(row)
assert len(events)<=28 and len(states)==12596
cases=arg['cases']
totals=[{tag:Counter() for tag in queries} for p in cases]
cache=[{} for p in cases]
logs=[];daily=[]
for j in range(28):
    day=date(2025,2,1)+timedelta(days=j)
    now=datetime.combine(day,datetime.min.time())
    # The last completed statistical day becomes visible two calendar days after its UTC start.
    stop=day-timedelta(days=1)
    c.execute(f"""create or replace temp table traffic as select * from raw_traffic
        where ready<=timestamp '{now}' and day_utc<date '{stop}';
        create or replace temp table edits as select * from raw_edits where ts<timestamp '{stop}'""")
    assert one("select max(day_utc) from traffic")[0]==stop-timedelta(days=1)
    contexts=[]
    for idx,base in enumerate(cases):
        width=(date.fromisoformat(base['stop'])-date.fromisoformat(base['split'])).days
        start=stop-timedelta(days=2*width)
        split=start+timedelta(days=width)
        p=dict(base,start=str(start),split=str(split),stop=str(stop))
        assert j or p==base
        complete={x[0] for x in rows(f"""select page_id from traffic where day_utc>=date '{start}'
          group by page_id having count(distinct day_utc)={2*width}""")}
        counts_by_id=counts(f"select page_id,count(*) from edits where ts>=timestamp '{split}' group by page_id")
        snapshot={tag:run(tag,p) for tag in queries}
        leaders={a[0] for a in snapshot['growth_top']}
        assert [r[0] for r in snapshot['growth_top']]==[r[0] for r in snapshot['rank_then_check']]
        for tag,v in snapshot.items():
            rolled=tag in ('growth_top','rank_then_check','check_then_rank')
            if not j:
                assert fp(v)==arg['initial'][idx][tag]['sha256'],tag
            else:
                changed=cache[idx][tag]!=v
                assert rolled or not changed
                totals[idx][tag]['window_changes']+=int(changed)
            daily.append((idx,str(day),p['start'],p['stop'],len(complete),tag,len(v),fp(v)))
        cache[idx]=snapshot
        contexts.append((p,leaders,complete,counts_by_id))
    for ts,i,r,parent,b,num,status in events[day]:
        old=states[i]
        assert old[0]==parent and now<=ts<now+timedelta(days=1)
        new=(r,b,num)
        assert (num is None)==(status!='known')
        predictions=[invalidations(i,old,new,*ctx) for ctx in contexts]
        c.execute('update state set rev=?,nbytes=?,ref_count=? where page_id=?',[r,b,num,i])
        states[i]=new
        for idx,ctx in enumerate(contexts):
            for tag in queries:
                refresh=predictions[idx][tag]
                # Full SQL reference is independent of the invalidation decision.
                answer=run(tag,ctx[0])
                changed=answer!=cache[idx][tag]
                if refresh:cache[idx][tag]=answer
                assert answer==cache[idx][tag],(tag,ts,i)
                a=totals[idx][tag]
                a['events']+=1
                a['invalidated']+=int(refresh)
                a['changed']+=int(changed)
                a['unchanged_retained']+=int(not refresh)
                a['redundant_refresh']+=int(refresh and not changed)
                a['errors']+=int(changed and not refresh)
                logs.append((idx,ts,i,r,tag,refresh,changed,fp(answer)))
assert len(logs)==len(queries)*len(cases)*one('select count(*) from ledger')[0]
assert len(daily)==28*len(queries)*len(cases)
c.execute("""create temp table comparisons(config int,ts timestamp,page_id bigint,rev bigint,query varchar,
 refresh boolean,changed boolean,answer_sha256 varchar);
 create temp table snapshots(config int,arrival_day date,window_start date,window_stop date,
 complete_pages bigint,query varchar,result_rows bigint,answer_sha256 varchar)""")
c.executemany("insert into comparisons values (?,?,?,?,?,?,?,?)",logs)
c.executemany("insert into snapshots values (?,?,?,?,?,?,?,?)",daily)
obj=dict(snapshots=28,window_transitions=27,events=one("select count(*) from ledger")[0],checks=len(logs),
 full_runs=len(logs)+len(daily),summary=totals,tables={},production=False,requests_generated=0,draw_allowed=False)
files=[]
out.mkdir()
for name in ('comparisons','snapshots'):
    dst=out/(name+'.parquet')
    c.execute(f"copy (from {name} order by 1,2,3,4) to '{dst}' (format parquet,compression zstd)")
    obj['tables'][name]=digest(dst)
    files.append(dst)
publish(obj,'二月逐修订及跨窗口全量SQL复算对照，仅检查依赖失效行为，不计缓存命中或收益',files)
