"""Rebuild the output-digest stream from immutable logs without consulting dependency decisions."""
for fname,h in [('febversions540/versions',arg['versions']),('bizsource420/sources',arg['facts']['sources']['sha256']),
 ('febdays540/traffic',arg['days']['traffic']['sha256']),('febdays540/edits',arg['days']['edits']['sha256']),
 *[('febreplay540/'+k,v) for k,v in arg['outputs'].items()]]:
    path=Path(fname+'.parquet')
    assert digest(path)==h
    c.execute(f"create view {path.stem} as from '{path}'")
assert one("select count(*)-count(distinct ts),countif(ts=ts::date::timestamp) from versions")== (0,0)
c.execute("""create temp table stream as
with unioned as (
 select config,query,arrival_day::timestamp as time_key,answer_sha256,null as changed,null as refresh,
        null::bigint page_id, null::bigint rev, true as rolled from snapshots
 union all
 select config,query,ts,answer_sha256,changed,refresh,page_id,rev,false from comparisons
)
select *,lag(answer_sha256) over(partition by config,query order by time_key) as prev_hash from unioned;
create temp table classified as
 select s.*,s.prev_hash<>s.answer_sha256 as differs,v.previous_state,v.state,v.zero_changed,
 v.ref_changed,v.bytes_changed
 from stream s left join versions v on s.time_key=v.ts and s.page_id=v.page_id and s.rev=v.rev;
create temp table changes as
 select config,query,countif(not rolled) as events,countif(rolled and differs) as boundaries,
 countif(not rolled and differs) as edits,countif(not rolled and refresh) as refreshes,
 countif(not rolled and differs and not refresh) as missed,
 countif(not rolled and differs and previous_state='known' and state='known' and not zero_changed) as same_zero,
 countif(not rolled and differs and (previous_state<>'known' or state<>'known')) as involving_unknown
 from classified group by config,query""")
assert one("""select count(*) from classified where not rolled and
  (state is null or prev_hash is null or changed is distinct from differs)""")== (0,)
checks=rows('from changes order by config,query')
assert len(checks)==10
for idx,tag,events,boundaries,edits,refreshes,missed,_,_ in checks:
    totals=arg['summary'][idx][tag]
    assert [events,boundaries,edits,refreshes,missed]==[totals[k] for k in ('events','window_changes','changed','invalidated','errors')]
assert one("""select count(*) from snapshots where window_stop<>arrival_day-1
 or window_stop-window_start<>case when config=0 then 14 else 6 end""")== (0,)
assert one("select count(*),count(distinct (config,query,arrival_day)) from snapshots")== (280,280)
assert one("""select count(*) from snapshots s join traffic t on t.day_utc>=s.window_start
 and t.day_utc<s.window_stop where s.query='growth_top' and t.ready>s.arrival_day::timestamp""")== (0,)
samples=rows("""with history as (
 select v.*,lag(v.ref_count) over (partition by v.page_id order by v.ts) prev_count,
 row_number() over (partition by v.page_id order by v.ts) seq from versions v
), detail as (
 select a.config,cast(h.ts as varchar) stamp,h.page_id,h.parent,h.rev,
 case when h.seq=1 then s.ref_count else h.prev_count end old_count,h.ref_count new_count
 from classified a join history h using(page_id,rev) left join sources s on h.page_id=s.page_id
 where a.query='rank_then_check' and a.differs and h.zero_changed=false
)
select * from detail qualify row_number() over (partition by config order by stamp,page_id)=1 order by config""")
obj=dict(events=checks,examples=samples,empty=rows("""select config,query,countif(result_rows=0),min(complete_pages),max(complete_pages)
 from snapshots group by config,query order by config,query"""),production=False,draw_allowed=False)
publish(obj,'按有序结果摘要重建两类变更统计，核对日快照可见性、空结果和零值状态未变的明细')
