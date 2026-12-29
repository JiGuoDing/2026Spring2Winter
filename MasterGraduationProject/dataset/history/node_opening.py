"""Run CPU-only page history reconstruction under the dedicated gpu04 construction root."""
import sys,os,csv,json
from pathlib import Path
from itertools import groupby
sys.path[:0]=['runtime/python313','control']
from node_audit import ROOT,preflight,record,digest
from opening_life import resolve,examples
import duckdb
def read(p):return json.loads(Path(p).read_bytes())
def iterate(c):
    while rows:=c.fetchmany(30000):yield from rows
def main():
    preflight()
    assert Path.cwd()==ROOT and duckdb.__version__=='1.4.3'
    examples()
    label=sys.argv[1]
    assert label.isalnum()
    jan=read('rosters/jan23/roster_verified.json')
    assert jan['complete'] and jan['source']==read('review_018/opening_union.json')['roster_pin']
    inputs=[]
    for p,h in jan['parts'].items():
        file=Path('rosters/jan23')/p
        assert digest(file)==h
        inputs.append(str(file))
    for k,m in [('opening_union','review_018'),('jan22_31','population')]:
        assert digest(Path('population/'+k+'.parquet'))==read(m+'/'+('bridge_events' if k=='jan22_31' else k)+'.json')['sha256']
    out=ROOT/label
    out.mkdir()
    c=duckdb.connect(config={'threads':3,'memory_limit':'7GB','preserve_insertion_order':False})
    c.execute(f"""create temp table jan as select * from read_parquet({inputs!r});
        create view ev as from 'population/jan22_31.parquet';
        create view work as from 'population/opening_union.parquet';
        create temp table active as select distinct page_id from ev""")
    assert c.execute('select count(*) from jan').fetchone()[0]==jan['rows']
    counts=c.execute("""select count(*),count(distinct page_id),min(ts),max(ts) from ev""").fetchone()
    assert counts[:2]==(2486755,1144829) and str(counts[3])<'2025-02-01'
    c.execute("""create temp table seeds as select * from jan semi join active using(page_id)""")
    print('source checks complete',counts,flush=True)
    cur=c.execute("""select e.page_id,j.ns,j.title,j.rev,j.nbytes,j.is_redirect,j.is_wikitext,
            e.ts,e.entity,e.action,e.ns,e.title,e.rev,e.parent,e.nbytes,e.created
            from ev e left join seeds j using(page_id) order by e.page_id,e.ts""")
    raw=out/'replay.csv'
    with raw.open('x',newline='',encoding='utf8') as f:
        w=csv.writer(f,lineterminator='\n')
        for i,(pid,grp) in enumerate(groupby(iterate(cur),lambda x:x[0]),1):
            g=list(grp)
            anchor=g[0][1:7] if g[0][1] is not None else None
            w.writerow((pid,*resolve(anchor,[x[7:] for x in g])))
    assert i==counts[1]
    print('replayed',i,flush=True)
    c.execute(f"""create temp table replay as from read_csv('{raw}',header=false,auto_detect=false,
         delim=',',quote='"',escape='"',columns={{'page_id':'bigint','status':'varchar','reason':'varchar',
         'anchor':'varchar','actions':'varchar','skipped':'int','generation':'int','ns':'int',
         'title':'varchar','rev':'bigint','nbytes':'bigint','is_redirect':'bool','wikitext':'bool'}});
         create temp table still as select j.page_id,j.title,j.rev,j.nbytes,j.is_redirect,j.is_wikitext
             from jan j anti join active using(page_id) where j.ns=0;
         create temp table claims as select title,count(*) as owners from (
             select title from still union all select title from replay where status='live')
             group by title having count(*)>1;
         create temp table disputed as select distinct title from ev semi join
             (select page_id from replay where status='review') r using(page_id) where ns=0 and title is not null""")
    f=out/'opening.parquet'
    # Retain the complete investigation list. A live page can still be a redirect or have missing content.
    c.execute(f"""copy (with combined as (
       select u.page_id,u.origin,u.disposition,u.flag18,u.quiet_xml,u.activity_class,u.jan_rev,
          coalesce(r.status,'static') as status,r.reason,r.anchor,r.actions,r.skipped,r.generation,
          coalesce(r.title,s.title) title,coalesce(r.rev,s.rev) rev,
          coalesce(r.nbytes,s.nbytes) nbytes,coalesce(r.is_redirect,s.is_redirect) is_redirect,
          coalesce(r.wikitext,s.is_wikitext) wikitext
       from work u left join replay r using(page_id) left join still s using(page_id))
       select x.*,case when status in ('review','deleted','outside') then status
            when x.title is null or x.rev is null or x.rev<=0 then 'missing_identity'
            when claims.owners>1 then 'title_collision'
            when disputed.title is not null then 'title_unclear'
            when x.page_id in (70069766,83752835) then 'id_dispute'
            when status='static' and disposition in ('prior_status_conflict','prior_version_conflict') then 'older_conflict'
            when status='static' and flag18 is not null and flag18<>'candidate' then 'older_conflict'
            when x.is_redirect then 'redirect'
            when x.nbytes<=0 or x.wikitext=false then 'nontext'
            when status='static' then 'stable_main'
            else 'replayed_main' end as outcome
           from combined x left join claims on claims.title=x.title left join disputed on disputed.title=x.title)
           to '{f}' (format parquet,compression zstd)""")
    c.execute(f"create view result as from '{f}'")
    def pairs(sql):return dict(c.execute(sql).fetchall())
    inputs_n=read('review_018/opening_union.json')['unique_ids']
    assert c.execute("""select count(*),count(distinct page_id),count(*) filter(status='static' and origin<>'only_jan_text'),
      count(*) filter(status<>'static' and origin='only_jan_text') from result""").fetchone()==(inputs_n,inputs_n,0,0)
    assert c.execute("""select count(*)-count(distinct title) from result where outcome in ('stable_main','replayed_main')""").fetchone()[0]==0
    report=dict(rows=inputs_n,events=counts[0],active=i,
        status=pairs("select status,count(*) from result group by 1"),
        outcomes=pairs("select outcome,count(*) from result group by 1"),
        unresolved=pairs("select reason,count(*) from replay where status='review' group by 1"),
        roots=pairs("select anchor,count(*) from replay group by 1"),
        lifecycle=c.execute("""select activity_class,status,count(*) from result where activity_class is not null group by 1,2 order by 1,2""").fetchall(),
        main_by_class=c.execute("""select coalesce(activity_class,'inactive'),outcome,count(*) from result where outcome in ('stable_main','replayed_main') group by 1,2 order by 1,2""").fetchall(),
        visibility='ts < 2025-02-01T00:00:00Z',roster=jan['source'],sha256=digest(f),source_code=digest(Path(__file__)),
        resolver=digest(Path(__file__).with_name('opening_life.py')),sample_drawn=False,final_body_verified=False)
    assert sum(report['outcomes'].values())==inputs_n and sum(report['unresolved'].values())==report['status'].get('review',0)
    c.close()
    receipt=out/'reconstruction.json'
    with receipt.open('x') as fh:json.dump(report,fh,indent=2)
    ack=record(label,[raw,f,receipt],'期初前名册及 1 月 22 日至 31 日事件','逐秒回放存续状态并隔离标题与身份争议，未抽样')
    print(json.dumps(dict(report=report,manifest=ack['manifest'])),flush=True)
if __name__=='__main__':main()
