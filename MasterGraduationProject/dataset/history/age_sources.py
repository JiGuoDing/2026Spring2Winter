"""Project only version dates from the contiguous historical evidence, without drawing a sample."""
from store_coverage import group,read
from latest import months
from land import *
def prepare():
    folder=P/'age52'
    folder.mkdir(exist_ok=True)
    path=folder/'older.parquet'
    meta=R/'age_inputs.json'
    if not meta.exists():
        dates=list(months())[:52]
        assert dates[0]=='2025-01' and dates[-1]=='2020-10' and dates[18]=='2023-07'
        pins={};paths=[];expect=0
        for k in dates:
            f=P/'latest'/(k+'.parquet')
            rec=read(f.with_suffix('.json'))
            assert sha(f)==rec['sha256'] and rec['month']==k and rec['newer_ids']==expect
            expect=rec['total_ids']
            pins[k]=rec['sha256']
            if k in dates[18:]:paths.append(f.as_posix())
        c=db(threads=2,limit='500MB')
        tmp=folder/f'older.{os.getpid()}.part'
        c.execute(f"""copy (select page_id,rev,ts from read_parquet({paths!r}) where rev>0 and edits=1 and ns=0)
           to '{tmp.as_posix()}' (format parquet,compression zstd)""")
        count,distinct,start,end=c.execute("select count(*),count(distinct page_id),min(ts),max(ts) from read_parquet(?)",[tmp.as_posix()]).fetchone()
        assert count==distinct and start>=datetime(2020,10,1) and end<datetime(2023,8,1)
        c.close()
        assert not path.exists()
        tmp.rename(path)
        js(meta,dict(months=pins,older_rows=count,sha256=sha(path),utc=now()))
    assert sha(path)==read(meta)['sha256']
    nov=P/'earlier/2024-11.parquet'
    assert sha(nov)==read(nov.with_suffix('.json'))['parquet_sha256']
    for key,files in [('age52',{'age52/older.parquet':path,'age52/pins.json':meta}),
        ('nov24',{'partitions/events/2024-11.parquet':nov,'partitions/events/2024-11.json':nov.with_suffix('.json')})]:
        ack=group('gpu04',key,files)
        js(R/(key+'_storage.json'),ack)
if __name__=='__main__':prepare()
