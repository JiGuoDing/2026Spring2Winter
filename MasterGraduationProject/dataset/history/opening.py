"""February opening screen. Month range is pinned. Never draw from a partial frame."""
from life import *
def build():
    ensure_space(160)
    window=[m for m in months if m<'2025-02']
    files=[(P/'latest'/(m+'.parquet')).as_posix() for m in window]
    v=[json.loads(Path(f).with_suffix('.json').read_bytes()) for f in files]
    assert len(v)==9 and v[0]['total_ids']==sum(x['added_ids'] for x in v)
    path=H/'opening.parquet'
    if path.exists():raise FileExistsError(path)
    tmp=path.with_suffix(f'.{os.getpid()}.part')
    c=db(threads=1,limit='390MB')
    states=H/'states.parquet'
    assert sha(states)==json.loads((R/'identity_build.json').read_bytes())['sha256']
    c.execute(f"""create view base as select * from read_parquet({files!r});
       create view history as select * from read_parquet('{states.as_posix()}')""")
    stats=dict(first=window[0],last=window[-1],cutoff_utc='2025-02-01T00:00:00Z',
        positive_ids=c.execute('select count(*) from base').fetchone()[0],
        disposition=dict(c.execute("select observation,count(*) from base group by 1").fetchall()))
    assert stats['positive_ids']==v[0]['total_ids'] and c.execute("select max(ts)<'2025-02-01' from base").fetchone()[0]
    print(now(),stats,flush=True)
    # For sampling, use only the fixed XML ranges, never membership based on later events.
    c.execute("""create temp table backed as select * from history
      where ts<'2025-02-01' and (page_id between 10 and 354 or page_id between 75901582 and 75994485)
      qualify row_number() over(partition by page_id order by ts desc)=1""")
    c.execute("""create temp table duplicate as
        select title,count(*) holders from base where ns=0 and title is not null and observation<>'delete'
        group by title having count(*)>1""")
    stats['multiple_claim_titles']=c.execute("select count(*) from duplicate").fetchone()[0]
    print(now(),'duplicate groups',stats['multiple_claim_titles'],flush=True)
    c.execute(f"""copy (
      select a.page_id,a.title,a.ts,a.rev,a.observation,b.generation,b.kind,b.target,b.fragment,
         case when d.holders>1 then 'name_collision'
              when a.observation<>'observed_main' then 'history_review'
              when b.page_id is null then 'body_not_covered'
              when b.status<>'live' or b.title is distinct from a.title or b.ns is distinct from a.ns
                   or b.ts<>a.ts or b.rev is distinct from a.rev then 'lineage_review'
              when b.kind='no_directive' then 'text_candidate'
              when b.kind='direct' then 'direct'
              when b.kind='qualified' then 'qualified'
              else 'body_review' end as screen
      from base a left join duplicate d using(title) left join backed b using(page_id)
      where a.ns=0 and a.title is not null and a.observation<>'delete')
      to '{tmp.as_posix()}' (format parquet,compression zstd,row_group_size 32768)""")
    c.execute(f"create view o as select * from read_parquet('{tmp.as_posix()}')")
    stats['screen']=dict(c.execute("select screen,count(*) from o group by 1").fetchall())
    stats['known_main_claims']=sum(stats['screen'].values())
    assert stats['known_main_claims']==c.execute("select count(*) from base where ns=0 and title is not null and observation<>'delete'").fetchone()[0]
    assert not c.execute("select count(*) from o where screen='text_candidate' and (rev is null or ts>='2025-02-01' or kind<>'no_directive')").fetchone()[0]
    c.execute("""create temp table links as with src as (select * from o where screen='direct'),
         dst as (select title, min(page_id) as dest,count(*) holders,min(screen) as outcome from o
                 where title in (select target from src) group by title)
         select src.page_id,src.rev,src.target,src.fragment,
            case when holders=1 then dest end as dest,
            case when holders is null then 'not_observed'
                 when holders>1 then 'multiple_claims'
                 when dest=src.page_id then 'self'
                 when outcome in ('direct','qualified') then 'second_redirect'
                 when outcome='text_candidate' then 'one_step_candidate'
                 else 'target_unverified' end as decision
         from src left join dst on src.target=dst.title""")
    stats['direct_targets']=dict(c.execute("select decision,count(*) from links group by 1").fetchall())
    assert sum(stats['direct_targets'].values())==stats['screen'].get('direct',0)
    linkpath=H/'opening_links.parquet'
    if linkpath.exists():raise FileExistsError(linkpath)
    c.execute(f"copy links to '{linkpath.as_posix()}' (format parquet)")
    c.close()
    tmp.rename(path)
    stats.update(sha256=sha(path),links_sha256=sha(linkpath),sample_drawn=False)
    js(R/'opening.json',stats)
    print(stats,flush=True)
if __name__=='__main__':build()
