"""Build one row per revised page-day and account separately for all daily view rows."""
from base import *
import time
root=P/'joint'
root.mkdir(exist_ok=True)
def build(key):
    out=root/(key+'.parquet')
    marker=root/(key+'.json')
    day=date.fromisoformat(key)
    month=day.isoformat()[:7]
    events=P/'events'/(month+'.parquet')
    views=P/'views'/(key+'.parquet')
    am=json.loads(events.with_suffix('.json').read_bytes())
    vm=json.loads(views.with_suffix('.json').read_bytes())
    keys=json.loads((P/'view_keys'/(key+'.json')).read_bytes())
    assert keys['input_sha256']==vm['sha256'] and keys['rows']==vm['rows']
    assert am['bytes']==events.stat().st_size and vm['bytes']==views.stat().st_size
    if marker.exists():
        r=json.loads(marker.read_bytes())
        assert r['event_hash']==am['sha256'] and r['traffic_hash']==vm['sha256'] and out.stat().st_size==r['bytes']
        return r
    ensure_space(150)
    print(now(),'starting',key,flush=True)
    tmp=out.with_suffix(f'.{os.getpid()}.building')
    c=db(threads=1,limit='390MB')
    c.execute(f"""create temp table edited as
       with agg as (
          select page_id, count(*) filter(entity='revision') as revisions,
             min(title) as title,min(ns) as ns,
             count(*) filter(entity='page') as lifecycle,
             (count(title)<>count(*) or min(title)<>max(title) or min(ns)<>max(ns)
              or count(ns)<>count(*)) as ambiguous,
             count(*) filter(created>ts) as anomaly
          from read_parquet('{events.as_posix()}')
          where ts>=date '{day}' and ts<date '{day}'+1 and page_id>0
          group by 1 having count(*) filter(entity='revision')>0),
       labeled as (
          select *,count(*) over (partition by ns,title) as same_name from agg)
       select *,case when lifecycle>0 then 'page_event'
                     when ambiguous or title='' or same_name>1 then 'uncertain_name'
                     when ns<>0 then 'other_namespace'
                     when anomaly>0 then 'suspect_creation'
                     else 'main' end as status from labeled""")
    c.execute(f"""create temp table match_by_id as
       select e.page_id,count(*) as num_rows,sum(v.visits)::bigint as visits,
              count(*) filter(v.title=e.title) as exact_rows,
              coalesce(sum(v.visits) filter(v.title=e.title),0)::bigint as exact_visits
       from read_parquet('{views.as_posix()}') v join edited e using(page_id) group by 1""")
    c.execute(f"""copy (select date '{day}' day_utc,timestamp '{vm['ready'][:19]}' ready,
         e.page_id,e.revisions,e.status,e.lifecycle,e.anomaly,
         case when not e.ambiguous then e.title end title,
         m.num_rows,m.visits,m.exact_rows,m.exact_visits,
         case when e.status='main' and m.exact_rows>0 and {keys['repeated_keys']}=0
              then m.exact_visits end matched_main_visits
         from edited e left join match_by_id m using(page_id))
         to '{tmp.as_posix()}' (format parquet,compression zstd,row_group_size 65536)""")
    c.execute(f"create view j as select * from read_parquet('{tmp.as_posix()}')")
    n,shared,rr,visits,eligible,matched,strict_visits,extras=c.execute("""select count(*),count(visits),sum(num_rows),sum(visits),
        count(*) filter(status='main'),count(matched_main_visits),sum(matched_main_visits),
        coalesce(sum(visits-exact_visits) filter(status='main'),0)
        from j""").fetchone()
    assert n==c.execute("select count(distinct page_id) from j").fetchone()[0]
    assert 0<=matched<=min(shared,eligible)<=n and 0<=(strict_visits or 0)<=visits<=vm['visits']-vm['no_id_visits']
    if key=='20250221':
        prior=json.loads((T/'evidence/key_overlap.json').read_text(encoding='utf-8-sig'))
        assert (n,shared,rr,visits)==tuple(prior[x] for x in ['revision_page_ids','shared_ids','rows_linked_to_same_day_revision','views_linked_to_same_day_revision'])
    c.close()
    r=dict(day=day.isoformat(),ready=vm['ready'],revision_ids=n,shared_ids=shared,shared_rows=rr,
        shared_visits=visits,main_candidates=eligible,matched_main_ids=matched,matched_main_visits=strict_visits or 0,
        main_other_title_visits=extras,no_id_visits=vm['no_id_visits'],
        no_same_day_revision_visits=vm['visits']-vm['no_id_visits']-visits,
        total_visits=vm['visits'],repeated_keys=keys['repeated_keys'],bytes=tmp.stat().st_size,
        event_hash=am['sha256'],traffic_hash=vm['sha256'],sha256=sha(tmp))
    tmp.rename(out)
    js(marker,r)
    print(now(),'complete',key,n,shared,eligible,matched,strict_visits,flush=True)
    return r
def run(follow):
    while True:
        q=sorted((P/'view_keys').glob('*.json'),key=lambda p:(p.stem!='20250221',p.stem))
        data=[]
        for p in q:
            data.append(build(p.stem))
            if len(data)==1 or len(data)==len(q):
                save(R/'joint_days.csv',sorted((json.loads(m.read_bytes()) for m in root.glob('*.json')),key=lambda r:r['day']))
        if not follow or len(q)==97:return
        if (P/'logs/keys.err').exists() and (P/'logs/keys.err').stat().st_size:raise RuntimeError('check keys.err')
        time.sleep(120)
if __name__=='__main__':run('--follow' in sys.argv)
