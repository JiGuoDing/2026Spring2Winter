"""Quantify the evidence available for comparing adjacent revisions before generating queries."""
from service import *
def run(release):
    s=Store(release)
    c=s.c
    # Compare normalized target multisets, preserving multiplicity. Position is not the target.
    c.execute("""create temp table targets as
        select rev,list((kind,target) order by kind,target) as targets from relation group by rev""")
    c.execute("""create temp table revisions as
      select v.*,e.parent, t.targets from verified_document v
      join observed_page_event e using(rev,page_id)
      left join targets t using(rev)
      where e.entity='revision'""")
    c.execute("""create temp table pairs as
        select a.page_id,a.rev,a.ts,b.rev prior_rev,b.ts prior_ts,
            (a.refs<>b.refs) as changed_refs, (a.targets is distinct from b.targets) as changed_targets,
            a.content_hash<>b.content_hash as changed_content
        from revisions a join revisions b on a.parent=b.rev and a.page_id=b.page_id
        where a.ts>=timestamp '2025-02-01' and a.ts<timestamp '2025-03-08' and b.ts<a.ts
        and a.ns=0 and b.ns=0 and a.title=b.title and a.status='ok' and b.status='ok'
        and not exists (select 1 from observed_page_event e where e.page_id=a.page_id and
          e.ts<=a.ts and e.entity='page' and e.action not in ('create','create-page'))""")
    result=dict(all_window_verified=c.execute("select count(*) from revisions where ts>='2025-02-01'").fetchone()[0])
    pairs,pages=c.execute("select count(*),count(distinct page_id) from pairs").fetchone()
    assert pairs==c.execute("select count(distinct rev) from pairs").fetchone()[0]
    result.update(pairs=pairs,pages=pages)
    groups=[dict(changed_content=a,changed_refs=b,changed_targets=d,pairs=n) for a,b,d,n in c.execute("""
      select changed_content,changed_refs,changed_targets,count(*) from pairs group by all order by 1,2,3""").fetchall()]
    assert sum(x['pairs'] for x in groups)==pairs
    result['groups']=groups
    js(R/(release+'_pairs.json'),result)
    print(result,flush=True)
    s.close()
if __name__=='__main__':run(sys.argv[1])
