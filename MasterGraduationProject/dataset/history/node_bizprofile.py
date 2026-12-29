"""Quantify matching coverage, check noncommuting results, rerun the same root query at frame scale."""
import hashlib
assert {k:hashlib.sha256(v.encode()).hexdigest() for k,v in queries.items()}==arg['query_hash']
for key,v in arg['facts'].items():
    p=Path('bizsource420')/(key+'.parquet')
    assert digest(p)==v['sha256']
    c.execute(f"create view {key} as from '{p}'")
coverage=rows("""with n as (select page_id,count(*) observed,sum(visits) visits from traffic group by 1)
 select case when observed is null then 'none' when observed=14 then 'all' else 'partial' end as quality,
 count(*),sum(visits),countif(ref_count=0),countif(ref_count is null)
 from pages left join n using(page_id) left join sources using(page_id,rev) group by 1 order by 1""")
assert sum(x[1] for x in coverage)==arg['facts']['pages']['rows']
paths=[]
for a in arg['cases']:
    params={k:a[k] for k in ('start','split','stop','min_edits','k')}
    checks=c.execute(queries['rank_then_check'],params).fetchall()
    first=c.execute(queries['check_then_rank'],params).fetchall()
    all_rows=c.execute(queries['growth_top'],{k:v for k,v in dict(params,k=arg['facts']['pages']['rows']).items() if k!='min_edits'}).fetchall()
    ranks={row[0]:(i,*row[1:]) for i,row in enumerate(all_rows,1)}
    assert [x[0] for x in checks if x[4]=='match']==[x[0] for x in first if ranks[x[0]][0]<=a['k']]
    paths.append(dict(prefix=a['prefix'],matches=[[pid,*ranks[pid],edits] for pid,delta,edits in first],
                      denominator=len(ranks),k=a['k']))
frame='childguard420/combined.parquet'
ev='partitions/events/2025-01.parquet'
assert digest(Path(frame))==arg['frame'] and digest(Path(ev))==arg['january']
c.execute(f"""create or replace view pages as from '{frame}';
 create or replace view edits as select p.page_id,e.rev,e.ts,e.parent from '{ev}' e join pages p
 on p.page_id=e.page_id and p.title=e.title where e.ns=0 and e.entity='revision'""")
positive=[]
for a in arg['cases']:
    params={k:a[k] for k in ('start','stop','prefix')}
    observed=c.execute(queries['prefix_roots'],params).fetchall()
    # Build an independent reference by revision event, with no SQL join or SQL prefix test.
    roots=rows(f"""select page_id,rev,title,ts from '{ev}'
        where ns=0 and entity='revision' and parent=0""")
    pairs=[(i,rev,title,ts) for i,rev,title,ts in roots if title and title.startswith(a['prefix']) and
        a['start']<=str(ts.date())<a['stop'] and i is not None and i>0]
    ids=sorted({x[0] for x in pairs})
    titles=dict(rows(f"select page_id,title from pages where page_id in ({','.join(map(str,ids))})")) if ids else {}
    expected=sorted([(i,rev,ts.isoformat(timespec='seconds')) for i,rev,title,ts in pairs if titles.get(i)==title],
                    key=lambda x:(x[2],x[0],x[1]))
    assert observed==expected
    positive.append(dict(parameters=params,events=len(observed),pages=len(set(x[0] for x in observed)),
        sha256=hashlib.sha256(json.dumps(expected,separators=(',',':')).encode()).hexdigest()))
publish(dict(coverage=coverage,paths=paths,frame_pages=one('select count(*) from pages')[0],
    expanded_roots=positive,draw_allowed=False),'核验同号同名访问记录覆盖、联合查询顺序与全候选表的无父修订查询')
