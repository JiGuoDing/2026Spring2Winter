"""Classify source events with no stable page key. Never match by title alone."""
from base import *
def run():
    prefix=json.loads((R/'prefix_018.json').read_bytes())
    c=db(threads=1,limit='115MB')
    groups={}
    for month,expected in prefix['prior_month_digests'].items():
        frame=json.loads((P/'frame'/(month+'.json')).read_bytes())
        latest=json.loads((P/'latest'/(month+'.json')).read_bytes())
        assert latest['sha256']==expected and latest['source']==frame['sha256']
        if not frame['unkeyed']:continue
        root=P/('events' if month>='2024-12' else 'earlier')
        raw=root/(month+'.parquet')
        source=json.loads(raw.with_suffix('.json').read_bytes())
        assert frame['sha256']==source['sha256'] and raw.stat().st_size==source['bytes']
        rows=c.execute("""select entity,action,case when ns=0 then 'main' when ns is null then 'unknown' else 'other' end as scope,
                 count(*),count(*) filter(rev>0),count(*) filter(page_id is null),count(*) filter(page_id=0)
                 from read_parquet(?) where page_id is null or page_id<=0 group by 1,2,3 order by 1,2,3""",[raw.as_posix()]).fetchall()
        assert sum(row[3] for row in rows)==frame['unkeyed']
        groups[month]=[dict(zip(['entity','action','namespace','events','has_revision','null_key','zero_key'],x)) for x in rows]
    c.close()
    assert sum(row['events'] for rows in groups.values() for row in rows)==prefix['unkeyed_rows']
    js(R/'unkeyed_018.json',dict(events=prefix['unkeyed_rows'],months=groups,imputed=False))
    print(groups)
if __name__=='__main__':run()
