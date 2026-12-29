"""Check incoming 60-day partitions against both the original population and the 72-archive list."""
import json,sys,time
from datetime import date,timedelta
from pathlib import Path
sys.path[:0]=['runtime/python313','control']
from node_audit import ROOT,digest,record,preflight
import duckdb
def read(p):return json.loads(Path(p).read_bytes())
def checked(label,p):
    pin,=ROOT.glob('UPLOAD_SHA256_*_'+label+'.txt')
    manifest=dict(x.split('  ',1)[::-1] for x in pin.read_text().splitlines())
    h=manifest[ROOT.name+'/'+p]
    assert digest(Path(p))==h
    return h
def setup(scope):
    assert checked('scope72','scope72/candidates.parquet')==scope
    c=duckdb.connect(config={'threads':2,'memory_limit':'7GB','preserve_insertion_order':False})
    c.execute("""create temp table pop as select page_id,title,cohort,last_day from 'scope72/candidates.parquet';
      create temp table dropped as select page_id from 'openingHistory01/opening.parquet'
      anti join pop using(page_id) where outcome in ('stable_main','replayed_main')""")
    assert c.execute("select count(*) from dropped").fetchone()[0]==6930968-c.execute("select count(*) from pop where cohort='original'").fetchone()[0]
    return c
def day(c,k,scope,dest):
    log=read('idViews01/'+k+'.json')
    strict=read('priorHistory01/'+k+'.json')
    source=read('partitions/views/'+k+'.json')
    assert log['source']==strict['source']==source['sha256']
    assert log['day']==strict['day']==k and log['exact_title']==strict['categories']['linked'][1]
    assert log['sha256']==checked('idViews01_'+k,'idViews01/'+k+'.parquet')
    path='partitions/views/'+k+'.parquet'
    h=checked('daily_'+k,path)
    assert c.execute(f"""select count(*),sum(visits),count(*) filter(day_utc is distinct from strptime('{k}','%Y%m%d')::date
        or ready is distinct from timestamp '{source['ready'][:19]}' or ready>timestamp '2025-02-01' or visits is null or visits<0) from '{path}'""").fetchone()==(source['rows'],source['visits'],0)
    c.execute(f"""create or replace temp table by_id as select p.page_id,
        sum(v.visits)::bigint id_visits,sum(if(v.title=p.title,v.visits,0))::bigint same_title
       from '{path}' v join pop p using(page_id) where p.last_day is null or p.last_day<v.day_utc group by 1;
    create or replace temp table uncertain as select p.page_id,sum(if(v.page_id is null,v.visits,0))::bigint absent_id,
        sum(if(v.page_id is not null,v.visits,0))::bigint other_id
        from '{path}' v join pop p using(title) where v.page_id is distinct from p.page_id
         and (p.last_day is null or p.last_day<v.day_utc) group by 1;
    create or replace temp table totals as select page_id,coalesce(id_visits,0) id_visits,
      coalesce(same_title,0) same_title,coalesce(absent_id,0) absent_id,coalesce(other_id,0) other_id
      from by_id full join uncertain using(page_id)""")
    assert c.execute(f"""with remain as (select t.page_id,t.id_visits,t.same_title from by_id t join pop p using(page_id)
       where p.cohort='original'),old as (from 'idViews01/{k}.parquet' anti join dropped using(page_id))
       select count(*) from remain full join old using(page_id) where remain.id_visits is distinct from old.id_visits
        or remain.same_title is distinct from old.exact""").fetchone()==(0,)
    groups=c.execute("""select cohort,count(*) filter(t.id_visits>0),sum(t.id_visits),sum(t.same_title)
       from totals t join pop using(page_id) group by 1 order by 1""").fetchall()
    n,v,x,bad=c.execute("""select count(*),sum(id_visits),sum(same_title),
       count(*) filter(same_title>id_visits or absent_id<0 or other_id<0) from totals""").fetchone()
    assert 0<=x<=v<=source['visits'] and v==sum(z[2] for z in groups) and not bad
    f=dest/(k+'.parquet')
    assert not f.exists()
    c.execute(f"copy totals to '{f}' (format parquet,compression zstd)")
    stat=dict(day=k,source=h,scope=scope,rows=n,id_visits=v,same_title=x,by_cohort=groups,sha256=digest(f))
    receipt=dest/(k+'.json')
    with receipt.open('x') as handle:json.dump(stat,handle)
    record(dest.name+'_'+k,[f,receipt],'按 72 包候选表与完整日分区复算访问量','逐页复查与初始名单交集的两种计数并分开记录缺页号与同名异号')
    return stat
def run(scope):
    preflight()
    assert Path.cwd()==ROOT and scope==read('scope72/audit.json')['sha256']
    dest=ROOT/'scopeDays72'
    dest.mkdir(exist_ok=True)
    c=setup(scope)
    days=[(date(2024,12,2)+timedelta(days=i)).strftime('%Y%m%d') for i in range(60)]
    pending=set(days)
    for _ in range(1440):
        for k in sorted(pending):
            if (dest/(k+'.json')).exists():
                stat=read(dest/(k+'.json'))
                assert stat['scope']==scope and stat['sha256']==checked(dest.name+'_'+k,dest.name+'/'+k+'.parquet')
            elif list(ROOT.glob('UPLOAD_SHA256_*_idViews01_'+k+'.txt')):
                stat=day(c,k,scope,dest)
            else:continue
            pending.remove(k)
            print(k,len(days)-len(pending),stat['id_visits'],flush=True)
        if not pending:break
        time.sleep(120)
    assert not pending,pending
if __name__=='__main__':run(sys.argv[1])
