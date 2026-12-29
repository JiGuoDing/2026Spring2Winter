"""Assemble the revised 72-archive diagnostic frame. No quota or random draw."""
for key,f in {'ledger':'openingDisputes68/ledger.parquet','held':'heldIdentity72/held.parquet',
 'body':'population/xml72_months18.parquet','matched':'bodyMatch72/matched.parquet',
 'actions':'dispute_inputs/actions.parquet','events':'population/jan22_31.parquet'}.items():
    assert digest(Path(f))==arg[key]
assert read('bodyMatch72/results.json')['xml_source']==arg['body']
assert read('heldIdentity72/audit.json')['inputs']['ledger']==arg['ledger']
c.execute("""create view h as from 'heldIdentity72/held.parquet';
create view l as from 'openingDisputes68/ledger.parquet';
create view x as from 'population/xml72_months18.parquet';
create view a as from 'dispute_inputs/actions.parquet';
create view m as from 'bodyMatch72/matched.parquet';
create view e as from 'population/jan22_31.parquet';
create view prev as from 'revisedHeat07/heat.parquet';
create temp table elder as select l.page_id,l.title,l.rev,l.nbytes,l.code route,
   case when x.page_id is null then 'not_covered'
        when x.ties<>1 or x.ts is distinct from a.ts or x.rev is distinct from l.rev
          or x.parent is distinct from coalesce(a.parent,0) or x.digest is distinct from a.content_hash
          or x.nbytes is distinct from l.nbytes or x.quality<>'ok' then 'conflict'
        when x.kind='no_directive' then 'text_checked'
        when x.kind in ('qualified','direct') then 'redirect' else 'uncertain' end as status
   from l left join x using(page_id) left join a on l.page_id=a.page_id and l.rev=a.rev
   where l.decision='check';
create temp table combined as
  select r.page_id,r.title,r.rev,r.nbytes,'original' cohort,r.outcome route,coalesce(m.assessment,'not_covered') body
   from r left join m using(page_id) where r.outcome in ('stable_main','replayed_main')
  union all select page_id,title,rev,nbytes,'restored',route,status from elder
  union all select page_id,proposed_title,proposed_rev,proposed_size,'reviewed',route,
     if(body='text_match','text_checked',body) from h where decision='check';
create temp table checks as select * from combined where body in ('text_checked','not_covered');
create temp table movement as select page_id,max(ts::date) last_day from (
 select t.page_id,e.ts from read_parquet(['partitions/events/2024-12.parquet','partitions/events/2025-01.parquet']) e
    join checks t using(page_id) where e.ts>='2024-12-02' and e.ts<'2025-02-01' and
   (e.entity='page' or e.ns is distinct from 0 or e.title is distinct from t.title or e.created>e.ts)
 union all
 select t.page_id,e.ts from read_parquet(['partitions/events/2024-12.parquet','partitions/events/2025-01.parquet']) e
    join checks t using(title) where e.ts>='2024-12-02' and e.ts<'2025-02-01' and e.ns=0
        and e.page_id is distinct from t.page_id) group by 1;
create temp table updated as select s.*,m.last_day from checks s left join movement m using(page_id)""")
assert one("select count(*) from elder")== (39071,)
assert one("select count(*) from (from (select page_id from l where decision='hold') full join h using(page_id) where h.prior_code is null)")== (0,)
num=one("select count(*) from updated")[0]
assert one("""select count(distinct page_id),count(distinct title),count(distinct rev),count(*) filter(rev<=0 or nbytes<=0 or title='')
    from updated""")== (num,num,num,0)
assert one("select count(*) from updated u join prev p using(page_id) where u.cohort='reviewed' or p.last_day is distinct from u.last_day")== (0,)
assert one("select count(*) from updated where cohort='reviewed' and route='candidate_paired_birth' and last_day is null")== (0,)
assert one("select count(*) from prev")== (6969757,)
# No reuse of the previous traffic numerator for newly admitted pages.
added=one('select count(*) from updated anti join prev using(page_id)')[0]
removed=one('select count(*) from prev anti join updated using(page_id)')[0]
assert num==6969757+added-removed
assert added==one("select count(*) from h where decision='check'")[0]
obj=dict(rows=num,new_pages=added,withheld_from_previous=removed,
    by_source=rows('select cohort,body,count(*) from combined group by 1,2 order by 1,2'),
    body_matched=one("select count(*) from updated where body='text_checked'")[0],
    pending_bodies=one("select count(*) from updated where body='not_covered'")[0],
    partial=one('select count(last_day) from updated')[0],
    by_source_and_coverage=rows("select cohort,last_day is not null,count(*) from updated group by 1,2 order by 1,2"),
    date_interruption_only=True,full_history_confirmed=False,draw_allowed=False)
out.mkdir()
dest=out/'candidates.parquet'
c.execute(f"copy updated to '{dest}' (format parquet,compression zstd)")
obj['sha256']=digest(dest)
publish(obj,'按 72 包正文刷新期初候选和身份中断日期，逐项核对旧候选增减，未分配名额',[dest])
