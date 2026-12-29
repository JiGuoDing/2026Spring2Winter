"""Extend the history of the 4,994 unresolved page IDs only. Use a fixed contiguous eight-month prefix."""
from run_evidence import *
from population import S
def main():
    target=S/'held26'
    target.mkdir(exist_ok=True)
    ledger=read(R/'openingDisputes68.json')['report']['sha256']
    ids=target/'held.tsv'
    script="""import sys
from pathlib import Path
sys.path[:0]=['runtime/python313','control']
from node_audit import digest
import duckdb
assert digest(Path('openingDisputes68/ledger.parquet'))==%r
for pid, in duckdb.connect(config={'threads':1}).execute("select page_id from 'openingDisputes68/ledger.parquet' where decision='hold' order by 1").fetchall():print(pid)
"""%ledger
    if not ids.exists():
        data=remote('gpu04',f'cd {ROOT} && nice -n 15 /data1/jgd/software/miniconda3/bin/python -B -',input=script.encode(),stdout=subprocess.PIPE).stdout
        assert len(data.splitlines())==4994
        with ids.open('xb') as dest:dest.write(data)
    c=db(threads=1,limit='320MB')
    c.execute(f"create temp table held as from read_csv('{ids.as_posix()}',header=false,columns={{'page_id':'bigint'}})")
    assert c.execute('select count(*),count(distinct page_id) from held').fetchone()==(4994,4994)
    paths=[];pins={}
    for month in ['2022-12']+[f'2023-{m:02}' for m in range(1,8)]:
        src=P/'earlier'/(month+'.parquet')
        meta=read(src.with_suffix('.json'))
        pins[month]=sha(src)
        assert meta['parquet_sha256']==pins[month]
        f=target/(month+'.parquet')
        if not f.exists():
            tmp=f.with_suffix('.part'+str(os.getpid()))
            c.execute(f"""copy (select page_id,ts,entity,action,ns,title,rev,source_row,created,parent,nbytes,content_hash
               from '{src.as_posix()}' semi join held using(page_id))
               to '{tmp.as_posix()}' (format parquet,compression zstd)""")
            tmp.rename(f)
        paths.append(f.as_posix())
        print(now(),month,flush=True)
    dest=target/'extra.parquet'
    if not dest.exists():
        tmp=dest.with_suffix('.building'+str(os.getpid()))
        c.execute(f"copy (from read_parquet({paths!r}) order by page_id,ts,source_row) to '{tmp.as_posix()}' (format parquet,compression zstd)")
        tmp.rename(dest)
    count,n,bad=c.execute(f"""select count(*),count(distinct page_id),count(*) filter(ts is null or ts<'2022-12-01' or ts>='2023-08-01')
       from '{dest.as_posix()}'""").fetchone()
    assert bad==0
    c.close()
    result=dict(start='2022-12',end='2023-07',months=pins,ledger=ledger,ids=sha(ids),events=count,observed=n,sha256=sha(dest))
    info=R/'held_extra.json'
    if info.exists():assert read(info)==result
    else:js(info,result)
    if not (P/'logs/gpu04_held_extra.json').exists():
        send('gpu04','held_extra',{'dispute_inputs/extra.parquet':dest,'dispute_inputs/extra.json':info})
if __name__=='__main__':main()
