"""Conservative guard interval for uncertain capture time on 23 January. Never read February events."""
from base import *
from population import S
def run():
    key=P/'events/2025-01.parquet'
    meta=json.loads(key.with_suffix('.json').read_bytes())
    assert key.stat().st_size==meta['bytes']
    out=S/'jan22_31.parquet'
    if out.exists():raise FileExistsError(out)
    tmp=out.with_suffix(f'.{os.getpid()}.part')
    c=db(threads=1,limit='190MB')
    c.execute(f"""copy (select page_id,title,ns,ts,entity,action,rev,parent,nbytes,content_hash,created
          from read_parquet('{key.as_posix()}') where ts>='2025-01-22' and ts<'2025-02-01')
          to '{tmp.as_posix()}' (format parquet,compression zstd)""")
    c.execute(f"create view obs as select * from read_parquet('{tmp.as_posix()}')")
    count,ids,bad,days=c.execute("""select count(*),count(distinct page_id) filter(page_id>0),
      count(*) filter(page_id is null or page_id<=0),count(distinct ts::date) from obs""").fetchone()
    assert days==10
    activities=c.execute('select entity,action,count(*) from obs group by 1,2 order by 1,2').fetchall()
    assert sum(k for _,_,k in activities)==count
    c.close();tmp.rename(out)
    report=dict(start='2025-01-22T00:00:00Z',end_exclusive='2025-02-01T00:00:00Z',days=days,events=count,
        positive_ids=ids,unkeyed=bad,types=activities,source=meta['sha256'],sha256=sha(out))
    js(R/'bridge_events.json',report);print(report)
if __name__=='__main__':run()
