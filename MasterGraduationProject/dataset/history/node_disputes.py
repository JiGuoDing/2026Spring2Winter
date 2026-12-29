"""Adjudicate opening membership only. No imputation of lifetime, redirection or missing traffic."""
for file,key in [('dispute_inputs/last_state.parquet','last'),('dispute_inputs/actions.parquet','actions'),
                 ('population/jan22_31.parquet','events'),(f'bodyMatch{n}/matched.parquet','body')]:
    assert digest(Path(file))==arg[key]
assert read('dispute_inputs/actions.json')['source']==arg['last']
assert read('dispute_inputs/source.json')['population']==arg['population']
jan=read('rosters/jan23/roster_verified.json')
assert jan['complete'] and jan['source']==read('openingHistory01/reconstruction.json')['roster']
paths=[]
for name,h in jan['parts'].items():
    f=Path('rosters/jan23')/name
    assert digest(f)==h
    paths.append(str(f))
c.execute(f"""create temp table issues as from r where outcome in ('older_conflict','review','title_unclear','title_collision','id_dispute');
create temp table jan as from read_parquet({paths!r});
create view ev as from 'population/jan22_31.parquet';
create temp table a as from 'dispute_inputs/actions.parquet';
create view l as from 'dispute_inputs/last_state.parquet';
create view xml as from 'bodyMatch{n}/matched.parquet'""")
assert one("select count(*),count(distinct page_id) from issues")== (48467,48467)
assert one("""select count(*),count(distinct page_id),count(*) filter(ts<'2023-08-01' or ts>='2025-02-01' or ts is null) from a""")[1:]==(48458,0)
assert one("select count(*) from l join issues using(page_id) where l.outcome=issues.outcome")== (48458,)
assert one("""select count(*) from (select page_id,ts,count(*) k from a group by 1,2 qualify ts=max(ts) over(partition by page_id))
    full join l using(page_id,ts) where n_at_last is distinct from k""")== (0,)
# Both extraction paths must agree on the overlap, including ties and nulls.
cols="page_id,ts,entity,action,ns,title,rev,parent,nbytes,created,content_hash"
c.execute(f"""create temp table guard as select {cols} from ev semi join issues using(page_id);
create view overlap as select {cols} from a where ts>='2025-01-22'""")
for x,y in [('guard','overlap'),('overlap','guard')]:
    assert one(f"select count(*) from (from {x} except all from {y})")== (0,)
c.execute("""create temp table edits as
  select page_id,max(ts) last_edit from a where entity='revision' group by 1;
create temp table lastedit as
  select a.page_id,e.last_edit,count(*) multiplicity,min(a.rev) last_rev,min(a.nbytes) last_size,
         min(a.content_hash) last_hash,min(a.ns) edit_ns,min(a.title) edit_title
  from a join edits e on a.page_id=e.page_id and a.ts=e.last_edit where a.entity='revision' group by 1,2;
create temp table chain as select a.page_id,count(*) event_count,
  count(*) filter(a.entity='page' and a.action='move' and a.ts=l.ts) final_moves,
  count(*) filter(a.entity='page' and a.action='delete' and a.ts=l.ts) final_deletes,
  count(*) filter(a.entity='page' and a.action in ('restore','merge','delete')) discontinuities,
  count(*) filter(a.ts>e.last_edit and (a.entity<>'page' or a.action<>'move')) gaps,
  count(*) filter(a.ts>=e.last_edit and a.created>a.ts) clock_errors,
  count(*) filter(a.ts>e.last_edit and a.entity='page' and a.action='move') after_edit_moves
  from a join l using(page_id) left join edits e using(page_id) group by 1;
create temp table recent as select page_id,count(*) guard_count,
  count(*) filter(ns=0 or ns is null) possible_main,
  count(distinct ns) distinct_spaces, min(ns) observed_space,
  count(*) filter(entity='page' and action not in ('create','create-page')) changes,
  min(ts) filter(entity='revision' and parent=0) first_edit,
  min(ts) filter(entity='page' and action='create') creation,
  max(ts) filter(entity='revision') recent_revision,
  max(epoch(created)-epoch(ts)) max_clock_skew
  from guard group by 1;
create temp table titles as select title,count(*) owners from jan semi join issues using(title) where ns=0 group by 1;
create temp table versions as select rev,count(*) owners from jan semi join issues using(rev) where rev>0 group by 1;
create temp table claims as select distinct title from ev where ns=0;
create temp table ledger as with flags as (
  select i.page_id,i.outcome,i.reason,i.flag18,i.title,i.rev,i.nbytes,
    j.ns roster_ns,j.rev roster_rev,l.observation,l.ts last_event,l.n_at_last,l.suspect_in_month,
    l.title last_title,l.ns last_space,l.rev last_observed_rev,
    h.* exclude(page_id),g.* exclude(page_id),b.* exclude(page_id),
    t.owners title_owners,v.owners rev_owners,cl.title is not null as title_in_guard,
    (j.ns=0 and j.title=i.title and j.rev=i.rev and j.nbytes=i.nbytes and j.nbytes>0
       and j.is_wikitext and not j.is_redirect and t.owners=1 and v.owners=1
       and cl.title is null and g.page_id is null and l.ts<'2025-01-22') is true as roster_ok,
    (l.ns=0 and l.title=i.title and b.multiplicity=1 and b.last_rev=i.rev and b.last_size=i.nbytes
       and b.last_hash is not null and h.clock_errors=0 and l.suspect_in_month=0) is true as matched,
    case when x.page_id is null then 'not_covered'
         when x.rev is distinct from i.rev or x.nbytes is distinct from i.nbytes or x.ts is distinct from b.last_edit
              or x.digest is distinct from b.last_hash then 'mismatch'
         when x.quality='ok' and x.kind='no_directive' then 'text_match'
         when x.kind in ('direct','qualified') then 'redirect'
         else 'incomplete' end body
  from issues i left join jan j on j.page_id=i.page_id left join l on l.page_id=i.page_id
  left join chain h on h.page_id=i.page_id left join recent g on g.page_id=i.page_id
  left join lastedit b on b.page_id=i.page_id left join titles t on i.title=t.title
  left join versions v on i.rev=v.rev left join claims cl on i.title=cl.title left join xml x on x.page_id=i.page_id),
  coded as (select *,case
    when outcome='older_conflict' then case
      when not roster_ok then 'hold_roster_or_claim'
      when flag18='name_collision' then 'hold_historical_collision'
      when body not in ('text_match','not_covered') then 'hold_body'
      when suspect_in_month>0 or clock_errors>0 then 'hold_time'
      when not matched then 'hold_missing_last_edit' end
    end provisional from flags),
  verdict as (select *,case
    when outcome='older_conflict' then case
       when provisional='hold_missing_last_edit' and last_edit is not null then 'hold_version_name_or_size'
       when provisional is not null then provisional
       when last_edit=last_event and last_observed_rev=rev and edit_ns=0 and edit_title=title
          and observation='prior_transition' and n_at_last=1 then 'check_edit_after_transition'
       when last_edit=last_event and last_observed_rev=rev and edit_ns=0 and edit_title=title
          and observation='conflict' and n_at_last=2 and final_moves=1 then 'check_same_second_move_edit'
       when observation='transition' and n_at_last=1 and final_moves=1 and after_edit_moves=1 and gaps=0
          and last_edit<last_event and multiplicity=1 and edit_ns=0 and edit_title<>title and discontinuities=0
          then 'check_single_move'
       else 'hold_complex_chain' end
    when outcome='review' then case
       when final_deletes=1 and n_at_last=1 and last_event>='2025-01-25' then 'out_terminal_delete'
       when possible_main=0 and distinct_spaces=1 and changes=0 and recent_revision>='2025-01-25'
          and (roster_ns=observed_space or (roster_ns is null and first_edit is not null and creation is not null))
          then 'out_other_space'
       when possible_main=0 then 'hold_other_space'
       when first_edit is not null and creation>first_edit and changes=0 and max_clock_skew between 1 and 5
          then 'hold_close_birth_times'
       else 'hold_'||coalesce(reason,'unknown') end
    else 'hold_'||outcome end code from coded)
select * exclude(provisional),split_part(code,'_',1) decision from verdict""")
assert one('select count(*),count(distinct page_id) from ledger')==(48467,48467)
assert one("""select count(*) from ledger where decision='check' and
  (not roster_ok or not matched or body not in ('not_covered','text_match') or outcome<>'older_conflict')""")== (0,)
assert one("""select count(*),count(distinct page_id),count(distinct title),count(distinct rev)
    from (select page_id,title,rev from r where outcome in ('stable_main','replayed_main')
    union all select page_id,title,rev from ledger where decision='check')""")[:3]==(6930968+one("select count(*) from ledger where decision='check'")[0],)*3
assert not one("""select count(*) from ledger l join r on r.rev=l.rev
   where l.decision='check' and r.outcome in ('stable_main','replayed_main')""")[0]
stats=counts("select decision,count(*) from ledger group by 1")
obj=dict(original=48467,decisions=stats,codes=counts('select code,count(*) from ledger group by 1 order by 2 desc'),
    sources=rows('select outcome,decision,count(*) from ledger group by 1,2 order by 1,2'),
    raw_records=one('select count(*) from a')[0],guard_records=one('select count(*) from guard')[0],
    last_seen=one('select count(*) from l')[0],body_checks=counts("select body,count(*) from ledger where decision='check' group by 1"),
    added_by_size=rows("""select case when nbytes<4096 then 0 when nbytes<65536 then 1 else 2 end,count(*) from ledger where decision='check' group by 1 order by 1"""),
    remaining_by_reason=rows("select reason,count(*) from ledger where outcome='review' and decision='hold' group by 1 order by 2 desc"),
    clock_probe=rows("""select possible_main>0,count(*),count(*) filter(creation>first_edit and max_clock_skew between 1 and 5 and changes=0)
       from ledger where reason='bad_creation_time' group by 1 order by 1"""),
    proposed_before_body_checks=6930968+stats['check'],full_history_confirmed=False,traffic_recomputed=False)
out.mkdir()
p=out/'ledger.parquet'
c.execute(f"copy (from ledger order by page_id) to '{p}' (format parquet,compression zstd)")
obj['sha256']=digest(p)
publish(obj,'逐个追查 48467 个争议页号，仅形成待核正文增量、范围外证据及保留争议清单',[p])
