"""Compare all IDs against the complete export and examine the Dec 1-4 overlap separately."""
assert digest(Path('scope72/candidates.parquet'))==arg['scope']
assert digest(Path('heldIdentity72/held.parquet'))==arg['held']
assert digest(Path('dispute_inputs/december.parquet'))==arg['projection']
ref=Path('rosters/dec01/roster_verified.json')
assert digest(ref)==arg['december']
meta=read(ref)
assert meta['complete'] and meta['source']=='4ee887dbc7fa0bded6a393f9e32cd455cbeb8214'
assert meta['dump_footer']=='-- Dump completed on 2024-12-03 16:12:45'
files=[]
for name,h in meta['parts'].items():
    f=ref.parent/name
    assert digest(f)==h
    files.append(str(f))
events='partitions/events/2024-12.parquet'
events_manifest,=ROOT.glob('UPLOAD_SHA256_*_events_2024-12.txt')
pin=dict(x.split('  ',1)[::-1] for x in events_manifest.read_text().splitlines())[ROOT.name+'/'+events]
assert digest(Path(events))==pin
c.execute(f"""create temp table dec0 as from read_parquet({files!r});
 create view compact as from 'dispute_inputs/december.parquet';
 create view h as from 'heldIdentity72/held.parquet';
 create view direct_extract as from dec0 semi join h using(page_id);
 create temp table target as from 'scope72/candidates.parquet';
 create temp table early as select page_id,ts,entity,action,rev,ns,title,created
     from '{events}' where ts>='2024-12-01' and ts<'2024-12-05'""")
assert one("select count(*),count(distinct page_id),count(*) filter(ns=0),count(*) filter(ns=0 and is_redirect) from dec0")== (meta['rows'],meta['rows'],meta['main'],meta['redirects'])
for a,b in [('compact','direct_extract'),('direct_extract','compact')]:
    assert one(f"select count(*) from (from {a} except all from {b})")==(0,)
assert one("""select count(*) from h left join dec0 d using(page_id) where d.rev is distinct from h.dec_rev
    or d.title is distinct from h.dec_title or d.ns is distinct from h.dec_ns or d.nbytes is distinct from h.dec_size""")== (0,)
c.execute("""create temp table early_edit as
   select t.page_id,min(e.ts) filter(e.entity='revision' and e.rev=m.rev) recorded_edit,
        count(*) filter(e.entity='revision') revision_events
   from target t join early e using(page_id) left join dec0 m using(page_id) group by 1;
 create temp table risky as select page_id,max(ts::date) last_change from (
   select t.page_id,e.ts from target t join early e using(page_id)
      where e.entity='page' or e.ns is distinct from 0 or e.title is distinct from t.title or e.created>e.ts
   union all select t.page_id,e.ts from target t join early e using(title)
      where e.ns=0 and e.page_id is distinct from t.page_id) group by 1;
 create temp table anchor as with classified as (
   select s.page_id,s.cohort,s.last_day,r.last_change,t.recorded_edit,t.revision_events,
      case when d.page_id is null then 'absent'
           when d.ns is distinct from 0 or d.title is distinct from s.title then 'different_identity'
           when d.is_redirect or not d.is_wikitext or d.nbytes<=0 then 'different_role'
           when d.rev=s.rev and d.nbytes<>s.nbytes then 'different_size'
           when d.rev=s.rev then 'same_version' else 'same_name' end detail
   from target s left join dec0 d using(page_id) left join risky r using(page_id) left join early_edit t using(page_id))
   select *,case when last_day is not null then 'partial'
      when detail not in ('same_version','same_name') then 'anchor_uncertain'
      when last_change is not null then 'prior_day_transition' else 'consistent' end finding from classified""")
assert one('select count(*),count(distinct page_id) from anchor')==(6971119,6971119)
assert one("""select count(*) from anchor where last_change>='2024-12-02'
  and (last_day is null or last_day<last_change)""")== (0,)
obj=dict(rows=meta['rows'],main=meta['main'],footer=meta['dump_footer'],event_pin=pin,
  held_readback=one('select count(*) from direct_extract')[0],overlap_start='2024-12-01',overlap_end_exclusive='2024-12-05',
  finding=counts("select finding,count(*) from anchor group by 1"),
  occupancy=rows("select cohort,finding,count(*) from anchor group by 1,2 order by 1,2"),
  detail=rows("select detail,last_day is null,count(*) from anchor group by 1,2 order by 1,2"),
  revision_date=rows("select cast(recorded_edit::date as varchar),count(*) from anchor where recorded_edit is not null group by 1 order by 1"),
  matching_later_revisions=one("select count(*) from anchor where recorded_edit>='2024-12-02'")[0],
  exposure_overlap=one("select count(*) from anchor where last_change>='2024-12-02'")[0],
  overlap_changes_for_reviewed=one("select count(*) from anchor where cohort='reviewed' and last_change is not null")[0],
  full_history_confirmed=False)
out.mkdir()
p=out/'anchor.parquet'
c.execute(f"copy anchor to '{p}' (format parquet,compression zstd)")
obj['sha256']=digest(p)
publish(obj,'从全量名册复查 4994 个页号并检验导出时间与访问量窗口的重叠，单列归属不确定页',[p])
