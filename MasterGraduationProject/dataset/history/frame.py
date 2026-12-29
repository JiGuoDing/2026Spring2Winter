"""Retain page IDs with no observed revision in the recent 62 days. No random draw at this stage."""
from base import *
def summarize(folder,month):
    meta=json.loads((folder/(month+'.json')).read_bytes())
    data=folder/(month+'.parquet')
    assert data.stat().st_size==meta['bytes']
    if 'parquet_sha256' in meta:assert sha(data)==meta['parquet_sha256']
    target=P/'frame'
    target.mkdir(exist_ok=True)
    output=target/(month+'.parquet')
    label=target/(month+'.json')
    if output.exists() and label.exists():
        previous=json.loads(label.read_bytes())
        assert previous['sha256']==meta['sha256'] and output.stat().st_size==previous['bytes']
        return previous
    pending=output.with_suffix('.partial')
    ensure_space(160)
    c=db(threads=1,limit='460MB')
    c.execute(f"create view src as select * from read_parquet('{data.as_posix()}')")
    n,lost=c.execute("select count(*),count(*) filter(page_id is null or page_id<=0) from src").fetchone()
    assert n==meta['rows']
    # Keep ties, every namespace and every end-of-month transition. Do not infer survival from a revision.
    c.execute(f"""copy (
        with last_seen as (
        select page_id,max(ts) last_at,count(*) events,
        count(*) filter(entity='revision') rev_count,
        max(ts) filter(entity='revision') last_edit,
        max(ts) filter(entity='page' and action not in ('create','create-page')) last_transition,
        count(*) filter(created>ts) suspect_creation
        from src where page_id>0 group by page_id)
        select s.page_id,s.ts,s.entity,s.action,s.rev,s.title,s.ns,s.source_row,
            a.events,a.rev_count,a.last_edit,a.last_transition,a.suspect_creation
        from src s join last_seen a on s.page_id=a.page_id and s.ts=a.last_at)
        to '{pending.as_posix()}' (format parquet,compression zstd,row_group_size 65536)""")
    pages,extra,ev,late,transitions=c.execute(f"""select count(*),sum(n-1),sum(events),sum(suspect_creation),
      count(*) filter(last_transition is not null) from (select page_id,count(*) n,min(events) events,
      min(suspect_creation) suspect_creation,max(last_transition) last_transition from
      read_parquet('{pending.as_posix()}') group by page_id)""").fetchone()
    assert ev+lost==n
    c.close()
    pending.rename(output)
    result=dict(month=month,sha256=meta['sha256'],bytes=output.stat().st_size,rows=n,unkeyed=lost,
        distinct_positive_ids=pages,extra_rows_at_last_second=extra,creation_later_than_event=late,with_transition=transitions)
    js(label,result)
    print(now(),result,flush=True)
    return result
def run():
    import time
    queue=[(P/'events',m) for m in ('2024-12','2025-01')]
    queue.extend((P/'earlier',r['file'].split('.')[2]) for r in inventory()
        if r.get('kind')=='event' and r['file'].split('.')[2]<'2024-12')
    assert len(queue)==289
    while queue:
        todo=[]
        for folder,m in queue:
            if (folder/(m+'.json')).exists():summarize(folder,m)
            else:todo.append((folder,m))
        if todo and '--once' in sys.argv:return
        if todo:
            from health import workers
            if not workers().get('backfill'):
                time.sleep(10)
                if not workers().get('backfill') and any(not (folder/(m+'.json')).exists() for folder,m in todo):
                    raise RuntimeError('backfill stopped with unpublished months')
            time.sleep(180)
        queue=todo
    save(R/'frame_months.csv',[json.loads(f.read_bytes()) for f in sorted((P/'frame').glob('*.json'))])
if __name__=='__main__':run()
