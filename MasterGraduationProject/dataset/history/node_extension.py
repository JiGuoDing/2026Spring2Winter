"""Audit a new, non-overlapping range of body archives without selecting or replacing any pages."""
for path,k in [('scope72/candidates.parquet','scope'),('population/xml72_months18.parquet','body'),
    ('heldIdentity72/held.parquet','held'),('population/jan22_31.parquet','events')]:
    assert digest(Path(path))==arg[k]
c.execute("""create temp table evidence(page_id bigint,rev bigint,ts timestamp,parent bigint,
   nbytes bigint,quality varchar,digest varchar,kind varchar)""")
expected=0
for f,(h,count,lo,hi,original) in arg['source'].items():
    assert digest(Path(f))==h
    c.execute(f"""copy evidence from '{f}' (format csv,header false,compression gzip,delim '\t',quote '',escape '')""")
    assert one(f'select count(*) from evidence where page_id between {lo} and {hi}')[0]==count
    expected+=count
assert one("select count(*),count(distinct rev),count(*) filter(ts is null or ts>='2025-02-01') from evidence")==(expected,expected,0)
assert one("select count(*) from evidence semi join 'population/xml72_months18.parquet' using(page_id)")== (0,)
c.execute("""create temp table x as select *,count(*) over(partition by page_id) as revision_count from evidence
  qualify row_number() over(partition by page_id order by rev)=1;
create temp table new_checks as select s.page_id,s.cohort,s.body previous,s.rev,x.ts,x.kind,x.quality,
  case when x.revision_count<>1 then 'tied'
       when x.rev is distinct from s.rev or x.nbytes is distinct from s.nbytes then 'mismatch'
       when x.quality<>'ok' or x.digest is null then 'missing_or_bad'
       when x.ts>='2025-01-22' and (e.ts is distinct from x.ts or coalesce(e.parent,0)<>x.parent
        or e.nbytes is distinct from x.nbytes or e.content_hash is distinct from x.digest) then 'event_mismatch'
       when s.cohort='reviewed' and (h.proposed_hash is distinct from x.digest or h.proposed_ts is distinct from x.ts
        or h.proposed_parent is distinct from x.parent) then 'review_mismatch'
       when s.cohort='restored' and (a.content_hash is distinct from x.digest or a.ts is distinct from x.ts
        or coalesce(a.parent,0)<>x.parent) then 'review_mismatch'
       when x.kind in ('direct','qualified') then 'redirect'
       when x.kind='no_directive' then 'text_checked' else 'uncertain' end assessment
  from x join 'scope72/candidates.parquet' s using(page_id)
    left join 'population/jan22_31.parquet' e on e.page_id=x.page_id and e.rev=x.rev and e.entity='revision'
    left join 'heldIdentity72/held.parquet' h on h.page_id=x.page_id
    left join 'dispute_inputs/actions.parquet' a on a.page_id=x.page_id and a.rev=x.rev and a.entity='revision'""")
assert digest(Path('dispute_inputs/actions.parquet'))==read('heldIdentity72/audit.json')['inputs']['actions']
size,unique,old=one("""select count(*),count(distinct page_id),count(*) filter(previous<>'not_covered') from new_checks""")
assert size==unique and old==0
categories=counts('select assessment,count(*) from new_checks group by 1')
added=categories.get('text_checked',0)
obj=dict(archive_first=73,archive_last=n,opening_rows=expected,candidate_rows=size,categories=categories,
    by_source=rows('select cohort,assessment,count(*) from new_checks group by 1,2 order by 1,2'),
    matched_with_previous=138098+added,additional_review=size-added,changes_applied_to_frame=False,full_history_confirmed=False)
out.mkdir()
p=out/'matches.parquet'
c.execute(f"copy new_checks to '{p}' (format parquet,compression zstd)")
obj['sha256']=digest(p)
publish(obj,'将新增正文分卷与 72 包候选逐页对照，保留需复核的冲突及重定向，不直接改变热度分母',[p])
