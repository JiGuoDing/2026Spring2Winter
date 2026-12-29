"""Additional per-page counter for titles differing from the logged destination. No alias assumed."""
import sys,os,time,json,csv
from datetime import date,datetime,timedelta,timezone
from pathlib import Path
sys.path[:0]=['runtime/python313','control']
from node_audit import ROOT,record,digest,preflight
import duckdb
def read(p):return json.loads(Path(p).read_bytes())
def run(label):
    preflight()
    assert Path.cwd()==ROOT and label.isalnum()
    prior=ROOT/'priorHistory01'
    out=ROOT/label;out.mkdir()
    days=[(date(2024,12,2)+timedelta(days=i)).strftime('%Y%m%d') for i in range(60)]
    c=duckdb.connect(config={'threads':2,'memory_limit':'6GB','preserve_insertion_order':False})
    frozen=read('openingHistory01/reconstruction.json')
    assert digest(Path('openingHistory01/opening.parquet'))==frozen['sha256']
    c.execute("""create temp table target as select page_id,title from 'openingHistory01/opening.parquet'
                  where outcome in ('stable_main','replayed_main');
        create temp table history as select page_id,ns,title,ts,entity,created
        from read_parquet(['partitions/events/2024-12.parquet','partitions/events/2025-01.parquet'])
        where ts>='2024-12-02' and ts<'2025-02-01';
        create temp table stop as select page_id,max(ts::date) last_day from (
           select t.page_id,h.ts from history h join target t using(page_id)
             where h.entity='page' or h.ns is distinct from 0 or h.title is distinct from t.title or h.created>h.ts
           union all
           select t.page_id,h.ts from history h join target t using(title)
             where h.ns=0 and h.page_id is distinct from t.page_id) group by 1;
        create temp table eligible as select * from target left join stop using(page_id)""")
    done={}
    for _ in range(1440):
        for key in days:
            if key in done or not list(ROOT.glob('UPLOAD_SHA256_*_priorHistory01_'+key+'.txt')):continue
            old=read(prior/(key+'.json'))
            assert old['day']==key and old['page_sha256']==frozen['sha256'] and old['sha256']==digest(prior/(key+'.parquet'))
            dst=out/(key+'.parquet')
            assert not dst.exists()
            c.execute(f"""copy (with logged as (
              select v.page_id,sum(v.visits)::bigint id_visits,
                sum(if(v.title=t.title,v.visits,0))::bigint exact
              from 'partitions/views/{key}.parquet' v join eligible t using(page_id)
              where t.last_day is null or t.last_day<v.day_utc group by 1)
              select l.page_id,l.id_visits,l.exact,l.id_visits-l.exact as different_title,
                     s.confirmed is distinct from l.exact as disagreement
              from logged l left join '{prior}/{key}.parquet' s using(page_id))
              to '{dst}' (format parquet,compression zstd)""")
            n,total,exact,unequal,bad=c.execute(f"""select count(*),sum(id_visits),sum(exact),sum(different_title),
                    count(*) filter(disagreement or different_title<0) from '{dst}'""").fetchone()
            assert bad==0 and exact==old['categories']['linked'][1] and unequal==old['categories']['name_mismatch'][1] and total==exact+unequal
            stats=dict(page_sha256=frozen['sha256'],day=key,pages=n,reported_id=total,exact_title=exact,
                 different_title=unequal,sha256=digest(dst),source=old['source'],selected_for_sampling=False)
            f=out/(key+'.json')
            with f.open('x') as w:json.dump(stats,w)
            record(label+'_'+key,[dst,f],'历史窗口内已核验访问量','在身份稳定的时段并列记录目标页号与严格同名两种计数，逐页复算核对')
            done[key]=stats
            print(key,stats,flush=True)
        if len(done)==60:break
        time.sleep(90)
    assert len(done)==60
    files=[str(out/(k+'.parquet')) for k in days]
    dest=out/'window.parquet'
    c.execute(f"""copy (with totals as (select page_id,sum(exact)::bigint same_title,sum(id_visits)::bigint logged_id
       from read_parquet({files!r}) group by 1)
       select page_id,last_day,coalesce(same_title,0) exact_in_stable_interval,coalesce(logged_id,0) id_in_stable_interval,
           if(last_day is null,coalesce(logged_id,0),null) full_period_logged_id
       from eligible left join totals using(page_id)) to '{dest}' (format parquet,compression zstd)""")
    n,known,total,strict=c.execute(f"select count(*),count(full_period_logged_id),sum(id_in_stable_interval),sum(exact_in_stable_interval) from '{dest}'").fetchone()
    assert total==sum(x['reported_id'] for x in done.values()) and strict==sum(x['exact_title'] for x in done.values())
    f=out/'complete.json'
    with f.open('x') as w:json.dump(dict(days=60,pages=n,full_period_id_coverage=known,reported_id=total,exact_title=strict,sha256=digest(dest),sample_drawn=False),w)
    record(label+'_window',[f,dest],'60 天目标页号与严格标题汇总','保留身份变化和不确定性，未确定最终入样资格')
if __name__=='__main__':run(sys.argv[1])
