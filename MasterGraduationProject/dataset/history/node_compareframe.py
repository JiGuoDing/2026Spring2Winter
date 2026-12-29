"""Test locked decisions on a later roster. Never infer earlier eligibility here."""
for f,k in [(f'reframe{n}/reviewed.parquet','final'),(f'reframe{n}/detail.parquet','detail')]:
    assert digest(Path(f))==arg[k]
pin=Path('rosters/feb01/roster_verified.json')
assert digest(pin)==arg['feb'] and read(pin)['complete']
parts=[]
for name,h in read(pin)['parts'].items():
    p=pin.parent/name
    assert digest(p)==h
    parts.append(str(p))
c.execute(f"""create temp table fixed as select a.*,b.finding from 'reframe{n}/detail.parquet' a
 join 'reframe{n}/reviewed.parquet' b using(page_id);
 create temp table feb as from read_parquet({parts!r}) semi join fixed using(page_id);
 create temp table compared as select a.page_id,a.finding,a.reason,a.rev,f.rev exported,
    case when f.page_id is null then 'missing' when f.ns<>0 then 'other_space'
    when f.is_redirect then 'redirect' when f.is_wikitext and f.nbytes>0 then 'text' else 'other' end role_seen,
    f.rev=a.rev and f.nbytes=a.nbytes same_version
    from fixed a left join feb f using(page_id)""")
assert one('select count(*),count(distinct page_id) from compared')==(2994,2994)
obj=dict(roles=rows("""select finding,role_seen,count(*),countif(same_version) from compared group by all order by 1,2"""),
   isolated=counts("""select role_seen,count(*) from compared where reason in ('delete_peer_only','move_peer_only') group by 1"""),
   movements=counts("select role_seen,count(*) from compared where reason='move_target_redirect' group by 1"),
   contradictions=counts("""select reason,count(*) from compared where (finding='outside' and role_seen='text')
      or (finding='text_checked' and role_seen<>'text') group by 1"""),
   denominator=2994,used_for_selection=False,draw_allowed=False)
out.mkdir()
dst=out/'compared.parquet'
c.execute(f"copy compared to '{dst}' (format parquet,compression zstd)")
obj['sha256']=digest(dst)
publish(obj,'在更新清单固定后独立核查二月名册，只记录分歧，禁止反向决定资格',[dst])
