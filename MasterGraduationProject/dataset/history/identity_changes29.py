"""Explain version differences after opening, without changing historical identity."""
from identity_bracket29 import OUT as EARLIER,ROWS as IDS,HOME
from base import R,D,sha
from tail_frame_store29 import execute
from archive_frame29 import bundle
from jan_ranges import read,save,encoded,digest
from collections import Counter,defaultdict
import sys,gzip,json
OUT=R/'identity_changes29.json'
SRC=HOME/'identity_changes29_source.json.gz'
EVENTS='3ea18247a0595f2dfacc79f93c7a723234d64b278c3a3c8556262cea8a17952e'
QUERY=r"""
sys.path[:0]=['runtime/python313']
import duckdb
path='partitions/events/2025-02.parquet'
assert digest(root/path)==args['events']
c=duckdb.connect(config={'threads':1,'memory_limit':'1GB','temp_directory':''})
cur=c.execute('''select page_id,entity,action,rev,parent,cast(ts as varchar) as ts,ns from read_parquet(?)
 where page_id in (select unnest(?)::bigint) and ts>='2025-02-01' and ts<='2025-02-01 09:31:21'
 order by page_id,ts,entity,action,rev,parent,ns''',[path,args['ids']])
names=[x[0] for x in cur.description]
print(json.dumps([dict(zip(names,r)) for r in cur.fetchall()]))
"""
def trace(x,events):
    edges=defaultdict(list);counts=Counter()
    for e in events:
        assert e['page_id']==x['page_id'] and '2025-02-01 00:00:00'<=e['ts']<='2025-02-01 09:31:21'
        if e['entity']=='revision' and e['action']=='create':
            edges[e['rev']].append(e);counts[e['parent']]+=1
    cur=x['later_rev'];seen=set();times=[];branch=False
    while cur and cur!=x['opening_rev']:
        if cur in seen:return 'cycle'
        if not edges[cur]:return 'missing_link'
        if len(edges[cur])!=1:return 'repeated_revision'
        e=edges[cur][0]
        if times and times[-1]<e['ts']:return 'clock_conflict'
        seen.add(cur);times.append(e['ts']);cur=e['parent']
        if counts[cur]>1:branch=True
    if not cur:return 'disconnected_root'
    if branch:return 'branch'
    return 'direct' if len(seen)==1 else 'multi_edit'
def run(write):
    assert __debug__ and sha(EARLIER)=='4981bc7e6bfef39da5dfa53e375311ec2f7083205f30da2269d9f812ea74a745'
    assert sha(IDS)==read(EARLIER)['details_sha256']
    with gzip.open(IDS) as f:xs=[r for r in map(json.loads,f) if r['later']=='revision_differs']
    assert len(xs)==190
    args=dict(ids=sorted(r['page_id'] for r in xs),events=EVENTS)
    cfg=dict(args=args,query=digest(QUERY.encode()))
    if not SRC.exists():
        assert write
        save(SRC,gzip.compress(encoded(dict(config=cfg,events=execute('gpu04',QUERY,args))),mtime=0))
    src=json.loads(gzip.decompress(SRC.read_bytes()));assert src['config']==cfg
    byid=defaultdict(list)
    for r in src['events']:
        assert r['page_id'] in args['ids']
        byid[r['page_id']].append(r)
    rows=[dict(page_id=x['page_id'],group=x['group'],start=x['opening_rev'],end=x['later_rev'],
           events=len(byid[x['page_id']]),comparison=trace(x,byid[x['page_id']])) for x in xs]
    counts=Counter(x['comparison'] for x in rows)
    focus=[x for x in rows if x['group'] in ('stable_revision','changed_since_december')]
    assert len(focus)==3
    doc=dict(prior=sha(EARLIER),events=EVENTS,script=sha(D/'identity_changes29.py'),source=sha(SRC),
       counts=counts,focus=focus,rows=rows,draw_allowed=False,integrated=False,used_for_selection=False,
       limits='Same-ID successor path through page-table footer, not an observation clock or proof of membership.')
    if write:save(OUT,encoded(doc))
    assert OUT.read_bytes()==encoded(doc)
    print(counts,focus,flush=True)
    files=[SRC,OUT,D/'identity_changes29.py',D/'test_identity_changes29.py']
    print(bundle('identity_changes29',{p.name:p for p in files},write,R/'identity_changes29_storage.json'))
if __name__=='__main__':run(sys.argv[1:]==['--publish'])
