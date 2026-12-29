"""Plan the next full archive reads from pre-cutoff evidence only. No raw pages written locally."""
import csv,json,subprocess
from collections import Counter,defaultdict
from land import ROOT,remote
from audit_identity import get,sha,R,js,now

def build(n=228):
    rec=get(f'integrate{n}')['report']
    pins={f'integrate{n}/decisions.parquet':rec['decisions_sha256'],
        'heldIdentity72/held.parquet':rec['inputs']['held'],
        'reframe180/reviewed.parquet':get('reframe180')['report']['reviewed_sha256'],
        f'integrate{n}/reviewed.parquet':rec['reviewed_sha256']}
    code=f"""import sys,json
from pathlib import Path
sys.path[:0]=['runtime/python313','control']
from node_audit import digest
import duckdb
for key,h in {pins!r}.items():assert digest(Path(key))==h
c=duckdb.connect(config={{'threads':2,'memory_limit':'2GB'}})
gap=c.execute(\"\"\"select d.page_id,d.prior,d.reason,d.row_count is not null,h.last_space=0,
 h.edit_rev is not null,h.jan_rev is not null,h.dec_rev is not null
 from 'integrate{n}/decisions.parquet' d join 'heldIdentity72/held.parquet' h using(page_id)
 where d.finding='unresolved' order by d.page_id\"\"\").fetchall()
matrix=c.execute(\"\"\"select a.finding,b.finding,count(*) from 'reframe180/reviewed.parquet' a
 join 'integrate{n}/reviewed.parquet' b using(page_id) group by 1,2 order by 1,2\"\"\").fetchall()
print(json.dumps([gap,matrix]))"""
    data=remote('gpu04',f'cd {ROOT} && nice -n 15 /data1/jgd/software/miniconda3/bin/python -B -',
        input=code.encode(),stdout=subprocess.PIPE).stdout
    gap,matrix=json.loads(data)
    assert len(set(row[0] for row in gap))==len(gap)==rec['disputes']['unresolved']
    assert sum(row[-1] for row in matrix)==4994
    files=R/'annual_archive_routes.csv'
    with files.open(encoding='utf-8-sig') as f:routes=[x for x in csv.DictReader(f) if x['kind']=='range']
    cat=get(f'catalog_xml{n}_months18')
    pending=set(cat['revision_pieces_pending'])
    seen={x['file']:x['source_sha256'] for x in cat['routes']}
    batch=get('ranges_229_252')
    seen.update({x['file']:x['sha256'] for x in batch[:2]})
    queue={x['file']:x['sha256'] for x in batch[2:]}
    grouped=defaultdict(Counter)
    archive=defaultdict(Counter)
    targets={}
    for pid,prior,reason,xml,main,edit,jan,dec in gap:
        hit=[x for x in routes if int(x['start_page'])<=pid<=int(x['end_page'])]
        assert len(hit)<=1
        name=hit[0]['file'] if hit else None
        if name in seen or name in queue:assert hit[0]['sha256']==seen.get(name,queue.get(name))
        if pid in pending:tag='revision_pieces'
        elif not hit:tag='unrouted'
        elif name in seen:tag='indexed' if xml else 'range_read_without_head'
        elif name in queue:tag='queued'
        else:tag='unread'
        assert not xml or tag=='indexed'
        row=Counter(pages=1,main=int(bool(main)),has_edit=int(edit),jan=int(jan),dec=int(dec),
            no_head=int(reason=='no_verified_head'),isolated=int(prior in ('delete_peer_only','move_peer_only')),
            main_with_edit=int(bool(main and edit)),missing_head_with_edit=int(reason=='no_verified_head' and edit))
        grouped[tag].update(row)
        if tag=='unread':
            targets[name]=hit[0]
            archive[name].update(row)
    ranking=sorted(archive,key=lambda k:(-archive[k]['missing_head_with_edit'],-archive[k]['main_with_edit'],-archive[k]['pages'],k))
    assert sum(x['pages'] for x in grouped.values())==len(gap)
    result=dict(n=n,pins=pins,inventory_sha256=sha(files),catalog_sha256=sha(R/f'catalog_xml{n}_months18.json'),
        queue_sha256=sha(R/'ranges_229_252.json'),fixed_180_to_current=matrix,unresolved=len(gap),
        by_route=dict(sorted(grouped.items())),unread_archives=len(ranking),selection_changed=False,
        ranked=[dict(file=k,sha256=targets[k]['sha256'],bytes=int(targets[k]['source_bytes']),**archive[k]) for k in ranking])
    p=R/f'route_unresolved{n}.json'
    if not p.exists():js(p,result)
    assert json.loads(p.read_bytes())==result
    print(matrix,dict(grouped),len(ranking),result['ranked'][:4])
if __name__=='__main__':build()
