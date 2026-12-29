"""Build pre-window evidence without projecting dump-day fields into historical state."""
from importer import records
from base import *
import fetch
root=P/'earlier'
root.mkdir(exist_ok=True)
def months():
    data=[r for r in inventory() if r.get('kind')=='event' and r['file'].split('.')[2]<'2024-12']
    assert len(data)==287 and len(set(r['file'] for r in data))==287
    return sorted(data,key=lambda r:(source(r['file']).is_file(),r['file']),reverse=True)
def ingest(r):
    name=r['file']
    month=name.split('.')[2]
    out=root/(month+'.parquet')
    meta=root/(month+'.json')
    if meta.exists():
        prev=json.loads(meta.read_bytes())
        assert prev['input']==name and prev['bytes']==out.stat().st_size
        return prev
    ensure_space(210)
    import time
    for outage in range(4):
        try:
            fetch.run([r])
            break
        except RuntimeError as err:
            if not isinstance(err.__context__,fetch.requests.RequestException) and not isinstance(err.__cause__,fetch.requests.RequestException):raise
            if outage==3:raise
            delay=300*(outage+1)
            print(now(),'network unavailable, retry in seconds',delay,name,flush=True)
            time.sleep(delay)
    print(now(),'decoding',name,flush=True)
    src=source(name)
    h=sha(src)
    if src.parent==P/'raw':
        assert h==json.loads((P/'raw'/(name+'.meta')).read_bytes())['sha256']
    if r.get('local_sha256'):assert r['local_sha256']==h
    tsv=P/'tmp'/(month+'.earlier.tsv')
    skipped=kept=other=0
    with tsv.open('wb') as stream:
        for i,line in enumerate(records(src),1):
            if b'\trevision\t' not in line[:35] and b'\tpage\t' not in line[:35]:
                other+=1
                continue
            x=line.split(b'\t')
            assert x[0]==b'enwiki' and len(x)==78
            if x[2] not in (b'revision',b'page'):
                other+=1
                continue
            if not x[4] or x[4][:7]!=month.encode():
                skipped+=1
                continue
            # Creation dates can refer to a later incarnation, so retain solely as an audit field.
            stream.write(b'\t'.join((str(i).encode(),x[2],x[3],x[4][:19],x[28],x[29],x[31],
                     x[37][:19],x[60],x[61],x[65],x[67]))+b'\n')
            kept+=1
    assert kept+skipped+other==i
    part=out.with_suffix('.partial')
    c=db(threads=1,limit='400MB')
    spec="source_row:bigint,entity:varchar,action:varchar,ts:timestamp,page_id:bigint,title:varchar,ns:integer,created:timestamp,rev:bigint,parent:bigint,nbytes:bigint,content_hash:varchar"
    fields='{'+','.join("'"+s.replace(":","':'")+"'" for s in spec.split(','))+'}'
    c.execute(f"""copy (select *, '{month}' as source_month from read_csv('{tsv.as_posix()}',columns={fields},
        delim='\t',quote='',escape='',header=false,auto_detect=false,parallel=false,strict_mode=true))
        to '{part.as_posix()}' (format parquet,compression zstd,row_group_size 65536)""")
    n,a,b,rev,late,missing=c.execute(f"""select count(*),min(ts),max(ts),count(*) filter(entity='revision'),
         count(*) filter(created>ts),count(*) filter(page_id is null or page_id<=0)
         from read_parquet('{part.as_posix()}')""").fetchone()
    c.close()
    assert n==kept and a.strftime('%Y-%m')==b.strftime('%Y-%m')==month
    result=dict(input=name,sha256=h,raw_rows=i,other=other,excluded_timestamp=skipped,rows=n,revision=rev,
                created_after_event=late,missing_id=missing,bytes=part.stat().st_size,parquet_sha256=sha(part))
    part.rename(out)
    js(meta,result)
    tsv.unlink()
    print(now(),result,flush=True)
    return result
def run(local):
    for r in months():
        if not local or source(r['file']).is_file():ingest(r)
    if not local:
        entries=[json.loads(f.read_bytes()) for f in sorted(root.glob('*.json'))]
        assert len(entries)==287
        save(R/'earlier_months.csv',entries)
if __name__=='__main__':run('--local' in sys.argv)
