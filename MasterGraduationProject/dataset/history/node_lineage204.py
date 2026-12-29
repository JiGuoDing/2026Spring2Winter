"""Use archived metadata to date exact versions. No inferred history for another page ID."""
directory=Path('stub16' if arg['parts']==16 else 'stub23')
pin=directory/'info.json'
assert digest(pin)==arg['stub']
info=read(pin)
assert info['parsed']==len(info['parts'])==arg['parts']
assert digest(directory/'ids.txt')==info['targets'] and digest(directory/'files.json')==info['pins']
files=[]
for i in range(1,arg['parts']+1):
    name=f'subset{i:02}.jsonl.gz'
    f=directory/name
    assert digest(f)==info['parts'][name]['sha256']
    files.append(str(f))
for path,k in [(f'ancestry{n}/ownership.parquet','ancestry'),(f'refresh{n}/revised.parquet','updated'),
    ('strata108/strata.parquet','strata'),(f'refresh{n}/review.parquet','revised_review'),
    ('heldIdentity72/held.parquet','held'),(f'population/xml{n}_months18.parquet','current')]:
    assert digest(Path(path))==arg[k]
c.execute(f"""create temp table m as from read_json({files!r},format='newline_delimited',
   columns={{page_id:'BIGINT',rev:'BIGINT',title:'VARCHAR',ns:'INTEGER',redirect:'BOOLEAN',parent:'BIGINT',
   ts:'TIMESTAMP',nbytes:'BIGINT',digest:'VARCHAR',model:'VARCHAR'}});
 create view flags as from 'ancestry{n}/ownership.parquet';
 create temp table u as select p.page_id,p.rev,p.nbytes,p.title,p.owner_flag,p.body,s.source_type
    from 'refresh{n}/revised.parquet' p join 'strata108/strata.parquet' s using(page_id,rev)
    where s.recency='unknown';
 create temp table dated as select u.*,m.ts,m.parent,m.digest,
   case when u.owner_flag then 'owner_review'
    when m.page_id is null then 'no_record'
    when m.rev is distinct from u.rev then 'another_version'
    when m.ns is distinct from 0 or m.redirect is distinct from false or m.title is distinct from u.title
     or m.model is distinct from 'wikitext' or m.nbytes is distinct from u.nbytes
     or m.digest is null or length(m.digest)<>31 or m.ts is null then 'attributes'
    when m.ts>='2024-11-03' then 'recent_without_event'
    when x.page_id is not null and (m.digest is distinct from x.digest or m.ts is distinct from x.ts or
         m.parent is distinct from x.parent or m.rev is distinct from x.rev) then 'xml_disagrees'
    else 'older_exact' end assessment
   from u left join m using(page_id)
   left join 'population/xml{n}_months18.parquet' x on x.page_id=u.page_id;
 create temp table check_owner as select a.page_id,a.event_owner,a.rev,a.path_class,
   case when m.page_id is null then 'no_record' when m.rev is distinct from a.rev then 'another_version'
    when m.ts is distinct from a.ts or m.digest is distinct from a.content_hash or m.parent is distinct from a.parent
      or m.nbytes is distinct from a.nbytes then 'different_metadata'
    when m.title is distinct from a.title or m.ns is distinct from 0 or m.redirect is distinct from false
      or m.model is distinct from 'wikitext' then 'same_content_other_role'
    else 'same_content_same_role' end assessment,b.rev=a.rev competing_version
   from flags a left join m on m.page_id=a.page_id left join m b on b.page_id=a.event_owner;
 create temp table unresolved as select t.page_id,h.reason,
    case when m.page_id is null then 'no_record' when m.rev=h.jan_rev and m.nbytes=h.jan_size and m.ns=h.jan_ns
      and m.redirect=h.jan_redirect and m.title=h.jan_title then 'matches_january' else 'other' end january
   from 'refresh{n}/review.parquet' t join 'heldIdentity72/held.parquet' h using(page_id)
   left join m using(page_id) where t.finding='unresolved'""")
assert one("select count(*),count(distinct page_id),count(*)filter(ts is null or ts>='2025-02-01') from m")== (info['selected'],info['selected'],0)
assert one("select count(*),count(distinct page_id) from check_owner")== (173,173)
pending=one(f"select count(*) from 'refresh{n}/review.parquet' where finding='unresolved'")[0]
assert one("select count(*),count(distinct page_id) from unresolved")== (pending,pending)
total=one("select count(*) from u")[0]
assert one("select count(*),count(distinct page_id) from dated")== (total,total)
categories=counts('select assessment,count(*) from dated group by 1')
assert categories['owner_review']==one(f"select count(*) from 'refresh{n}/revised.parquet' where owner_flag")[0]
assert categories['owner_review']==one('select count(*) from flags semi join u using(page_id,rev)')[0]
obj=dict(observed=info['selected'],source_parts=arg['parts'],complete_input=arg['parts']==27,
    unknown_before=total,date_checks=categories,still_unknown=total-categories.get('older_exact',0),
    dates_by_year=rows("select year(ts),count(*) from dated where assessment='older_exact' group by 1 order by 1"),
    owner_checks=counts("select assessment,count(*) from check_owner group by 1"),
    competing_same_version=one("select count(*) from check_owner where competing_version")[0],
    unresolved=counts("select january,count(*) from unresolved group by 1"),
    membership_changed=False,draw_allowed=False)
out.mkdir()
paths=[]
for table in ('dated','check_owner','unresolved'):
    dst=out/(table+'.parquet')
    c.execute(f"copy {table} to '{dst}' (format parquet,compression zstd)")
    obj[table+'_sha256']=digest(dst)
    paths.append(dst)
publish(obj,'核对公开修订元数据与候选身份，仅对原页同版本补记时间，保留身份冲突与未决记录，未纳入正文计数',paths)
