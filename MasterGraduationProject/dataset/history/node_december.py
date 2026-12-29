"""Cross-check December identity and diagnose missing history. Never add members using this snapshot alone."""
ref=Path('rosters/dec01/roster_verified.json')
assert digest(ref)==arg['december']
meta=read(ref)
assert meta['complete'] and meta['source']=='4ee887dbc7fa0bded6a393f9e32cd455cbeb8214'
assert digest(Path('openingDisputes68/ledger.parquet'))==arg['ledger']
assert digest(Path('bodyMatch68/matched.parquet'))==arg['body']
files=[]
for name,h in meta['parts'].items():
    p=ref.parent/name
    assert digest(p)==h
    files.append(str(p))
c.execute(f"""create temp table dec as from read_parquet({files!r});
  create view d as from 'openingDisputes68/ledger.parquet';
  create view heat as from 'revisedHeat07/heat.parquet';
  create temp table evidence as select r.page_id,d.code,coalesce(d.decision,'base') cohort,h.coverage,
     case when m.page_id is null then 'absent'
          when m.ns is distinct from 0 then 'non_main'
          when m.title is distinct from r.title then 'different_or_unresolved_title'
          when m.is_redirect or not m.is_wikitext or m.nbytes<=0 then 'other_role'
          when m.rev=r.rev and m.nbytes=r.nbytes then 'same_revision_size'
          when m.rev=r.rev then 'size_conflict' else 'same_identity' end finding,
     m.ns dec_ns,m.rev dec_rev,m.nbytes dec_size,m.is_redirect dec_redirect
    from r left join d using(page_id) left join heat h on h.page_id=r.page_id
    left join dec m on m.page_id=r.page_id where h.page_id is not null or d.page_id is not null""")
assert one("select count(*),count(distinct page_id),count(*) filter(ns=0) from dec")== (meta['rows'],meta['rows'],meta['main'])
assert digest(Path('revisedHeat07/heat.parquet'))==read('revisedHeat07/audit.json')['sha256']
assert one("select count(*),count(distinct page_id) from evidence")== (6969757+4402+4994,)*2
obj=dict(roster_rows=meta['rows'],roster_main=meta['main'],footer=meta['dump_footer'],
    profile=rows('select cohort,coverage,finding,count(*) from evidence group by 1,2,3 order by 1,2,3'),
    unresolved=rows("select code,finding,count(*) from evidence where cohort='hold' group by 1,2 order by 1,2"),
    stable_changes=one("""select count(*) from evidence where coverage='stable'
        and finding not in ('same_identity','same_revision_size')""")[0])
out.mkdir()
file=out/'december.parquet'
c.execute(f"copy evidence to '{file}' (format parquet,compression zstd)")
obj['sha256']=digest(file)
publish(obj,'对照窗口前名册，单列无变更记录但身份、角色、长度存疑的页面，保留原争议',[file])
