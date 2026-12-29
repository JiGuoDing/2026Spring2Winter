"""Resolve all original XML-only claims against a fixed longer history, without imputing unknowns."""
from base import *
from identity_input import event
from population import S
def run(n=15):
    c=db(threads=1,limit='235MB')
    info=json.loads((R/f'prefix_{n:03}.json').read_bytes())
    gap=S/'xml_without_annual_claim.parquet'
    assert sha(gap)==json.loads((R/'coverage_gap.json').read_bytes())['gap_sha256']
    c.execute(f"""create temp table missing as select *,count(*) over(partition by page_id) as ties
          from read_parquet('{gap.as_posix()}') qualify row_number() over(partition by page_id order by rev)=1""")
    c.execute(f"""create temp table evidence as select f.* from read_parquet('{(S/f'prefix_{n:03}.parquet').as_posix()}') f
                    semi join missing using(page_id)""")
    c.execute("""create temp table raw(page_id bigint,ts timestamp,rev bigint,ns int,parent bigint,
                nbytes bigint,content_hash varchar,title varchar)""")
    history=sorted(m for m in info['prior_month_digests'] if m<'2024-02')
    for m in history:
        c.execute("""insert into raw select e.page_id,e.ts,e.rev,e.ns,e.parent,e.nbytes,e.content_hash,e.title
             from read_parquet(?) e semi join missing x using(page_id,ts,rev) where entity='revision'""",[event(m).as_posix()])
        print(now(),m,flush=True)
    c.execute("""create temp table joined as select x.page_id,x.ts,x.rev,x.nbytes,x.kind,x.quality,
           f.flag,f.ts event_time,f.rev event_revision,
           case when f.page_id is null and x.ts<? then 'before_history'
                when f.page_id is null then 'absent_inside_history'
                when f.flag<>'candidate' then f.flag
                when x.ties<>1 then 'tied'
                when f.rev is distinct from x.rev or f.ts<>x.ts then 'different_revision'
                when x.quality<>'ok' then 'body_problem'
                when e.n is distinct from 1 or e.ns is distinct from 0 or e.title is null
                     or coalesce(e.parent,0)<>x.parent or e.nbytes is distinct from x.nbytes
                     or e.content_hash is distinct from x.digest then 'event_mismatch'
                when x.kind='no_directive' then 'preliminary_text'
                when x.kind in ('direct','qualified') then x.kind else 'review_body' end status
           from missing x left join evidence f on f.page_id=x.page_id
           left join (select *,count(*) over(partition by page_id) n from raw
             qualify row_number() over(partition by page_id order by rev)=1) e on x.page_id=e.page_id""",[info['start']+'-01'])
    groups=dict(c.execute("select status,count(*) from joined group by 1").fetchall())
    assert sum(groups.values())==213140
    # Do not infer a historical namespace from the XML export title.
    stale=c.execute("""select page_id,rev,ts from joined where status='absent_inside_history' order by page_id limit 12""").fetchall()
    dst=S/f'gap_{n:03}.parquet'
    if dst.exists():raise FileExistsError(dst)
    c.execute(f"copy joined to '{dst.as_posix()}' (format parquet,compression zstd)")
    c.close()
    report=dict(original_ids=sum(groups.values()),start=info['start'],found=sum(groups.values())-groups.get('absent_inside_history',0)-groups.get('before_history',0),
                outcomes=groups,examples_absent=stale,sha256=sha(dst),sample_drawn=False)
    js(R/f'gap_{n:03}.json',report);print(report)
if __name__=='__main__':run(int(sys.argv[1]))
