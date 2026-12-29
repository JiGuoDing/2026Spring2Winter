"""Reconcile every page/date to exact, unnumbered, other-ID, and other-title evidence."""
import datetime as dt
for key in ('pages','traffic'):
    p=Path('bizsource420')/(key+'.parquet')
    assert digest(p)==arg['facts'][key]['sha256']
    c.execute(f"create temp table {key} as from '{p}'")
assert one("select count(*),count(distinct page_id),count(distinct title) from pages")== (12596,12596,12596)
assert set(arg['daily'])=={f'202501{d}' for d in range(17,31)}
jan=Path('partitions/events/2025-01.parquet')
assert digest(jan)==arg['january']
c.execute(f"""create temp table flag as select p.page_id,count(*) n from pages p join '{jan}' e using(page_id)
 where e.ts>=timestamp '2025-01-17' and e.ts<timestamp '2025-02-01'
 and (e.entity='page' or e.ns is distinct from 0 or e.title is distinct from p.title)
 group by p.page_id;
 create temp table grid(page_id bigint,day_utc date,exact_visits bigint,unnumbered bigint,other_id bigint,
 alias_visits bigint,unstable boolean)""")
daily={}
for key,h in sorted(arg['daily'].items()):
    path=Path('partitions/views')/(key+'.parquet')
    assert digest(path)==h
    day=dt.datetime.strptime(key,'%Y%m%d').date()
    meta=read(path.with_suffix('.json'))
    c.execute(f"create or replace view daily as from '{path}'")
    facts=one("""select count(*),sum(visits),countif(page_id is null),min(visits),countif(visits=0),
      countif(day_utc is distinct from ?::date or ready is distinct from ?::timestamp or visits is null) from daily"""
      .replace('?::date',f"date '{day}'").replace('?::timestamp',f"timestamp '{day+dt.timedelta(days=2)}'"))
    assert facts[:3]==(meta['rows'],meta['visits'],meta['no_id_rows']) and facts[3]>=0 and facts[-1]==0
    daily[key]=facts
    c.execute(f"""insert into grid with byname as (
      select p.page_id, sum(d.visits) filter (where d.page_id=p.page_id) x,
      sum(d.visits) filter (where d.page_id is null) u,
      sum(d.visits) filter (where d.page_id<>p.page_id) other
      from daily d join pages p on p.title=d.title group by p.page_id
    ), byid as (
      select p.page_id,sum(d.visits) v from daily d join pages p using(page_id)
      where d.title is distinct from p.title group by p.page_id
    )
    select p.page_id,date '{day}',x,u,other,v,f.n is not null
    from pages p left join byname using(page_id) left join byid using(page_id) left join flag f using(page_id)""")
c.execute("""create temp table cells as select *,
 case when exact_visits>0 then 'direct_positive' when exact_visits=0 then 'direct_zero'
 when other_id is not null then 'other_id' when alias_visits is not null then 'other_title'
 when unnumbered is not null then 'missing_id_only' else 'no_row' end state
 from grid""")
assert one("select count(*),count(distinct (page_id,day_utc)) from cells")== (12596*14,)*2
assert one("""select count(*) from cells full join traffic using(page_id,day_utc)
 where exact_visits is distinct from visits""")== (0,)
c.execute("""create temp table totals as select page_id,count(exact_visits) direct_days,
    countif(exact_visits is not null or unnumbered is not null) title_days,
    countif(unnumbered is not null) without_id_days,
    countif(unstable or other_id is not null or alias_visits is not null) warnings,
    sum(coalesce(exact_visits,0)) direct_sum,sum(coalesce(unnumbered,0)) no_id_sum
    from cells group by page_id""")
obj=dict(days=daily,states=counts('select state,count(*) from cells group by 1'),
 multi=one("""select countif(unnumbered is not null),countif(alias_visits is not null),
 countif(other_id is not null),countif(exact_visits is not null and unnumbered is not null),
 countif(unstable),countif(exact_visits is null and (unnumbered is not null or other_id is not null or alias_visits is not null))
 from cells"""),
 coverage=one("""select countif(direct_days=14),countif(title_days=14),countif(title_days=14 and direct_days<14 and warnings=0),
 countif(direct_days=0),countif(title_days=0),countif(warnings>0),sum(direct_sum),sum(no_id_sum)
 from totals"""),
 verified_zero=one("select count(*) from cells where exact_visits=0")[0],
 missing_filled=0,draw_allowed=False)
out.mkdir()
dst=out/'cells.parquet'
c.execute(f"copy (from cells order by page_id,day_utc) to '{dst}' (format parquet,compression zstd)")
obj['sha256']=digest(dst)
publish(obj,'逐页逐日分离同号同名、缺页号、异号、异名和无记录。未填零或变更排名口径',[dst])
