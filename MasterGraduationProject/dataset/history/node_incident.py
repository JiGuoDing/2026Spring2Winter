"""Freeze a pre-opening evidence table. Never equate a same-title deletion with deletion of another ID."""
for path,key in [('adjust156/reviewed.parquet','reviewed'),('heldIdentity72/held.parquet','held'),
    ('dispute_inputs/actions.parquet','actions'),('dispute_inputs/extra.parquet','earlier'),
    ('population/jan22_31.parquet','events'),('log27/log.jsonl.gz','log')]:
    assert digest(Path(path))==arg[key]
files=[]
for i in range(1,28):
    f=f'stubmain/part{i:02}.parquet'
    assert digest(Path(f))==arg['files'][str(i)]['sha256']
    files.append(f)
c.execute("""create temp table u as select h.* from 'adjust156/reviewed.parquet' a join 'heldIdentity72/held.parquet' h using(page_id) where a.finding='unresolved';
create view e as from 'population/jan22_31.parquet';
create temp table span as select * from 'dispute_inputs/actions.parquet' semi join u using(page_id)
    union all by name select * from 'dispute_inputs/extra.parquet' semi join u using(page_id);
create temp table lg as select *,at_utc::timestamp t from read_json_auto('log27/log.jsonl.gz',format='newline_delimited',sample_size=-1);
create temp view names as select *,case observed_space when 0 then '' when 1 then 'Talk:' when 2 then 'User:' when 3 then 'User_talk:' when 4 then 'Wikipedia:' when 5 then 'Wikipedia_talk:' when 6 then 'File:' when 7 then 'File_talk:' when 8 then 'MediaWiki:' when 9 then 'MediaWiki_talk:' when 10 then 'Template:' when 11 then 'Template_talk:' when 12 then 'Help:' when 13 then 'Help_talk:' when 14 then 'Category:' when 15 then 'Category_talk:' when 100 then 'Portal:' when 101 then 'Portal_talk:' when 118 then 'Draft:' when 119 then 'Draft_talk:' when 828 then 'Module:' when 829 then 'Module_talk:' end || last_title as full_title from u;
create temp table ids as select page_id,count(*) as records,countif(entity='revision') as edits,
  countif(ts>='2024-12-01' and (ns is null or ns=0)) as main_or_null,
  countif(entity='revision' and (created>ts or created is null)) bad_clock,
  countif(entity='page' and action not in ('create','create-page') and ts>='2024-12-01') lifecycle
  from span group by 1;
create temp table at_delete as select a.page_id,d.page_id old_id,l.log_id from names a
 join e g on a.page_id=g.page_id and g.entity='page' and g.action='create' and g.ts=a.last_event
 and g.created=g.ts and g.ns=a.observed_space and g.title=a.last_title
 join e d on d.ts=g.ts and d.entity='page' and d.action='delete' and d.page_id<>g.page_id and d.ns=g.ns and d.title=g.title
 join lg l on l.t=d.ts and l.src=a.full_title and l.kind='delete' and l.op='delete';
create temp table moves as select a.page_id,l.log_id,l.no_redirect, l.associated,
 exists(select 1 from e z where z.entity='revision' and z.rev=l.associated and z.page_id<>a.page_id
   and abs(epoch(z.ts-l.t))<=1) destination_edit
 from names a join lg l on l.t=a.last_event and l.src=a.full_title and l.kind='move'
 join e g on a.page_id=g.page_id and g.entity='page' and g.action='create' and g.ts=l.t and g.created=g.ts
    and g.ns=a.observed_space and g.title=a.last_title;
create temp table touch as select src title,t from lg union all select dst,t from lg where dst is not null;
create temp table flags as select a.page_id,count(*) as contacts,countif(t>a.last_event) as later
 from names a join touch l on l.title=a.full_title group by 1;
create temp table opponents as select distinct a.page_id from u a join e z
  on z.ns=0 and z.title=a.jan_title and z.page_id<>a.page_id;
create temp table heads as select a.page_id,z.rev,z.parent,z.nbytes,z.ts,z.content_hash,z.ns,z.title,
  count(*) over(partition by a.page_id) as at_head from u a join span z using(page_id)
  where z.ts=a.proposed_ts and z.entity='revision' qualify row_number() over(partition by a.page_id order by z.rev)=1""")
assert one("select count(*),count(distinct page_id) from u")== (2994,2994)
for tbl in ['lg','e','span']:
    assert one(f"select count(*) from {tbl} where "+('t' if tbl=='lg' else 'ts')+" is null or "+('t' if tbl=='lg' else 'ts')+">='2025-02-01'")== (0,)
c.execute(f"""create temp table stub as from read_parquet({files!r}) semi join u using(page_id);
create temp table evidence as select a.page_id,a.route,a.prior_code,a.last_space,a.last_event,a.jan_ns,a.dec_ns,
 a.jan_rev,a.jan_size,a.jan_redirect,a.same_pair,a.edit_rev,a.proposed_ts,a.proposed_hash,a.proposed_parent,
 h.nbytes edit_size,h.at_head,h.ns edit_ns,h.ts edit_ts,h.parent edit_parent,h.content_hash edit_hash,
 h.rev head_rev,a.edit_title=a.last_title same_name,a.period_changes,a.distinct_spaces,
 s.ts stub_ts,s.rev stub_rev,s.parent stub_parent,i.records,i.edits,i.bad_clock,i.main_or_null,
 d.old_id,d.log_id deletion,m.log_id movement,m.destination_edit,m.no_redirect,coalesce(f.later,0) later,
 (i.records=1 and i.edits=0 and a.jan_ns is null and a.dec_ns is null and a.after_dec=1 and
    a.before_guard=0 and a.births=1 and s.page_id is null and a.n_at_last=1) is true lone_create,
 (a.last_space>0 and a.last_space=a.edit_space and h.ns=a.last_space and h.title=a.last_title
    and h.rev=a.edit_rev and h.ts=a.last_event and h.at_head=1 and h.content_hash is not null and h.nbytes>0
    and i.main_or_null=0 and i.lifecycle=0 and a.distinct_spaces=1 and a.observed_space=a.last_space
    and (a.dec_ns is null or a.dec_ns=a.last_space) and (a.jan_ns is null or a.jan_ns=a.last_space)
    and ((a.jan_ns=a.last_space and a.dec_ns=a.last_space) or (a.births=1 and a.before_guard=0 and exists(
      select 1 from e v where v.page_id=a.page_id and v.entity='revision' and coalesce(v.parent,0)=0
        and v.ns=a.last_space and v.title=a.last_title and v.created=v.ts)))
    and s.page_id is null and a.full_title is not null and coalesce(f.contacts,0)=0 and i.bad_clock=0) is true nonmain,
 (a.route='hold_historical_disagreement' and a.same_pair and a.after_dec=0 and s.rev=a.jan_rev and s.nbytes=a.jan_size
    and not s.redirect and s.wiki and s.ts=a.last_event and s.ts<'2024-12-01' and h.rev=s.rev and h.ts=s.ts
    and h.nbytes=s.nbytes and h.at_head=1 and h.ns=0 and h.title=a.jan_title and h.title=a.last_title
    and h.content_hash is not null and coalesce(h.parent,0)=s.parent and coalesce(f.contacts,0)=0
    and o.page_id is null and a.prior_code<>'hold_historical_collision') is true stable_head
 from names a left join ids i using(page_id) left join heads h using(page_id) left join stub s using(page_id)
 left join at_delete d using(page_id) left join moves m using(page_id) left join flags f using(page_id)
 left join opponents o using(page_id)""")
assert one('select count(*),count(distinct page_id) from evidence')==(2994,2994)
assert one('select count(*) from evidence where page_id=old_id or (deletion is not null and movement is not null)')==(0,)
obj=dict(rows=2994,delete_pairs=one('select count(old_id) from evidence')[0],
  paired=rows("""select route,lone_create,count(*) from evidence where old_id is not null group by all order by 1,2"""),
  moves=rows("""select no_redirect,lone_create,destination_edit,count(*) from evidence where movement is not null group by all order by all"""),
  nonmain=one("select count(*) from evidence where nonmain")[0],stable=one("select count(*) from evidence where stable_head")[0],
  routes=counts('select route,count(*) from evidence group by 1'),draw_allowed=False)
out.mkdir()
dst=out/'evidence.parquet'
c.execute(f"copy (from evidence order by page_id) to '{dst}' (format parquet,compression zstd)")
obj['sha256']=digest(dst)
publish(obj,'固定 2994 页的期初前证据，辨别同秒异号删除、移动、非主空间和稳定版本，不直接改变样本',[dst])
