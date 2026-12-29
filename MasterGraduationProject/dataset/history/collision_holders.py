"""Recover every competing holder behind the 18-month title flags, including inactive IDs."""
from resume_rosters import transfer,read
from population import S
from base import *
def main():
    ref=read(R/'prefix_018.json')
    data=P/'jan_all/holders.parquet'
    stamp=data.with_suffix('.json')
    if not stamp.exists():
        f=S/'prefix_018.parquet'
        assert sha(f)==ref['frame_sha256']
        sources=[]
        for m,h in ref['prior_month_digests'].items():
            path=P/'latest'/(m+'.parquet')
            assert sha(path)==h
            sources.append(path.as_posix())
        c=db(threads=2,limit='900MB')
        tmp=data.with_suffix(f'.{os.getpid()}.tmp')
        c.execute(f"""copy (select a.page_id,a.title,a.rev,a.ts,a.observation from read_parquet({sources!r}) a
            join '{f.as_posix()}' p on a.page_id=p.page_id and a.ts=p.ts and a.rev is not distinct from p.rev
            where p.flag='name_collision' and a.ns=0 and a.observation<>'delete'
            order by a.title,a.page_id) to '{tmp.as_posix()}' (format parquet,compression zstd)""")
        counts=c.execute('select count(*),count(distinct page_id),count(distinct title) from read_parquet(?)',[str(tmp)]).fetchone()
        assert counts==(1700,1700,848)
        assert c.execute('select min(n) from (select title,count(*) n from read_parquet(?) group by 1)',[str(tmp)]).fetchone()==(2,)
        tmp.rename(data)
        js(stamp,dict(utc=now(),prefix=sha(f),months=ref['prior_month_digests'],sha256=sha(data),counts=counts))
    assert read(stamp)['sha256']==sha(data)
    transfer('gpu04','jan_stubs_collisions',{'stubmain/'+p.name:p for p in (data,stamp)})
if __name__=='__main__':main()
