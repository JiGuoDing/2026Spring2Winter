"""Conservative audit of the pre-opening traffic. Keep day-level exclusions and never backfill with future data."""
import sys,os,time,json,csv
from datetime import date,datetime,timedelta,timezone
from pathlib import Path
sys.path[:0]=['runtime/python313','control']
from node_audit import ROOT,BASE,record,digest,preflight
import duckdb
def read(p):return json.loads(Path(p).read_bytes())
def stamp():return datetime.now(timezone.utc).isoformat()
def check_source(key):
    reports=list(ROOT.glob('UPLOAD_SHA256_*_daily_'+key+'.txt'))
    if not reports:return False
    assert len(reports)==1
    lines=reports[0].read_text().splitlines()
    if len(lines)<5:return False
    hashes={line.split('  ',1)[1]:line.split('  ',1)[0] for line in lines}
    assert len(hashes)==5
    for name in ['views/'+key+'.json','views/'+key+'.parquet','joint/'+key+'.json','view_keys/'+key+'.json']:
        path=Path('partitions')/name
        assert digest(path)==hashes[ROOT.name+'/'+str(path)]
    return True
def run(label):
    preflight()
    assert label.isalnum() and Path.cwd()==ROOT
    spec=read('population/sampling_design.json')
    start=date.fromisoformat(spec['traffic_start'])
    days=[(start+timedelta(days=x)).strftime('%Y%m%d') for x in range(60)]
    assert days[0]=='20241202' and days[-1]=='20250130'
    calendar={r['day_utc'].replace('-',''):r for r in csv.DictReader(open('core/calendar.csv',encoding='utf-8-sig'))}
    assert all(calendar[d]['view_assumed_release_utc']<=spec['snapshot'] for d in days)
    frozen=read('openingHistory01/reconstruction.json')
    assert digest(Path('openingHistory01/opening.parquet'))==frozen['sha256']
    out=ROOT/label;out.mkdir(exist_ok=True)
    c=duckdb.connect(config={'threads':2,'memory_limit':'7GB','preserve_insertion_order':False})
    # A high-confidence suffix is bounded by the last lifecycle event, name mismatch or conflicting title claim.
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
    n,restricted=c.execute("select count(*),count(last_day) from eligible").fetchone()
    assert n==sum(frozen['outcomes'][k] for k in ['stable_main','replayed_main'])
    print(stamp(),'pages',n,'partial coverage',restricted,flush=True)
    done={}
    for key in days:
        p=out/(key+'.json')
        if p.exists():
            meta=read(p)
            assert meta['page_sha256']==frozen['sha256'] and digest(out/(key+'.parquet'))==meta['sha256']
            assert list(ROOT.glob('UPLOAD_SHA256_*_'+label+'_'+key+'.txt'))
            done[key]=meta
    for _ in range(1440):
        for key in days:
            if key in done or not check_source(key):continue
            date_s=calendar[key]['day_utc']
            raw=read('partitions/views/'+key+'.json')
            checks=read('partitions/view_keys/'+key+'.json')
            assert checks['repeated_keys']==0 and checks['input_sha256']==raw['sha256']
            assert raw['ready']==calendar[key]['view_assumed_release_utc'] and raw['input']==calendar[key]['view_file']
            dest=out/(key+'.parquet')
            if dest.exists():raise FileExistsError(dest)
            tmp=out/(key+'.'+str(os.getpid())+'.part')
            c.execute(f"""create or replace temp table dayrows as
               select v.page_id,v.title,v.visits,t.page_id as matched,
               case when v.page_id is null then 'missing_id'
                    when t.page_id is null then 'not_target'
                    when t.last_day>=date '{date_s}' then 'history_unclear'
                    when t.title is distinct from v.title then 'name_mismatch'
                    else 'linked' end as status
               from 'partitions/views/{key}.parquet' v left join eligible t using(page_id)
               where day_utc=date '{date_s}' and ready=timestamp '{raw['ready'][:19]}'""")
            tally={k:[a,b] for k,a,b in c.execute('select status,count(*),sum(visits) from dayrows group by 1').fetchall()}
            assert sum(x[0] for x in tally.values())==raw['rows']==checks['rows']
            assert sum(x[1] for x in tally.values())==raw['visits']
            assert tally.get('missing_id',[0,0])[1]==raw['no_id_visits']
            # Other claims to a title (including missing IDs) introduce doubt, never extra counted views.
            c.execute(f"""copy (with observed as (
              select matched page_id,sum(if(status='linked',visits,0))::bigint confirmed,
                bool_or(status<>'linked') disputed from dayrows where matched is not null group by 1),
              contested as (select distinct t.page_id from dayrows d join target t using(title)
                where d.page_id is distinct from t.page_id)
              select coalesce(o.page_id,u.page_id) page_id,coalesce(o.confirmed,0) confirmed,
                    (coalesce(o.disputed,false) or u.page_id is not null) uncertain
                from observed o full join contested u using(page_id)) to '{tmp}' (format parquet,compression zstd)""")
            linked,disputed=c.execute("select sum(confirmed),count(*) filter(uncertain) from read_parquet(?)",[str(tmp)]).fetchone()
            assert linked==tally.get('linked',[0,0])[1]
            tmp.rename(dest)
            info=dict(day=key,utc=stamp(),source=raw['sha256'],page_sha256=frozen['sha256'],sha256=digest(dest),
                      rows=raw['rows'],visits=raw['visits'],categories=tally,uncertain_pages=disputed)
            p=out/(key+'.json')
            with p.open('x') as handle:json.dump(info,handle)
            record(label+'_'+key,[p,dest],'期初前已校验日访问量与历史身份','以稳定页号和当日标题核实访问量，不对无页号访问强制归属')
            done[key]=info
            print(stamp(),key,info,flush=True)
        if len(done)==60:break
        time.sleep(80)
    if len(done)!=60:raise TimeoutError('incomplete prior traffic')
    paths=[str(out/(key+'.parquet')) for key in days]
    result=out/'window.parquet'
    assert not result.exists()
    c.execute(f"""copy (with volume as (select page_id,sum(confirmed)::bigint linked_visits,
               bool_or(uncertain) disputed from read_parquet({paths!r}) group by 1)
           select e.page_id,e.last_day,coalesce(v.linked_visits,0) linked_lower_bound,
           coalesce(v.disputed,false) disputed,
           case when e.last_day is null and not coalesce(v.disputed,false) then coalesce(v.linked_visits,0) end as unambiguous_logged_visits
           from eligible e left join volume v using(page_id)) to '{result}' (format parquet,compression zstd)""")
    count,clear,total=c.execute(f"select count(distinct page_id),count(unambiguous_logged_visits),sum(linked_lower_bound) from '{result}'").fetchone()
    assert count==n and total==sum(x['categories'].get('linked',[0,0])[1] for x in done.values())
    summary=out/'complete.json'
    with summary.open('x') as f:json.dump(dict(days=60,utc=stamp(),pages=count,full_unambiguous=clear,linked=total,
            unknown=count-clear,sha256=digest(result),sample_drawn=False),f)
    record(label+'_window',[result,summary],'期初前 60 个可见日分区','仅汇总无冲突区间的可归属访问，不按零值填补不明状态')
    c.close()
if __name__=='__main__':run(sys.argv[1])
