"""Audit a pinned prefix against the twelve-month frame, including newly competing title claims."""
from population import S
from latest import months
from base import *
import numpy as np
def run(n):
    if not 12<n<=289:raise ValueError(n)
    baseline=json.loads((R/'population_year.json').read_bytes())
    selected=list(months())[:n]
    tag=f'prefix_{n:03}'
    out=S/(tag+'.parquet')
    report=R/(tag+'.json')
    if report.exists():raise FileExistsError(report)
    files=[];seen=np.zeros(128_000_000,dtype=bool)
    c=db(threads=1,limit='360MB')
    total=0;unkeyed=0;chain={}
    for m in selected:
        p=P/'latest'/(m+'.parquet')
        d=json.loads(p.with_suffix('.json').read_bytes())
        month=json.loads((P/'frame'/(m+'.json')).read_bytes())
        assert d['month']==m and d['newer_ids']==total and d['source']==month['sha256']
        unkeyed+=month['unkeyed']
        ids=c.sql(f"select page_id from read_parquet('{p.as_posix()}')").fetchnumpy()['page_id']
        assert len(ids)==d['added_ids'] and (not len(ids) or (ids.min()>0 and ids.max()<len(seen) and not seen[ids].any()))
        seen[ids]=True
        total+=len(ids)
        assert total==d['total_ids']
        files.append(p.as_posix());chain[m]=d['sha256']
    assert int(seen.sum())==total
    del ids,seen
    print(now(),'checked IDs',total,flush=True)
    c.execute(f"create view full_history as select * from read_parquet({files!r})")
    assert c.execute("select count(*) from full_history where ts is null or ts<? or ts>='2025-02-01'",[selected[-1]+'-01']).fetchone()[0]==0
    c.execute("""create temp table conflicts as select title,count(*) as holders,
        count(*) filter(ts>='2024-02-01') old_claims
        from full_history where ns=0 and observation<>'delete' and title is not null
        group by title having count(*)>1""")
    competing=c.execute('select count(*),count(*) filter(old_claims>1),sum(holders) from conflicts').fetchone()
    assert competing[1]==baseline['competing_titles']
    print(now(),'conflicts',competing,flush=True)
    tmp=out.with_suffix(f'.{os.getpid()}.part')
    # Store main namespace and review rows only. Keep separate totals for all excluded categories.
    c.execute("""create view flags as select page_id,ts,rev,title,
        case when observation='delete' then 'deleted'
             when ns is null or title is null or title='' then 'unknown_identity'
             when ns<>0 then 'outside_main'
             when holders>1 then 'name_collision'
             when observation='observed_main' and rev is not null then 'candidate'
             else 'review' end as flag,
        coalesce(observation='observed_main' and rev is not null and ns=0 and title<>'' and
                  coalesce(old_claims,0)<=1 and ts>='2024-02-01',false) as base_ok
        from full_history left join conflicts using(title)""")
    if out.exists():raise FileExistsError(out)
    c.execute(f"""copy (select page_id,rev,ts,flag,base_ok from flags)
                  to '{tmp.as_posix()}' (format parquet,compression zstd,row_group_size 65536)""")
    c.execute(f"create view current_frame as select * from read_parquet('{tmp.as_posix()}')")
    counts=dict(c.execute("select flag,count(*) from current_frame group by 1").fetchall())
    assert sum(counts.values())==total
    a,b,d,e=c.execute("""select count(*) filter(base_ok),count(*) filter(base_ok and flag='name_collision'),
      count(*) filter(ts<'2024-02-01' and flag='candidate'),count(*) filter(base_ok and flag='candidate')
      from current_frame""").fetchone()
    assert a==baseline['groups']['candidate']==b+e and counts['candidate']==e+d
    by_month=c.execute("""select strftime(ts,'%Y-%m'),count(*),count(*) filter(flag='candidate'),
      count(*) filter(base_ok and flag='name_collision') from current_frame group by 1 order by 1""").fetchall()
    c.close()
    tmp.rename(out)
    save(R/(tag+'_months.csv'),[dict(month=m,ids=i,candidate=j,disqualified_since_annual=k) for m,i,j,k in by_month])
    info=dict(start=selected[-1],cutoff=baseline['cutoff'],positive_ids=total,unkeyed_rows=unkeyed,groups=counts,
              competing_titles=competing[0],annual_candidate=a,withdrawn=b,older_added=d,retained=e,
              prior_month_digests=chain,frame_sha256=sha(out),sample_drawn=False)
    js(report,info);print(now(),counts,b,d,flush=True)
if __name__=='__main__':run(int(sys.argv[1]))
