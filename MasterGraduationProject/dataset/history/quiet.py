"""Coverage audit only. Do not feed future visits back into sampling or version decisions."""
from base import *
def run():
    ensure_space(150)
    c=db(threads=1,limit='440MB')
    parts=['2025-01','2024-12','2024-11']
    for m in parts:
        summary=json.loads((P/'latest'/(m+'.json')).read_bytes())
        assert sha(P/'latest'/(m+'.parquet'))==summary['sha256']
    data=[(P/'latest'/(m+'.parquet')).as_posix() for m in parts]
    c.execute(f"create view last_three as select * from read_parquet({data!r})")
    c.execute("""create temp table november as select page_id,title,rev,ts,
        count(*) over (partition by title) names_in_group
        from last_three where ts<'2024-12-01' and observation='observed_main'""")
    stats=dict(day='2025-02-21',before='2025-02-01',history_start='2024-11-01')
    stats['added_ids']=c.execute("select count(*) from last_three where ts<'2024-12-01'").fetchone()[0]
    stats['added_main_candidates']=c.execute('select count(*) from november').fetchone()[0]
    expected=stats['added_main_candidates']
    assert expected==summary['classification']['observed_main']
    def path(m):return (P/('events' if m>='2024-12' else 'earlier')/(m+'.parquet')).as_posix()
    # Verify independently, including all later records in the same month and both next months.
    source=c.execute(f"""select count(*) from november n join read_parquet('{path('2024-11')}') e
       using(page_id,ts,rev,title) where e.entity='revision' and e.ns=0""").fetchone()[0]
    assert source==expected
    for m in parts:
        conflict=c.execute(f"""select count(*) from read_parquet('{path(m)}') e
             join november n on e.page_id=n.page_id where e.ts>n.ts""").fetchone()[0]
        assert conflict==0
        print(now(),'verified absence of later observations',m,flush=True)
    stats['source_matches']=source
    c.execute(f"""create temp table quiet as select n.* from november n
       anti join (select page_id from read_parquet('{path('2025-02')}')
         where ts<'2025-02-22' and page_id>0) b using(page_id)""")
    stats['without_events_through_day']=c.execute('select count(*) from quiet').fetchone()[0]
    c.execute("""create temp table stable as select q.page_id,q.title from quiet q
        anti join (select title from last_three where ts>='2024-12-01' and ns=0 and title is not null) b
        using(title) where q.names_in_group=1""")
    stats['screened_ids']=c.execute('select count(*) from stable').fetchone()[0]
    pv=P/'views/20250221.parquet'
    manifest=json.loads((P/'view_keys/20250221.json').read_bytes())
    assert manifest['repeated_keys']==0
    stats['traffic_hash']=manifest['input_sha256']
    c.execute(f"""create temp table reached as select s.page_id,
         sum(v.visits) visits,coalesce(sum(v.visits) filter(v.title=s.title),0) exact_visits
         from read_parquet('{pv.as_posix()}') v join stable s using(page_id)
         group by s.page_id""")
    n,exact,allv,exv,only,onlyv=c.execute("""select count(*),count(*) filter(exact_visits>0),
         sum(visits),sum(exact_visits),count(*) filter(exact_visits=visits and visits>0),
         sum(visits) filter(exact_visits=visits and visits>0) from reached""").fetchone()
    assert 0<only<=exact<=n<=stats['screened_ids']<=stats['without_events_through_day']<=source
    assert 0<onlyv<=exv<=allv
    stats.update(page_id_matches=n,title_and_id_matches=exact,id_visits=allv,
                 exact_visits=exv,all_titles_match_ids=only,all_titles_match_visits=onlyv)
    c.close()
    js(R/'quiet_coverage.json',stats)
    print(stats)
if __name__=='__main__':run()
