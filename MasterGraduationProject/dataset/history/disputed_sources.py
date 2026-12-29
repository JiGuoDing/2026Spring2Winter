"""Collect last-observation evidence for every disputed ID from the pinned prefix, not from February."""
from land import *
from population import S
from collections import Counter
def read(p):return json.loads(p.read_bytes())
def run():
    frozen=read(R/'openingHistory01.json')['report']
    pin=read(R/'prefix_018.json')
    folder=S/'claims18'
    folder.mkdir(exist_ok=True)
    ids=folder/'ids.tsv'
    if not ids.exists():
        code="""import sys
from pathlib import Path
sys.path[:0]=['runtime/python313','control']
import duckdb
from node_audit import digest
assert digest(Path('openingHistory01/opening.parquet'))==%r
db=duckdb.connect(config={'threads':2,'memory_limit':'4GB'})
for k,cat in db.execute("select page_id,outcome from 'openingHistory01/opening.parquet' where outcome in ('older_conflict','review','title_collision','title_unclear','id_dispute') order by 1").fetchall():
    print(k,cat,sep='\\t')
"""%frozen['sha256']
        data=remote('gpu04',f'cd {ROOT} && nice -n 15 /data1/jgd/software/miniconda3/bin/python -B -',input=code.encode(),stdout=subprocess.PIPE).stdout
        assert len(data.splitlines())==48467
        with ids.open('xb') as f:f.write(data)
    c=db(threads=1,limit='158MB')
    c.execute(f"""create temp table ids as from read_csv('{ids.as_posix()}',delim='\t',header=false,
        columns={{'page_id':'bigint','outcome':'varchar'}})""")
    assert c.execute('select count(*),count(distinct page_id) from ids').fetchall()==[(48467,48467)]
    stats=Counter();files={};paths=[]
    for m,expected in pin['prior_month_digests'].items():
        src=P/'latest'/(m+'.parquet')
        assert read(src.with_suffix('.json'))['sha256']==expected
        dst=folder/(m+'.parquet')
        if not dst.is_file():
            assert sha(src)==expected
            tmp=dst.with_suffix(f'.{os.getpid()}.part')
            c.execute(f"""copy (select s.*,i.outcome from read_parquet('{src.as_posix()}') s join ids i using(page_id))
               to '{tmp.as_posix()}' (format parquet,compression zstd)""")
            tmp.rename(dst)
        files[m]=sha(dst);paths.append(dst.as_posix())
        for cat,k,n in c.execute("select outcome,observation,count(*) from read_parquet(?) group by 1,2",[dst.as_posix()]).fetchall():
            stats[cat+'/'+k]+=n
        print(now(),m,sum(stats.values()),flush=True)
        js(R/'dispute_extraction.json',dict(utc=now(),counts=stats,months=len(paths),source=frozen['sha256'],rows=sum(stats.values())))
    assert len(paths)==18
    out=folder/'last_state.parquet'
    if not out.exists():
        tmp=out.with_suffix(f'.{os.getpid()}.part')
        c.execute(f"copy (select * from read_parquet({paths!r}) order by page_id) to '{tmp.as_posix()}' (format parquet,compression zstd)")
        assert c.execute('select count(distinct page_id),count(*) from read_parquet(?)',[tmp.as_posix()]).fetchall()==[(sum(stats.values()),)*2]
        tmp.rename(out)
    c.close()
    result=dict(rows=sum(stats.values()),unobserved=48467-sum(stats.values()),counts=stats,parts=files,sha256=sha(out),
         population=frozen['sha256'],prefix=pin['frame_sha256'],ids_sha256=sha(ids))
    js(R/'dispute_source.json',result)
    if not (P/'logs/gpu04_dispute_sources.json').is_file():
        send('gpu04','dispute_sources',{'dispute_inputs/last_state.parquet':out,'dispute_inputs/source.json':R/'dispute_source.json'})
if __name__=='__main__':run()
