"""Exact source names only. Compare queries on the frozen opening scope to ordered Python answers."""
import re,hashlib
def fp(result):
    return hashlib.sha256(json.dumps(result,ensure_ascii=False,separators=(',',':')).encode()).hexdigest()
for key,meta in arg['facts'].items():
    path=Path('bizsource420')/(key+'.parquet')
    assert digest(path)==meta['sha256']
    c.execute(f"create temp table {key} as from '{path}'")
    assert one(f'select count(*) from {key}')[0]==meta['rows']
assert digest(Path('childguard588/combined.parquet'))==arg['snapshot_frame']
assert one("""select count(*) from pages p full join
 (from 'childguard588/combined.parquet' where page_id between 57290653 and 57354113) f using(page_id)
 where (p.title,p.rev,p.nbytes,p.body) is distinct from (f.title,f.rev,f.nbytes,f.body)""")== (0,)
assert one("select count(*) from tokens anti join pages using(page_id,rev)")== (0,)
assert one("select count(*) from tokens anti join (from sources where parsed='ok') using(page_id,rev)")== (0,)
assert one("select count(*)-count(distinct (page_id,day_utc)) from traffic")== (0,)
data=dict(pages=rows('select page_id,title from pages'),
          checked={x[0] for x in rows("select page_id from pages where body='text_checked'")},
          sources=rows('select page_id,parsed from sources'),
          tokens=rows("select page_id,kind,target from tokens where kind in ('link','category')"),
          traffic=rows('select page_id,day_utc,visits from traffic'),edits=rows('select page_id,ts from edits'))
cases=[]
assert len(queries)==8
for i,p in enumerate(arg['cases']):
    ref=relation_answers(data,p)
    assert set(ref)==set(queries)
    case={}
    for name,sql in queries.items():
        keys=set(re.findall(r'\$([a-z_]+)',sql))
        result=c.execute(sql,{k:p[k] for k in keys}).fetchall()
        assert result==ref[name],(name,len(result),len(ref[name]))
        if name=='leader_link_evidence':assert [x[0] for x in result]==arg['leaders'][i]
        case[name]=dict(rows=len(result),sha256=fp(result),params=sorted(keys))
    cases.append(case)
assert len(cases)==2
obj=dict(cases=cases,edge_reach=ref['edge_reach'],matched=16,scope=len(data['pages']),
         distinct_category_pairs=one("select count(distinct (page_id,target)) from tokens where kind='category'")[0],
         draw_allowed=False,production=False,requests_generated=False)
publish(obj,'八项关系与联合业务查询按行复算，严格按当前页段内目标名连接，不推断目标页不存在')
