"""Build a compact independent projection from ALL verified December parts, never from a partial dump."""
from run_evidence import *
from population import S
import time
def run():
    info=R/'dec01/roster_verified.json'
    for _ in range(180):
        if info.exists():break
        time.sleep(30)
    meta=read(info); folder=P/'roster_dec01'
    raw=read(R/'dec01/roster_source.json')
    assert meta['source']==raw['sha1']=='4ee887dbc7fa0bded6a393f9e32cd455cbeb8214' and meta['complete']
    assert raw['bytes']==2243721716
    parts=folder/read(folder/'verified_directory.json')['directory']
    working=S/'held26';ids=working/'held.tsv'
    c=db(threads=1,limit='220MB')
    c.execute(f"create temp table held as from read_csv('{ids.as_posix()}',header=false,columns={{'page_id':'bigint'}})")
    assert c.execute('select count(*),count(distinct page_id) from held').fetchone()==(4994,4994)
    files=[]
    for k,h in meta['parts'].items():
        p=parts/k
        assert sha(p)==h
        files.append(p.as_posix())
    c.execute(f"create view full_december as from read_parquet({files!r})")
    assert c.execute('select count(*),count(*) filter(ns=0),count(*) filter(ns=0 and is_redirect) from full_december').fetchone()==(meta['rows'],meta['main'],meta['redirects'])
    c.execute("create temp table subset as from full_december semi join held using(page_id)")
    count=c.execute("select count(*),count(distinct page_id),count(*) filter(ns=0) from subset").fetchone()
    assert count[0]==count[1]
    f=working/'december.parquet'
    if not f.exists():
        tmp=f.with_suffix('.building'+str(os.getpid()))
        c.execute(f"copy (from subset order by page_id) to '{tmp.as_posix()}' (format parquet,compression zstd)")
        tmp.rename(f)
    assert not c.execute(f"select count(*) from (from subset except all from '{f.as_posix()}')").fetchone()[0]
    c.close()
    obj=dict(sha256=sha(f),source=raw['sha256'],manifest=sha(info),rows=meta['rows'],parts=len(files),ids=sha(ids),found=count[0],main=count[2],absent=4994-count[0],footer=meta['dump_footer'])
    name=R/'held_december.json'
    if not name.exists():js(name,obj)
    assert read(name)==obj
    print(now(),obj,flush=True)
    if not (P/'logs/gpu04_held_december.json').exists():
        send('gpu04','held_december',{'dispute_inputs/december.parquet':f,'dispute_inputs/december.json':name})
if __name__=='__main__':run()
