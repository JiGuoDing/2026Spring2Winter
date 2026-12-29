"""Second review of the 4,994 held IDs. Read only pinned pre-opening evidence."""
from collections import defaultdict
examples()
for k,f in {'ledger':'openingDisputes68/ledger.parquet','events':'population/jan22_31.parquet',
 'projection':'dispute_inputs/december.parquet','earlier':'dispute_inputs/extra.parquet',
 'actions':'dispute_inputs/actions.parquet','body':'population/xml72_months18.parquet',
 'matched':'bodyMatch72/matched.parquet'}.items():
    assert digest(Path(f))==arg[k]
m=read('dispute_inputs/december.json')
extra=read('dispute_inputs/extra.json')
assert m['manifest']==arg['december'] and m['ids']==extra['ids'] and extra['ledger']==arg['ledger']
assert m['sha256']==arg['projection'] and extra['sha256']==arg['earlier']
jan=read('rosters/jan23/roster_verified.json')
assert jan['complete'] and jan['source']==read('openingHistory01/reconstruction.json')['roster']
parts=[]
for name,h in jan['parts'].items():
    p=Path('rosters/jan23')/name
    assert digest(p)==h
    parts.append(str(p))
c.execute(f"""create view ledger as from 'openingDisputes68/ledger.parquet';
create temp table d as from ledger where decision='hold';
create temp table jan as from read_parquet({parts!r});
create view dec0 as from 'dispute_inputs/december.parquet';
create view e as from 'population/jan22_31.parquet';
create temp table span as select * from 'dispute_inputs/actions.parquet' semi join d using(page_id)
 union all by name select * from 'dispute_inputs/extra.parquet';
create view xml as from 'population/xml72_months18.parquet';
create temp table xguard as from e semi join d using(page_id)""")
assert one('select count(*),count(distinct page_id) from d')==(4994,4994)
assert one("select count(*) from span where ts<'2022-12-01' or ts>='2025-02-01' or ts is null")== (0,)
assert one('select count(*) from span anti join d using(page_id)')==(0,)
assert one('select count(*) from dec0 anti join d using(page_id)')==(0,)
assert one('select count(*),count(distinct page_id) from dec0')==(m['found'],m['found'])
assert one('select count(*) from jan')[0]==jan['rows']
import hashlib
assert hashlib.sha256(''.join(str(t[0])+'\n' for t in rows('select page_id from d order by 1')).encode()).hexdigest()==m['ids']
def anchor(name):
    return {pid:Anchor(*values) for pid,*values in rows(f"""select page_id,ns,title,rev,nbytes,is_redirect,is_wikitext
              from {name} semi join d using(page_id)""")}
old=anchor('dec0')
seed=anchor('jan')
guard=defaultdict(list)
for pid,*values in rows("""select page_id,ts,entity,action,ns,title,rev,parent,nbytes,content_hash,created from xguard"""):
    guard[pid].append(Edit(*values))
c.execute("""create temp table traced(page_id bigint,chain_status varchar,tail_rev bigint,tail_size bigint,
 tail_title varchar,tail_hash varchar,tail_ts timestamp,tail_parent bigint,chain_length integer)""")
traces=[]
for pid,values in guard.items():
    reason,last,length=resolve(old.get(pid),seed.get(pid),values)
    traces.append((pid,reason,*((last.rev,last.size,last.title,last.digest,last.ts,last.parent) if last else (None,)*6),length))
c.executemany("insert into traced values (?,?,?,?,?,?,?,?,?)",traces)
c.execute("""create temp table latest as select page_id,ts,rev,nbytes,content_hash,parent,title,ns,
  count(*) over(partition by page_id,ts) multiplicity from span where entity='revision'
  qualify row_number() over(partition by page_id order by ts desc,source_row)=1;
create temp table activity as select page_id,
    count(*) filter(ts>='2024-12-01') after_dec,
    count(*) filter(ts<'2025-01-22') before_guard,
    count(*) filter(ts<'2023-08-01') extra_n,
    count(*) filter(ts>='2024-12-01' and (ns is null or ns=0)) period_main,
    count(*) filter(ts>='2024-12-01' and entity='page' and action not in ('create','create-page')) period_changes,
    count(*) filter(ts>='2024-12-01' and ts<'2025-01-22' and entity='page' and action in ('create','create-page')) before_birth,
    count(*) filter(ts>='2025-01-22' and entity='page' and action='create') births
    from span group by 1;
create temp table review as with evidence as (
 select d.page_id,d.code prior_code,d.outcome,d.reason,d.last_event,d.last_title,d.last_space,
  d.observed_space,d.distinct_spaces,d.possible_main,d.changes,d.n_at_last,
  j.ns jan_ns,j.title jan_title,j.rev jan_rev,j.nbytes jan_size,j.is_redirect jan_redirect,
  b.ns dec_ns,b.title dec_title,b.rev dec_rev,b.nbytes dec_size,b.is_redirect dec_redirect,
  (j.ns=0 and b.ns=0 and j.title=b.title and j.rev=b.rev and j.nbytes=b.nbytes and j.nbytes>0
   and j.is_wikitext and b.is_wikitext and not j.is_redirect and not b.is_redirect) is true same_pair,
  t.chain_status,t.chain_length,h.* exclude(page_id),d.roster_ok,
  u.multiplicity,u.ns edit_space,u.title edit_title,u.rev edit_rev,
  coalesce(t.tail_title,case when d.outcome='older_conflict' then j.title end) proposed_title,
  coalesce(t.tail_rev,case when d.outcome='older_conflict' then j.rev end) proposed_rev,
  coalesce(t.tail_size,case when d.outcome='older_conflict' then j.nbytes end) proposed_size,
  coalesce(t.tail_hash,u.content_hash) proposed_hash,coalesce(t.tail_ts,u.ts) proposed_ts,
  coalesce(t.tail_parent,u.parent,0) proposed_parent,
  (u.rev=j.rev and u.nbytes=j.nbytes and u.content_hash is not null and u.multiplicity=1
     and u.ns=0 and d.last_space=0 and d.last_title=j.title and (u.title=j.title or u.ts<d.last_event)) is true historical_match,
  case when b.page_id is null then 'absent' when b.ns<>0 then 'other_space' when b.is_redirect then 'redirect'
       when b.rev=j.rev and b.title=j.title and b.nbytes=j.nbytes then 'same_version'
       when b.title=j.title then 'same_title' else 'other_title_or_no_jan' end dec_state
 from d left join jan j using(page_id) left join dec0 b using(page_id)
 left join latest u using(page_id) left join activity h using(page_id) left join traced t using(page_id))
 select *,case
 when prior_code='hold_other_space' then case
    when jan_ns=0 or dec_ns=0 or period_main<>0 or distinct_spaces<>1 or period_changes<>0 then 'hold_scope_change'
    when jan_ns=observed_space and (dec_ns is null or dec_ns=observed_space) and last_space=jan_ns
        and jan_rev=edit_rev and multiplicity=1 then 'out_nonmain_anchor'
    when jan_ns is null and dec_ns is null and before_guard=0 and births=1 and last_event>='2025-01-25'
        and last_space=observed_space and edit_rev is null and after_dec=1 then 'outside_observed_creation'
    else 'hold_scope_uncertain' end
 when outcome='older_conflict' then case
    when not roster_ok then 'hold_roster'
    when not same_pair then 'hold_different_anchors'
    when after_dec<>0 then 'hold_interval_event'
    when not historical_match then 'hold_historical_disagreement'
    when prior_code='hold_missing_last_edit' and extra_n>0 then 'candidate_earlier_revision'
    when prior_code='hold_historical_collision' then 'candidate_past_collision'
    when prior_code='hold_time' then 'candidate_time_flag'
    when prior_code='hold_complex_chain' then 'candidate_old_transition'
    else 'hold_historical_disagreement' end
 when outcome<>'review' then prior_code
 when proposed_rev is null then 'hold_'||coalesce(chain_status,'unknown')
 when chain_status='paired_birth' and before_guard>0 then 'hold_prior_incarnation'
 when chain_status<>'paired_birth' and dec_ns is null and before_birth=0 then 'hold_december_absence'
 when chain_status<>'paired_birth' and dec_ns is not null and (dec_redirect or dec_size<=0) then 'hold_prior_role'
 when proposed_rev=jan_rev and jan_redirect then 'out_same_redirect'
 else 'candidate_'||chain_status end route from evidence;
create temp table eligible as from review where starts_with(route,'candidate_');
create temp table claims as select proposed_title,count(*) owners from eligible group by 1;
create temp table versions as select proposed_rev,count(*) owners from eligible group by 1;
create temp table rival as
 select distinct s.page_id from eligible s join jan j on s.proposed_title=j.title and j.ns=0 and s.page_id<>j.page_id
 union select s.page_id from eligible s join jan j on s.proposed_rev=j.rev and s.page_id<>j.page_id
 union select s.page_id from eligible s join e on s.proposed_title=e.title and e.ns=0 and s.page_id<>e.page_id
 union select s.page_id from eligible s join e on s.proposed_rev=e.rev and s.page_id<>e.page_id
 union select s.page_id from eligible s join r on s.proposed_title=r.title and s.page_id<>r.page_id and r.status in ('live','static')
 union select s.page_id from eligible s join r on s.proposed_rev=r.rev and s.page_id<>r.page_id and r.status in ('live','static');
create temp table result as with classify as (
 select s.*,v.page_id is not null or u.owners>1 or w.owners>1 as rival_claim,
    case when not starts_with(s.route,'candidate_') then 'not_proposed'
         when x.page_id is null then 'not_covered'
         when x.ties<>1 or x.rev is distinct from s.proposed_rev or x.ts is distinct from s.proposed_ts
           or x.nbytes is distinct from s.proposed_size or x.digest is distinct from s.proposed_hash
           or x.parent is distinct from s.proposed_parent then 'mismatch'
         when x.quality='ok' and x.kind='no_directive' then 'text_match'
         when x.quality='ok' and x.kind in ('direct','qualified') then 'redirect'
         else 'uncertain' end body
    from review s left join claims u using(proposed_title) left join versions w using(proposed_rev)
       left join rival v using(page_id) left join xml x using(page_id))
 select *,case when starts_with(route,'out_') then 'out'
               when route='outside_observed_creation' then 'unconfirmed_outside'
               when not starts_with(route,'candidate_') or rival_claim or body in ('mismatch','uncertain') then 'hold'
               when body='redirect' then 'out' else 'check' end decision from classify""")
assert one("select count(*),count(distinct page_id) from result")==(4994,4994)
assert one("""select count(*) from result where decision='check' and
 (proposed_title is null or proposed_rev is null or proposed_rev<=0 or proposed_size is null or proposed_size<=0
   or proposed_hash is null or proposed_ts is null or proposed_ts>='2025-02-01' or rival_claim is not false
   or body not in ('not_covered','text_match'))""")== (0,)
assert one("""select count(*) from result where decision='check' and outcome='older_conflict'
  and (not same_pair or not historical_match or after_dec<>0)""")== (0,)
assert one("""select count(*) from result where decision='out' and route='out_nonmain_anchor'
 and (jan_ns=0 or last_space=0 or possible_main>0 or dec_ns=0)""")== (0,)
obj=dict(decisions=counts('select decision,count(*) from result group by 1'),routes=rows('select route,decision,count(*) from result group by 1,2 order by 3 desc,1'),
  previous=rows("select prior_code,decision,count(*) from result group by 1,2 order by 1,2"),
  december=counts("select dec_state,count(*) from result group by 1"),
  extra=one("select sum(extra_n),count(*) filter(extra_n>0) from result"),
  proposed=rows("select body,decision,count(*) from result where starts_with(route,'candidate_') group by 1,2 order by 1,2"),
  improvements=counts("select route,count(*) from result where decision='check' group by 1"),
  rival_claims=one("select count(*) from result where starts_with(route,'candidate_') and rival_claim")[0],
  pending=one("select count(*) from result where decision in ('hold','unconfirmed_outside')")[0],
  fully_recovered=False)
out.mkdir()
dest=out/'held.parquet'
c.execute(f"copy (from result order by page_id) to '{dest}' (format parquet,compression zstd)")
obj['sha256']=digest(dest)
publish(obj,'用两期名册、26 个月事件和 72 包正文复查 4994 个页号，保留仅有创建记录的疑点',[dest])
