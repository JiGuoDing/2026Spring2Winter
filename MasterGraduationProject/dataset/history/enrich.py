"""Compare the XML as-of revision to both structural frames and the raw event source."""
from population import S,MONTHS
from identity_input import *
import time

def crosscheck():
    report=json.loads((R/'node_shards.json').read_bytes())
    assert report['verified_packs']==12
    annual=S/'annual.parquet'
    meta=json.loads((R/'population_year.json').read_bytes())
    assert sha(annual)==meta['frame_sha256']
    c=db(threads=1,limit='300MB')
    c.execute("""create temp table xml(page_id bigint,rev bigint,ts timestamp,parent bigint,
                nbytes bigint,quality varchar,digest varchar,kind varchar)""")
    for s in report['shards']:
        p=P/'expansion'/(s['job']+'.tsv.gz')
        c.execute(f"""copy xml from '{p.as_posix()}' (format csv,header false,compression gzip,delim '\t',quote '',escape '')""")
        assert c.execute(f"select count(*) from xml where page_id between {s['lo']} and {s['hi']}").fetchone()[0]==s['counts']['opening_rows']
    n,distinct_ids,unique_rev,late=c.execute("""select count(*),count(distinct page_id),count(distinct rev),
           count(*) filter(ts>='2025-02-01' or ts is null) from xml""").fetchone()
    assert n==unique_rev==report['counts']['opening_rows'] and not late
    c.execute("""create temp table x as select *,count(*) over(partition by page_id) as ties
          from xml qualify row_number() over(partition by page_id order by rev)=1""")
    c.execute("""create temp table raw_events as select page_id,rev,ts,ns,title,parent,nbytes,content_hash
           from read_parquet(?) where entity='revision' limit 0""",[(S/'source_2025-01.parquet').as_posix()])
    for m in MONTHS:
        p=S/('source_'+m+'.parquet')
        info=json.loads(p.with_suffix('.json').read_bytes())
        assert info['source']==fingerprint(m) and info['sha256']==sha(p)
        c.execute("""insert into raw_events select e.page_id,e.rev,e.ts,e.ns,e.title,e.parent,e.nbytes,e.content_hash
           from read_parquet(?) e semi join x using(page_id,ts,rev) where e.entity='revision'""",[p.as_posix()])
    c.execute(f"""create temp table matched as select a.page_id,a.ts,a.rev,a.title,a.flag,x.ties,x.nbytes,x.digest,
        case when x.ties>1 then 'tied'
          when a.rev is distinct from x.rev or a.ts<>x.ts then 'revision_differs'
          when x.quality is distinct from 'ok' then coalesce(x.quality,'absent')
          when e.claims is distinct from 1 or e.ns is distinct from 0 or a.title is distinct from e.title
              or e.nbytes is distinct from x.nbytes or coalesce(e.parent,0)<>x.parent
              or e.content_hash is distinct from x.digest then 'event_review'
          when x.kind='no_directive' then 'text_candidate'
          when x.kind in ('direct','qualified') then x.kind else 'body_review' end result
        from read_parquet('{annual.as_posix()}') a join x using(page_id)
        left join (select *,count(*) over(partition by page_id,ts,rev) claims from raw_events
               qualify row_number() over(partition by page_id,ts,rev order by title)=1) e
               on e.page_id=x.page_id and e.ts=x.ts and e.rev=x.rev""")
    def counts(where):
        return dict(c.execute("select result,count(*) from matched where "+where+" group by 1").fetchall())
    year=counts("flag='candidate'")
    c.execute(f"""create temp table baseline as select page_id,screen from read_parquet('{(H/'opening.parquet').as_posix()}')
        semi join x using(page_id) where screen in ('text_candidate','body_not_covered','body_review','lineage_review','direct','qualified')""")
    assert c.execute("select count(*) from baseline where screen<>'body_not_covered'").fetchone()[0]==0
    nine=counts('page_id in (select page_id from baseline)')
    assert sum(nine.values())==c.execute('select count(*) from baseline').fetchone()[0]
    orig=json.loads((R/'opening.json').read_bytes())['screen']
    by_flag=dict(c.execute("select flag,count(*) from matched group by 1").fetchall())
    path=S/'expanded_opening.parquet'
    assert not path.exists()
    c.execute(f"copy matched to '{path.as_posix()}' (format parquet,compression zstd)")
    res=dict(cutoff=meta['cutoff'],xml_opening_ids=distinct_ids,xml_extra_rows=n-distinct_ids,
        tied_ids=c.execute('select count(*) from x where ties>1').fetchone()[0],annual_by_flag=by_flag,
        absent_from_annual=distinct_ids-sum(by_flag.values()),annual_screen=year,nine_month_screen=nine,
        original_nine_month_text=orig['text_candidate'],combined_nine_month_preliminary=orig['text_candidate']+nine.get('text_candidate',0),
        expanded_sha256=sha(path),sample_drawn=False,full_lifecycle_verified=False)
    c.close()
    js(R/'expanded_opening.json',res)
    print(now(),res,flush=True)
if __name__=='__main__':
    for _ in range(120):
        if ((R/'population_year.json').exists() and all((S/('source_'+m+'.json')).exists() for m in MONTHS)
            and json.loads((R/'node_shards.json').read_bytes())['verified_packs']==12):break
        time.sleep(10)
    crosscheck()
