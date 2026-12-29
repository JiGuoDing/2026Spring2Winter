"""Explain holdout role disagreement with the first day's transitions. Diagnosis only."""
for f,k in [('reframe180/tests.parquet','tests'),('reframe180/combined.parquet','combined'),('adjust180/combined.parquet','old')]:
    assert digest(Path(f))==arg[k]
pin=Path('rosters/feb01/roster_verified.json')
assert digest(pin)==arg['feb'] and read(pin)['complete']
parts=[]
for name,h in read(pin)['parts'].items():
    p=pin.parent/name
    assert digest(p)==h
    parts.append(str(p))
events='partitions/events/2025-02.parquet'
manifest,=ROOT.glob('UPLOAD_SHA256_*_events_2025-02.txt')
assert digest(Path(events))+'  '+ROOT.name+'/'+events in manifest.read_text().splitlines()
c.execute(f"""create temp table base as select b.page_id,b.rev,b.nbytes,b.evidence,b.last_day,t.assessment,b.visits
    from 'adjust180/combined.parquet' b left join 'reframe180/tests.parquet' t using(page_id,rev)
    where b.page_id between 78844483 and 79079523;
 create temp table checkroles as select b.*,f.rev exported,f.nbytes new_size,
    case when f.page_id is null then 'missing' when f.ns<>0 then 'other_space'
     when f.is_redirect then 'redirect' when f.is_wikitext and f.nbytes>0 then 'text' else 'other' end future_role
    from base b left join read_parquet({parts!r}) f using(page_id);
 create temp table edits as from '{events}' semi join base using(page_id)
    where ts>='2025-02-01' and ts<'2025-02-02';
 create temp table trace as with recursive chain(page_id,rev,ts,depth) as (
    select a.page_id,z.rev,z.ts,1 from checkroles a join edits z on z.page_id=a.page_id and z.parent=a.rev
    and z.entity='revision' where a.rev<>a.exported
    union all select c.page_id,v.rev,v.ts,c.depth+1 from chain c join edits v
     on v.page_id=c.page_id and v.parent=c.rev and v.ts>=c.ts and v.entity='revision' where c.depth<500)
    select a.page_id,max(c.depth) hops from chain c join checkroles a on a.page_id=c.page_id and c.rev=a.exported
     group by 1;
 create temp table diagnosis as select a.*,t.hops,exists(select 1 from edits e where e.page_id=a.page_id
   and e.entity='page' and e.action='move') day_move from checkroles a left join trace t using(page_id)""")
assert one("select count(*),count(distinct page_id),count(assessment) from diagnosis")== (21578,21578,20807)
assert one("select count(*) from diagnosis where hops>=500")== (0,)
obj=dict(results=rows("""select assessment,future_role,count(*),countif(rev=exported),count(hops),countif(day_move)
 from diagnosis group by all order by 1,2"""),states=rows("""select assessment,evidence,count(*),sum(visits)
 from base group by all order by 1,2"""),used_for_selection=False,draw_allowed=False)
out.mkdir()
p=out/'comparison.parquet'
c.execute(f"copy diagnosis to '{p}' (format parquet,compression zstd)")
obj['sha256']=digest(p)
publish(obj,'核查两个新增范围内次日页面角色差异，后验名册和当日事件不写入总体',[p])
