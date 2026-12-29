"""Pin a reproducible cohort and collect events for historical identity validation."""
from base import *
H=P/'identity'
H.mkdir(exist_ok=True)
months=[f'2024-{n:02}' for n in range(5,13)]+['2025-01','2025-02','2025-03']
def event(m):
    return P/('events' if m>='2024-12' else 'earlier')/(m+'.parquet')
def fingerprint(m):
    f=event(m)
    j=json.loads(f.with_suffix('.json').read_bytes())
    assert f.stat().st_size==j['bytes']
    return j['sha256']
def collect():
    ensure_space(160)
    c=db(threads=1,limit='315MB')
    files=[event(m).as_posix() for m in months[-4:]]
    c.execute(f"""create temp table changed as
      select distinct page_id from read_parquet({files!r})
       where entity='page' and action in ('move','merge','delete','restore') and page_id>0""")
    print('changed pages',c.execute('select count(*) from changed').fetchone()[0],flush=True)
    for m in reversed(months):
        dest=H/(m+'.parquet')
        label=dest.with_suffix('.json')
        if dest.exists() and label.exists():
            assert json.loads(label.read_bytes())['source']==fingerprint(m)
            continue
        if dest.exists():raise FileExistsError(dest)
        tmp=dest.with_suffix(f'.{os.getpid()}.part')
        extra='or page_id in (select page_id from changed)' if m>='2024-12' else ''
        c.execute(f"""copy (select page_id,ts,entity,action,ns,title,rev,parent,nbytes,content_hash,source_row,created
            from read_parquet('{event(m).as_posix()}') where
            page_id between 10 and 354 or page_id between 75901582 and 75994485 {extra})
            to '{tmp.as_posix()}' (format parquet,compression zstd)""")
        n=c.execute(f"select count(*) from read_parquet('{tmp.as_posix()}')").fetchone()[0]
        tmp.rename(dest)
        js(label,dict(month=m,rows=n,source=fingerprint(m),sha256=sha(dest)))
        print(now(),m,n,flush=True)
    c.close()
if __name__=='__main__':collect()
