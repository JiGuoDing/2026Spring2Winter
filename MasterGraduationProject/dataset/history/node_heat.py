"""Recompute from raw daily partitions after the membership review. Never use popularity for deciding membership."""
from datetime import date,timedelta
assert n in (7,60)
def pin(label,file):
    manifest,=ROOT.glob('UPLOAD_SHA256_*_'+label+'.txt')
    pins=dict(row.split('  ',1)[::-1] for row in manifest.read_text().splitlines())
    h=pins[ROOT.name+'/'+file]
    assert digest(Path(file))==h
    return h
assert pin('openingDisputes68','openingDisputes68/ledger.parquet')==arg['ledger']
assert pin('bodyMatch68','bodyMatch68/matched.parquet')==arg['body']
events={m:pin('events_'+m,'partitions/events/'+m+'.parquet') for m in ['2024-12','2025-01']}
c.execute("""create temp table candidates as
  select r.page_id,r.title,r.nbytes,'base' cohort from r
    where r.outcome in ('stable_main','replayed_main')
  union all select page_id,title,nbytes,'added' from 'openingDisputes68/ledger.parquet' where decision='check';
create temp table target as
  select t.*,coalesce(x.assessment,'not_covered') body_status
  from candidates t left join 'bodyMatch68/matched.parquet' x using(page_id)
  where t.cohort='added' or x.assessment is null or x.assessment='text_checked';
create temp table history as select page_id,ns,title,ts,entity,created
  from read_parquet(['partitions/events/2024-12.parquet','partitions/events/2025-01.parquet'])
  where ts>='2024-12-02' and ts<'2025-02-01';
create temp table stop as select page_id,max(ts::date) last_day from (
   select t.page_id,h.ts from history h join target t using(page_id)
     where h.entity='page' or h.ns is distinct from 0 or h.title is distinct from t.title or h.created>h.ts
   union all
   select t.page_id,h.ts from history h join target t using(title)
     where h.ns=0 and h.page_id is distinct from t.page_id) group by 1""")
total=one("select count(*) from candidates")[0]
eligible=one('select count(*),count(distinct page_id),count(distinct title) from target')
assert eligible[0]==eligible[1]==eligible[2] and total==read('openingDisputes68/audit.json')['proposed_before_body_checks']
if n==60:
    ref=Path('rosters/dec01/roster_verified.json')
    assert digest(ref)==arg['december']
    meta=read(ref)
    assert meta['complete'] and meta['source']=='4ee887dbc7fa0bded6a393f9e32cd455cbeb8214'
    files=[]
    for name,h in meta['parts'].items():
        p=ref.parent/name
        assert digest(p)==h
        files.append(str(p))
    c.execute(f"""create temp table dec as select page_id,ns,title,is_redirect,nbytes,is_wikitext
        from read_parquet({files!r}) semi join target using(page_id);
      create temp table anchor as select t.page_id,case when d.page_id is null then 'absent'
        when d.ns is distinct from 0 or d.title is distinct from t.title then 'changed'
        when d.is_redirect or d.nbytes<=0 or not d.is_wikitext then 'other_role'
        else 'consistent' end anchor_state from target t left join dec d using(page_id)""")
else:
    c.execute("create temp table anchor as select page_id,'pending' anchor_state from target")
c.execute("""create temp table scope as select t.page_id,t.title,t.cohort,t.nbytes,s.last_day,a.anchor_state,
   case when s.last_day is not null then 'partial'
        when a.anchor_state not in ('consistent','pending') then 'uncertain'
        else 'stable' end coverage
   from target t left join stop s using(page_id) join anchor a using(page_id)""")
assert one("select count(*) from scope")[0]==eligible[0]
days=[(date(2024,12,2)+timedelta(days=i)).strftime('%Y%m%d') for i in range(n)]
pins={};tally=[];clients={};missing={};web_without_app={}
c.execute("create temp table accumulated as select page_id,0::bigint id_visits,0::bigint same_title,0::bigint missing_title_id,0::bigint other_owner,0::int active_days from scope")
for day in days:
    path='partitions/views/'+day+'.parquet'
    pins[day]=pin('daily_'+day,path)
    src=read('partitions/views/'+day+'.json')
    assert read('idViews01/'+day+'.json')['source']==src['sha256']
    check=one(f"""select count(*),sum(visits),count(*) filter(day_utc is distinct from strptime('{day}','%Y%m%d')::date
        or ready is null or ready>timestamp '2025-02-01' or visits<0 or visits is null) from '{path}'""")
    assert check==(src['rows'],src['visits'],0)
    for client,v,miss in rows(f"select client,sum(visits),sum(if(page_id is null,visits,0)) from '{path}' group by 1"):
        clients[client]=clients.get(client,0)+v
        missing[client]=missing.get(client,0)+miss
    c.execute(f"""create temp table vol as select s.page_id,sum(v.visits)::bigint y,
       sum(if(s.title=v.title,v.visits,0))::bigint x,
       sum(if(v.client='mobile-app',v.visits,0))::bigint app from '{path}' v join scope s using(page_id)
       where s.last_day is null or s.last_day<v.day_utc group by 1;
    create temp table ambiguous as select s.page_id,sum(if(v.page_id is null,v.visits,0))::bigint m,
       sum(if(v.page_id is not null,v.visits,0))::bigint k from '{path}' v join scope s using(title)
       where v.page_id is distinct from s.page_id and (s.last_day is null or s.last_day<v.day_utc) group by 1;
    create temp table updated as select a.page_id,id_visits+coalesce(y,0) id_visits,same_title+coalesce(x,0) same_title,
        missing_title_id+coalesce(m,0) missing_title_id,other_owner+coalesce(k,0) other_owner,
        active_days+if(y>0,1,0) active_days from accumulated a left join vol using(page_id)
        left join ambiguous using(page_id);
    drop table accumulated;alter table updated rename to accumulated; drop table ambiguous;""")
    z=one('select sum(x),sum(y) from vol')
    web_without_app[day]=one('select sum(y-app) from vol')[0]
    assert 0<=z[0]<=z[1]<=src['visits']
    tally.append([day,*z]);c.execute("drop table vol")
c.execute(f"""create macro band(v) as case when v is null then null when v=0 then 0 when v<{n} then 1
    when v<{10*n} then 2 when v<{100*n} then 3 else 4 end;
create temp table scored as select s.* exclude(title),a.* exclude(page_id),
   band(if(coverage='stable',id_visits,null)) id_band,band(if(coverage='stable',same_title,null)) exact_band,
   case when last_day is null then {n} else greatest(0, date '2024-12-02'+{n}-1-last_day) end observed_days
   from scope s join accumulated a using(page_id)""")
assert one("""select count(*),count(distinct page_id),sum(same_title),sum(id_visits),
  count(*) filter(id_visits<same_title or active_days>observed_days or id_band<exact_band
    or (coverage<>'stable' and id_band is not null)) from scored""")==(*eligible[:2],sum(x[1] for x in tally),sum(x[2] for x in tally),0)
obj=dict(days=days,pins=pins,events=events,volume_by_client=clients,missing_id_by_client=missing,
    attributed_web_visits=web_without_app,source_pages=total,provisional=eligible[0],
    withheld_by_body=total-eligible[0],classes=rows("select cohort,coverage,anchor_state,count(*) from scored group by 1,2,3 order by 1,2,3"),
    stable=one("""select count(*),sum(same_title),sum(id_visits),count(*) filter(id_band<>exact_band),
      count(*) filter(same_title=0 and id_visits>0),count(*) filter(id_visits=0 and missing_title_id>0),
      count(*) filter(other_owner>0),count(*) filter(missing_title_id>0) from scored where coverage='stable'"""),
    stable_columns=['pages','same_title','logged','band_changed','from_zero','zero_with_missing','other_owner','missing_id'],
    matrix=rows("select exact_band,id_band,count(*) from scored where coverage='stable' group by 1,2 order by 1,2"),
    thresholds=[1,n,10*n,100*n],all_days=n==60,final_frame=False)
out.mkdir()
p=out/'heat.parquet'
c.execute(f"copy scored to '{p}' (format parquet,compression zstd)")
obj['sha256']=digest(p)
publish(obj,'从每日原始分区重新计算修订候选的可观测访问量，区分身份变化与标题归属不确定，未抽样',[p])
