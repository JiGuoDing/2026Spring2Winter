"""Check the precise event type at the last recorded second, including same-second transitions."""
from disputed_sources import *
def run():
    folder=S/'claims18'
    paths=[];pins={}
    c=db(threads=1,limit='270MB')
    src=folder/'last_state.parquet'
    assert sha(src)==read(R/'dispute_source.json')['sha256']
    c.execute(f"create temp table lastobs as from '{src.as_posix()}'")
    for month,h in read(R/'prefix_018.json')['prior_month_digests'].items():
        prev=P/'latest'/(month+'.json')
        assert read(prev)['sha256']==h
        f=P/('events' if month>='2024-12' else 'earlier')/(month+'.parquet')
        meta=read(f.with_suffix('.json'))
        assert meta['sha256']==read(prev)['source'] and f.stat().st_size==meta['bytes']
        pins[month]=sha(f)
        if 'parquet_sha256' in meta:assert pins[month]==meta['parquet_sha256']
        part=folder/(month+'.actions.parquet')
        if not part.exists():
            tmp=part.with_suffix('.part'+str(os.getpid()))
            c.execute(f"""copy (select x.page_id,x.ts,x.entity,x.action,x.ns,x.title,x.rev,x.source_row,
                x.created,x.parent,x.nbytes,x.content_hash
               from '{f.as_posix()}' x semi join lastobs using(page_id)) to '{tmp.as_posix()}' (format parquet)""")
            tmp.rename(part)
        paths.append(part.as_posix())
        print(now(),month,flush=True)
    c.execute(f"create view act as from read_parquet({paths!r})")
    assert not c.execute("""select count(*) from (select page_id,ts,count(*) n from act group by 1,2 qualify ts=max(ts) over(partition by page_id))
       full join lastobs using(page_id,ts) where n is distinct from n_at_last""").fetchone()[0]
    final=folder/'actions.parquet'
    if not final.exists():
        c.execute(f"copy (from act order by page_id,ts,source_row) to '{final.as_posix()}' (format parquet,compression zstd)")
    counts=c.execute("""select a.entity,a.action,count(*) from act a join lastobs using(page_id,ts)
                   where outcome='older_conflict' group by 1,2 order by 3 desc""").fetchall()
    c.close()
    js(R/'dispute_actions.json',dict(sha256=sha(final),source=sha(src),pins=pins,older_events=counts))
    print(counts,flush=True)
    if not (P/'logs/gpu04_dispute_actions.json').exists():
        send('gpu04','dispute_actions',{'dispute_inputs/actions.parquet':final,'dispute_inputs/actions.json':R/'dispute_actions.json'})
if __name__=='__main__':run()
