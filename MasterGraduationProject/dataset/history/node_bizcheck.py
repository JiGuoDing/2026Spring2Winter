"""Validate ordered outputs, not just row counts. Source tables are shared by both paths."""
import re,hashlib
data={}
for name,meta in arg['facts'].items():
    src=Path('bizsource420')/(name+'.parquet')
    assert digest(src)==meta['sha256']
    c.execute(f"create view {name} as from '{src}'")
    data[name]=rows('from '+name)
    assert len(data[name])==meta['rows']
def fingerprint(result):
    return hashlib.sha256(json.dumps(result,ensure_ascii=False,separators=(',',':')).encode()).hexdigest()
def run_case(db,inputs,params):
    reference=independent(inputs,params)
    assert set(reference)==set(queries)
    computed={}
    for name,sql in queries.items():
        keys=set(re.findall(r'\$([a-z_]+)',sql))
        assert len(db.extract_statements(sql))==1
        result=db.execute(sql,{key:params[key] for key in keys}).fetchall()
        assert result==reference[name],(name,len(result),len(reference[name]))
        computed[name]=result
    # Multi-step path uses the ranked list, then looks up evidence only for those IDs.
    staged=[]
    for i,_,_,delta in computed['growth_top']:
        cnt,ref=db.execute("""select (select count(*) from edits where page_id=$i
            and ts >= $s::date and ts < $t::date), (select ref_count from sources where page_id=$i)""",
            dict(i=i,s=params['split'],t=params['stop'])).fetchone()
        flag='below' if cnt<params['min_edits'] else 'unknown' if ref is None else 'match' if not ref else 'cited'
        staged.append((i,delta,cnt,ref,flag))
    assert staged==computed['rank_then_check']
    return computed
def pack(params,computed):
    detail=computed['rank_then_check']
    return dict(parameters=params,outputs={k:dict(rows=len(v),sha256=fingerprint(v)) for k,v in computed.items()},
        outcomes=dict(Counter(x[4] for x in detail)),ranked_ids=[x[0] for x in detail],
        post_filter=[x[0] for x in detail if x[4]=='match'],pre_filter=[x[0] for x in computed['check_then_rank']],
        bands=dict(computed['ref_distribution']),edits=sum(x[2] for x in computed['edit_days']),
        complete_days=c.execute("""select count(*) from (select page_id from traffic
         where day_utc>=$s::date and day_utc<$t::date group by page_id having count(*)=$t::date-$s::date)""",
         dict(s=params['start'],t=params['stop'])).fetchone()[0])
default=dict(start='2025-01-17',split='2025-01-24',stop='2025-01-31',k=10,min_days=2,min_edits=3,
    min_members=2,min_bytes=4096,threshold=5,prefix='A')
cases=[]
for p in [default,dict(default,start='2025-01-25',split='2025-01-28',k=20,min_edits=1,
    min_members=3,min_bytes=2048,threshold=10,prefix='S')]:
    cases.append(pack(p,run_case(c,data,p)))
obj=dict(cases=cases,query_sha256={k:hashlib.sha256(sql.encode()).hexdigest() for k,sql in queries.items()},
    ordered_checks=len(queries)*len(cases),staged_checks=len(cases),draw_allowed=False,production=False)
publish(obj,'以预写 SQL 和 Python 独立聚合比对五类任务，联合分析另核对逐页取证。未用于抽样')
