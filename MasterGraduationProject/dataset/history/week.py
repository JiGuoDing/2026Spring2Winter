"""Exercise publication boundaries and distinct dependencies on the same daily inputs."""
from verify import blocked,Store,NotAvailable,date,timedelta,datetime,R,js,run
from base import P,json
def check():
    s=Store('week')
    d=date(2025,2,21)
    a=s.snapshot('alpha','2025-02-23T23:59:59Z')
    b=s.snapshot('alpha','2025-02-24')
    c=s.snapshot('alpha','2025-02-25')
    after=s.snapshot('alpha','2025-02-26')
    try:
        fixed=s.token(a,'edited_activity',(3,d))
        rolling=s.token(a,'edited_activity',(3,None))
        assert fixed[-1]==rolling[-1] and fixed!=rolling
        assert s.edited_activity(a,3)==s.edited_activity(b,3,d)
        assert s.revalidate(b,fixed) and not s.revalidate(b,rolling)
        assert s.revalidate(a,rolling) and s.revalidate(after,fixed)
        blocked(NotAvailable,s.edited_activity,b,7)
        blocked(NotAvailable,s.edited_activity,after,1)
        blocked(NotAvailable,s.edited_activity,c,8)
        blocked(PermissionError,s.edited_activity,s.snapshot('gamma',c.at),7)
        assert not s.revalidate(s.snapshot('beta',b.at),fixed)
        days=s.edited_activity(c,7)
        assert len(days)==7
        for i,row in enumerate(days):
            date_key=d+timedelta(days=i-4)
            marker=json.loads((P/'joint'/(date_key.strftime('%Y%m%d')+'.json')).read_bytes())
            assert row[0]==date_key and row[1:]==tuple(marker[k] for k in ('revision_ids','shared_ids','main_candidates','matched_main_ids','matched_main_visits'))
            assert s.edited_activity(s.snapshot('alpha',marker['ready']),1)==[row]
            blocked(NotAvailable,s.edited_activity,s.snapshot('alpha',datetime.fromisoformat(marker['ready'])-timedelta(seconds=1)),1,date_key)
        # Independent query on the underlying tables with separate event and exact-title aggregation.
        independent=s.c.execute("""with source as (
          select page_id,min(title) t,min(ns) ns,
            count(*) filter(entity='page') life,
            count(*) filter(created>ts) anomalies,
            count(*)=count(title) and count(*)=count(ns) and min(title)=max(title) and min(ns)=max(ns) clean
          from wiki_event where ts>=timestamp '2025-02-21' and ts<timestamp '2025-02-22' and page_id>0
          group by page_id having bool_or(entity='revision')),
        collisions as (select t from source where ns=0 group by t having count(*)>1),
        eligible as (select * from source where life=0 and anomalies=0 and clean and ns=0 and t<>''
          and not exists (select 1 from collisions where collisions.t=source.t))
        select count(distinct v.page_id),sum(v.visits) from pageview v join eligible e
           on e.page_id=v.page_id and e.t=v.title where day_utc='2025-02-21' and ready<=?""",[a.at]).fetchone()
        assert independent==days[4][-2:]==(55857,31546774)
        result=dict(utc_from=days[0][0],utc_to=days[-1][0],columns=['day','revision_ids','shared_ids','main_candidates','matched_main_ids','matched_main_visits'],
                observed=days,independent_feb21=independent,
                prior_interval=[t for t,h in rolling[-1]],current_interval=[t for t,h in s.edit_window(b,3)],
                fixed_still_valid=s.revalidate(b,fixed),rolling_still_valid=s.revalidate(b,rolling),
                tests=['seven release boundaries','rejected partial history','rejected unavailable newest date','permissions','independent raw calculation'])
        js(R/'week_windows.json',result)
        print('PASS',result,flush=True)
    finally:s.close()
if __name__=='__main__':
    check()
    run('week')
