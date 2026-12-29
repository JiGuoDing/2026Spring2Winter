"""Revisit the separate queue against both pre-opening rosters, events and completed opening projections."""
from reverse_opening29 import execute,pins,save,sha,D,R,P,json,gzip,encoded,digest,sys
from collections import Counter

OUT=R/'queue_map29.json'
TABLE=P/'tail3108/queue_map29.jsonl.gz'
QUERY=r"""
sys.path.insert(0,'runtime/python313')
import duckdb
for p,h in args.items():assert digest(root/p)==h,p
q=duckdb.connect(config={'threads':3,'memory_limit':'7GB','temp_directory':''}).execute
q('''create temp table h as select t.page_id,t.original_queue,t.recheck_exclusion,coalesce(t.in_fixed,false) in_fixed,
 u.identity_check,u.owner_check,u.assessment
 from 'exclusion3108/todo_safe.parquet' t left join 'queues3108/todo.parquet' u using(page_id);
 create temp table active as select page_id,title,rev from 'childguard3108/combined.parquet';
 create temp table x as
 select page_id,rev,ts,parent,nbytes,quality,digest,kind,ties,'regular' as source
 from 'population/xml3108_months18.parquet' semi join h using(page_id)
 union all
 select page_id,rev,ts,parent,nbytes,quality,digest,kind,ties,'tail' as source
 from 'tail_projection29/opening.parquet' semi join h using(page_id) where is_representative''')
assert q("select count(*),count(distinct page_id) from h").fetchone()==(3869,3869)
assert q("select count(*) from active join h using(page_id)").fetchone()==(0,)
for name,alias in [('dec01','d'),('jan23','j')]:
    base=root/'rosters'/name
    meta=json.loads((base/'roster_verified.json').read_bytes())
    assert meta['complete']
    files=[]
    for f,h in meta['parts'].items():
        assert digest(base/f)==h
        files.append(str(base/f))
    q("create temp table "+alias+" as from read_parquet(?) semi join h using(page_id)",[files])
q('''
create temp table e as select page_id,rev,parent,ts,entity,action,title,ns
 from read_parquet(['partitions/events/2024-12.parquet','partitions/events/2025-01.parquet'])
 where ts>='2024-12-01' and ts<'2025-02-01';
create temp table activity as select e.page_id,count(*) as observed_events,
 countif(ts>='2025-01-22') as bridge_events,countif(entity='page') as lifecycle_events
 from e semi join h using(page_id) group by e.page_id;
create temp table children as select j.page_id,count(*) as child_count,countif(e.page_id<>j.page_id) as other_children
 from j join e on e.parent=j.rev and e.entity='revision' group by j.page_id;
create temp table name_seen as select j.page_id,count(*) as other_claims
 from j join e on j.title=e.title and e.ns=0 and e.page_id is distinct from j.page_id group by j.page_id;
create temp table findings as
 select h.*,d.rev as dec_rev,j.rev as jan_rev,j.ns as jan_ns,j.title as jan_title,
  j.is_redirect as jan_redirect,j.nbytes as jan_bytes,
  coalesce(j.ns=0 and not j.is_redirect and j.is_wikitext and j.nbytes>0,false) as jan_ordinary,
  coalesce(d.ns=0 and not d.is_redirect and d.is_wikitext and d.nbytes>0,false) as dec_ordinary,
  coalesce((d.rev,d.title,d.nbytes)=(j.rev,j.title,j.nbytes) and d.rev is not null,false) as stable,
  x.rev as opening_rev,x.quality,x.kind,x.ties,x.source,
  coalesce(x.rev=j.rev and x.nbytes=j.nbytes,false) as exact_jan,
  coalesce(x.quality='ok' and x.kind='no_directive' and x.digest is not null and x.ties=1,false) as readable,
  coalesce(a.observed_events,0) as observed_events,coalesce(a.bridge_events,0) as bridge_events,
  coalesce(a.lifecycle_events,0) as lifecycle_events,coalesce(c.child_count,0) as children,
  coalesce(c.other_children,0) as other_children,coalesce(n.other_claims,0) as other_claims,
  exists(select 1 from active v where v.rev=j.rev) as revision_collision,
  exists(select 1 from active v where v.title=j.title) as title_collision
 from h left join d using(page_id) left join j using(page_id) left join x using(page_id)
 left join activity a using(page_id) left join children c using(page_id) left join name_seen n using(page_id)
''')
rows=q('select * from findings order by page_id')
cols=[v[0] for v in rows.description]
print(json.dumps(dict(cols=cols,rows=rows.fetchall()),default=str))
"""

def classify(x):
    if x['jan_rev'] is None:return 'missing_january_roster'
    if not x['jan_ordinary']:return 'january_not_regular'
    if x['revision_collision'] or x['title_collision']:return 'candidate_collision'
    if x['children'] or x['other_claims'] or x['lifecycle_events'] or x['bridge_events']:return 'requires_event_replay'
    if not (x['stable'] and x['dec_ordinary']):return 'different_or_absent_december'
    if x['ties'] and x['ties']>1:return 'tied'
    if x['opening_rev'] is None:return 'stable_rosters_no_opening'
    if not x['exact_jan']:return 'stable_rosters_different_opening'
    if not x['readable']:return 'stable_rosters_check_text'
    return 'stable_and_matching_needs_prior_review'

def run(check):
    assert __debug__
    files=pins()
    files={p:h for p,h in files.items() if not p.startswith(('tail_frame','jan_','childguard3108/held'))}
    files.update({'queues3108/todo.parquet':'fc75fd6dabc79427930e538455822d63cf14643a379c7d3be5fe9899a8c027e9',
        'exclusion3108/todo_safe.parquet':'42c9220a87699df8d4f85a12722ff9ca3de163d07fa5a2375de42967d08e44d8',
        'rosters/dec01/roster_verified.json':'b28330f8b668317f6799117708e043a97c215432ea0f90cf84b93eeb2c0c7b5f',
        'rosters/jan23/roster_verified.json':'26468c6be4695f5ca06e946d476e372b704309b36a5e2e874f07df75f32a2c95',
        'partitions/events/2024-12.parquet':'88ceb428f7025e2111a85e5554d249c59d32b9892e91e24bcaa6840b90bc8761',
        'partitions/events/2025-01.parquet':'60222498cdd78d41425d27ae40522770a76f8f162d1a70cb2c181fa0185650b6'})
    d=execute('gpu04',QUERY,files)
    items=[dict(zip(d['cols'],r,strict=True)) for r in d['rows']]
    assert len(items)==len({r['page_id'] for r in items})==3869
    for r in items:r['next_check']=classify(r)
    counts=Counter(r['next_check'] for r in items)
    fixed=Counter(r['next_check'] for r in items if r['in_fixed'])
    assert sum(fixed.values())==1794
    raw=gzip.compress(b''.join(encoded(r) for r in items),mtime=0)
    info=dict(sources=files,code=sha(D/'queue_map29.py'),targets=len(items),categories=counts,fixed=fixed,
            opening_coverage=Counter(r['source'] or 'no_opening' for r in items),data_sha256=digest(raw),
            used_after_opening_roster=False,integrated=False,draw_allowed=False,
            limits='Triage only. Does not remove prior disputes, prove survival or update sampling probabilities.')
    if check:assert OUT.read_bytes()==encoded(info) and TABLE.read_bytes()==raw
    else:save(TABLE,raw);save(OUT,encoded(info))
    print(counts,fixed,info['opening_coverage'],sha(OUT))

if __name__=='__main__':run(sys.argv[1:]==['--check'])
