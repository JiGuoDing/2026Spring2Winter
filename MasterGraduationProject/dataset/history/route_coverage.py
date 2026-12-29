"""Choose whole archives by missing evidence only. No workload, traffic, or sample labels."""
from land import *
from collections import Counter
def read(key):return json.loads((R/(key+'.json')).read_bytes())
def plan():
    baseline=next((key for key,end in [(1332,1332),(876,1044),(660,900),(612,756),(540,612),(420,468)] if f'--after{end}' in sys.argv),324)
    prior={324:324,420:468,540:612,612:756,660:900,876:1044,1332:1332}[baseline]
    count_batches={1332:24,876:12}.get(baseline,6)
    reservations=range(baseline+1,prior,24)
    ref=read(f'review_status{baseline}')
    cat=read(f'catalog_xml{baseline}_months18')
    if baseline>=660:
        assert ref['continuous']==baseline and not ref['sample_drawn'] and not ref['draw_allowed']
        assert [r['host'] for r in read(f'xml{baseline}_months18_storage')]==['gpu04','gpu05','gpu04']
    taken={a['file'] for a in cat['routes']}
    assert len(taken)==baseline+2
    if reservations:
        for start in reservations:
            reserved=read(f'ranges_{start}_{start+23}')
            assert len(reserved)==24
            assert [r['job'] for r in reserved]==[f'p{i}' for i in range(start,start+24)]
            taken.update(x['file'] for x in reserved)
        assert len(taken)==prior+2
    path=R/'annual_archive_routes.csv'
    if baseline>=660:
        # The previous route batches already bind file names, official digests and sizes.
        # Require those exact reservations before allowing the next 144 archives.
        for old,first in ((540,613),(612,757),(660,901)):
            if first>prior:continue
            prior_plan=read(f'route_coverage{old}')
            assert prior_plan['inventory_sha256']==sha(path)
            for start in reservations:
                if not first<=start<first+144:continue
                for i,x in enumerate(read(f'ranges_{start}_{start+23}'),start-first):
                    source=prior_plan['selected'][i]
                    assert (x['file'],x['sha256'],x['bytes'])==(source['file'],source['sha256'],source['size'])
                    if baseline==876:
                        from placement import host_for
                        assert x['host']==host_for(first+i,x['sha256'])
    files=[a for a in rows(path) if a['kind']=='range' and a['file'] not in taken and not any(
        int(a['start_page'])<=pid<=int(a['end_page']) for pid in cat['revision_pieces_pending'])]
    intervals=sorted((int(a['start_page']),int(a['end_page']),i) for i,a in enumerate(files))
    assert all(x[1]<y[0] for x,y in zip(intervals,intervals[1:]))
    code=f"""import sys,json
from pathlib import Path
sys.path[:0]=['runtime/python313','control']
from node_audit import digest
import duckdb
assert digest(Path('childguard{baseline}/combined.parquet'))=={ref['combined_sha256']!r}
assert digest(Path('exclusion{baseline}/todo_safe.parquet'))=={ref['todo_sha256']!r}
c=duckdb.connect(config={{'threads':2,'memory_limit':'4GB'}})
c.execute("create temp table ranges(lo bigint,hi bigint,idx int)")
c.executemany("insert into ranges values (?,?,?)",{intervals!r})
q=c.execute('''with needs as (
select page_id,1 pending,0 review from 'childguard{baseline}/combined.parquet' where body='not_covered'
union all select page_id,0,1 from 'exclusion{baseline}/todo_safe.parquet')
select idx,sum(pending),sum(review) from needs asof left join ranges on page_id>=lo where page_id<=hi group by idx''').fetchall()
print(json.dumps(q))"""
    data=remote('gpu04',f'cd {ROOT} && nice -n 15 /data1/jgd/software/miniconda3/bin/python -B -',
        input=code.encode(),stdout=subprocess.PIPE).stdout
    pool={}
    for i,a,b in json.loads(data):
        x=files[i]
        pool[i]=dict(file=x['file'],sha256=x['sha256'],size=int(x['source_bytes']),pending=a,review=b,lo=int(x['start_page']))
    assert sum(x['pending'] for x in pool.values())<=ref['bodies']['not_covered']
    selected=[]
    for batch in range(count_batches):
        for kind,count in [('pending',12),('review',8),('grid',4)]:
            if kind=='grid':
                grid=sorted(pool,key=lambda i:pool[i]['lo'])
                order=[grid[(2*j+1)*len(grid)//(2*count)] for j in range(count)]
            else:order=sorted(pool,key=lambda i:(-pool[i][kind],-pool[i]['pending'],pool[i]['lo']))[:count]
            for i in order:selected.append(dict(**pool.pop(i),reason=kind))
    assert len(selected)==len(set(x['file'] for x in selected))==24*count_batches
    result=dict(frame=ref['combined_sha256'],queue=ref['todo_sha256'],inventory_sha256=sha(path),
        totals={k:sum(r[k] for r in selected) for k in ['size','pending','review']},selected=selected,
        membership_changed=False,uses_activity=False,draw_allowed=False)
    if reservations or baseline==1332:
        result.update(baseline=baseline,reserved_through=prior,first=prior+1,last=prior+24*count_batches,
                      reservation_sha256=[sha(R/f'ranges_{i}_{i+23}.json') for i in reservations])
    return baseline,result
def main():
    baseline,result=plan()
    dest=R/f'route_coverage{baseline}.json'
    if not dest.exists():js(dest,result)
    assert read(dest.stem)==result
    print(result['totals'])
if __name__=='__main__':main()
