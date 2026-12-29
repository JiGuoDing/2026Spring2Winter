"""Separate a verified XML tip from evidence of existence under the same title at cutoff."""
for key,p in [('classified','queueaudit564/classified'),('selected','queuehistory564/selected'),
 ('held72','heldIdentity72/held'),('reasons','bridgegap564/decisions'),('frame564','childguard564/combined')]:
    src=Path(p+'.parquet')
    assert digest(src)==arg[key]
    c.execute(f"create view {key} as from '{src}'")
c.execute("""create temp table same_tip as
 select a.page_id,a.rev,a.ts,a.nbytes,d.reason,h.last_event,h.last_space,
 coalesce(a.jan_rev=a.rev and a.dec_rev=a.rev and a.dec_ns=0 and a.jan_ns=0,false) two_rosters,
 coalesce(h.jan_title=h.dec_title and h.last_title=h.jan_title and h.last_space=0
 and not h.dec_redirect and not h.jan_redirect and h.jan_size=a.nbytes and h.dec_size=a.nbytes,false) same_meta
 from classified a join reasons d using(page_id) join held72 h using(page_id)
 where a.verdict='consistent_tip' and a.fixed;
 create temp table after_tip as
 select s.page_id,e.entity,e.action,e.ts,e.ns from same_tip s join selected e using(page_id) where e.ts>s.ts;
 create temp table timeline as select t.page_id,t.reason,t.two_rosters,t.same_meta,
 count(e.page_id) later_events,countif(e.action='delete') deletions,countif(e.action='restore') restorations,
 countif(e.action='move') moves,countif(e.action='merge') merges,max(e.ts) last_action
 from same_tip t left join after_tip e using(page_id) group by all""")
assert one('select count(*),count(distinct page_id) from timeline')==(300,300)
assert one("select count(*) from after_tip where entity='revision' or ts>='2025-02-01'")== (0,)
assert one("select count(*) from classified join frame564 using(page_id)")== (0,)
obj=dict(reasons=counts("select reason,count(*) from timeline group by reason order by reason"),
    histories=rows("""select two_rosters,same_meta,count(*),countif(later_events>0),countif(moves>0),
       countif(deletions>0),countif(restorations>0),countif(merges>0) from timeline group by all order by all"""),
    both=rows("""select s.page_id,s.rev,cast(s.ts as varchar),s.same_meta,s.reason,e.action,cast(e.ts as varchar)
       from same_tip s left join after_tip e using(page_id) where s.two_rosters order by s.page_id,e.ts"""),
    controls=rows("""select coalesce(heat_band,-1),count(*),min(visits),max(visits),countif(body='text_checked'),
    countif(evidence='robust'),countif(evidence='sensitive') from frame564 group by 1 order by 1"""),
    draw_allowed=False,eligibility_changed=False)
assert sum(obj['reasons'].values())==300
out.mkdir()
p=out/'timeline.parquet'
c.execute(f"copy (from timeline order by page_id) to '{p}' (format parquet,compression zstd)")
obj['sha256']=digest(p)
publish(obj,'固定争议集内版本可比页面的同版名册与末次修订后操作，独立核对热度层分母',[p])
