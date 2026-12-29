"""Independent closure check. Keep evidence after the cutoff out of queue decisions."""
for tag,k,f in [('b','proof','blockaudit636/proof'),('a','evidence','ownertrace612/evidence'),
        ('late','posts','ownertrace612/after_cutoff'),('checks','anchors','missingtrace612/owner_checks'),
        ('q','queue','gapreview636/unified')]:
    p=Path(f+'.parquet')
    assert digest(p)==arg[k]
    c.execute(f"create view {tag} as from '{p}'")
for tag,h in arg['latest'].items():
    p=Path('gapfollow636')/(tag+'.parquet')
    assert digest(p)==h
    c.execute(f"create view t_{tag} as from '{p}'")
assert digest(Path('partitions/events/2025-01.parquet'))==arg['months']['2025-01']
assert digest(Path('heldIdentity72/held.parquet'))==arg['held']
c.execute("""create temp table focus as
 select page_id,'tracked' scope_name from t_conflicts union all select page_id,'new' from t_added
 union all select page_id,'competing' from b;
 create temp table kept as select f.*,q.reason from focus f left join q using(page_id);
 create temp table exceptions as select a.page_id,a.event_id,e.ns,e.entity,e.action,count(*) event_count
 from a join b using(page_id) join 'partitions/events/2025-01.parquet' e on e.page_id=a.event_id
 where e.ts>='2025-01-22' and e.ts<'2025-02-01' group by all;
 create temp table additions as select a.page_id,h.jan_rev,h.dec_rev,h.prior_code,
 count(e.page_id) events,countif(e.page_id is not null and e.ns is null) unknown_ns,
 countif(e.entity='revision') edits,countif(e.action='move' and e.entity='page') moves,
 min(e.ts) first_at,max(e.ts) last_at
 from t_added a join 'heldIdentity72/held.parquet' h using(page_id)
 left join t_additional_events e using(page_id) group by all""")
assert one("select count(*),count(distinct page_id),count(reason) from kept")== (968,968,968)
assert one("select coalesce(sum(event_count),0) from exceptions")==one("select sum(rival_events) from b")
assert one("select count(*) from additions")== (2,)
assert one("select count(*) from t_checks anti join kept using(page_id)")== (0,)
obj=dict(eligibility_changed=False,draw_allowed=False,post_used_for_selection=False,
   queue=rows("select scope_name,reason,count(*) from kept group by 1,2 order by 1,2"),
   exceptions=rows("from exceptions order by all"),
   comparison_only=rows("""select l.exact_candidate,b.rival_events,count(*) from b join late l using(page_id)
   group by 1,2 order by 1,2"""),
   added=rows("""select page_id,prior_code,jan_rev,dec_rev,events,unknown_ns,edits,moves,
       cast(first_at as varchar),cast(last_at as varchar) from additions order by page_id"""),
   ownership=one("""select count(distinct page_id),count(distinct holder_id) from checks where foreign_n=1 and linked=1"""))
publish(obj,'复核 914 个原缺项、2 个新增缺项与 52 个异号候选的去重与队列归属，期初后名册仅单列对照')
