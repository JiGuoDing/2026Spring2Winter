"""Latest observation before 2025-02-01. Walk only a gap-free prefix backwards.
Do not infer a page's survival or draw a sample from this table."""
from base import *
import numpy as np
import time
folder=P/'latest'
folder.mkdir(exist_ok=True)
def months():
    for year in range(2025,2000,-1):
        for m in range(1 if year==2025 else 12,0,-1):yield f'{year:04}-{m:02}'
def collapse(c):
    c.execute("""create temp view classified as
      with grouped as (
       select page_id,min(ts) ts,min(title) title,min(ns) ns,
          count(*) n_at_last, count(*) filter(entity='revision') edits,
          min(rev) rev, count(*) filter(entity='page' and action='delete') del,
          count(*) filter(entity='page' and action in ('move','merge','restore')) moves,
          count(*) filter(entity='page' and action not in ('create','create-page','delete','move','merge','restore')) other,
          (count(title)<>count(*) or count(ns)<>count(*) or min(title)<>max(title)
           or min(ns)<>max(ns)) inconsistent_name, max(last_transition) latest_transition_in_month,
          max(suspect_creation) suspect_in_month
       from pending group by page_id)
      select page_id,ts,case when not inconsistent_name then title end title,
             case when not inconsistent_name then ns end ns,case when edits=1 then rev end rev,
             n_at_last,edits,del,moves,inconsistent_name,latest_transition_in_month,suspect_in_month,
             case when del=n_at_last then 'delete'
                  when del>0 or other>0 or edits>1 or (moves>0 and n_at_last>1) then 'conflict'
                  when inconsistent_name or title='' then 'unknown_name'
                  when moves>0 then 'transition'
                  when edits<>1 or rev is null then 'no_revision'
                  when ns<>0 then 'other_namespace'
                  when latest_transition_in_month is not null then 'prior_transition'
                  when suspect_in_month>0 then 'creation_anomaly'
                  else 'observed_main' end as observation
      from grouped""")
def ingest(month,mask,prior):
    f=P/'frame'/(month+'.parquet')
    m=json.loads(f.with_suffix('.json').read_bytes())
    assert f.stat().st_size==m['bytes'] and m['month']==month
    dest=folder/(month+'.parquet')
    label=dest.with_suffix('.json')
    c=db(threads=1,limit='480MB')
    if label.exists():
        r=json.loads(label.read_bytes())
        assert r['source']==m['sha256'] and r['newer_ids']==prior and r['sha256']==sha(dest)
        ids=c.sql(f"select page_id from read_parquet('{dest.as_posix()}')").fetchnumpy()['page_id']
        assert len(ids)==r['added_ids'] and not mask[ids].any()
    else:
        ensure_space(155)
        print(now(),'processing',month,flush=True)
        c.execute(f"create view src as select * from read_parquet('{f.as_posix()}')")
        all_ids=np.unique(c.sql("select page_id from src").fetchnumpy()['page_id'])
        assert len(all_ids)==m['distinct_positive_ids']
        assert all_ids.min()>0 and all_ids.max()<len(mask)
        ids=all_ids[~mask[all_ids]]
        del all_ids
        c.register('fresh',{'page_id':ids})
        c.execute("create view pending as select * from src semi join fresh using(page_id)")
        collapse(c)
        tmp=dest.with_suffix('.building')
        c.execute(f"copy classified to '{tmp.as_posix()}' (format parquet,compression zstd,row_group_size 65536)")
        c.execute(f"create view emitted as select * from read_parquet('{tmp.as_posix()}')")
        result=c.sql("select page_id from emitted").fetchnumpy()['page_id']
        assert np.array_equal(np.sort(result),ids)
        dist=dict(c.sql("select observation,count(*) from emitted group by 1").fetchall())
        assert not c.execute("""select count(*) from emitted where strftime(ts,'%Y-%m')<>? or ts is null
            or (observation='observed_main' and (ns<>0 or rev is null or title is null))""",[month]).fetchone()[0]
        r=dict(month=month,source=m['sha256'],newer_ids=prior,positive_ids=m['distinct_positive_ids'],
            added_ids=len(ids),total_ids=prior+len(ids),unkeyed_rows=m['unkeyed'],classification=dist,
            sha256=sha(tmp))
        tmp.rename(dest)
        js(label,r)
        print(now(),r,flush=True)
    c.close()
    mask[ids]=True
    return r
def run(follow=False):
    mask=np.zeros(128_000_000,dtype=bool)
    out=[];n=0
    progress=R/'latest_progress.json'
    saved=json.loads(progress.read_bytes())['months'] if progress.exists() else 0
    for month in months():
        while not (P/'frame'/(month+'.json')).exists():
            if not follow:return
            from health import workers
            if not workers().get('frame'):
                time.sleep(10)
                if not workers().get('frame') and not (P/'frame'/(month+'.json')).exists():
                    raise RuntimeError('frame stopped before '+month)
            time.sleep(90)
        r=ingest(month,mask,n)
        n=r['total_ids']
        assert int(mask.sum())==n
        out.append(r)
        if len(out)>saved:js(progress,dict(through=month,months=len(out),expected=289,ids=n,observations=out))
    assert len(out)==289
if __name__=='__main__':run('--follow' in sys.argv)
