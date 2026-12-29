"""Verify the entry point of simple main-page revision chains against the pre-cutoff export."""
from base import *
from population import S
from store_coverage import wait_file,read
def run():
    first=S/'active_chains.parquet';src=S/'jan22_31.parquet'
    chain=read(R/'active_chains.json')
    assert sha(first)==chain['sha256'] and sha(src)==read(R/'bridge_events.json')['sha256']
    c=db(threads=1,limit='310MB')
    c.execute(f"""create temp table pages as select page_id,last_rev,last_edit,edits
             from read_parquet('{first.as_posix()}') where class='one_name_linked';
        create temp table revisions as select page_id,title,rev,parent,ts,nbytes,content_hash
        from read_parquet('{src.as_posix()}') semi join pages using(page_id) where entity='revision'""")
    c.execute("""create temp table endpoints as select page_id,arg_min(parent,ts) first_parent,min(ts) first_ts,
        arg_min(coalesce(parent,0),ts) guard_parent,min(title) title,count(*) n,
        arg_max(rev,ts) final_rev,max(ts) final_ts from revisions group by page_id""")
    assert c.execute("""select count(*) from endpoints join pages using(page_id)
        where n=edits and last_edit=final_ts and last_rev=final_rev""").fetchone()[0]==chain['groups']['one_name_linked']
    print(now(),'guard chains verified',flush=True)
    completed=wait_file(R/'jan23/roster_verified.json')
    root=P/'roster_jan23'
    folder=root/read(root/'verified_directory.json')['directory']
    parts=[(folder/p).as_posix() for p in completed['parts']]
    c.execute(f"""create temp table anchors as select page_id,title,ns,rev,nbytes from read_parquet({parts!r})
               semi join pages using(page_id)""")
    # The export may already include some events on 23 Jan. A valid anchor is either the actual first parent
    # or a unique revision of this chain. Never apply an already included revision twice.
    c.execute("""create temp table match_points as select e.page_id,e.rev,min(e.ts) anchor,
            min(e.nbytes) event_bytes,count(*) claims
            from revisions e semi join anchors using(page_id,rev) group by 1,2""")
    out=S/'active_replay.parquet'
    if out.exists():raise FileExistsError(out)
    c.execute(f"""copy (select e.page_id,e.final_rev,e.final_ts,a.rev as anchor_rev,m.anchor,e.n,
            case when a.page_id is null then 'absent_in_earlier_export'
                 when a.ns<>0 or a.title is distinct from e.title then 'identity_review'
                 when m.claims>1 then 'duplicate_anchor'
                 when m.anchor>='2025-01-25' then 'anchor_after_export_day'
                 when m.anchor is not null and m.event_bytes is distinct from a.nbytes then 'anchor_length_review'
                 when m.anchor is not null then 'revision_in_chain'
                 when e.guard_parent>0 and e.guard_parent=a.rev then 'parent_of_first'
                 else 'missing_anchor' end result
            from endpoints e left join anchors a using(page_id) left join match_points m using(page_id))
            to '{out.as_posix()}' (format parquet, compression zstd)""")
    counts=dict(c.execute('select result,count(*) from read_parquet(?) group by 1',[out.as_posix()]).fetchall())
    assert sum(counts.values())==chain['groups']['one_name_linked']
    c.close()
    report=dict(types=counts,unambiguous_page_chains=sum(counts.values()),
        matched=counts.get('parent_of_first',0)+counts.get('revision_in_chain',0),
        final_body_verified=False,sample_drawn=False,sha256=sha(out))
    js(R/'active_replay.json',report);print(report)
if __name__=='__main__':run()
