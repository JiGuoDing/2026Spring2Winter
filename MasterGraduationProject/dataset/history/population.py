"""Twelve-month structural audit. Does not use measurement-window outcomes or draw a sample."""
from base import *
import time
S=P/'sample'
S.mkdir(exist_ok=True)
MONTHS=[f'2024-{i:02}' for i in range(2,13)]+['2025-01']
def build():
    while not (P/'latest/2024-02.json').is_file():
        if (P/'logs/latest.err').stat().st_size or (P/'logs/frame.err').stat().st_size:raise RuntimeError('upstream')
        time.sleep(20)
    c=db(threads=1,limit='380MB')
    dest=S/'annual.parquet'
    if dest.exists():raise FileExistsError(dest)
    tmp=dest.with_suffix(f'.{os.getpid()}.part')
    files=[(P/'latest'/(m+'.parquet')).as_posix() for m in MONTHS]
    meta=[json.loads(Path(f).with_suffix('.json').read_bytes()) for f in files]
    n=0
    for m in reversed(meta):
        assert m['newer_ids']==n
        n+=m['added_ids']
    print(now(),'start',n,flush=True)
    c.execute(f"create view evidence as select * from read_parquet({files!r})")
    # Exact one-record-per-ID test independent of monthly merge counters.
    import numpy as np
    seen=np.zeros(128_000_000,dtype=bool)
    for f,m in zip(files,meta):
        ids=c.sql(f"select page_id from read_parquet('{f}')").fetchnumpy()['page_id']
        assert len(ids)==m['added_ids'] and ids.min()>0 and not seen[ids].any()
        seen[ids]=True
    assert int(seen.sum())==n
    del seen,ids
    count,bad=c.execute("select count(*),count(*) filter(ts<'2024-02-01' or ts>='2025-02-01' or ts is null) from evidence").fetchone()
    assert n==count and not bad
    print(now(),'identity and time checked',flush=True)
    # Include competing claims in conflict detection even when a row is not itself eligible.
    c.execute("""create temp table ambiguous_titles as select title,count(*) holders from evidence
        where ns=0 and title is not null and observation<>'delete' group by title having count(*)>1""")
    conflicts=c.execute("select count(*),sum(holders) from ambiguous_titles").fetchone()
    print(now(),'conflicts',conflicts,flush=True)
    c.execute(f"""copy (select page_id,ts,rev,title,
           case when observation='delete' then 'deleted'
                when ns is null or title is null or title='' then 'unknown_identity'
                when ns<>0 then 'outside_main'
                when holders>1 then 'name_collision'
                when observation='observed_main' and rev is not null then 'candidate'
                else 'review' end flag
           from evidence left join ambiguous_titles using(title))
           to '{tmp.as_posix()}' (format parquet,compression zstd,row_group_size 65536)""")
    c.execute(f"create view annual as select * from read_parquet('{tmp.as_posix()}')")
    groups=dict(c.execute("select flag,count(*) from annual group by 1").fetchall())
    assert sum(groups.values())==n
    # With a longer lookback a newly observed historical claimant can disqualify a prior title.
    recent,older=c.execute("select count(*) filter(ts>='2024-05-01'),count(*) filter(ts<'2024-05-01') from annual where flag='candidate'").fetchone()
    old_count=json.loads((R/'archive_summary.json').read_bytes())['total_structural_candidates']
    assert recent<=old_count
    rows_by_month=c.execute("select strftime(ts,'%Y-%m'),count(*),count(*) filter(flag='candidate') from annual group by 1 order by 1").fetchall()
    c.close()
    tmp.rename(dest)
    save(R/'population_months.csv',[dict(last_month=m,ids=k,candidates=b) for m,k,b in rows_by_month])
    result=dict(cutoff='2025-02-01T00:00:00Z',months=MONTHS,ids=n,groups=groups,competing_titles=conflicts[0],
        retained_from_nine_months=recent,new_older_candidates=older,previously_admissible_now_excluded=old_count-recent,
        no_positive_id_rows=sum(json.loads((P/'frame'/(m+'.json')).read_bytes())['unkeyed'] for m in MONTHS),
        frame_sha256=sha(dest),sample_drawn=False)
    js(R/'population_year.json',result)
    print(now(),result,flush=True)
if __name__=='__main__':build()
