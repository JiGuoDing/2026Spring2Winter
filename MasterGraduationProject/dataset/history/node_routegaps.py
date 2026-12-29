"""Account for missing opening evidence by archive availability, without changing file priority."""
for name,path,k in [('flags',f'lifecross{n}/flags.parquet','cohort'),
                    ('pages',f'childguard{n}/combined.parquet','provisional')]:
    assert digest(Path(path))==arg[k]
    c.execute(f"create view {name} as from '{path}'")
c.execute("create temp table archive_ranges(lo bigint,hi bigint,bucket varchar)")
c.executemany("insert into archive_ranges values (?,?,?)",arg['intervals'])
pieces=','.join(str(int(v)) for v in arg['pieces'])
c.execute(f"""create temp table needs as
 select page_id,'unresolved' role_name,rev is not null has_tip,edits,history_edits from flags
 union all select page_id,'pending',false,null,null from pages where body='not_covered';
 create temp table diagnostic as select t.*,
 case when t.page_id in ({pieces}) then 'revision_piece'
 when r.hi is null or t.page_id>r.hi then 'no_interval' else r.bucket end status
 from needs t asof left join archive_ranges r on t.page_id>=r.lo""")
assert one("select count(*),count(distinct page_id) from diagnostic")== (arg['fixed_count']+arg['pending_count'],)*2
assert one("select count(*) from diagnostic where has_tip and status<>'integrated'")== (0,)
obj=dict(groups=rows("""select role_name,has_tip,status,count(*),countif(edits>0),countif(history_edits>0)
 from diagnostic group by all order by 1,2,3"""),draw_allowed=False,eligibility_changed=False)
out.mkdir()
p=out/'fixed.parquet'
c.execute(f"copy (from diagnostic where role_name='unresolved' order by page_id) to '{p}' (format parquet,compression zstd)")
obj['sha256']=digest(p)
publish(obj,'分开计数有档案范围但无期初记录、尚待处理、跨卷修订页及无可见区间的页号，不改变顺序',[p])
