"""Distinguish missing main-namespace anchors, observed moves and gaps in parent evidence."""
for f,k in [(f'adjust{n}/combined.parquet','combined'),(f'pathcheck{n}/traces.parquet','trace'),
    ('population/jan22_31.parquet','events'),('rosters/jan23/roster_verified.json','jan'),('log27/log.jsonl.gz','log')]:
    assert digest(Path(f))==arg[k]
files=[]
for key,h in read('rosters/jan23/roster_verified.json')['parts'].items():
    path=Path('rosters/jan23')/key
    assert digest(path)==h
    files.append(str(path))
c.execute(f"""create temp table v as select t.*,p.title,p.last_day,p.visits,p.heat_band from 'pathcheck{n}/traces.parquet' t
 join 'adjust{n}/combined.parquet' p using(page_id,rev) where t.verdict not in ('linked','root_seen');
 create temp table j as from read_parquet({files!r}) semi join v using(page_id);
 create temp table e as from 'population/jan22_31.parquet' semi join v using(page_id);
 create temp table logs as select *,at_utc::timestamp t from read_json_auto('log27/log.jsonl.gz',sample_size=-1,format='newline_delimited')
   where kind='move' and at_utc::timestamp>='2025-01-22' and at_utc::timestamp<'2025-02-01';
 create temp table link as select a.page_id,m.ts,l.log_id,l.src,l.dst,l.associated,
   e.rev is not null and e.page_id=a.page_id revision_linked
   from v a join e m on a.page_id=m.page_id and m.entity='page' and m.action='move'
   join logs l on abs(epoch(m.ts-l.t))<=1 and a.title=l.dst
   left join e on e.entity='revision' and e.rev=l.associated;
 create temp table moves as select page_id,count(distinct log_id) log_count,
    count(distinct log_id) filter(revision_linked) rev_count from link group by 1;
 create temp table gap as select a.page_id,e.parent missing,e.ts from v a join e using(page_id)
   anti join (select rev from e where entity='revision') p on e.parent=p.rev
   where a.verdict='missing_intermediate' and e.entity='revision';
 create temp table res as select v.*,j.ns,j.rev j_rev,g.missing,
    exists(select 1 from e where e.page_id=v.page_id and e.entity='page' and e.action='move') moved,
    exists(select 1 from e where e.page_id=v.page_id and e.entity='page' and e.action='restore') restored,
    exists(select 1 from e where e.page_id=v.page_id and e.entity='revision' and j.rev=e.rev and j.nbytes=e.nbytes) roster_observed,
    coalesce(m.log_count,0) log_count,coalesce(m.rev_count,0) rev_count
    from v left join j using(page_id) left join gap g using(page_id) left join moves m using(page_id)""")
cnt=one('select count(*) from v')[0]
assert one('select count(*),count(distinct page_id) from res')==(cnt,cnt)
assert one("select count(*) from res where verdict='missing_intermediate' and missing is null")== (0,)
obj=dict(rows=cnt,flags='verdict flags pages moved linked_log linked_revision partial heat_assigned',
 review=rows("""select verdict,extra_flags,count(*),count(*)filter(moved),count(*)filter(log_count=1),
 count(*)filter(log_count=1 and rev_count=1),count(*)filter(last_day is not null),count(heat_band) from res group by all order by 1,2"""),
 columns='namespace pages moved restored unique_log revision_supported roster_at_boundary roster_in_chain unbridged',
 migration=rows("""select ns,count(*),count(*)filter(moved),count(*)filter(restored),count(*)filter(log_count=1),
  count(*)filter(log_count=1 and rev_count=1),count(*)filter(j_rev=missing),count(*)filter(roster_observed),
  count(*)filter(not coalesce(j_rev=missing,false) and not roster_observed)
  from res where verdict='missing_intermediate' group by ns order by ns"""),
 unresolved=one("""select count(*) from res where verdict='missing_intermediate'
  and not coalesce(j_rev=missing,false) and not roster_observed""")[0],
 changed_population=False,verified_full_history=False)
out.mkdir()
dst=out/'review.parquet'
c.execute(f"copy res to '{dst}' (format parquet,compression zstd)")
obj['sha256']=digest(dst)
publish(obj,'用一月名册及移动日志区分迁入、观察边界与待追溯前序版本，未将移动日志当作历史正文',[dst])
