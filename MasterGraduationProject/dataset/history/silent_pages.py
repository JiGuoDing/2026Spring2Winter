"""Test recovery of long-quiet pages against original text. No read of post-cutoff page state."""
from base import *
from population import S
import time
def read(f):return json.loads(f.read_bytes())
def compare(path,parts,archive_count,complete):
    xml=S/f'xml{archive_count}_months15.parquet'
    assert sha(xml)==read(R/f'xml{archive_count}_months15.json')['opening_sha256']
    paths=[(path/f'pages_{i:03}.parquet').as_posix() for i in range(parts)]
    if complete:
        approved=read(R/'january_bridge.json')
        assert len(paths)==len(approved['output_hashes']) and approved['source_verified']
        for p in paths:assert sha(Path(p))==approved['output_hashes'][Path(p).name]
    c=db(threads=1,limit='180MB')
    c.execute(f"""create view candidates as select * from read_parquet({paths!r})
                    where disposition='no_event_in_15_months';
            create view history as select * from read_parquet('{xml.as_posix()}')""")
    c.execute("""create temp table pairs as select x.page_id,x.ts,x.rev,x.nbytes,x.digest,
       case when x.flag is not null then 'frame_disagreement'
            when x.ties<>1 then 'tied' when x.quality<>'ok' then 'missing_or_invalid'
            when x.ts>='2023-11-01' then 'requires_event_trace'
            when x.rev<>a.rev then 'changed_revision' when x.nbytes<>a.nbytes then 'length_conflict'
            when x.kind='no_directive' then 'corroborated'
            else 'directive_review' end result
       from history x join candidates a using(page_id)""")
    groups=dict(c.execute('select result,count(*) from pairs group by 1').fetchall())
    count=c.execute('select count(*) from candidates').fetchone()[0]
    assert sum(groups.values())==c.execute('select count(distinct page_id) from pairs').fetchone()[0]
    assert not groups.get('frame_disagreement')
    key='recovered_silent' if complete else 'silent_preview'
    out=S/(key+'.parquet')
    if out.exists():raise FileExistsError(out)
    c.execute(f"copy pairs to '{out.as_posix()}' (format parquet,compression zstd)")
    c.close()
    info=dict(roster_parts=parts,archives=archive_count,unobserved_in_history=count,
       observed_in_xml=sum(groups.values()),outcomes=groups,without_xml=count-sum(groups.values()),
       source_verified=complete,can_sample=False,sha256=sha(out))
    js(R/(key+'.json'),info);print(info,flush=True)
if __name__=='__main__':
    if sys.argv[1]=='preview':
        info=read(P/'roster_jan23/provisional_bridge.json')
        assert info['input_parts']>=8
        compare(S/sys.argv[2],8,30,False)
    elif sys.argv[1]=='final':
        for _ in range(300):
            if (R/'january_bridge.json').exists() and (R/'xml36_months15.json').exists():break
            time.sleep(60)
        rec=read(R/'january_bridge.json')
        compare(S/read(S/'bridge_directory.json')['directory'],rec['input_parts'],36,True)
