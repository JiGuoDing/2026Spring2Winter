"""Locate missing parent revisions in closed historical monthly files, without changing eligibility."""
from land import *
import time
def read(f):return json.loads(f.read_bytes())
def main():
    tag='parent_months252'
    dest=P/'identity'/tag
    dest.mkdir(exist_ok=True)
    report=read(R/'longtrace252.json')['report']
    source_hash=report['sha256']
    code=f"""import sys,json
from pathlib import Path
sys.path[:0]=['runtime/python313','control']
from node_audit import digest
import duckdb
p=Path('longtrace252/paths.parquet')
assert digest(p)=={source_hash!r}
c=duckdb.connect(config={{'threads':1,'memory_limit':'800MB'}})
print(json.dumps(c.execute("select page_id,stop_id from 'longtrace252/paths.parquet' where extended='outside_subset' order by page_id").fetchall()))"""
    data=remote('gpu04',f'cd {ROOT} && nice -n 15 /data1/jgd/software/miniconda3/bin/python -B -',
        input=code.encode(),stdout=subprocess.PIPE).stdout
    points=json.loads(data)
    assert len(points)==len(set(x for x,k in points))==58
    refs=','.join(str(int(x)) for x in sorted(set(k for _,k in points)))
    c=db(threads=1,limit='170MB')
    sequence=[f'{y}-{m:02}' for y in range(2015,2025) for m in range(1,13) if '2015-05'<=f'{y}-{m:02}'<'2024-12'][::-1]
    assert len(sequence)==115
    matches={}
    for ix,m in enumerate(sequence,1):
        path=P/'earlier'/f'{m}.parquet'
        rec=read(path.with_suffix('.json'))
        pin=dest/(m+'.json')
        if not pin.exists():
            assert path.stat().st_size==rec['bytes'] and sha(path)==rec['parquet_sha256']
            hits=c.execute(f"""select page_id,rev,parent,ts from read_parquet(?) where rev in ({refs}) and entity='revision' order by rev,page_id""",[str(path)]).fetchall()
            assert all(t.strftime('%Y-%m')==m for pid,r,parent,t in hits)
            js(pin,dict(hash=rec['parquet_sha256'],target=source_hash,hits=hits))
        saved=read(pin)
        assert saved['target']==source_hash and saved['hash']==rec['parquet_sha256']
        for pid,rev,parent,t in saved['hits']:matches.setdefault(rev,[]).append((pid,parent,t))
        same=other=ambiguous=0
        for pid,rev in points:
            x=matches.get(rev,[])
            if len(x)>1:ambiguous+=1
            elif x and x[0][0]==pid:same+=1
            elif x:other+=1
        obj=dict(input_sha256=source_hash,months=ix,planned=len(sequence),through=m,latest=sequence[0],target=len(points),
            same_owner=same,other_owner=other,ambiguous=ambiguous,not_seen=len(points)-same-other-ambiguous,
            complete=ix==len(sequence),used_for_selection=False,sample_drawn=False)
        js(R/(tag+'_progress.json'),obj)
        if ix%5==0 or ix==len(sequence):print(now(),m,ix,same,other,ambiguous,flush=True)
    c.close()
    pin=R/(tag+'.json')
    if not pin.exists():js(pin,obj)
    assert read(pin)==obj
    if not (P/'logs'/('gpu04_'+tag+'.json')).exists():
        send('gpu04',tag,{**{tag+'/'+m+'.json':dest/(m+'.json') for m in sequence},tag+'/summary.json':pin})
if __name__=='__main__':main()
