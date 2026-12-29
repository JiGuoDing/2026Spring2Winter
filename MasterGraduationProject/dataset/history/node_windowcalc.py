"""Check rolling business SQL with an independent row evaluator, against pinned daily snapshots."""
import hashlib,re
from datetime import datetime
def stamp(value):
    return hashlib.sha256(json.dumps(value,separators=(',',':')).encode()).hexdigest()

for table,source,h in [('pages','bizsource420/pages',arg['facts']['pages']['sha256']),
    ('opening','bizsource420/sources',arg['facts']['sources']['sha256']),
    ('versions','febversions540/versions',arg['versions']),
    ('snapshots','febreplay540/snapshots',arg['outputs']['snapshots']),
    ('t_all','febdays540/traffic',arg['days']['traffic']['sha256']),
    ('e_all','febdays540/edits',arg['days']['edits']['sha256'])]:
    path=Path(source+'.parquet')
    assert digest(path)==h
    c.execute(f"create temp table {table} as from '{path}'")
assert digest(Path('childguard564/combined.parquet'))==arg['frame564']
assert one("""select count(*) from pages p full join
 (from 'childguard564/combined.parquet' where page_id between 57290653 and 57354113) f using(page_id)
 where (p.title,p.rev,p.nbytes,p.body) is distinct from (f.title,f.rev,f.nbytes,f.body)""")== (0,)
assert one("select count(*),count(distinct (page_id,day_utc)) from t_all")== (179367,179367)
assert one('select count(*),count(distinct rev) from e_all')==(1893,1893)
assert one("select count(*) from versions where ts=date_trunc('day',ts)")== (0,)
c.execute("set threads=1")
ids=[x[0] for x in rows('select page_id from pages order by page_id')]
ref=counts('select page_id,ref_count from opening')
changes=rows("select ts,page_id,ref_count from versions order by ts,rev")
assert len(ids)==len(set(ids))==12596 and len(queries)==8
traffic_rows=rows('select page_id,day_utc,visits,ready from t_all')
edit_rows=rows('select page_id,ts from e_all')
params={k:set(re.findall(r'\$([a-z_]+)',v)) for k,v in queries.items()}
log=[]
for j in range(28):
    arrival=date(2025,2,1)+timedelta(days=j)
    now=datetime.combine(arrival,datetime.min.time())
    stop=arrival-timedelta(days=1)
    for ts,i,num in changes:
        if ts<now:ref[i]=num
    c.execute(f"""create or replace temp view sources as
      select page_id,ref_count from (
         select page_id,ref_count, timestamp '2025-02-01' ts from opening
         union all select page_id,ref_count,ts from versions where ts<timestamp '{now}')
      qualify row_number() over(partition by page_id order by ts desc)=1;
      create or replace temp view traffic as from t_all where ready<=timestamp '{now}' and day_utc<date '{stop}';
      create or replace temp view edits as from e_all where ts<date '{stop}'""")
    assert counts('select page_id,ref_count from sources')==ref
    for idx,base in enumerate(arg['cases']):
        width=date.fromisoformat(base['stop'])-date.fromisoformat(base['split'])
        start,split=stop-2*width,stop-width
        p=dict(base,start=str(start),split=str(split),stop=str(stop))
        bound=one(f"""select window_start,window_stop,complete_pages from snapshots
        where arrival_day=date '{arrival}' and config={idx} and query='growth_top'""")
        assert bound[:2]==(start,stop)
        answers=rolling_reference(p,ids,[(i,d,v) for i,d,v,t in traffic_rows if t<=now],edit_rows,ref)
        assert set(answers)==set(queries)
        assert len(answers['peak_overlap'])==sum(x[1] for x in answers['attention_by_refs'])==bound[2]
        for key,sql in queries.items():
            actual=c.execute(sql,{v:p[v] for v in params[key]}).fetchall()
            expect=answers[key]
            assert actual==expect,(idx,j,key,len(actual),len(expect),next(((x,y) for x,y in zip(actual,expect) if x!=y),None))
            gaps=sum(x[-1] is None for x in actual) if key=='edit_neighbors' else None
            log.append((idx,str(arrival),str(start),str(stop),key,len(actual),stamp(actual),stamp(expect),gaps))
assert len(log)==448
c.execute("""create temp table ledger(config int,arrival_day date,window_start date,window_stop date,
 task varchar,result_rows bigint,answer_sha256 varchar,reference_sha256 varchar,unknown_delta bigint)""")
c.executemany("insert into ledger values (?,?,?,?,?,?,?,?,?)",log)
obj=dict(checks=len(log),days=28,structures=len(queries),sample_size=len(ids),draw_allowed=False,
    production=False,requests_generated=False,results=rows("""select config,task,min(result_rows),
    max(result_rows),countif(result_rows=0),sum(unknown_delta) from ledger group by all order by 1,2"""))
out.mkdir()
p=out/'ledger.parquet'
c.execute(f"copy ledger to '{p}' (format parquet,compression zstd)")
obj['ledger']=digest(p)
publish(obj,'八条预写业务计算在二十八个日初快照下按两组参数逐行复核，保留空集和缺项',[p])
