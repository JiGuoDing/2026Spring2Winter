"""Run via run_evidence. Compare attribution on an identical fixed set, never impute the remaining days."""
from datetime import date,timedelta
assert n in (6,7,60)
days=[(date(2024,12,2)+timedelta(days=i)).strftime('%Y%m%d') for i in range(n)]
files=[];sources={};totals=[0,0]
for day in days:
    for label0 in ['idViews01','priorHistory01']:
        assert len(list(ROOT.glob('UPLOAD_SHA256_*_'+label0+'_'+day+'.txt')))==1
    d=read('idViews01/'+day+'.json')
    old=read('priorHistory01/'+day+'.json')
    path='idViews01/'+day+'.parquet'
    assert d['day']==day==old['day'] and d['source']==old['source']
    assert d['page_sha256']==old['page_sha256']==arg['population']
    assert d['sha256']==digest(Path(path)) and d['exact_title']==old['categories']['linked'][1]
    totals[0]+=d['exact_title'];totals[1]+=d['reported_id']
    sources[day]=d['sha256'];files.append(path)
c.execute(f"""create temp table target as select page_id,title,nbytes from r where outcome in ('stable_main','replayed_main');
create temp table history as select page_id,ns,title,ts,entity,created
  from read_parquet(['partitions/events/2024-12.parquet','partitions/events/2025-01.parquet'])
  where ts>='2024-12-02' and ts<'2025-02-01';
create temp table blocked as
 select t.page_id from history h join target t using(page_id)
   where h.entity='page' or h.ns is distinct from 0 or h.title is distinct from t.title or h.created>h.ts
 union select t.page_id from history h join target t using(title) where h.ns=0 and h.page_id is distinct from t.page_id;
create temp table visits as select page_id,sum(exact)::bigint x,sum(id_visits)::bigint y,
  count(*) filter(disagreement or id_visits<exact or exact<0) bad
  from read_parquet({files!r}) group by 1;
create macro band(v) as case when v=0 then 0 when v<{n} then 1 when v<{10*n} then 2 when v<{100*n} then 3 else 4 end;
create temp table paired as select t.page_id,case when nbytes<4096 then 0 when nbytes<65536 then 1 else 2 end size_group,
  coalesce(v.x,0) x,coalesce(v.y,0) y,band(coalesce(v.x,0)) b,band(coalesce(v.y,0)) d
  from target t anti join blocked using(page_id) left join visits v using(page_id)""")
assert one("select sum(x),sum(y),sum(bad) from visits")==(*totals,0)
m=rows("select b,d,count(*) from paired group by 1,2 order by 1,2")
a=one("""select count(*),sum(x),sum(y),count(*) filter(x<>y),count(*) filter(b<>d),
 count(*) filter(x=0 and y>0),count(*) filter(d<b) from paired""")
assert a[0]==6882148 and sum(t[2] for t in m)==a[0] and a[-1]==0
publish(dict(days=days,days_expected=60,full_window=n==60,day_pins=sources,thresholds=[1,n,10*n,100*n],
    compared_pages=a[0],strict=a[1],by_id=a[2],count_changed=a[3],class_changed=a[4],zero_to_positive=a[5],
    matrix_from_title_to_id=m,by_size_pages_and_changed=rows("select size_group,count(*),count(*) filter(b<>d) from paired group by 1 order by 1"),
    excluded=one('select count(*) from blocked')[0],includes_noncanonical_ids=True),
    '固定未见身份中断的页号，比较同名和日志页号计数，不外推缺日')
