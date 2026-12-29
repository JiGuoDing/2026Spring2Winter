"""Search only signed-off immutable index files. No bulk copy of page content."""
from land import remote,ROOT,sha,R,js,subprocess,json,Path,now
from time import sleep
import hashlib
script=r'''
import json,hashlib,sqlite3,sys
from pathlib import Path
def sha(p):
    h=hashlib.sha256()
    with p.open('rb') as f:
        for block in iter(lambda:f.read(2**20),b''):h.update(block)
    return h.hexdigest()
base=Path.cwd()
nodes=[]
if host=='gpu04':
    import duckdb
    assert sha(base/'bizpairs420/pairs.parquet')==pairs
    assert duckdb.sql("select rev from 'bizpairs420/pairs.parquet' where status='missing_child' order by rev").fetchall()==[(x,) for x in wanted]
for path,proof in sources:
    f=base/path
    manifest=base.parent/proof
    assert base in f.resolve().parents and manifest.resolve().parent==base
    expected,=[l.split('  ',1)[0] for l in manifest.read_text().splitlines() if l.endswith('  '+str(f.relative_to(base.parent)))]
    assert sha(f)==expected
    db=sqlite3.connect(f.as_uri()+'?mode=ro&immutable=1',uri=True)
    hits=db.execute('select rev,page,ts,parent,bytes,status from revision where rev in (?,?) order by rev',wanted).fetchall()
    db.close()
    nodes.append((path,expected,hits))
print(json.dumps(nodes))
'''
def main():
    cat=R/'catalog_xml444_months18.json'
    routes=json.loads(cat.read_bytes())['routes']
    pairs=json.loads((R/'bizpairs420.json').read_bytes())['report']['sha256']
    wanted=[1270980003,1271452778]
    summary=dict(catalog_sha256=sha(cat),pairs=pairs,ids=wanted,hosts={},covered_only=True)
    for host in ('gpu04','gpu05'):
        sources=[]
        for x in routes:
            if x['host']!=host:continue
            db='index.sqlite' if x['storage']=='sqlite+zstd' else x['file']+'.sqlite'
            assert x['directory'].startswith(ROOT+'/')
            sources.append((x['directory'][len(ROOT)+1:]+'/'+db,x['manifests'][-1]))
        code="import sys;sys.path[:0]=['runtime/python313','control']\n"
        code+=f'host={host!r}\nsources={sources!r}\nwanted={wanted!r}\npairs={pairs!r}\n'+script
        py='/data1/jgd/software/miniconda3/bin/python' if host=='gpu04' else 'python3'
        for i in range(4):
            try:
                found=json.loads(remote(host,f'cd {ROOT} && nice -n 15 {py} -B -',input=code.encode(),stdout=subprocess.PIPE).stdout)
                break
            except subprocess.CalledProcessError as e:
                if i==3 or e.returncode!=255:raise
                sleep(15)
        assert len(found)==len(sources)==len({x[0] for x in found})
        summary['hosts'][host]=dict(checked=len(found),index_list_sha256=hashlib.sha256(json.dumps(found).encode()).hexdigest(),matches=[x for x in found if x[2]])
        print(now(),host,len(found),len(summary['hosts'][host]['matches']),flush=True)
    assert sum(x['checked'] for x in summary['hosts'].values())==446
    dst=R/'child_lookup444.json'
    if not dst.exists():js(dst,summary)
    assert json.loads(dst.read_bytes())==summary
if __name__=='__main__':main()
