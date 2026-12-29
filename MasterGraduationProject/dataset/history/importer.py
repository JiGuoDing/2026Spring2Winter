"""Ingest local artifacts to immutable month/day Parquet partitions."""
from base import *
import bz2, time, re
sys.path.append(str(T))
from scan import records
dates=rows(T/'results/calendar.csv')
release={r['view_file']:r['view_assumed_release_utc'] for r in dates}
def pack(file):
    view=file.startswith('pageviews-')
    key=file[10:18] if view else file.split('.')[2]
    root=P/('views' if view else 'events')
    dest=root/(key+'.parquet')
    stat=root/(key+'.json')
    if stat.exists() and dest.exists():return
    ensure_space()
    src=source(file)
    manifest=next(x for x in inventory() if x['file']==file)
    assert src.stat().st_size==int(manifest['bytes'])
    h=sha(src)
    if manifest.get('local_sha256'):assert manifest['local_sha256']==h
    if src.parent==P/'raw':assert h==json.loads((P/'raw'/(file+'.meta')).read_bytes())['sha256']
    temp=P/'tmp'/(key+'.tsv')
    file_out=dest.with_suffix('.partial')
    count=0
    if view:
        dt=date.fromisoformat(key).isoformat()
        spec="title:varchar,page_id:bigint,client:varchar,visits:bigint,hour_code:varchar"
        more=f"date '{dt}' as day_utc,timestamp '{release[file][:19]}' as ready"
    else:
        spec="source_row:bigint,entity:varchar,action:varchar,ts:timestamp,page_id:bigint,title:varchar,ns:integer,created:timestamp,rev:bigint,parent:bigint,nbytes:bigint,content_hash:varchar"
        more=f"'{key}' as source_month"
    print('start',now(),file,flush=True)
    count,i=to_tsv(src,temp,view)
    fields='{'+','.join("'"+s.replace(":","':'")+"'" for s in spec.split(','))+'}'
    c=db(limit='650MB')
    sql=f"""select *, {more} from read_csv('{temp.as_posix()}',columns={fields},delim='\\t',
            quote='',escape='',header=false,auto_detect=false,parallel=false,strict_mode=true)"""
    c.execute(f"copy ({sql}) to '{file_out.as_posix()}' (format parquet,compression zstd,row_group_size 65536)")
    finish(c,key,file,h,count,i,file_out,dest,stat,view)
    temp.unlink()

def to_tsv(src,temp,view):
    count=0
    with temp.open('wb') as stream:
        for i,line in enumerate(records(src),1):
            if view:
                if not line.startswith(b'en.wikipedia '):continue
                a=line.rsplit(b' ',4)
                if len(a)!=5 or not a[0].startswith(b'en.wikipedia ') or not a[3].isdigit():raise ValueError(i)
                a[0]=a[0][13:]
                if not a[1].isdigit() or a[1]==b'0':a[1]=b''
                out=b'\t'.join(a)
            else:
                if b'\tpage\t' not in line[:35] and b'\trevision\t' not in line[:35]:continue
                x=line.split(b'\t')
                if x[2] not in (b'page',b'revision'):continue
                if not x[4] or not (b'2024-12-01'<=x[4]<b'2025-03-08'):continue
                assert x[0]==b'enwiki' and len(x)==78
                out=b'\t'.join((str(i).encode(),x[2],x[3],x[4][:19],x[28],x[29],x[31],x[37][:19],x[60],x[61],x[65],x[67]))
            stream.write(out+b'\n')
            count+=1
    return count,i

def finish(c,key,file,h,count,i,file_out,dest,stat,view):
    file_ref=f"read_parquet('{file_out.as_posix()}')"
    metrics=dict(input=file,sha256=h,raw_rows=i,rows=count,bytes=file_out.stat().st_size)
    if view:
        n,v,l,m,bad=c.execute(f"""select count(*),sum(visits),count(*) filter(page_id is null),
            sum(visits) filter(page_id is null),count(*) filter(not regexp_full_match(hour_code,'([A-X][0-9]+)+')
            or list_sum(list_transform(regexp_extract_all(hour_code,'[0-9]+'),lambda x: x::bigint))<>visits
            or length(list_distinct(regexp_extract_all(hour_code,'[A-X]')))<>length(regexp_extract_all(hour_code,'[A-X]'))) from {file_ref}""").fetchone()
        assert n==count and bad==0,(n,count,bad)
        metrics.update(visits=v,no_id_rows=l,no_id_visits=m,ready=release[file])
        if key=='20250221':assert (n,v,l,m)==(14517794,248742080,1823237,9277007)
    else:
        daily=c.execute(f"select ts::date,count(*) filter(entity='revision'),count(*) filter(entity='page') from {file_ref} group by 1").fetchall()
        expected={x['day_utc']:(int(x['revision_rows']),int(x['page_rows'])) for x in dates if x['event_file']==file}
        assert {d.isoformat():(r,p) for d,r,p in daily}==expected
        metrics.update(days=len(daily),revisions=sum(r for _,r,_ in daily))
    c.close()
    file_out.replace(dest)
    js(stat,metrics)
    print('complete',now(),metrics,flush=True)

def traffic():
    while True:
        todo=[f for f in release if not (P/'views'/(f[10:18]+'.json')).exists()]
        if not todo:break
        available=[n for n in todo if source(n).exists() and (source(n).parent!=P/'raw' or (P/'raw'/(n+'.meta')).exists())]
        if not available:
            if (P/'logs/traffic.err').exists() and (P/'logs/traffic.err').stat().st_size: raise RuntimeError('check traffic.err')
            time.sleep(25)
        for f in available:pack(f)
if __name__=='__main__':
    if sys.argv[1]=='traffic':traffic()
    else:
        for f in sys.argv[1:]:pack(f)
