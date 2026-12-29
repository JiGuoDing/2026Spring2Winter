"""Stage a graph and leader enrichment independently. Compare exact targets against the full provisional frame."""
import hashlib
for key in ['pages','tokens','sources']:
    path=Path('bizsource420')/(key+'.parquet')
    assert digest(path)==arg['facts'][key]['sha256']
    c.execute(f"create temp table {key} as from '{path}'")
path=Path('childguard588/combined.parquet')
assert digest(path)==arg['snapshot_frame']
c.execute(f"""create temp table edges as select page_id,target,count(*) occurrences
 from tokens where kind='link' group by page_id,target;
 create temp table matched as select f.page_id,f.title,f.body from '{path}' f
 semi join (select distinct target from edges) e on f.title=e.target;
 create temp table classified as select e.*,m.page_id as dest,
 case when l.page_id=e.page_id then 'self' when l.page_id is not null then 'local_'||l.body
 when m.page_id is null then 'unmatched_name' else 'other_'||m.body end as bucket
 from edges e left join pages l on e.target=l.title left join matched m on e.target=m.title;
 create temp table internal as select page_id,dest from classified where bucket in ('local_text_checked','local_not_covered');
 create temp table paths as select a.page_id origin,b.dest,count(distinct a.dest) via
 from internal a join internal b on b.page_id=a.dest where a.page_id<>b.dest
 group by a.page_id,b.dest;
 create temp table link_counts as select page_id,count(*) AS name_count,
 countif(bucket in ('local_text_checked','local_not_covered')) other_local
 from classified group by page_id""")
assert one("select count(*),count(distinct (page_id,target)),sum(occurrences) from classified")== (161228,161228,224670)
assert one("select count(*) from classified where bucket like 'local_%' and dest is null")== (0,)
def check(i,key,result):
    ref=arg['relation_rows'][i][key]
    assert len(result)==ref['rows'] and hashlib.sha256(json.dumps(result,ensure_ascii=False,separators=(',',':')).encode()).hexdigest()==ref['sha256'],key
mutual=rows("""select least(page_id,dest) a,greatest(page_id,dest) b from internal
 group by all having count(*)=2 order by a,b""")
path=Path('bizsource420/traffic.parquet')
assert digest(path)==arg['facts']['traffic']['sha256']
c.execute(f"create temp table traffic as from '{path}'")
for idx,p in enumerate(arg['cases']):
    check(idx,'reciprocal_links',mutual)
    check(idx,'two_hop_gap',rows(f"""select origin,dest,via from paths p where not exists
        (select 1 from internal t where t.page_id=p.origin and t.dest=p.dest)
        order by via desc,origin,dest limit {p['k']}"""))
    leader_delta=c.execute("""select page_id,sum(if(day_utc<$split::date,-visits,visits))
        from traffic where day_utc>=$start::date and day_utc<$stop::date group by page_id
        having count(*)=$stop::date-$start::date order by 2 desc,page_id limit $k""",
        {k:p[k] for k in ['start','split','stop','k']}).fetchall()
    assert [x[0] for x in leader_delta]==arg['leaders'][idx]
    detail=rows("""select p.page_id,if(s.parsed='ok',coalesce(l.name_count,0),null),
        if(s.parsed='ok',coalesce(l.other_local,0),null)
        from pages p left join sources s using(page_id,rev) left join link_counts l using(page_id)""")
    lookup={i:(names,other) for i,names,other in detail}
    check(idx,'leader_link_evidence',[(i,d,*lookup[i]) for i,d in leader_delta])
obj=dict(staged=6,counts=rows("""select bucket,count(*),count(distinct target),sum(occurrences)
  from classified group by 1 order by 1"""),two_hop_pairs=one("select count(*) from paths")[0],
  draw_allowed=False,production=False,requests_generated=False)
out.mkdir()
dest=out/'edge_scope.parquet'
c.execute(f"copy (from classified order by page_id,target) to '{dest}' (format parquet,compression zstd)")
obj['sha256']=digest(dest)
publish(obj,'全体候选按同名目标复核页段范围，分步核验双向、两跳和访问增量榜取证，未解析重定向',[dest])
