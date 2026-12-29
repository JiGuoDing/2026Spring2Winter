"""Select raw daily rows by disputed ID or title. No eligibility decisions or traffic thresholds."""
from datetime import date,timedelta
for path,key in [('heldIdentity72/held.parquet','held'),('terminal108/delta.parquet','delta'),
                 ('scope72/candidates.parquet','scope'),('population/jan22_31.parquet','events')]:
    assert digest(Path(path))==arg[key]
days=[(date(2024,12,2)+timedelta(days=i)).strftime('%Y%m%d') for i in range(60)]
assert list(arg['days'])==days
c.execute("""create temp table h as from 'heldIdentity72/held.parquet';
 create temp table ids as select page_id from h union select page_id from 'terminal108/delta.parquet'
    where assessment<>'text_checked';
 create temp table names as select distinct title from (
   select jan_title title from h union select dec_title from h union select edit_title from h
   union select proposed_title from h union select title from 'scope72/candidates.parquet' semi join ids using(page_id)
   union select title from 'population/jan22_31.parquet' semi join ids using(page_id)) where title is not null;
 create temp table subset(day_utc date,page_id bigint,title varchar,visits bigint)""")
source_rows=0
for day,h in arg['days'].items():
    path=Path('partitions/views')/(day+'.parquet')
    assert digest(path)==h
    pin,=ROOT.glob(f'UPLOAD_SHA256_*_daily_{day}.txt')
    assert h+'  '+ROOT.name+'/'+str(path) in pin.read_text().splitlines()
    info=read(path.with_suffix('.json'))
    assert one(f"""select count(*),sum(visits),count(*) filter(where day_utc is distinct from strptime('{day}','%Y%m%d')::date
      or ready is null or ready>timestamp '2025-02-01' or visits is null or visits<0) from '{path}'""")== (info['rows'],info['visits'],0)
    source_rows+=info['rows']
    c.execute(f"""insert into subset select day_utc,page_id,title,sum(visits) from '{path}'
      where page_id in (select page_id from ids) or title in (select title from names) group by all""")
assert one("select count(distinct day_utc) from subset")== (60,)
out.mkdir()
p=out/'slice.parquet'
c.execute(f"copy subset to '{p}' (format parquet,compression zstd)")
obj=dict(rows=one('select count(*) from subset')[0],ids=one('select count(*) from ids')[0],
   titles=one('select count(*) from names')[0],days=len(days),source_rows=source_rows,sha256=digest(p))
publish(obj,'核对全部六十个日分区，保存争议和变动页号及相关标题的逐日明细，用于重新归属',[p])
