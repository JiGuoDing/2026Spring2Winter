"""Diagnose retrospective first-edits in isolated creation events. No inference in the live frame."""
for f,k in [('childguard252/held_all.parquet','queue'),('bridgegap252/decisions.parquet','decisions'),
 ('heldIdentity72/held.parquet','held'),('incident156/evidence.parquet','history'),
 ('integrate228/reviewed.parquet','fixed'),('log27/log.jsonl.gz','log'),('population/xml252_months18.parquet','current')]:
    assert digest(Path(f))==arg[k]
events=[]
for m in ['2024-12','2025-01']:
    pin,=ROOT.glob('UPLOAD_SHA256_*_events_'+m+'.txt')
    p='partitions/events/'+m+'.parquet'
    assert digest(Path(p))+'  '+ROOT.name+'/'+p in pin.read_text().splitlines()
    events.append(p)
c.execute("""create temp table g as select h.*,d.prior,d.reason why from 'heldIdentity72/held.parquet' h join 'bridgegap252/decisions.parquet' d using(page_id) semi join 'childguard252/held_all.parquet' using(page_id) semi join (from 'integrate228/reviewed.parquet' where finding='unresolved') using(page_id);
create view i as from 'incident156/evidence.parquet';
create view l as from read_json_auto('log27/log.jsonl.gz',sample_size=-1)""")

assert one("select count(*),count(distinct page_id) from g")== (1909,1909)

for f,k in [('creationtrace/create.tsv.gz','raw'),('creationtrace/meta.json','meta'),('childguard252/combined.parquet','combined')]:
    assert digest(Path(f))==arg[k]
for m in ['2025-02','2025-03']:
    pin,=ROOT.glob('UPLOAD_SHA256_*_events_'+m+'.txt')
    p='partitions/events/'+m+'.parquet'
    assert digest(Path(p))+'  '+ROOT.name+'/'+p in pin.read_text().splitlines()
    events.append(p)
c.execute("""create temp table raw as from read_csv('creationtrace/create.tsv.gz',delim='\\t',header=false,quote='',columns={'source_row':'bigint','page_id':'bigint','ts':'timestamp','rebuilt':'boolean','created':'timestamp','first_edit':'timestamp'});
create temp table iso as select g.page_id,g.prior,g.last_space,r.* exclude(page_id) from g join raw r on g.page_id=r.page_id and g.last_event=r.ts where prior like '%peer_only'""")

c.execute(f"""create view jan as from '{events[1]}' where entity='page' and action='create';
create temp table later as select page_id,min(ts) seen,min(ts)filter(coalesce(parent,0)=0) root,
 min(ts)filter(entity='revision' and coalesce(parent,0)=0 and nbytes>0 and content_hash is not null) hashed
 from read_parquet({events[2:]!r}) semi join iso using(page_id)
 where ts>='2025-02-01' and ts<'2025-03-08' and entity='revision' group by 1;
create temp table diagnosis as select s.*,i.lone_create,i.destination_edit,i.no_redirect,i.old_id,i.later,
 d.seen,d.root,d.hashed,case when first_edit is null and seen=root then 'observed_root_only'
  when first_edit is null then 'missing'
  when first_edit<'2025-02-01' then 'before_cutoff'
  when first_edit>='2025-03-08' then 'outside_window'
  when seen=first_edit and root=seen then 'matched_root' else 'conflict' end assessment
 from iso s join i using(page_id) left join later d using(page_id);
create view b as from 'childguard252/combined.parquet'""")
total=read('creationtrace/meta.json')['creates']
assert one("select count(*),count(distinct source_row) from raw")== (total,total)
assert one("select count(*) from jan")== (total,)
assert one("""select count(*) from raw full join jan using(source_row)
 where raw.page_id is distinct from jan.page_id or raw.ts is distinct from jan.ts or raw.created is distinct from jan.created""")== (0,)
assert one("select count(*),count(distinct page_id),countif(lone_create) from diagnosis")== (604,604,604)
assert one("select count(*) from diagnosis join b using(page_id)")== (0,)
assert one("""select count(*) from read_parquet(['partitions/events/2024-12.parquet','partitions/events/2025-01.parquet'])
 semi join diagnosis using(page_id) where entity='revision'""")== (0,)
assert one("select count(*) from diagnosis where assessment in ('missing','outside_window') and seen is not null")== (0,)
assert one("select count(*) from diagnosis where assessment in ('conflict','before_cutoff')")== (0,)
obj=dict(raw_creates=total,isolated=604,source_rows_verified=total,
 timing=counts("select assessment,count(*) from diagnosis group by 1"),
 columns=['prior','classification','rows','main','rebuilt_from_deletion','root_with_digest','later_title_event'],
 details=rows("""select prior,assessment,count(*),countif(last_space=0),countif(rebuilt),countif(hashed=seen),countif(later>0)
 from diagnosis group by all order by 1,2"""),
 control_columns=['month_creates','later_first','unknown_first','after_jan21_later_first'],
 control=one("""select count(*),countif(first_edit>='2025-02-01'),countif(first_edit is null),
 countif(first_edit>='2025-02-01' and ts>='2025-01-22') from raw"""),
 admitted=one("""select count(*),countif(first_edit>='2025-02-01'),countif(first_edit is null),
 countif(first_edit>='2025-02-01' and ts>='2025-01-22') from raw semi join b using(page_id)"""),
 retrospective=True,used_for_selection=False,draw_allowed=False)
out.mkdir()
dst=out/'diagnosis.parquet'
c.execute(f"copy (from diagnosis order by page_id) to '{dst}' (format parquet,compression zstd)")
obj['sha256']=digest(dst)
publish(obj,'仅作事后核对。一月原始建页记录与后续修订列分开保存，严禁用于资格、分层或在线判定',[dst])
