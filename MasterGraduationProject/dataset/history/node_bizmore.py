"""Reuse the fixed business slice. Recheck membership before comparing independent aggregations."""
import re,hashlib
data={}
for key,v in arg['facts'].items():
    path=Path('bizsource420')/(key+'.parquet')
    assert digest(path)==v['sha256']
    c.execute(f"create view {key} as from '{path}'")
    data[key]=rows('from '+key)
assert digest(Path('daymatch420/cells.parquet'))==arg['grid']
assert digest(Path('partitions/events/2025-01.parquet'))==arg['january']
assert digest(Path('childguard444/combined.parquet'))==arg['revised']
c.execute("""create view cells as from 'daymatch420/cells.parquet';
 create temp table edit_size as select e.*,v.nbytes from edits e
 join 'partitions/events/2025-01.parquet' v on e.rev=v.rev and e.ts=v.ts and v.page_id=e.page_id
 where v.entity='revision' and v.parent is not distinct from e.parent""")
assert one('select count(*),count(distinct rev) from edit_size')==(len(data['edits']),)*2
for name in ('cells','edit_size'):data[name]=rows('from '+name)
assert len(data['cells'])==len(data['pages'])*14
drift=one("""with cohort as (select * from 'childguard444/combined.parquet' where page_id between 57290653 and 57354113)
 select countif(p.page_id is null),countif(v.page_id is null),
 countif(p.rev<>v.rev or p.title<>v.title or p.nbytes<>v.nbytes),countif(p.body<>v.body)
 from pages p full join cohort v using(page_id)""")
def encode(x):
    return hashlib.sha256(json.dumps(x,ensure_ascii=False,separators=(',',':')).encode()).hexdigest()
cases=[]
for params,prior in zip(arg['cases'],arg['prior_leaders'],strict=True):
    expected=reduce_facts(data,params)
    assert set(expected)==set(queries)
    outputs={}
    for tag,sql in queries.items():
        keys=set(re.findall(r'\$([a-z_]+)',sql))
        assert len(c.extract_statements(sql))==1
        got=c.execute(sql,{k:params[k] for k in keys}).fetchall()
        assert got==expected[tag],(tag,len(got),len(expected[tag]))
        outputs[tag]=dict(rows=len(got),sha256=encode(got))
    assert [row[0] for row in expected['leader_edits']]==prior
    changes=expected['byte_changes']
    daily=expected['daily_coverage']
    assert sum(v[2] for v in daily)==len(data['pages'])*(date.fromisoformat(params['stop'])-date.fromisoformat(params['start'])).days
    cases.append(dict(parameters=params,outputs=outputs,edited_missing=expected['edited_missing'],
        size_groups=expected['ref_per_size'],known_pairs=sum(v[1] for v in changes),missing_pairs=sum(v[2] for v in changes),
        additions=sum(v[3] or 0 for v in changes),net=sum(v[4] or 0 for v in changes),
        prefix=expected['link_prefix'][0],same_leaders=True))
obj=dict(cases=cases,sql={k:hashlib.sha256(s.encode()).hexdigest() for k,s in queries.items()},
         comparisons=len(queries)*len(cases),frame_delta=drift,draw_allowed=False,production=False)
out.mkdir()
dst=out/'edit_size.parquet'
c.execute(f"copy (from edit_size order by page_id,rev) to '{dst}' (format parquet,compression zstd)")
obj['sha256']=digest(dst)
publish(obj,'十二条新业务规则与独立行聚合核对，保留访问缺项及父版本覆盖，复查第444包页段变化',[dst])
