"""Check the claimed, pre-opening version using only January events; interpret text separately."""
import json,gzip,sys
from collections import Counter,defaultdict
from base import P,R,D,sha
from jan_ranges import read,save,encoded,digest
from history_resolve29 import refs,ROLE
from tail_frame_store29 import execute
ROOT=P/'tail3108'
SRC=ROOT/'prior_role29_source.json.gz'
LEDGER=ROOT/'prior_role29.jsonl.gz'
OUT=R/'prior_role29.json'
JAN='60222498cdd78d41425d27ae40522770a76f8f162d1a70cb2c181fa0185650b6'
QUERY=r"""
sys.path[:0]=['runtime/python313']
import duckdb
p='partitions/events/2025-01.parquet'
assert digest(root/p)==args['jan']
c=duckdb.connect(config={'threads':1,'memory_limit':'2GB','temp_directory':''})
cur=c.execute('''select source_row,entity,action,ts,page_id,title,ns,created,rev,parent,nbytes,content_hash
 from read_parquet(?) where ts>='2025-01-01' and ts<'2025-02-01' and (
 page_id in (select unnest(?)::bigint) or rev in (select unnest(?)::bigint)
 or parent in (select unnest(?)::bigint) or ns=0 and title in (select unnest(?)::varchar))
 order by ts,source_row''',[p,args['ids'],args['revs'],args['revs'],args['titles']])
cols=[v[0] for v in cur.description]
print(json.dumps([dict(zip(cols,r)) for r in cur.fetchall()],default=str))
"""
def evidence(t,events):
    pid=t['page_id'];v=t['rev'];name=t['title'].replace(' ','_')
    head=[e for e in events if e['rev']==v and e['entity']=='revision']
    if len(head)!=1:return 'missing_or_duplicate'
    row=head[0]
    if row['action']!='create' or row['page_id']!=pid:return 'owner_or_action'
    if row['ns']!=0 or row['title']!=name:return 'label'
    if row['ts']!=t['ts'] or row['parent']!=t['parent'] or row['nbytes']!=t['nbytes'] or row['content_hash']!=t['expected_digest']:return 'metadata'
    if not '2025-01-01'<=row['ts']<'2025-02-01':return 'clock'
    if any(e['parent']==v and e['entity']=='revision' for e in events):return 'child'
    if any(e['ts']>=t['ts'] and e['title']==name and e['ns']==0 and e['page_id']!=pid for e in events):return 'rival'
    for e in events:
        if e['page_id']!=pid or e['ts']<t['ts'] or e['source_row']==row['source_row']:continue
        if e['ts']==t['ts'] and e['title']==name and e['ns']==0 and e['action']=='create-page' and not t['parent']:continue
        return 'later_or_tied_action'
    return 'unique_terminal'
def run(write):
    assert __debug__
    subset={k:v for k,v in refs().items() if v['prior']!='february_no_index_entry'}
    assert len(subset)==271
    args=dict(ids=sorted(subset),revs=sorted(r['rev'] for r in subset.values()),
        titles=sorted(r['title'].replace(' ','_') for r in subset.values()),jan=JAN)
    cfg=dict(arguments=digest(encoded(args)),query=digest(QUERY.encode()))
    if not SRC.exists():
        assert write
        save(SRC,gzip.compress(encoded(dict(config=cfg,events=execute('gpu04',QUERY,args))),mtime=0))
    data=json.loads(gzip.decompress(SRC.read_bytes()));assert data['config']==cfg
    events=data['events']
    assert len({r['source_row'] for r in events})==len(events)
    assert all('2025-01-01'<=r['ts']<'2025-02-01' for r in events)
    rows=[];groups=defaultdict(Counter)
    for k,x in sorted(subset.items()):
        subset_events=[e for e in events if e['page_id']==k or e['rev']==x['rev'] or e['parent']==x['rev'] or
                       (e['ns']==0 and e['title']==x['title'].replace(' ','_'))]
        answer=evidence(x,subset_events)
        groups[x['prior']][answer]+=1
        rows.append(dict(page_id=k,rev=x['rev'],prior=x['prior'],status=answer,
            linked_rows=[e['source_row'] for e in subset_events]))
    raw=gzip.compress(b''.join(encoded(r) for r in rows),mtime=0)
    doc=dict(opening=ROLE,script=sha(D/'prior_role29.py'),inputs=sha(SRC),details_sha256=digest(raw),
        checked=len(rows),events=len(events),groups=groups,draw_allowed=False,integrated=False,
        used_future_events=False,limits='January terminal record check only. The archive search cohort was chosen earlier. This check alone cannot establish body role or eligibility.')
    if write:save(LEDGER,raw);save(OUT,encoded(doc))
    assert LEDGER.read_bytes()==raw and OUT.read_bytes()==encoded(doc)
    print(groups,sha(OUT))
if __name__=='__main__':run(sys.argv[1:]==['--save'])
