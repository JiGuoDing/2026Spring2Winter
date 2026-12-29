"""Keep ambiguous and partial pages visible. This labels sensitivity, never makes a sample."""
assert n in (7,60)
p=Path(f'revisedHeat{n:02}/heat.parquet')
assert digest(p)==arg['heat']
c.execute(f"create view heat as from '{p}'")
if n==60:
    check=Path('decemberIdentity/december.parquet')
    assert digest(check)==arg['anchor']
    c.execute(f"create view tested as select h.*,d.finding from heat h left join '{check}' d using(page_id)")
    assert one("select count(*) from tested where finding is null")[0]==0
else:
    c.execute("create view tested as select h.*,'pending' finding from heat h")
c.execute(f"""create macro b(x) as case when x=0 then 0 when x<{n} then 1 when x<{10*n} then 2 when x<{100*n} then 3 else 4 end;
create temp table audit as with s as (
    select page_id,cohort,coverage,observed_days,active_days,id_band,exact_band,b(id_visits+missing_title_id) alt_band,
      case when nbytes<4096 then 0 when nbytes<65536 then 1 else 2 end size_group,
      other_owner>0 conflicting_owner,missing_title_id>0 unlinked_title,
      exact_band<>id_band title_effect,b(id_visits+missing_title_id)<>id_band missing_effect,finding
      from tested)
    select *,case when coverage='partial' then 'partial'
      when coverage<>'stable' or finding not in ('pending','same_identity','same_revision_size') then 'anchor_uncertain'
      when conflicting_owner then 'conflicting_owner'
      when title_effect or missing_effect then 'sensitive'
      else 'robust' end evidence from s""")
assert one('select count(*),count(distinct page_id) from audit')==(6969757,6969757)
assert one("""select count(*) from audit where evidence='robust' and
  (observed_days<>%d or exact_band is null or exact_band<>id_band or alt_band<>id_band or conflicting_owner)"""%n)==(0,)
stat=counts("select evidence,count(*) from audit group by 1")
matrix=rows("select evidence,id_band,count(*) from audit group by 1,2 order by 1,2")
overlap=rows("""select title_effect,missing_effect,conflicting_owner,count(*) from audit
   where coverage='stable' group by 1,2,3 order by 1,2,3""")
obj=dict(counts=stat,overlap=overlap,by_band=matrix,
    by_cohort=rows("select cohort,evidence,count(*) from audit group by 1,2 order by 1,2"),
    by_size=rows("select size_group,evidence,count(*) from audit group by 1,2 order by 1,2"),
    full_window=n==60,final_frame=False)
out.mkdir()
dst=out/'sensitivity.parquet'
c.execute(f"copy audit to '{dst}' (format parquet,compression zstd)")
obj['sha256']=digest(dst)
publish(obj,'比较三种归属口径并核对身份冲突，保留无法完整观测的页面',[dst])
