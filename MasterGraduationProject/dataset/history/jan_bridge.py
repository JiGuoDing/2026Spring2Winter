"""Pre-cutoff evidence only. Isolate pages requiring history replay instead of assuming survival."""
from base import *
from population import S
import time,numpy as np
from collections import Counter
def read(p):return json.loads(p.read_bytes())
def run():
    root=P/'roster_jan23'
    dest=S/('bridge_'+str(os.getpid()));dest.mkdir()
    daily=read(R/'bridge_events.json')
    src=S/'jan22_31.parquet'
    assert daily['unkeyed']==0 and sha(src)==daily['sha256']
    info=read(R/'prefix_015.json')
    c=db(threads=1,limit='255MB')
    c.execute(f"create view events as select * from read_parquet('{src.as_posix()}')")
    c.execute("""create temp table known_ids as select distinct page_id from events;
      create temp table names as select distinct title from events where ns=0 and title is not null""")
    assert c.execute('select count(*) from known_ids').fetchone()[0]==daily['positive_ids']
    lookup=np.zeros(90000000,dtype=np.int32)
    rows=0
    cursor=c.execute("""select page_id,case when flag='candidate' then rev else -1 end
                     from read_parquet(?)""",[(S/'prefix_015.parquet').as_posix()])
    while batch:=cursor.fetchmany(75000):
        a=np.asarray(batch,dtype=np.int64);rows+=len(batch)
        assert a[:,1].max()<2**31
        lookup[a[:,0]]=a[:,1]
    assert rows==np.count_nonzero(lookup)==info['positive_ids']
    parts={};outputs={};counts=Counter();last=None;start=time.time()
    while True:
        final=(R/'jan23/roster_verified.json').exists()
        if final:
            verified=read(R/'jan23/roster_verified.json')
            d=read(root/'verified_directory.json')['directory'];files=len(verified['parts'])
        else:
            progress=read(root/'progress.json')
            d=progress['directory'];files=progress['files']
        if last and d!=last:raise ValueError('roster reader changed')
        last=d
        for i in range(len(parts),files):
            p=root/d/f'pages_{i:03}.parquet'
            out=dest/p.name
            # Persist a compact diagnostic ledger for all main, non-redirect, nonempty wikitext rows.
            c.execute(f"""create or replace temp table part as select r.page_id,r.rev,r.nbytes,
                k.page_id is not null as activity,n.title is not null as title_claim
                from (select page_id,rev,title,nbytes from read_parquet('{p.as_posix()}')
                    where ns=0 and is_wikitext and not is_redirect and nbytes>0 and rev>0) r
                left join known_ids k using(page_id) left join names n using(title)""")
            q=c.sql('select page_id from part').fetchnumpy()['page_id']
            indexed={'pid':q,'prior':lookup[q]}
            c.register('idx',indexed)
            c.execute(f"""copy (select r.*,case when activity then 'replay_page'
                when title_claim then 'review_title' when prior=0 then 'no_event_in_15_months'
                when prior<0 then 'prior_status_conflict' when prior=rev then 'prior_version_agrees'
                else 'prior_version_conflict' end as disposition
                from part r join idx on r.page_id=idx.pid)
                to '{out.as_posix()}' (format parquet,compression zstd)""")
            c.unregister('idx')
            stats=dict(c.execute('select disposition,count(*) from read_parquet(?) group by 1',[out.as_posix()]).fetchall())
            assert sum(stats.values())==len(q)
            parts[p.name]=sha(p);outputs[p.name]=sha(out)
            counts.update(stats);start=time.time()
            print(now(),i+1,counts,flush=True)
        result=dict(utc=now(),input_parts=len(parts),types=counts,observed_main_text=sum(counts.values()),
               event_start=daily['start'],event_end_exclusive=daily['end_exclusive'],
               pre_cutoff_sources_only=True,source_verified=final,sample_drawn=False)
        if final:
            assert parts==verified['parts'] and sum(counts.values())==verified['nonempty_wikitext_nonredirect']
            result['roster_pin']=verified['source'];result['output_hashes']=outputs
            js(S/'bridge_directory.json',dict(directory=dest.name))
            js(R/'january_bridge.json',result);break
        js(root/'provisional_bridge.json',result)
        if time.time()-start>3600:raise TimeoutError('no new data')
        time.sleep(50)
    c.close()
if __name__=='__main__':run()
