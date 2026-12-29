"""Use Feb 1 only after freezing all decisions. No candidate writes or input to earlier stages."""
for path,k in [(f'bridgegap{n}/reviewed.parquet','final'),(f'bridgegap{n}/decisions.parquet','verdicts')]:
    assert digest(Path(path))==arg[k]
pin=Path('rosters/feb01/roster_verified.json')
assert digest(pin)==arg['feb'] and read(pin)['complete']
parts=[]
for name,h in read(pin)['parts'].items():
    p=pin.parent/name
    assert digest(p)==h
    parts.append(str(p))
c.execute(f"""create view d as from 'bridgegap{n}/decisions.parquet';
 create temp table feb as from read_parquet({parts!r}) semi join d using(page_id);
 create temp table comparison as select d.page_id,d.prior,d.reason,d.finding,d.rev,f.rev export_rev,
    case when f.page_id is null then 'missing' when f.ns<>0 then 'other_space'
         when f.is_redirect then 'redirect' when f.is_wikitext and f.nbytes>0 then 'text' else 'other' end role_seen,
    f.rev=d.rev and f.nbytes=d.nbytes same_version,
    f.title=d.title same_name from d left join feb f using(page_id);
 create temp table compare as select *,case
   when finding='outside' then role_seen='text'
   when finding='unresolved' then null else role_seen<>'text' end eligibility_conflict from comparison""")
assert one("select count(*),count(distinct page_id) from compare")== (one("select count(*) from d")[0],)*2
assert one(f"""select count(*) from d join 'bridgegap{n}/reviewed.parquet' z using(page_id)
    where d.finding is distinct from z.finding""")== (0,)
obj=dict(roles=rows("""select finding,role_seen,count(*),countif(same_version),countif(same_name) from compare group by all order by 1,2"""),
    accepted=rows("""select finding,role_seen,count(*),countif(same_version) from compare where finding in ('text_checked','not_covered') group by all order by 1,2"""),
    conflicts=counts('select reason,count(*) from compare where eligibility_conflict group by 1'),
    withheld=one("select count(*) from compare where finding='unresolved'")[0],
    tested=one("select count(*) from compare where eligibility_conflict is not null")[0],
    used_for_selection=False,draw_allowed=False)
out.mkdir()
p=out/'comparison.parquet'
c.execute(f"copy compare to '{p}' (format parquet,compression zstd)")
obj['sha256']=digest(p)
publish(obj,'用期初后名册独立核验已固定的一月名册与后续存续结论，不改变成员或热度',[p])
