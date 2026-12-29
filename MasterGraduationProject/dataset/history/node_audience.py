"""Complete-day paired visits and leader follow-ups on the shared opening snapshot."""
import hashlib

def fingerprint(table):
    stream=json.dumps(table,ensure_ascii=False,default=str,separators=(',',':')).encode()
    return dict(rows=len(table),sha256=hashlib.sha256(stream).hexdigest())

for key,meta in arg['facts'].items():
    path=Path('bizsource420')/(key+'.parquet')
    assert digest(path)==meta['sha256']
    c.execute(f"create temp table {key} as from '{path}'")
    assert one(f'select count(*) from {key}')[0]==meta['rows']
frame=Path(f'childguard{n}/combined.parquet')
assert digest(frame)==arg['snapshot_frame']
assert one(f"""select count(*) from pages p full join
    (from '{frame}' where page_id between 57290653 and 57354113) f using(page_id)
    where (p.title,p.rev,p.nbytes,p.body) is distinct from (f.title,f.rev,f.nbytes,f.body)""")== (0,)
assert one("select count(*)-count(distinct (page_id,day_utc)) from traffic")== (0,)
assert one("select count(*) from traffic where ready>timestamp '2025-02-01' or visits is null or visits<0")== (0,)
assert one("select count(*) from tokens anti join (from sources where parsed='ok') using(page_id,rev)")== (0,)
assert one("select count(*) from sources anti join pages using(page_id,rev)")== (0,)
assert one("select count(*) from sources where stamp>=timestamp '2025-02-01'")== (0,)
assert one("select count(*)-count(distinct page_id) from sources")== (0,)
assert one("select count(*) from traffic anti join pages using(page_id)")== (0,)
data=dict(pages=rows('select page_id,title from pages'),sources=rows('select page_id,parsed from sources'),
          tokens=rows("select page_id,kind,target from tokens where kind in ('link','category')"),
          traffic=rows('select page_id,day_utc,visits from traffic'),edits=rows('select page_id,ts from edits'))
cases=[]
assert len(queries)==8 and sum(k.startswith('leader_') for k in queries)==5
for index,p in enumerate(arg['cases']):
    answer=audience_answers(data,p)
    assert set(answer)==set(queries)
    results={}
    # Materialize the shared stages once in an isolated scope per parameter set.
    with duckdb.connect(':memory:',config={'threads':1,'memory_limit':'512MB'}) as staged:
        for key in arg['facts']:
            staged.execute(f"create view {key} as from 'bizsource420/{key}.parquet'")
        build_stages(staged,p)
        full=staged.execute('from stage_changes order by page_id').fetchall()
        top=staged.execute('from stage_leaders order by delta desc,page_id').fetchall()
        top_ids=[v[0] for v in top]
        assert top_ids==arg['leaders'][index]
        for key,sql in queries.items():
            direct=execute_query(c,sql,p)
            via=execute_query(staged,staged_sql(key,sql),p)
            assert direct==answer[key]==via,(key,index,len(direct),len(answer[key]),len(via))
            if key.startswith('leader_') and key!='leader_sensitivity':
                assert [v[0] for v in direct]==top_ids
            results[key]=fingerprint(direct)
    sensitivity=answer['leader_sensitivity']
    assert all(0<=keep<=size==len(top) for day,size,keep in sensitivity)
    shares=[v[0] for v in answer['share_gains']]
    cases.append(dict(outputs=results,complete=fingerprint(full),leaders=fingerprint(top),
        half_reach=answer['half_reach'],share_overlap=len(set(shares)&set(top_ids)),
        same_order=shares==top_ids,sensitivity=[(str(d),size,keep) for d,size,keep in sensitivity],
        concentrated=sum(v[1]>0 and v[-1]<=0 for v in answer['leader_impact']),
        lag_missing=sum(v[-1] is None for v in answer['leader_edit_lag']),
        no_inbound=sum(v[2]==0 for v in answer['leader_sources']),
        peer_status_unknown=sum(v[2] is None for v in answer['leader_peers'])))
assert len(cases)==2
obj=dict(cases=cases,scope=len(data['pages']),matched=16,staged=16,
         draw_allowed=False,production=False,requests_generated=False)
publish(obj,'按同一快照及两期完整观测口径复算八项业务计算，分步路径共用访问汇总及增量排名')
