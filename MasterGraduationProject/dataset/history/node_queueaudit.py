"""Explain the entire review queue, independent of cache and post-cutoff observations."""
for f,k in [('exclusion564/todo_safe','todo'),('exclusion540/todo_safe','prior_todo'),
            ('exclusion564/reviewed_safe','reviewed_safe'),('queues564/todo','queue_detail'),
            ('childguard564/combined','frame564'),('population/xml564_months18','xml564'),
            ('heldIdentity72/held','held72')]:
    assert digest(Path(f+'.parquet'))==arg[k],k
assert digest(Path('queuehistory564/selected.parquet'))==arg['facts564']['selected']['sha256']
c.execute("""create view ev as from 'queuehistory564/selected.parquet';
 create view cur as from 'exclusion564/todo_safe.parquet';
 create view prev as from 'exclusion540/todo_safe.parquet';
 create view reviewed as from 'exclusion564/reviewed_safe.parquet';
 create view frame as from 'childguard564/combined.parquet';
 create view detail as from 'queues564/todo.parquet';
 create temp table focus as select t.page_id,coalesce(t.in_fixed,false) fixed,x.rev,x.ts,x.parent,x.nbytes,
 x.ties,x.digest,x.kind,x.quality,d.assessment,d.owner_check,h.dec_rev,h.jan_rev,h.dec_ns,h.jan_ns
 from cur t left join 'population/xml564_months18.parquet' x using(page_id)
 left join detail d using(page_id) left join 'heldIdentity72/held.parquet' h using(page_id);
 create view edits as from ev where entity='revision';
 create temp table per_page as select page_id,count(*) observed,countif(entity='revision') revisions,
 max(ts) filter(entity='revision') last_edit,countif(entity='page' and action='create') births
 from ev group by page_id;
 create temp table tips as select f.page_id,count(*) owners,countif(e.page_id=f.page_id) own,
 countif(e.page_id=f.page_id and e.ts=f.ts and coalesce(e.parent,0)=coalesce(f.parent,0)
 and e.nbytes=f.nbytes and e.content_hash=f.digest) exact_hits,
 countif(e.ns=0) mainspace from focus f join edits e using(rev) group by 1;
 create temp table children as select f.page_id,count(*) nchildren,
 countif(e.page_id<>f.page_id) cross_children from focus f join edits e on f.rev=e.parent group by 1;
 create temp table parents as select f.page_id,count(*) nparents,
 countif(e.page_id=f.page_id and e.ts<=f.ts) local_parent
 from focus f join edits e on f.parent=e.rev where f.parent>0 group by 1;
 create temp table classified as select f.*,a.* exclude(page_id),t.* exclude(page_id),ch.* exclude(page_id),
 p.* exclude(page_id),
 case when f.rev is null then 'no_xml'
 when f.ties<>1 then 'tie'
 when f.quality is distinct from 'ok' then 'xml_quality'
 when t.owners is null then 'not_observed'
 when t.owners<>1 then 'multiple'
 when t.own<>1 then 'owner'
 when t.exact_hits<>1 then 'metadata_or_digest'
 when a.last_edit>f.ts then 'later_same_id'
 when ch.nchildren>0 then 'child'
 when t.mainspace<>1 then 'nonmain_revision'
 when f.kind in ('direct','qualified') then 'redirect'
 when f.kind is distinct from 'no_directive' then 'uncertain_source'
 when f.parent>0 and (p.nparents is distinct from 1 or p.local_parent is distinct from 1) then 'parent'
 else 'consistent_tip' end verdict
 from focus f left join per_page a using(page_id) left join tips t using(page_id)
 left join children ch using(page_id) left join parents p using(page_id)""")
assert one("select count(*),count(distinct page_id),countif(fixed) from classified")== (2514,2514,1818)
assert one("select count(*) from classified join frame using(page_id)")== (0,)
assert one("select count(*) from classified where ts>='2025-02-01' or last_edit>='2025-02-01'")== (0,)
assert one("select count(*) from classified where fixed and page_id not in (select page_id from reviewed where in_fixed and finding='unresolved')")== (0,)
assert one("select count(*) from ev")[0]==arg['facts564']['selected']['rows']
obj=dict(months=289,draw_allowed=False,eligibility_changed=False,
    incoming=counts("select assessment,count(*) from (from cur anti join prev using(page_id)) join detail using(page_id) group by 1"),
    outgoing=counts("select finding,count(*) from (from prev anti join cur using(page_id)) left join reviewed using(page_id) group by 1"),
    groups=rows("select verdict,count(*),countif(fixed),countif(not fixed) from classified group by verdict order by 2 desc,1"),
    facts=rows("""select fixed,count(*),count(rev),countif(revisions>0),countif(observed=1 and births=1),
    countif(exact_hits=1),countif(cross_children>0),countif(nparents=1 and local_parent=0),
    countif(verdict='consistent_tip' and jan_rev=rev and dec_rev=rev and dec_ns=0 and jan_ns=0)
    from classified group by fixed order by 1 desc"""),
    heat=rows("""select coalesce(heat_band,-1),count(*),countif(body='text_checked'),sum(visits),
       sum(visits) filter(body='text_checked'),countif(evidence='sensitive') from frame group by 1 order by 1"""),
    missing=rows("""select evidence,count(*),countif(body='text_checked'),countif(visits=0),countif(observed_days=0)
       from frame where heat_band is null group by 1 order by 1"""))
assert sum(x[1] for x in obj['heat'])==6953823
assert sum(x[2] for x in obj['heat'])==1740588
out.mkdir()
dest=out/'classified.parquet'
c.execute(f"copy (from classified order by page_id) to '{dest}' (format parquet,compression zstd)")
obj['sha256']=digest(dest)
publish(obj,'待复核页号、修订归属、同页父版本和后继版本交叉核对，单独统计热度覆盖，不纳入成员',[dest])
