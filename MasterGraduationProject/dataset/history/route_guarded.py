"""Rank full ranges by recovered pages awaiting first independent body verification."""
import csv,json,subprocess
from land import ROOT,remote
from audit_identity import get,sha,R,js
def plan():
    p=get('childguard228')['report']
    pins={k:p[k+'_sha256'] for k in ['combined','held_all','reviewed']}
    pins['initial']=get('integrate228')['report']['reviewed_sha256']
    code=f"""import sys,json
from pathlib import Path
sys.path[:0]=['runtime/python313','control']
from node_audit import digest
import duckdb
for tag,h in {pins!r}.items():
    path='integrate228/reviewed' if tag=='initial' else 'childguard228/'+tag
    assert digest(Path(path+'.parquet'))==h
c=duckdb.connect(config={{'threads':2,'memory_limit':'2GB'}})
x=c.execute(\"\"\"select r.page_id,if(i.finding='unresolved','restored','previous') kind
  from 'childguard228/reviewed.parquet' r join 'integrate228/reviewed.parquet' i using(page_id)
  join 'childguard228/combined.parquet' b using(page_id) where r.finding='not_covered' and b.body=r.finding
  union all select page_id,'held' from 'childguard228/held_all.parquet'\"\"\").fetchall()
print(json.dumps(x))"""
    data=remote('gpu04',f'cd {ROOT} && nice -n 15 /data1/jgd/software/miniconda3/bin/python -B -',
        input=code.encode(),stdout=subprocess.PIPE).stdout
    points=json.loads(data)
    assert len(points)==len(set(x for x,k in points))==p['audit_queue']+p['disputes']['not_covered']
    assert sum(k=='restored' for x,k in points)==p['fixed']['not_covered']
    cat=get('catalog_xml228_months18')
    existing={x['file'] for x in cat['routes']}
    for group in ('ranges_229_252','ranges_253_276'):
        existing.update(x['file'] for x in get(group))
    assert len(existing)==278
    files=R/'annual_archive_routes.csv'
    with files.open(encoding='utf-8-sig') as f:routes=[x for x in csv.DictReader(f) if x['kind']=='range']
    pool=[]
    for r in routes:
        if r['file'] in existing:continue
        lo,hi=int(r['start_page']),int(r['end_page'])
        if any(lo<=pid<=hi for pid in cat['revision_pieces_pending']):continue
        values=[k for x,k in points if lo<=x<=hi]
        if 'restored' not in values:continue
        pool.append(dict(file=r['file'],sha256=r['sha256'],bytes=int(r['source_bytes']),
            restored=values.count('restored'),previous=values.count('previous'),held=values.count('held')))
    chosen=sorted(pool,key=lambda x:(-x['restored'],-x['previous'],-x['held'],x['file']))[:24]
    assert len(chosen)==24
    obj=dict(inputs=pins,inventory_sha256=sha(files),eligible=len(pool),
        totals={k:sum(x[k] for x in chosen) for k in ['restored','previous','held','bytes']},selected=chosen)
    path=R/'route_guarded228.json'
    if not path.exists():js(path,obj)
    assert get('route_guarded228')==obj
    print(obj['totals'])
if __name__=='__main__':plan()
