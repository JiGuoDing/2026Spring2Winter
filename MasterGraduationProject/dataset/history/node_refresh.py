"""Reconcile cumulative opening XML against the fixed 108-volume baseline and its 60-day scores."""
assert n>108
for f,k in [('aligned108/provisional.parquet','aligned'),('aligned108/review.parquet','review'),
    ('guard108/decisions.parquet','guard'),('ownership108/review_needed.parquet','flags'),
    ('population/xml108_months18.parquet','xml'),(f'population/xml{n}_months18.parquet','current'),
    ('heldIdentity72/held.parquet','held'),('population/jan22_31.parquet','events')]:
    assert digest(Path(f))==arg[k]
assert digest(Path('dispute_inputs/actions.parquet'))==read('heldIdentity72/audit.json')['inputs']['actions']
c.execute(f"""create view s as from 'aligned108/provisional.parquet';
 create view prev as from 'population/xml108_months18.parquet';
 create view cur as from 'population/xml{n}_months18.parquet';
 create view flags as from 'ownership108/review_needed.parquet';
 create temp table x as from cur anti join prev using(page_id)""")
fields='page_id,rev,ts,parent,nbytes,quality,digest,kind,ties'
assert one(f"select count(*) from (select {fields} from prev except all select {fields} from cur)")== (0,)
assert one("select count(*)-count(distinct page_id),count(*)filter(ts is null or ts>='2025-02-01') from cur")== (0,0)
c.execute("""create temp table hit as select x.page_id,s.cohort,s.body prior_body,s.rev,x.ts,x.kind,x.quality,
  case when x.ties<>1 then 'tied'
       when x.rev is distinct from s.rev or x.nbytes is distinct from s.nbytes then 'mismatch'
       when x.quality<>'ok' or x.digest is null then 'missing_or_bad'
       when x.ts>='2025-01-22' and (e.ts is distinct from x.ts or coalesce(e.parent,0)<>x.parent
        or e.nbytes is distinct from x.nbytes or e.content_hash is distinct from x.digest) then 'event_mismatch'
       when s.cohort='guard' and (g.content_hash is distinct from x.digest or g.ts is distinct from x.ts
        or coalesce(g.parent,0)<>x.parent or g.rev is distinct from x.rev) then 'guard_mismatch'
       when s.cohort='reviewed' and (h.proposed_hash is distinct from x.digest or h.proposed_ts is distinct from x.ts
        or h.proposed_parent is distinct from x.parent) then 'review_mismatch'
       when s.cohort='restored' and (a.content_hash is distinct from x.digest or a.ts is distinct from x.ts
        or coalesce(a.parent,0)<>x.parent) then 'review_mismatch'
       when x.kind in ('direct','qualified') then 'redirect'
       when x.kind='no_directive' then 'text_checked' else 'uncertain' end assessment
  from x join s using(page_id)
    left join 'population/jan22_31.parquet' e on e.page_id=x.page_id and e.rev=x.rev and e.entity='revision'
    left join 'guard108/decisions.parquet' g on g.page_id=x.page_id
    left join 'heldIdentity72/held.parquet' h on h.page_id=x.page_id
    left join 'dispute_inputs/actions.parquet' a on a.page_id=x.page_id and a.rev=x.rev and a.entity='revision';
 create temp table revised as select s.* replace(coalesce(h.assessment,s.body) as body),
    f.page_id is not null owner_flag from s left join hit h using(page_id) left join flags f using(page_id)
    where h.page_id is null or h.assessment='text_checked';
 create temp table review as select t.page_id,t.finding prior_state,
    case when t.finding='not_covered' and h.assessment='redirect' then 'outside'
     when t.finding='not_covered' and h.assessment='text_checked' then 'text_checked'
     when h.assessment is not null and t.finding='not_covered' then 'unresolved' else t.finding end finding
    from 'aligned108/review.parquet' t left join hit h using(page_id)""")
size,unique,old=one("select count(*),count(distinct page_id),count(*) filter(prior_body<>'not_covered') from hit")
assert size==unique and old==0
cats=counts('select assessment,count(*) from hit group by 1')
removed=size-cats.get('text_checked',0)
total=6970850-removed
assert one("select count(*),count(distinct page_id),count(distinct rev),count(distinct title) from revised")== (total,)*4
assert one("select count(*),count(distinct page_id) from review")== (4994,4994)
assert one("""select count(*) from review r left join revised a using(page_id) where
 (r.finding in ('text_checked','not_covered') and r.finding is distinct from a.body) or
 (r.finding in ('outside','unresolved') and a.page_id is not null)""")== (0,)
traffic=one("select sum(visits),sum(same_title) from revised")
loss=one("select sum(visits),sum(same_title) from s anti join revised using(page_id)")
assert [a+b for a,b in zip(traffic,loss)]==read('aligned108/audit.json')['traffic']
obj=dict(archive_first=109,archive_last=n,days=60,opening_added=one('select count(*) from x')[0],
    hits=size,categories=cats,removed=removed,rows=total,traffic=traffic,removed_visits=loss,
    review=counts('select finding,count(*) from review group by 1'),
    bodies=counts('select body,count(*) from revised group by 1'),
    unresolved_covered=one("select count(*) from review join cur using(page_id) where finding='unresolved'")[0],
    flags=one("select count(*),count(*)filter(body='text_checked') from revised where owner_flag"),
    quality=counts("select evidence,count(*) from revised group by 1"),
    draw_allowed=False,full_history=False)
out.mkdir()
paths=[]
for table,k in [('revised','sha256'),('hit','checks'),('review','review_hash')]:
    dest=out/(table+'.parquet')
    c.execute(f"copy {table} to '{dest}' (format parquet,compression zstd)")
    obj[k]=digest(dest)
    paths.append(dest)
publish(obj,'对照 108 包固定基线增量核验期初正文，按页号保留 60 天热度与争议清单，未抽样',paths)
