"""Route frozen pre-cutoff identities to archive ranges, including every fragment for split pages."""
from land import *
from store_coverage import read
def run():
    items=rows(R/'annual_archive_routes.csv')
    assert len(items)==len({x['file'] for x in items})==3449
    task=[(x['kind'],int(x['start_page']),int(x['end_page'])) for x in items]
    report=read(R/'openingHistory01.json')['report']
    code="""from bisect import bisect_left,bisect_right
from array import array
from pathlib import Path
import sys,json
sys.path[:0]=['runtime/python313','control']
from node_audit import digest
import duckdb
source=Path('openingHistory01/opening.parquet')
assert digest(source)==%r
c=duckdb.connect(config={'threads':2,'memory_limit':'3GB'})
refs=%r
rows=c.execute("select page_id from 'openingHistory01/opening.parquet' where outcome in ('stable_main','replayed_main') order by page_id")
ids=array('q')
while batch:=rows.fetchmany(50000):ids.extend(x[0] for x in batch)
marked=bytearray(len(ids))
counts=[];pieces=set();overlap=set()
for kind,a,b in refs:
    i,j=bisect_left(ids,a),bisect_right(ids,b)
    counts.append(j-i)
    if kind=='revision_piece':
        if j>i:
            assert j-i==1 and ids[i]==a==b
            if a not in pieces and marked[i]:overlap.add(a)
            pieces.add(a)
    else:assert not any(marked[i:j])
    marked[i:j]=b'\\1'*(j-i)
missing=[pid for pid,m in zip(ids,marked) if not m]
print(json.dumps(dict(counts=counts,pages=len(ids),routed=sum(marked),unrouted=len(missing),
      missing_examples=missing[:20],pieces=sorted(pieces),overlap=sorted(overlap))))
"""%(report['sha256'],task)
    result=json.loads(remote('gpu04',f'cd {ROOT} && nice -n 15 /data1/jgd/software/miniconda3/bin/python -B -',input=code.encode(),stdout=subprocess.PIPE).stdout)
    assert result['pages']==result['routed']+result['unrouted']==sum(report['outcomes'][k] for k in ['stable_main','replayed_main'])
    counts=result.pop('counts')
    assert len(counts)==len(items)
    for r,n in zip(items,counts):
        r.pop('candidate_ids')
        r['preliminary_main_ids']=n
    required=[x for x in items if x['preliminary_main_ids']>0]
    result.update(sha256=report['sha256'],required_files=len(required),required_bytes=sum(int(x['source_bytes']) for x in required),
       required_piece_files=sum(x['kind']=='revision_piece' for x in required),sample_drawn=False)
    save(R/'opening_archive_routes.csv',items)
    js(R/'opening_archive_coverage.json',result)
    print(result)
if __name__=='__main__':run()
