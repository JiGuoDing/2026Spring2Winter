"""Map preliminary page IDs to required packages. Revision labels are not time intervals."""
from identity_input import *
import re,numpy as np
from collections import defaultdict,Counter
from bisect import bisect_left
def routes():
    span=[];extra=defaultdict(list)
    for r in inventory():
        if r.get('kind')!='text':continue
        name=r['file']
        m=re.fullmatch(r'enwiki-2026-12-01-p(\d+)p(\d+)\.xml\.7z',name)
        if m:
            span.append((int(m[1]),int(m[2]),r))
        else:
            m=re.fullmatch(r'enwiki-2026-12-01-p(\d+)r(\d+)r(\d+)\.xml\.7z',name)
            if not m:raise ValueError(name)
            extra[int(m[1])].append((int(m[2]),int(m[3]),r))
    span.sort(key=lambda x:x[0])
    assert all(a<=b for a,b,_ in span) and all(x[1]<y[0] for x,y in zip(span,span[1:]))
    return span,extra
def files_for(page):
    span,extra=routes()
    i=bisect_left([x[1] for x in span],page)
    base=[span[i][2]] if i<len(span) and span[i][0]<=page else []
    return base+[x[2] for x in extra.get(page,[])]
def run(annual=False):
    c=db(threads=1,limit='290MB')
    f=H/'opening.parquet'
    sql=f"""select page_id from read_parquet('{f.as_posix()}') where screen in
        ('text_candidate','body_not_covered','body_review','lineage_review','direct','qualified')"""
    prefix='annual_' if annual else ''
    if annual:
        f=P/'sample/annual.parquet'
        sql=f"select page_id from read_parquet('{f.as_posix()}') where flag='candidate'"
    # No inclusion based on whether the archive happened to have been downloaded.
    ids=np.sort(c.sql(sql).fetchnumpy()['page_id'])
    c.close()
    assert (np.diff(ids)>0).all()
    span,extra=routes()
    audit=[];marked=np.zeros(len(ids),dtype=bool)
    def add(r,count,typ,lo,hi,rev_begin='',rev_end=''):
        audit.append(dict(file=r['file'],kind=typ,start_page=lo,end_page=hi,first_revision_label=rev_begin,
            last_revision_label=rev_end,candidate_ids=int(count),source_bytes=int(r['bytes']),sha256=r['official_sha256']))
    for lo,hi,r in span:
        a,b=np.searchsorted(ids,[lo,hi+1])
        add(r,b-a,'range',lo,hi)
        marked[a:b]=True
    pieces=Counter()
    for page,parts in extra.items():
        a,b=np.searchsorted(ids,[page,page+1])
        pieces['pages_in_scope']+=int(b-a)
        if b>a and marked[a]:pieces['also_in_ranges']+=1
        marked[a:b]=True
        for x,y,r in parts:
            add(r,b-a,'revision_piece',page,page,x,y)
            pieces['descending_labels']+=int(x>y)
            pieces['necessary_extra_files']+=int(b-a)
    result=dict(total_structural_candidates=len(ids),file_count=len(audit),
        range_files=len(span),split_pages=len(extra),piece_files=sum(len(x) for x in extra.values()),
        files_intersecting=sum(x['candidate_ids']>0 for x in audit),
        bytes_intersecting=sum(x['source_bytes'] for x in audit if x['candidate_ids']),
        bytes_all=sum(x['source_bytes'] for x in audit),unrouted=int((~marked).sum()),pieces=pieces)
    assert len(audit)==len(set(x['file'] for x in audit))==3449
    if annual:
        assert len(ids)==json.loads((R/'population_year.json').read_bytes())['groups']['candidate']
    save(R/(prefix+'archive_routes.csv'),audit)
    js(R/(prefix+'archive_summary.json'),result)
    if result['unrouted']:
        js(H/(prefix+'unrouted.json'),ids[~marked].tolist())
    print(result,flush=True)
if __name__=='__main__':run('--annual' in sys.argv)
