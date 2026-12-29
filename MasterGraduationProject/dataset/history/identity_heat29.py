"""Sensitivity of 75-cell quotas to the pre-opening identity review. Never draw a page."""
from identity_bracket29 import source,PINS,HOME,execute
from base import R,D,sha
from archive_frame29 import bundle
from sample_design import bucket,quotas
from jan_ranges import save,read,encoded,digest
from datetime import datetime
from collections import Counter
import sys,json,gzip
OUT=R/'identity_heat29.json'
DETAIL=HOME/'identity_heat29.jsonl.gz'
EXTRACT=HOME/'identity_heat29_source.json.gz'
FILES={'scopeWindow60/scores.parquet':'bc7307c46571872cc068df2f7b3da31df0dc0ab910ad30e1c9e4aaf071f38180',
    'childguard3108/combined.parquet':'daa7861586e17b46a90f50c6f0235fba9074c160fb683d0325dbb5d31dcf48fe'}
QUERY=r"""
sys.path[:0]=['runtime/python313']
import duckdb
for name,h in args['files'].items():assert digest(root/name)==h
q=duckdb.connect(config={'threads':1,'memory_limit':'2GB','temp_directory':''}).execute
q('create temp table a as select unnest(?)::bigint page_id,unnest(?)::varchar title,unnest(?)::bigint rev,unnest(?)::bigint nbytes',
 [list(v) for v in zip(*args['items'])])
q("create view b as select page_id,title,rev from 'childguard3108/combined.parquet'")
q('''create temp table collisions as select a.page_id,'id' as reason from a semi join b using(page_id)
  union all select a.page_id,'title' from a semi join b using(title)
  union all select a.page_id,'revision' from a semi join b using(rev)''')
cur=q('''select a.page_id,s.page_id is not null and s.nbytes=a.nbytes and s.rev=a.rev and s.title=a.title
  and s.last_day is not distinct from p.last_day as same_basis,
  p.finding,cast(p.last_day as varchar) as last_day,p.visits,p.same_title,p.absent_id,p.other_id,p.active_days,
  p.observed_days,p.evidence,p.heat_band,
  coalesce((select string_agg(reason,',' order by reason) from collisions c where c.page_id=a.page_id),'') as conflicts
  from a left join 'scope72/candidates.parquet' s using(page_id)
  left join 'scopeWindow60/scores.parquet' p using(page_id) order by a.page_id''')
cols=[x[0] for x in cur.description]
print(json.dumps([dict(zip(cols,r)) for r in cur.fetchall()]))
"""
def evaluate(x,r,body,spec):
    assert x['page_id']==r['page_id']==body['page_id']
    assert (x['jan_rev'],x['jan_bytes'])==(body['rev'],body['nbytes']) and body['verified'] and body['kind']=='no_directive'
    if r['conflicts']:return 'conflict',None
    if x['identity_check'] or x['in_fixed']:return 'earlier_hold',None
    if r['same_basis'] is not True or r['finding'] is None:return 'needs_traffic_review',None
    valid=r['last_day'] is None and r['finding']=='consistent' and r['other_id']==0
    assert (r['heat_band'] is not None)==valid
    if valid:assert r['observed_days']==60
    k=bucket(datetime.fromisoformat(body['ts']),body['nbytes'],r['visits'] if valid else None,spec)
    assert k[2]==(r['heat_band'] if valid else -1)
    return 'conditional_only',k
def run(write):
    assert __debug__
    for name in ('identity_matrix29','queue_map29','queue_jan_read29','anchor_restore29'):
        assert sha(R/(name+'.json'))==PINS[name]
    matrix=source('identity_matrix29','identity_matrix29.jsonl.gz')
    queue=source('queue_map29','queue_map29.jsonl.gz','data_sha256')
    bodies=source('queue_jan_read29','queue_jan29/checked.jsonl.gz')|source('anchor_restore29','anchor_restore29/checks.jsonl.gz')
    # The later page table never supplies or filters an item.
    selected=[queue[k] for k in sorted(bodies) if matrix[k]['classification'] in
        ('aligned_identity_annual_body_missing','monthly_payload_incomplete','annual_body_unavailable')]
    assert len(selected)==1625
    items=[]
    for x in selected:
        assert x['jan_rev']==x['opening_rev'] and x['ties']==1 and x['dec_ordinary'] and x['jan_ordinary']
        assert all(not x[k] for k in ('bridge_events','children','lifecycle_events','other_children','other_claims','title_collision','revision_collision'))
        items.append([x[k] for k in ('page_id','jan_title','jan_rev','jan_bytes')])
    assert all(len(set(col))==1625 for col in list(zip(*items))[:3])
    daily=read(R/'scopeWindow60.json')['report'];files=dict(FILES)
    assert daily['complete_calendar'] and len(daily['days'])==60 and daily['sha256']==files['scopeWindow60/scores.parquet']
    files['scope72/candidates.parquet']=daily['inputs']['scope']
    assert sha(R/'sampling_design.json')=='cff351fce5dd8418b50b6475f3443fddf5dc3cb7779035178844b9bd05b847b6'
    spec=read(R/'sampling_design.json')
    args=dict(files=files,items=items)
    cfg=dict(arguments=digest(encoded(args)),query=digest(QUERY.encode()))
    if not EXTRACT.exists():
        assert write
        save(EXTRACT,gzip.compress(encoded(dict(config=cfg,rows=execute('gpu04',QUERY,args))),mtime=0))
    src=json.loads(gzip.decompress(EXTRACT.read_bytes()));assert src['config']==cfg
    rows=[];added=Counter()
    for x,r in zip(selected,src['rows'],strict=True):
        k=x['page_id']
        status,cell=evaluate(x,r,bodies[k],spec)
        if cell:added[cell]+=1
        rows.append(dict(page_id=k,rev=x['jan_rev'],assessment=status,conditional_cell=cell))
    ref=R/'opening_late29_005.json'
    assert sha(ref)=='cd29fd55a5fd07164a4aabb46dd39f40d2cdc21e44e19ca05c1e71d956117107'
    previous=read(ref)['strata']
    counts={tuple(r['key']):r['population'] for r in previous}
    prior={tuple(r['key']):r['quota'] for r in previous}
    assert quotas(counts,1000000)==prior
    for k,v in added.items():counts[k]=counts.get(k,0)+v
    new=quotas(counts,1000000)
    delta={k:new[k]-prior.get(k,0) for k in counts}
    data=gzip.compress(b''.join(map(encoded,rows)),mtime=0)
    doc=dict(total=len(rows),assessment=Counter(r['assessment'] for r in rows),conditional_additions=sum(added.values()),
        conditional_unassigned_heat=sum(v for k,v in added.items() if k[2]==-1),reference=sha(ref),source=sha(EXTRACT),
        evidence=Counter(x['evidence'] or 'no_previous_score' for x in src['rows']),conflicts=sum(bool(x['conflicts']) for x in src['rows']),
        conditional_population=sum(counts.values()),seats_moved=sum(v for v in delta.values() if v>0),
        cells_changed=sum(v!=0 for v in delta.values()),conditional_quota=sum(new.values()),
        cells=[dict(key=list(k),additional=added[k],delta=delta[k],preview=new[k]) for k in sorted(new)],
        details_sha256=digest(data),script=sha(D/'identity_heat29.py'),integrated=False,draw_allowed=False,
        membership_changed=False,sample_drawn=False,used_later_for_selection=False,
        limits='Hypothetical only. Same archived 60-day scores if prior basis matches. Incomplete history and all existing holds remain.')
    if write:save(DETAIL,data);save(OUT,encoded(doc))
    assert OUT.read_bytes()==encoded(doc) and DETAIL.read_bytes()==data
    print({k:v for k,v in doc.items() if k not in ('cells',)},flush=True)
    pack=[OUT,EXTRACT,DETAIL,D/'identity_heat29.py',D/'test_identity_heat29.py']
    print(bundle('identity_heat29',{p.name:p for p in pack},write,R/'identity_heat29_storage.json'))
if __name__=='__main__':run(sys.argv[1:]==['--publish'])
