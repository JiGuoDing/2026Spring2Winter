"""Replay the 625 event-affected outside IDs on December/January evidence. No membership updates."""
from queue_jan_read29 import PIN,MAP,HOME
from reverse_opening29 import execute,save,sha,D,R,P,json,gzip,encoded,digest,sys
from collections import Counter,defaultdict
from jan_ranges import read
OUT=R/'queue_bridge29.json'
FILE=HOME/'queue_bridge29.jsonl.gz'
ORIGIN=HOME/'queue_bridge29_sources.json.gz'
SQL=r"""
sys.path.insert(0,'runtime/python313')
import duckdb
for path,h in args['files'].items():assert digest(root/path)==h,path
q=duckdb.connect(config={'threads':2,'memory_limit':'6GB','temp_directory':''}).execute
q('create temp table s as select unnest(?)::bigint page_id,unnest(?)::bigint as jan_rev,unnest(?)::varchar as jan_title',args['keys'])
q('''create temp table e as
 select page_id,entity,action,ts,ns,title,rev,parent,nbytes,content_hash as digest,source_month,source_row
 from read_parquet(['partitions/events/2024-12.parquet','partitions/events/2025-01.parquet'])
 where ts>='2024-12-01' and ts<'2025-02-01';
 create temp table own as select e.* from e semi join s using(page_id);
 create temp table refs as select jan_rev as rev from s union select rev from own where entity='revision';
 create temp table prior as
 select page_id,rev,ts,parent,nbytes,digest,kind,quality,ties from 'population/xml3108_months18.parquet' semi join s using(page_id)
 union all select page_id,rev,ts,parent,nbytes,digest,kind,quality,ties from 'tail_projection29/opening.parquet' semi join s using(page_id) where is_representative''')
assert q('select count(*) from s join "childguard3108/combined.parquet" using(page_id)').fetchone()==(0,)
assert q('select count(*),count(distinct page_id),count(distinct jan_rev) from s').fetchone()==(625,625,625)
def fetch(sql):
    c=q(sql);return dict(fields=[a[0] for a in c.description],rows=c.fetchall())
events=fetch('''select * from e where page_id in (select page_id from s) or
    (ns=0 and title in (select jan_title from s)) or
    (entity='revision' and (parent in (select rev from refs) or rev in (select rev from refs)))
    order by ts,source_month,source_row''')
prior=fetch('select * from prior order by page_id')
print(json.dumps(dict(events=events,prior=prior),default=str))
"""

def chain(p,own,foreign,other):
    first=p['jan_rev']
    if foreign:return 'foreign_revision_or_child',[]
    if other:return 'competing_title',[]
    if any(e['entity']!='revision' or e['action']!='create' for e in own):return 'lifecycle_or_action',[]
    if any(e['ns']!=0 or e['title']!=p['jan_title'] for e in own):return 'title_or_namespace',[]
    if len(own)!=len({e['rev'] for e in own}):return 'duplicate_revision',[]
    edges=defaultdict(list)
    for e in own:edges[e['parent']].append(e)
    current=first;seen={first};path=[]
    while edges[current]:
        if len(edges[current])!=1:return 'branching',path
        e=edges[current][0]
        if e['rev'] in seen:return 'cycle',path
        if e['ts']<'2025-01-22' or e['ts']>='2025-02-01' or (path and e['ts']<path[-1]['ts']):
            return 'time_conflict',path
        seen.add(e['rev']);path.append(e);current=e['rev']
    # Ignore rows before the possible Jan 23 snapshot only when the Jan head
    # itself is observed and every such row is its ancestor in this window.
    older={e['rev']:e for e in own if e['rev'] not in seen-{first}}
    back=first;stamp=path[0]['ts'] if path else '2025-02-01'
    while back in older:
        e=older.pop(back)
        if e['ts']>stamp or e['ts']>'2025-01-23 13:51:21':return 'time_conflict',path
        stamp=e['ts'];back=e['parent']
        if back in seen:return 'cycle',path
        seen.add(back)
    if older:return 'unconnected',path
    if not path:return 'no_observed_successor',path
    return 'unique_chain',path

def match(head,xml):
    if xml is None:return 'no_xml'
    if xml['ties']!=1:return 'xml_time_tie'
    if head['rev']!=xml['rev']:return 'other_revision'
    if xml['quality']!='ok' or not xml['digest']:return 'no_xml_body'
    if not head['digest'] or not head['nbytes']:return 'event_incomplete'
    if any(head[k]!=xml[k] for k in ('ts','parent','nbytes','digest','page_id')):return 'metadata_differs'
    if xml['kind']!='no_directive':return 'directive_'+str(xml['kind'])
    return 'matching_ordinary_head'

def load(p,check):
    pins=read(MAP)['sources']
    files={k:v for k,v in pins.items() if k.startswith(('childguard3108/combined.','partitions/events/','population/','tail_projection29/'))}
    assert len(files)==5
    args=dict(keys=[list(a) for a in zip(*[(r['page_id'],r['jan_rev'],r['jan_title']) for r in p.values()])],files=files)
    if not check:
        d=execute('gpu04',SQL,args)
        save(ORIGIN,gzip.compress(encoded(dict(doc=d,queue=PIN,files=files,query=digest(SQL.encode()))),mtime=0))
    obj=json.loads(gzip.decompress(ORIGIN.read_bytes()))
    assert obj['files']==files and obj['queue']==PIN and obj['query']==digest(SQL.encode())
    def unpack(name):
        v=obj['doc'][name]
        return [dict(zip(v['fields'],r,strict=True)) for r in v['rows']]
    return unpack('events'),unpack('prior')

def run(check):
    assert __debug__ and sha(MAP)==PIN and sha(HOME/'queue_map29.jsonl.gz')==read(MAP)['data_sha256']
    with gzip.open(HOME/'queue_map29.jsonl.gz','rb') as src:
        p={r['page_id']:r for r in map(json.loads,src) if r['next_check']=='requires_event_replay'}
    assert len(p)==625
    events,prior=load(p,check)
    xml={r['page_id']:r for r in prior}
    assert len(xml)==len(prior) and set(xml)<=p.keys()
    own=defaultdict(list);names=defaultdict(list);references=defaultdict(list)
    for e in events:
        assert '2024-12-01'<=e['ts']<'2025-02-01'
        own[e['page_id']].append(e)
        if e['ns']==0:names[e['title']].append(e)
        if e['entity']=='revision':
            for ref in {e['rev'],e['parent']}:references[ref].append(e)
    out=[]
    for pid,t in sorted(p.items()):
        same=own[pid];others=[e for e in names[t['jan_title']] if e['page_id']!=pid]
        ids={t['jan_rev']}|{e['rev'] for e in same if e['entity']=='revision'}
        foreign={ (e['source_month'],e['source_row']) for v in ids for e in references[v] if e['page_id']!=pid}
        assert len(same)==t['observed_events'] and len(others)==t['other_claims']
        assert (xml[pid]['rev'] if pid in xml else None)==t['opening_rev']
        reason,route=chain(t,same,foreign,others)
        result=match(route[-1],xml.get(pid)) if reason=='unique_chain' else 'held'
        out.append(dict(page_id=pid,jan_rev=t['jan_rev'],jan_title=t['jan_title'],result=result,reason=reason,
            path=[e['rev'] for e in route],other_claims=len(others),foreign=sorted(foreign),in_fixed=t['in_fixed'],
            opening_rev=t['opening_rev'],assessment=t['assessment'],identity_check=t['identity_check']))
    raw=gzip.compress(b''.join(encoded(r) for r in out),mtime=0)
    info=dict(script=sha(D/'queue_bridge29.py'),queue=PIN,source_sha256=sha(ORIGIN),details_sha256=digest(raw),
        distinct_pages=len(out),observed_on_ids=sum(len(own[k]) for k in p),classification=Counter(r['reason'] for r in out),
        unique_chains=Counter(r['result'] for r in out if r['reason']=='unique_chain'),
        matching_fixed=sum(r['in_fixed'] and r['result']=='matching_ordinary_head' for r in out),
        draw_allowed=False,integrated=False,outside_candidates=True,post_used=False,
        limitations='Only Dec/Jan events on the known ID, January title and linked revisions. A coherent observed chain does not cancel prior exclusions or guarantee complete history.')
    if not check:save(FILE,raw);save(OUT,encoded(info))
    assert FILE.read_bytes()==raw and OUT.read_bytes()==encoded(info)
    print(info['classification'],info['unique_chains'],sha(OUT))

if __name__=='__main__':run(sys.argv[1:]==['--check'])
