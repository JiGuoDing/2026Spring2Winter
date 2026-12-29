"""Prioritize complete XML ranges by unresolved version-chain evidence, independent of activity."""
from land import *
def get(name):return json.loads((R/(name+'.json')).read_bytes())
def plan():
    report=get('chainaudit252')['report']
    assert report['pre_cutoff'] and not report['used_for_selection']
    code=f"""import sys,json
from pathlib import Path
sys.path[:0]=['runtime/python313','control']
from node_audit import digest
import duckdb
p=Path('chainaudit252/chains.parquet')
assert digest(p)=={report['sha256']!r}
c=duckdb.connect(config={{'threads':1,'memory_limit':'1GB'}})
print(json.dumps(c.execute("select page_id,followup from 'chainaudit252/chains.parquet' where not xml_present").fetchall()))"""
    data=remote('gpu04',f'cd {ROOT} && nice -n 15 /data1/jgd/software/miniconda3/bin/python -B -',
        input=code.encode(),stdout=subprocess.PIPE).stdout
    points=json.loads(data)
    assert len(points)==len(set(x for x,k in points))==report['xml']['absent']
    cat=get('catalog_xml252_months18')
    existing={x['file'] for x in cat['routes']}
    for group in ('ranges_253_276','ranges_277_300'):existing.update(x['file'] for x in get(group))
    assert len(existing)==302
    choices=[]
    files=R/'annual_archive_routes.csv'
    for r in rows(files):
        if r['kind']!='range' or r['file'] in existing:continue
        lo,hi=int(r['start_page']),int(r['end_page'])
        if any(lo<=pid<=hi for pid in cat['revision_pieces_pending']):continue
        hit=[k for x,k in points if lo<=x<=hi]
        if not hit:continue
        choices.append(dict(file=r['file'],sha256=r['sha256'],bytes=int(r['source_bytes']),lo=lo,hi=hi,
            unresolved=len(hit),terminal=hit.count('check_terminal'),titles=hit.count('title'),lifecycle=hit.count('lifecycle')))
    chosen=sorted(choices,key=lambda a:(-a['unresolved'],-a['terminal'],-a['titles'],a['file']))[:24]
    assert len(chosen)==24
    assert all(x['hi']<y['lo'] or y['hi']<x['lo'] for x in chosen for y in chosen if x!=y)
    obj=dict(chain_sha256=report['sha256'],inventory_sha256=sha(files),eligible=len(choices),
        totals={k:sum(x[k] for x in chosen) for k in ['unresolved','terminal','titles','lifecycle','bytes']},
        selected=chosen,uses_first_edit=False,uses_heat=False,draw_allowed=False)
    path=R/'route_chain252.json'
    if not path.exists():js(path,obj)
    assert get('route_chain252')==obj
    print(obj['totals'])
if __name__=='__main__':plan()
