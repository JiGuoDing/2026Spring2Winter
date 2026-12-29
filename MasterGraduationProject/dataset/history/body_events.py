"""Extract all event claims in the twelve ranges, including duplicate evidence."""
from population import S,MONTHS
from identity_input import *
def run():
    files=[json.loads((P/f'expansion/p{i:02}.json').read_bytes()) for i in range(1,13)]
    ranges=sorted([(r['lo'],r['hi']) for r in files]+[(10,354),(75901582,75994485)])
    assert all(a[1]<b[0] for a,b in zip(ranges,ranges[1:]))
    cond=' or '.join(f"page_id between {r['lo']} and {r['hi']}" for r in files)
    c=db(threads=1,limit='195MB')
    for m in reversed(MONTHS):
        out=S/('source_'+m+'.parquet')
        src=fingerprint(m)
        if out.exists():
            entry=json.loads(out.with_suffix('.json').read_bytes())
            assert entry['source']==src and entry['sha256']==sha(out)
            continue
        tmp=out.with_suffix(f'.{os.getpid()}.part')
        c.execute(f"""copy (select page_id,rev,ts,parent,nbytes,content_hash,ns,title,entity,action
          from read_parquet('{event(m).as_posix()}') where ({cond}))
          to '{tmp.as_posix()}' (format parquet,compression zstd)""")
        tmp.rename(out)
        js(out.with_suffix('.json'),dict(source=src,sha256=sha(out)))
        print(now(),m,out.stat().st_size,flush=True)
    c.close()
if __name__=='__main__':run()
