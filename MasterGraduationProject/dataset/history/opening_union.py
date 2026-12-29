"""Build a pre-cutoff investigation list. No admission, activity imputation or post-cutoff reads."""
from population import S
from store_coverage import read
from base import *

def build():
    j=read(R/'january_bridge.json')
    assert j['source_verified'] and j['pre_cutoff_sources_only']
    folder=S/read(S/'bridge_directory.json')['directory']
    names=[]
    for n,h in j['output_hashes'].items():
        assert sha(folder/n)==h
        names.append((folder/n).as_posix())
    c=db(threads=1,limit='430MB')
    c.execute(f"create view jan as select * from read_parquet({names!r})")
    for alias,file,report,key in [
        ('changes','active_chains','active_chains','sha256'),('anchors','active_replay','active_replay','sha256'),
        ('old','prefix_018','prefix_018','frame_sha256'),('bodies','recovered_silent','recovered_silent','sha256')]:
        p=S/(file+'.parquet')
        assert sha(p)==read(R/(report+'.json'))[key]
        c.execute(f"create view {alias} as select * from read_parquet('{p.as_posix()}')")
    a,b=read(R/'sampling_design.json')['bytes']
    f=S/'opening_union.parquet'
    if f.exists():raise FileExistsError(f)
    temp=f.with_suffix(f'.{os.getpid()}.part')
    c.execute(f"""copy (with both_inputs as (
            select coalesce(j.page_id,d.page_id) page_id,j.rev as jan_rev,j.nbytes as jan_bytes,
            j.disposition,d.class as activity_class,d.last_rev as observed_last_edit,
            case when j.page_id is null then 'only_activity' when d.page_id is null then 'only_jan_text'
            else 'both' end origin from jan j full join changes d using(page_id))
        select u.*,a.result as anchor_check,o.flag as flag18,o.rev as rev18,t.result as quiet_xml
        from both_inputs u left join anchors a using(page_id)
        left join bodies t using(page_id) left join old o using(page_id))
        to '{temp.as_posix()}' (format parquet, compression zstd)""")
    c.close()
    validate(temp)

def validate(temp):
    f=S/'opening_union.parquet'
    assert temp.parent==S and temp.is_file() and not f.exists()
    j=read(R/'january_bridge.json')
    assert j['source_verified'] and j['pre_cutoff_sources_only']
    a,b=read(R/'sampling_design.json')['bytes']
    c=db(threads=1,limit='430MB')
    c.execute(f"create view ids as select * from read_parquet('{temp.as_posix()}')")
    (n,distinct_n,bad,anchored),=c.execute("""select count(*),count(distinct page_id),
         count(*) filter(where page_id<=0 or ((origin='both') is distinct from coalesce(disposition='replay_page',false))),
         count(anchor_check) from ids""").fetchall()
    assert n==distinct_n and bad==0 and anchored==read(R/'active_replay.json')['unambiguous_page_chains']
    sources=dict(c.sql('select origin,count(*) from ids group by 1').fetchall())
    assert sources['both']+sources['only_jan_text']==j['observed_main_text']
    assert sources['both']+sources['only_activity']==read(R/'bridge_events.json')['positive_ids']
    outside=dict(c.sql("select activity_class,count(*) from ids where origin='only_activity' group by 1").fetchall())
    sizes=c.sql(f"""select case when jan_bytes<{a} then 1 when jan_bytes<{b} then 2 else 3 end bucket,
        count(*),count(*) filter(disposition='no_event_in_15_months'),
        count(*) filter(flag18 is null),count(*) filter(flag18 is null and disposition='no_event_in_15_months'),
        count(*) filter(flag18 is null and quiet_xml='corroborated')
        from ids where jan_rev is not null group by 1 order by 1""").fetchall()
    sizes=[dict(zip(['bucket','jan','quiet15','absent18','quiet_still_absent18','xml_confirmed_quiet18'],row)) for row in sizes]
    totals={k:sum(row[k] for row in sizes) for k in sizes[0] if k!='bucket'}
    assert totals['jan']==j['observed_main_text'] and totals['quiet15']==j['types']['no_event_in_15_months']
    assert totals['quiet_still_absent18']==read(R/'quiet_sensitivity.json')['still_without_18']
    exceptions=c.sql("""select page_id,quiet_xml,flag18 from ids where quiet_xml is not null and quiet_xml<>'corroborated'""").fetchall()
    c.close()
    temp.rename(f)
    report=dict(utc=now(),roster_pin=j['roster_pin'],unique_ids=n,origins=sources,only_activity=outside,
                jan_byte_bounds=[a,b],by_jan_bytes=sizes,totals=totals,exceptions=exceptions,
                eligible_population=False,sample_drawn=False,sha256=sha(f))
    js(R/'opening_union.json',report)
    print(report,flush=True)

if __name__=='__main__':build()
