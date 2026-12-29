"""Keep the body adjudication independent of the running daily denominators."""
assert n in (84,108)
for f,k in [('scope72/candidates.parquet','scope'), ('heldIdentity72/held.parquet','held'),
            (f'extension{n}/matches.parquet','extension')]:
    assert digest(Path(f))==arg[k]
tie=read('tied76/audit.json')
assert tie['resolved']==arg['resolved'] and tie['inputs']['held']==arg['held']
c.execute("create temp table linked(page_id bigint,prior varchar,parent bigint,terminal bigint)")
c.executemany("insert into linked values (?,?,?,?)",tie['resolved'])
c.execute(f"""create view h as from 'heldIdentity72/held.parquet';
create view s as from 'scope72/candidates.parquet';
create view x as from 'extension{n}/matches.parquet';
create temp table new_evidence as
  select x.page_id,x.cohort,x.rev,case when l.page_id is not null then 'text_checked'
        when x.quality='missing' then 'missing_body' else x.assessment end assessment,false new_claim
  from x left join linked l using(page_id)
  union all
  select h.page_id,'reviewed',h.proposed_rev,'text_checked',true from h join linked l using(page_id)
  where h.decision='hold';
create temp table review as select h.page_id,h.route,h.decision,h.proposed_rev,h.proposed_title,
     case when h.decision='out' then 'outside'
          when e.assessment='text_checked' or (h.decision='check' and h.body='text_match') then 'text_checked'
          when e.assessment='redirect' then 'outside'
          when e.page_id is null and h.decision='check' then 'not_covered'
          else 'unresolved' end finding
     from h left join new_evidence e using(page_id)""")
assert one("""select count(*) from linked l join h using(page_id) left join x using(page_id)
    where h.proposed_rev=l.terminal and h.decision=l.prior and not h.rival_claim and
    ((h.decision='hold' and x.page_id is null) or (h.decision='check' and x.assessment='tied' and x.rev=l.terminal))""")== (3,)
assert one("select count(*),count(distinct page_id) from review")==(4994,4994)
assert one("""select count(*) from new_evidence e left join s using(page_id) where
    (e.new_claim and s.page_id is not null) or (not e.new_claim and
    (s.body is distinct from 'not_covered' or s.rev is distinct from e.rev))""")== (0,)
for key,field in [('title','proposed_title'),('rev','proposed_rev')]:
    assert one(f"""select count(*) from h join new_evidence e using(page_id)
       join s on h.{field}=s.{key} where e.new_claim""")== (0,)
a=counts("select finding,count(*) from review group by 1")
b=counts("select assessment,count(*) from new_evidence where not new_claim group by 1")
original=one("select count(*) from s where body='text_checked'")[0]
extra=one('select count(*) from new_evidence where new_claim')[0]
assert original==138098 and extra==2 and sum(a.values())==4994
assert one("select count(*) from review where finding='text_checked' and proposed_rev is null")== (0,)
obj=dict(archives=n,review=a,extension_within_fixed_list=b,review_candidates=a['text_checked']+a['not_covered'],
    checked_in_fixed_list=original+b['text_checked'],checked_beyond_fixed_list=extra,
    total_checked_text=original+b['text_checked']+extra,needs_daily_recount=True,
    changed_daily_denominator=False,complete_history=False,draw_allowed=False)
out.mkdir()
p=out/'review.parquet'
d=out/'delta.parquet'
for table,target in [('review',p),('new_evidence',d)]:
    c.execute(f"copy (from {table} order by page_id) to '{target}' (format parquet,compression zstd)")
obj.update(sha256=digest(p),delta=digest(d))
publish(obj,'合并同秒修订核验结果和新增正文分卷，保留独立的日计数基准和需重算的页号',[p,d])
