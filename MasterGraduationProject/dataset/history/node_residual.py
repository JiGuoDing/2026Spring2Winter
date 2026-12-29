"""Separate terminal membership uncertainty from window exposure uncertainty. No traffic-based ranking."""
for key,path in [('scope','scope72/candidates.parquet'),('anchor','openingAnchor72/anchor.parquet'),
                 ('held','heldIdentity72/held.parquet'),('scores','scopeDays15Trial/scores.parquet')]:
    assert digest(Path(path))==arg[key]
for unit in ('dec01','jan23'):
    base=Path('rosters')/unit
    roster=read(base/'roster_verified.json')
    assert roster['complete']
    for name,h in roster['parts'].items():assert digest(base/name)==h
c.execute("""create view h as from 'heldIdentity72/held.parquet';
  create view a as from 'openingAnchor72/anchor.parquet';
  create view s as from 'scope72/candidates.parquet';
  create view r15 as from 'scopeDays15Trial/scores.parquet';
  create temp table issue as select s.page_id,s.rev,s.body,s.title,a.detail,a.finding
   from s join a using(page_id) where a.finding in ('anchor_uncertain','prior_day_transition');
  create temp table jan as from 'rosters/jan23/pages_*.parquet' semi join issue using(page_id);
  create temp table d as from 'rosters/dec01/pages_*.parquet' semi join issue using(page_id);
  create temp table unresolved as select page_id,'opening' kind,route reason,prior_code previous_status,
     case when rival_claim then 'competing_title_or_version'
          when body='mismatch' then 'xml_disagreement'
          when decision='unconfirmed_outside' then 'only_nonmain_creation'
          when prior_code='hold_other_space' then 'nonmain_lifecycle'
          when outcome='older_conflict' then 'earlier_identity'
          when outcome='review' then 'guard_chain'
          else 'identity_or_title' end review_group
    from h where decision in ('hold','unconfirmed_outside')
  union all select i.page_id,'exposure',i.detail,i.finding,case
      when i.finding='prior_day_transition' then 'prior_day_transition'
      when d.page_id is null then 'no_december_row'
      when d.ns<>0 then 'namespace_change'
      when d.title<>i.title then 'different_title'
      when d.is_redirect and j.is_redirect then 'both_redirect'
      when d.is_redirect then 'december_redirect'
      else 'verify_role' end
    from issue i left join d using(page_id) left join jan j using(page_id)""")
assert one("select count(*),count(distinct page_id) from unresolved")== (19301,19301)
assert one("""select count(*) from unresolved u join s using(page_id) where u.kind='opening'""")== (0,)
assert one("select count(*) from unresolved where kind='exposure'")== (16056,)
assert one("select count(*) from unresolved where kind='opening'")== (3245,)
summary=dict(problem_groups=rows("""select kind,review_group,count(*) from unresolved group by 1,2 order by 1,3 desc"""),
     exposure=rows("""select u.review_group,count(*),count(*) filter(i.body='text_checked'),
        count(*) filter(j.rev=i.rev),sum(r.visits) from unresolved u join issue i using(page_id)
        left join jan j using(page_id) join r15 r using(page_id) group by 1 order by 2 desc"""),
     covered_15=rows("""select a.finding,count(*),sum(r.visits),sum(r.same_title),count(*) filter(r.observed_days=0)
        from a join r15 r using(page_id) group by 1 order by 1"""),
     caution='The 15-day diagnostics are not sampling weights. Partial or disputed coverage is retained.',
     draw_allowed=False)
out.mkdir()
p=out/'unresolved.parquet'
c.execute(f"copy (from unresolved order by kind,page_id) to '{p}' (format parquet,compression zstd)")
summary['sha256']=digest(p)
publish(summary,'将期初身份争议与热度窗口覆盖问题分开，保持同一份数据集，未用流量反向决定入样',[p])
