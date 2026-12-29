"""Out-of-window falsification table only. No writes to candidate or eligibility tables."""
assert digest(Path('closeout156/resolved.parquet'))==arg['closeout']
pin=Path('rosters/feb01/roster_verified.json')
assert digest(pin)==arg['feb'] and read(pin)['complete']
parts=[]
for name,h in read(pin)['parts'].items():
    p=pin.parent/name
    assert digest(p)==h
    parts.append(str(p))
c.execute(f"""create view fixed as from 'closeout156/resolved.parquet';
 create temp table feb as from read_parquet({parts!r}) semi join fixed using(page_id);
 create temp table compared as select a.page_id,a.reason,a.rev,f.rev exported,
    case when f.page_id is null then 'missing' when f.ns<>0 then 'other_space'
    when f.is_redirect then 'redirect' when f.is_wikitext and f.nbytes>0 then 'text' else 'other' end role_seen,
    case when f.page_id is null or a.rev is null then null
    else f.rev=a.rev and f.nbytes=a.nbytes end same_version
    from fixed a left join feb f using(page_id)""")
assert one('select count(*),count(distinct page_id) from compared')==(2994,2994)
obj=dict(roles=rows("""select reason,role_seen,count(*),countif(same_version) from compared group by all order by 1,2"""),
   isolated=counts("""select role_seen,count(*) from compared where reason in ('delete_peer_only','move_peer_only') group by 1"""),
   contradictions=counts("""select reason,count(*) from compared where (reason in ('xml_redirect','xml_nonmain','roster_nonmain') and role_seen='text')
      or (reason='moved_then_text' and role_seen<>'text') group by 1"""),
   denominator=2994,used_for_selection=False,draw_allowed=False)
out.mkdir()
dst=out/'compared.parquet'
c.execute(f"copy compared to '{dst}' (format parquet,compression zstd)")
obj['sha256']=digest(dst)
publish(obj,'只用二月名册事后检验已锁定的分类，禁止倒推抽样成员',[dst])
