"""Reopen exclusions inconsistent with both pre-opening main-namespace rosters. Never add candidates."""
for f,k in [(f'childguard{n}/reviewed.parquet','final'),(f'childguard{n}/combined.parquet','combined'),
 ('integrate228/reviewed.parquet','fixed'),(f'queues{n}/todo.parquet','queue'),('heldIdentity72/held.parquet','held'),
 ('childguard252/reviewed.parquet','previous'),(f'population/xml{n}_months18.parquet','current'),
 (f'integrate{n}/decisions.parquet','decisions')]:
    assert digest(Path(f))==arg[k]
c.execute(f"""create view b as from 'childguard{n}/combined.parquet';
 create view reviewed as from 'childguard{n}/reviewed.parquet';
 create view q as from 'queues{n}/todo.parquet';
 create temp table reopen as select r.page_id,h.dec_rev,h.jan_rev,h.last_space,h.last_event,
   x.rev,x.ts,x.parent,x.kind,d.reason from reviewed r join 'heldIdentity72/held.parquet' h using(page_id)
   left join 'population/xml{n}_months18.parquet' x using(page_id)
   left join 'integrate{n}/decisions.parquet' d using(page_id)
 where r.finding='outside' and h.jan_ns=0 and h.dec_ns=0 and not h.jan_redirect and not h.dec_redirect;
 create temp table reviewed_safe as select a.page_id,a.finding raw_finding,
   if(z.page_id is not null,'unresolved',a.finding) finding,p.finding as prior,
   f.finding='unresolved' in_fixed from reviewed a join 'childguard252/reviewed.parquet' p using(page_id)
   join 'integrate228/reviewed.parquet' f using(page_id) left join reopen z using(page_id);
 create temp table todo_safe as select u.page_id,q.page_id is not null original_queue,
   z.page_id is not null recheck_exclusion,r.in_fixed from (select page_id from q union select page_id from reopen) u
   left join q using(page_id) left join reopen z using(page_id) left join reviewed_safe r using(page_id)""")
assert one('select count(*),count(distinct page_id),countif(in_fixed) from reviewed_safe')==(4994,4994,2348)
assert one("select count(*) from todo_safe join b using(page_id)")== (0,)
assert one("select count(*) from reviewed_safe anti join todo_safe using(page_id) where finding='unresolved'")== (0,)
assert one("select count(*) from reviewed_safe where finding<>raw_finding and raw_finding<>'outside'")== (0,)
assert one("select count(*) from reviewed_safe r join b using(page_id) where r.finding is distinct from b.body")== (0,)
obj=dict(exclusions=one("select count(*) from reviewed where finding='outside'")[0],
 reasons=counts('select reason,count(*) from reopen group by 1'),reopened=one('select count(*) from reopen')[0],
 fixed=counts('select finding,count(*) from reviewed_safe where in_fixed group by 1'),
 original_1909=counts("select finding,count(*) from reviewed_safe where in_fixed and prior='unresolved' group by 1"),
 disputes=counts('select finding,count(*) from reviewed_safe group by 1'),
 transitions=rows("select prior,finding,count(*) from reviewed_safe where in_fixed group by 1,2 order by 1,2"),
 queue=one('select count(*) from todo_safe')[0],pre_cutoff_only=True,changed_candidates=False,draw_allowed=False)
assert sum(obj['original_1909'].values())==1909
out.mkdir()
files=[]
for tbl in ['reopen','reviewed_safe','todo_safe']:
    dst=out/(tbl+'.parquet')
    c.execute(f"copy (from {tbl} order by page_id) to '{dst}' (format parquet,compression zstd)")
    obj[tbl+'_sha256']=digest(dst)
    files.append(dst)
publish(obj,'复核两期均为普通正文的排除项。冲突退回待核，仅扩充证据队列，不改动抽样候选或分层',files)
