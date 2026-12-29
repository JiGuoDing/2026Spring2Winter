"""Aggregate exactly the requested dates. A 15-day subset verifies the pipeline, never establishes bands."""
from datetime import date,timedelta
assert n in (15,60)
days=[(date(2024,12,2)+timedelta(days=i)).strftime('%Y%m%d') for i in range(60)]
if n==15:days=days[:10]+days[-5:]
assert len(set(days))==n
assert digest(Path('scope72/candidates.parquet'))==arg['scope']
assert digest(Path('dispute_inputs/december.parquet'))==arg['projection']
files=[];pins={};id_sum=exact_sum=0
for k in days:
    label0='scopeDays72_'+k
    manifest,=ROOT.glob('UPLOAD_SHA256_*_'+label0+'.txt')
    hashes=dict(z.split('  ',1)[::-1] for z in manifest.read_text().splitlines())
    for ext in ['.json','.parquet']:
        f=Path('scopeDays72')/(k+ext)
        assert digest(f)==hashes[ROOT.name+'/'+str(f)]
    day=read('scopeDays72/'+k+'.json')
    assert day['scope']==arg['scope'] and day['day']==k and day['sha256']==hashes[ROOT.name+'/'+str(f)]
    pins[k]=day['sha256']
    id_sum+=day['id_visits'];exact_sum+=day['same_title']
    files.append(str(f))
c.execute(f"""create temp table scope as from 'scope72/candidates.parquet';
 create temp table totals as select page_id,sum(id_visits)::bigint v,sum(same_title)::bigint x,
 sum(absent_id)::bigint missing,sum(other_id)::bigint rival,count(*) filter(id_visits>0) active_days
 from read_parquet({files!r}) group by 1""")
if n==60:
    assert digest(Path('openingAnchor72/anchor.parquet'))==arg['anchor']
    c.execute("create temp table anchor as select page_id,finding from 'openingAnchor72/anchor.parquet'")
else:c.execute("create temp table anchor as select page_id,'not_assessed' finding from scope")
c.execute("create temp table dates(dt date)")
c.executemany("insert into dates values (?)",[(date.fromisoformat(k),) for k in days])
c.execute(f"""create macro band(x) as case when x=0 then 0 when x<60 then 1 when x<600 then 2 when x<6000 then 3 else 4 end;
create temp table scores as with nominal as (
 select s.page_id,s.cohort,s.last_day,a.finding,coalesce(t.v,0) visits,coalesce(t.x,0) same_title,
   coalesce(t.missing,0) absent_id,coalesce(t.rival,0) other_id,coalesce(t.active_days,0) active_days,
   (select count(*) from dates where s.last_day is null or dt>s.last_day) observed_days
   from scope s left join totals t using(page_id) join anchor a using(page_id))
 select *,case when {n}<60 then 'incomplete_calendar' when last_day is not null then 'partial'
        when finding<>'consistent' then 'anchor_uncertain'
        when other_id>0 then 'title_conflict'
        when band(visits)<>band(same_title) or band(visits+absent_id)<>band(visits) then 'sensitive'
        else 'robust' end evidence,
     case when {n}=60 and last_day is null and finding='consistent' and other_id=0 then band(visits) end heat_band
 from nominal""")
expected=read('scope72/audit.json')['rows']
assert one("""select count(*),count(distinct page_id),sum(visits),sum(same_title),
  count(*) filter(visits<same_title or active_days>observed_days or
    (heat_band is not null and evidence not in ('robust','sensitive'))) from scores""")== (expected,expected,id_sum,exact_sum,0)
if n<60:assert one("select count(heat_band) from scores")== (0,)
obj=dict(days=days,day_hashes=pins,rows=expected,recorded_id_visits=id_sum,same_title=exact_sum,
    categories=rows("select evidence,heat_band,count(*) from scores group by 1,2 order by 1,2"),
    groups=rows("select cohort,count(*),count(*) filter(observed_days=0),count(*) filter(visits>0),sum(visits) from scores group by 1 order by 1"),
    complete_calendar=n==60,complete_history=False,draw_allowed=False)
out.mkdir()
dest=out/'scores.parquet'
c.execute(f"copy scores to '{dest}' (format parquet,compression zstd)")
obj['sha256']=digest(dest)
publish(obj,'逐日核对累计访问量，观察不足不分档，尚未抽样',[dest])
