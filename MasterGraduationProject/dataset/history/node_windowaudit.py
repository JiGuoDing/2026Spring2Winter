"""Rebuild denominators, edge effects and staged computations from the pinned daily facts."""
import hashlib
for file,key,h in [
 ('windowcalc564/ledger','ledger',arg['ledger']),
 ('febdays540/traffic','traffic',arg['days']['traffic']['sha256']),
 ('febdays540/edits','edits',arg['days']['edits']['sha256']),
 ('febreplay540/snapshots','snapshots',arg['outputs']['snapshots'])]:
    path=Path(file+'.parquet')
    assert digest(path)==h
    c.execute(f"create view {key} as from '{path}'")
assert one("""select count(*),count(distinct (arrival_day,config,task)),
 countif(answer_sha256 is distinct from reference_sha256) from ledger""")== (448,448,0)
c.execute("""create temp table grid as select config,arrival_day,window_start,window_stop,
 complete_pages,(window_stop-window_start)//2 half_width,result_rows k
 from snapshots where query='growth_top';
 create temp table obs as select g.config,g.arrival_day,t.page_id,t.day_utc,t.visits
 from grid g join traffic t on t.day_utc>=g.window_start and t.day_utc<g.window_stop
 and t.ready<=g.arrival_day;
 create temp table moments as select g.config,g.arrival_day,t.page_id,min(t.ts::date) d
 from grid g join edits t on t.ts>=g.window_start and t.ts<g.window_stop group by all;
 create temp table neighbors as select m.*,g.window_start,g.window_stop,a.visits before_n,b.visits after_n
 from moments m join grid g using(config,arrival_day)
 left join obs a on m.config=a.config and m.arrival_day=a.arrival_day and m.page_id=a.page_id and a.day_utc=m.d-1
 left join obs b on m.config=b.config and m.arrival_day=b.arrival_day and m.page_id=b.page_id and b.day_utc=m.d+1;
 create temp table complete as select config,arrival_day,page_id,
 sum(visits) filter(where day_utc<window_start+half_width::int) a,
 sum(visits) filter(where day_utc>=window_start+half_width::int) b
 from obs join grid using(config,arrival_day) group by config,arrival_day,page_id,half_width
 having count(*)=2*half_width;
 create temp table ranked as select *,row_number() over(partition by config,arrival_day order by a desc,page_id) earlier,
 row_number() over(partition by config,arrival_day order by b desc,page_id) later from complete""")
assert one("select count(*) from grid")== (56,)
assert one("""select count(*) from ledger l join grid g using(config,arrival_day)
 where (l.window_start,l.window_stop) is distinct from (g.window_start,g.window_stop)
 or g.window_stop<>g.arrival_day-1 or (task='peak_overlap' and result_rows<>complete_pages)""")== (0,)
checks=0
for idx,day,den,k in rows("select config,arrival_day,complete_pages,k from grid order by config,arrival_day"):
    where=f"config={idx} and arrival_day=date '{day}'"
    assert one("select count(*) from ranked where "+where)==(den,)
    assert k==arg['cases'][idx]['k']
    for task,sql in [
      ('rank_turnover',f"""select page_id,earlier,later from ranked where {where}
        and ((earlier<={k} and later>{k}) or (earlier>{k} and later<={k})) order by page_id"""),
      ('edit_neighbors',f"""select page_id,strftime(d,'%Y-%m-%d'),before_n,after_n,after_n-before_n
        from neighbors where {where} order by page_id""")]:
        result=rows(sql)
        fp=hashlib.sha256(json.dumps(result,separators=(',',':')).encode()).hexdigest()
        assert one(f"select result_rows,answer_sha256 from ledger where {where} and task='{task}'")== (len(result),fp)
        checks+=1
assert checks==112
obj=dict(staged=checks,draw_allowed=False,production=False,
 gaps=rows("""select config,count(*),countif(before_n is null or after_n is null),
 countif(d=window_start or d=window_stop-1),
 countif(d>window_start and d<window_stop-1 and (before_n is null or after_n is null))
 from neighbors group by config order by 1"""),
 transitions=rows("""with x as (select *,lag(answer_sha256) over(partition by config,task order by arrival_day) p from ledger)
 select config,task,count(p),countif(p<>answer_sha256) from x group by all order by 1,2"""))
for idx,total,gaps,edge,missing in obj['gaps']:
    assert edge+missing==gaps
    assert one(f"select sum(result_rows),sum(unknown_delta) from ledger where config={idx} and task='edit_neighbors'")== (total,gaps)
publish(obj,'以日历与历史事实分步核对榜单进出及首次编辑相邻日，区分窗口截断和内部缺项')
