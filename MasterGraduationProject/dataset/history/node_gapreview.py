"""Provisional supplement for ownership, incomplete metadata and name discrepancies. No member changes."""
for tag,src in [('audit_rows','gapstrict588/check'),('problem','revtransfer588/review'),
                ('comparison','population/xml612_months18'),('frame',f'childguard{n}/combined'),
                ('todo',f'exclusion{n}/todo_safe')]:
    assert digest(Path(src+'.parquet'))==arg[tag]
    c.execute(f"create view {tag} as from '{src}.parquet'")
c.execute("""create temp table reviewed as
 select a.*,f.page_id is not null in_frame,f.rev=a.rev still_current,f.body,t.page_id is not null queued,
 p.page_id is not null owner_confirmed,x.page_id xml_id,x.page_id=a.owner_id as same_xml_owner,
 case when a.result='other' then 'owner_conflict'
      when a.result<>'matched' or a.hash_present is not true then 'metadata_incomplete'
      when a.matching_name is not true then 'check_name_or_namespace'
      else 'missing_text_only' end reason
 from audit_rows a left join frame f using(page_id)
 left join todo t on a.page_id=t.page_id left join problem p on a.page_id=p.page_id and a.rev=p.rev
 left join comparison x on x.rev=a.rev""")
assert one("select count(*),count(distinct page_id) from reviewed")== (11926,11926)
assert one("select count(*) from reviewed where owner_confirmed is distinct from (reason='owner_conflict')")== (0,)
assert one("select count(*) from reviewed where in_frame and queued")== (0,)
c.execute("""create temp table supplemental as from reviewed where reason<>'missing_text_only' and in_frame and still_current;
 create temp table unified as select page_id,'base' reason from todo union all select page_id,reason from supplemental""")
size=one("select count(*) from todo")[0]
extra=one("select count(*) from supplemental")[0]
assert one("select count(*),count(distinct page_id) from unified")== (size+extra,size+extra)
obj=dict(base=size,extra=extra,total=size+extra,
 groups=rows("""select reason,count(*),countif(queued),countif(in_frame and still_current),
 countif(in_frame and still_current and body='text_checked'),countif(same_xml_owner),
 countif(same_length is null),countif(hash_present is not true),countif(latest_time is true)
 from reviewed group by reason order by reason"""),
 draw_allowed=False,eligibility_changed=False,reference=588)
out.mkdir()
files=[]
obj['tables']={}
for name in ['reviewed','supplemental','unified']:
    dest=out/(name+'.parquet')
    c.execute(f"copy (from {name} order by page_id) to '{dest}' (format parquet,compression zstd)")
    files.append(dest)
    obj['tables'][name]=digest(dest)
publish(obj,'补充修订归属、元数据缺项及名称或命名空间差异，逐页去重并保留原始候选清单',[*files])
