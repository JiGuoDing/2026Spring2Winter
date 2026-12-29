"""Check sequence continuity in the guard interval without assuming that an edited page is still ordinary."""
from population import S
from base import *
def run():
    e=S/'jan22_31.parquet'
    meta=json.loads((R/'bridge_events.json').read_bytes())
    assert sha(e)==meta['sha256']
    f=S/'active_chains.parquet'
    if f.exists():raise FileExistsError(f)
    temp=f.with_suffix(f'.{os.getpid()}.part')
    c=db(threads=1,limit='325MB')
    c.execute(f"create view src as select * from read_parquet('{e.as_posix()}')")
    c.execute("""create temp table chain as
       with ordered as (select page_id,ts,rev,parent,lag(rev) over w prev,lag(ts) over w prev_ts
         from src where entity='revision' window w as (partition by page_id order by ts,rev))
       select page_id,count(*) edits,count(*) filter(prev_ts=ts) ties,
              count(*) filter(prev is not null and parent is distinct from prev) gaps,
              count(*) filter(rev is null or rev<=0) invalid,
              arg_max(rev,ts) last_rev,max(ts) last_edit from ordered group by 1""")
    c.execute(f"""copy (with state as (
        select page_id,count(*) filter(entity='page') page_actions,
               count(*) filter(entity='page' and action='delete') deletes,
               count(*) filter(entity='page' and action in ('merge','move','restore')) changes,
               count(*) filter(created>ts) bad_time,
               min(ns) lo,max(ns) hi,min(title) first_name,max(title) second_name,
               count(*) filter(title is null or title='' or ns is null) unknown_name
        from src group by page_id)
        select s.page_id,edits,gaps,ties,page_actions,
          case when changes>0 or deletes>0 then 'lifecycle_review'
               when page_actions>0 then 'creation_review'
               when unknown_name>0 or lo<>hi or first_name<>second_name or bad_time>0 then 'unstable_identity'
               when lo<>0 then 'outside_main'
               when ties>0 then 'tied_second' when invalid>0 or edits is null then 'unknown_revision'
               when gaps>0 then 'broken_parent_chain' else 'one_name_linked' end as class,
          case when ties=0 then last_rev end as last_rev,last_edit
        from state s left join chain using(page_id))
        to '{temp.as_posix()}' (format parquet,compression zstd)""")
    groups=dict(c.execute("select class,count(*) from read_parquet(?) group by 1",[temp.as_posix()]).fetchall())
    assert sum(groups.values())==meta['positive_ids']
    single,multiple,edit_count=c.execute("""select count(*) filter(class='one_name_linked' and edits=1),
       count(*) filter(class='one_name_linked' and edits>1),sum(edits) from read_parquet(?)""",[temp.as_posix()]).fetchone()
    assert single+multiple==groups['one_name_linked']
    assert edit_count==sum(k for obj,action,k in meta['types'] if obj=='revision')
    c.close()
    temp.rename(f)
    out=dict(groups=groups,clean_single=single,clean_multiple=multiple,edit_count=edit_count,
         initial_parent_verified=False,ordinary_body_verified=False,sample_drawn=False,sha256=sha(f))
    js(R/'active_chains.json',out);print(out)
if __name__=='__main__':run()
