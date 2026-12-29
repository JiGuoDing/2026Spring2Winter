"""Project the main namespace from all archived article stubs, ignoring contributor and comment fields."""
from base import *
import gzip,re,concurrent.futures as futures
from stub_fetch import folder
dest=P/'jan_all'
def read(p):return json.loads(p.read_bytes())
def extract(args):
    i,name,meta=args
    pin=dest/f'part{i:02}.json'
    src=folder/name
    pq=pin.with_suffix('.parquet')
    if pin.exists():
        old=read(pin)
        assert old['source']==meta['source'] and old['sha256']==sha(pq)
        return old
    assert sha(src)==meta['source'] and not pq.exists()
    tmp=pin.with_suffix(f'.{os.getpid()}.tsv')
    count=total=0
    ids=re.compile(rb'<ns>(\d+)</ns>\s*<id>(\d+)</id>')
    header=re.compile(rb'<revision>\s*<id>(\d+)</id>\s*(?:<parentid>(\d+)</parentid>\s*)?<timestamp>([0-9T:-]{19})Z</timestamp>')
    length=re.compile(rb'<text\b[^>]*?\bbytes="(\d+)"')
    with tmp.open('xb',buffering=2**20) as out,gzip.open(src,'rb') as fh:
        tail=b''
        while data:=fh.read(2**22):
            blocks=(tail+data).split(b'</page>')
            tail=blocks.pop()
            assert len(tail)<16*2**20
            for x in blocks:
                total+=1
                a=ids.search(x)
                assert a is not None
                if a[1]!=b'0':continue
                b=header.search(x)
                assert b and b[3]<b'2025-02-01' and x.count(b'<revision>')==1
                l=length.search(x)
                fields=(a[2],b[1],b[2] or b'0',b[3],l[1] if l else b'',b'1' if b'<redirect ' in x else b'0',
                        b'1' if b'<model>wikitext</model>' in x else b'0')
                out.write(b'\t'.join(fields)+b'\n')
                count+=1
    assert total==meta['counts']['pages'] and count>0
    c=db(threads=1,limit='450MB')
    scratch=pq.with_suffix(f'.{os.getpid()}.part')
    c.execute(f"""copy (select * from read_csv('{tmp.as_posix()}',delim='\\t',header=false,
        columns={{'page_id':'INTEGER','rev':'INTEGER','parent':'INTEGER','ts':'TIMESTAMP_S',
        'nbytes':'INTEGER','redirect':'BOOLEAN','wiki':'BOOLEAN'}})) to '{scratch.as_posix()}' (format parquet,compression zstd)""")
    assert c.execute('select count(*),count(distinct page_id),count(distinct rev) from read_parquet(?)',[str(scratch)]).fetchone()==(count,)*3
    c.close()
    scratch.rename(pq)
    result=dict(part=i,original=name,source=meta['source'],pages=total,main=count,bytes=pq.stat().st_size,sha256=sha(pq))
    js(pin,result)
    print(now(),i,total,count,flush=True)
    return result
def run():
    ensure_space(180)
    dest.mkdir(exist_ok=True)
    receipt=read(R/'jan_stubs_projection.json')
    assert receipt['parsed']==27
    work=[(i,k,receipt['parts'][f'subset{i:02}.jsonl.gz']) for i,k in enumerate(read(R/'jan_stubs.json')['files'],1)]
    done={}
    with futures.ProcessPoolExecutor(max_workers=3) as pool:
        for result in pool.map(extract,work):
            done[str(result['part'])]=result
            js(R/'snapshot_index_progress.json',dict(utc=now(),complete=len(done),main=sum(v['main'] for v in done.values()),parts=done))
    manifest=R/'snapshot_index.json'
    if not manifest.exists():js(manifest,read(R/'snapshot_index_progress.json'))
    assert read(manifest)['parts']==done
if __name__=='__main__':run()
