"""Explain last-observation differences. Retain all negative and ambiguous outcomes."""
for f,k in [('childguard324/combined.parquet','combined'),('exclusion324/todo_safe.parquet','todo'),
 ('population/xml324_months18.parquet','source'),('horizon324/missing_review.parquet','gaps'),
 ('horizon324/exceptions.parquet','exceptions'),('log27/log.jsonl.gz','log'),('population/jan22_31.parquet','events')]:
    assert digest(Path(f))==arg[k]
def parts(key,name):
    p=Path('rosters')/name/'roster_verified.json'
    assert digest(p)==arg[key] and read(p)['complete']
    names=[]
    for nm,h in read(p)['parts'].items():
        assert digest(p.parent/nm)==h
        names.append(str(p.parent/nm))
    return names
jan=parts('jan','jan23')
dec=parts('dec','dec01')
c.execute(f"""create view b as from 'childguard324/combined.parquet';
create view h as from 'exclusion324/todo_safe.parquet';
create view j as from read_parquet({jan!r});
create view e as from 'population/jan22_31.parquet';
create temp table logs as select *,at_utc::timestamp tm from read_json_auto('log27/log.jsonl.gz',sample_size=-1);
create temp table leads as from 'horizon324/missing_review.parquet'
 where (jan_rev=rev and wiki and not redirect) or (xml_rev=rev and kind='no_directive' and quality='ok' and ties=1);
create temp table comparison as select a.*,j.is_redirect jan_redirect,j.ns jan_ns,d.is_redirect dec_redirect,d.ns dec_ns,
 j.page_id is not null jan_seen,d.page_id is not null dec_seen
 from leads a left join j using(page_id) left join read_parquet({dec!r}) d using(page_id);
create temp table x as select v.*,b.title,b.nbytes,b.route,
 (j.rev=b.rev and j.ns=0 and j.title=b.title and j.nbytes=b.nbytes and j.is_wikitext and not j.is_redirect) is true roster
 from 'horizon324/exceptions.parquet' v join b using(page_id) left join j using(page_id);
create temp table moves as select x.page_id,count(*) hits,min(epoch(m.ts-v.ts)) lag_secs
 from x join e m on x.page_id=m.page_id and m.ts=x.ts and m.entity='page' and m.action='move' and m.ns=0 and m.title=x.title
 join logs l on l.tm=x.ts and l.kind='move' and l.dst=x.title and l.associated=x.rev
 join e v on x.page_id=v.page_id and x.rev=v.rev and v.entity='revision' and v.nbytes=x.nbytes
 and v.content_hash is not null and v.ts<=x.ts
 where x.observation='transition' group by 1;
create temp table ties as select x.page_id,count(*) hits
 from x join e v on x.page_id=v.page_id and v.rev=x.rev and v.ts=x.ts and v.entity='revision'
 join e p on p.page_id=v.page_id and p.ts=v.ts and p.rev=v.parent and p.entity='revision'
 where x.observation='conflict' and x.edits=2 and x.n_at_last=2 and v.ns=0 and v.title=x.title
 and v.nbytes=x.nbytes and v.content_hash is not null and p.rev<>v.rev group by 1;
create temp table details as select x.*,case
 when roster and jan_support then 'roster_and_stub'
 when moves.hits=1 then 'move_with_revision'
 when ties.hits=1 then 'same_second_parent'
 when xml_support then 'xml_only'
 else 'review' end evidence_path
 from x left join moves using(page_id) left join ties using(page_id)""")
assert one('select count(*),count(distinct page_id) from details')==(10027,10027)
assert one('select count(*),count(distinct page_id) from comparison')==(9,9)
assert one("select count(*) from logs where tm>='2025-02-01'")== (0,)
obj=dict(eligible_jan_outside=one("""select count(*) from j anti join r using(page_id) anti join b using(page_id)
 anti join h using(page_id) where j.ns=0 and not j.is_redirect and j.is_wikitext and j.nbytes>0""")[0],
    lead_roles=rows('select jan_seen,dec_seen,jan_redirect,dec_redirect,count(*) from comparison group by all order by all'),
    evidence=counts('select evidence_path,count(*) from details group by 1'),
    intersections=rows("""select match_state,evidence_path,count(*),countif(body='text_checked'),countif(xml_support)
    from details group by 1,2 order by 1,2"""),
    pending=rows("""select observation,route,count(*),countif(body='text_checked') from details
       where evidence_path in ('review','xml_only') group by 1,2 order by 1,2"""),
    draw_allowed=False,used_for_selection=False)
out.mkdir()
files=[]
for tab in ['details','comparison']:
    dst=out/(tab+'.parquet')
    c.execute(f"copy (from {tab} order by page_id) to '{dst}' (format parquet,compression zstd)")
    obj[tab+'_sha256']=digest(dst)
    files.append(dst)
publish(obj,'全期差异回查年初前名册、移动日志和父修订顺序，审查原总体外的旧版线索，不调整资格',files)
