"""Partition XML-only IDs by date, with no assumption about their historical namespace."""
from sample_design import *
def run():
    s=design()
    c=db(threads=1,limit='210MB')
    m=P/'sample/expanded_opening.parquet'
    assert sha(m)==json.loads((R/'expanded_opening.json').read_bytes())['expanded_sha256']
    c.execute(f"""create view obs as select * from read_parquet('{m.as_posix()}');
          create temp table xml(page_id bigint,rev bigint,ts timestamp,parent bigint,
                nbytes bigint,quality varchar,digest varchar,kind varchar)""")
    for r in json.loads((R/'node_shards.json').read_bytes())['shards']:
        p=P/'expansion'/(r['job']+'.tsv.gz')
        c.execute(f"""copy xml from '{p.as_posix()}' (format csv,header false,compression gzip,delim '\t',quote '',escape '')""")
    unmatched=c.execute("""with missing as (select * from xml anti join obs using(page_id)
                      qualify row_number() over(partition by page_id order by rev)=1)
                     select count(*),count(*) filter(ts<'2024-02-01'),count(*) filter(ts>='2024-02-01')
                     from missing""").fetchone()
    report=json.loads((R/'expanded_opening.json').read_bytes())
    assert unmatched[0]==report['absent_from_annual']==sum(unmatched[1:])
    gap=P/'sample/xml_without_annual_claim.parquet'
    if not gap.exists():
        tmp=gap.with_suffix(f'.{os.getpid()}.part')
        c.execute(f"""copy (select * from xml anti join obs using(page_id) order by page_id,rev)
                 to '{tmp.as_posix()}' (format parquet,compression zstd)""")
        tmp.rename(gap)
    assert c.execute("select count(distinct page_id) from read_parquet(?)",[gap.as_posix()]).fetchone()[0]==unmatched[0]
    agg=c.execute("""select case when ts<'2024-05-01' then 'older' else 'recent' end period_label,
       count(*),count(*) filter(result='text_candidate'),count(*) filter(result in ('direct','qualified'))
       from obs where flag='candidate' group by 1 order by 1""").fetchall()
    records=c.execute("""select page_id,ts,nbytes,NULL from obs where flag='candidate' and result='text_candidate'
        order by page_id""").fetchall()
    counts=Counter(bucket(*r[1:],s) for r in records)
    k=min(1000,len(records))
    got=sample(records,counts,k,s)
    assert got==sample(records,counts,k,s) and len(set(x for v in got.values() for x in v))==k
    data=dict(gap_sha256=sha(gap),absent_from_annual=unmatched[0],last_xml_before_window=unmatched[1],last_xml_inside_window=unmatched[2],
       annual_by_last_edit=[dict(group=g,candidates=n,text=t,redirects=d) for g,n,t,d in agg],
       software_check=dict(rows=len(records),nonempty_cells=len(got),test_count=k,repeatable=True,
         saved_ids=False,traffic_used=False,production_draw=False))
    js(R/'coverage_gap.json',data);print(data)
if __name__=='__main__':run()
