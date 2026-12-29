"""Which missing parent links actually precede the two-month search window?"""
from collections import defaultdict
for f,k in [('chainaudit252/chains.parquet','chain'),('dispute_inputs/actions.parquet','actions'),
 ('dispute_inputs/extra.parquet','earlier'),('heldIdentity72/held.parquet','held')]:
    assert digest(Path(f))==arg[k]
c.execute("""create view q as from 'chainaudit252/chains.parquet';
create temp table v as select page_id,rev,ts,parent,nbytes,content_hash from 'dispute_inputs/actions.parquet'
 semi join q using(page_id) where entity='revision' union all
 select page_id,rev,ts,parent,nbytes,content_hash from 'dispute_inputs/extra.parquet' semi join q using(page_id) where entity='revision'""")
assert one("select min(ts)>='2022-12-01',max(ts)<'2025-02-01',count(distinct page_id) from v")== (True,True,467)
by_id=defaultdict(list)
for x in rows("from v order by rev,page_id"):by_id[x[1]].append(x)
def follow(pid,tip,jan,dec):
    seen=set()
    old=0
    time=None
    hidden=0
    cur=tip
    while cur:
        if cur in seen:return ('cycle',old,hidden,cur)
        if len(by_id[cur])>1:return ('ambiguous',old,hidden,cur)
        if by_id[cur] and by_id[cur][0][0]!=pid:return ('other_owner_in_subset',old,hidden,cur)
        if cur==jan:return ('jan',old,hidden,cur)
        if cur==dec:return ('dec',old,hidden,cur)
        if not by_id[cur]:return ('outside_subset',old,hidden,cur)
        owner,v,ts,parent,size,h=by_id[cur][0]
        if time and ts>time:return ('clock',old,hidden,cur)
        old+=int(ts.year<2024 or ts.year==2024 and ts.month<12)
        hidden+=int(not h or not size)
        seen.add(cur)
        time=ts
        cur=parent
    return ('root',old,hidden,0)
c.execute("create temp table paths(page_id bigint,endpoint varchar,extended varchar,earlier_steps int,hidden_steps int,stop_id bigint)")
c.executemany("insert into paths values (?,?,?,?,?,?)",[(pid,prior,*follow(pid,tip,j,d))
    for pid,prior,tip,j,d in rows("select page_id,endpoint,tip,jan_rev,dec_rev from q where endpoint in ('gap','outside_or_missing')")])
assert one("select count(*),count(distinct page_id) from paths")== (79,79)
obj=dict(total=79,columns=['before','after','rows','older_revisions','hidden_steps'],
 transitions=rows("select endpoint,extended,count(*),sum(earlier_steps),sum(hidden_steps) from paths group by 1,2 order by 1,2"),
 extended_pages=one("select count(*) from paths where earlier_steps>0")[0],
 window=['2022-12-01','2025-02-01'],scope='disputed IDs only',used_for_selection=False,draw_allowed=False)
out.mkdir()
dst=out/'paths.parquet'
c.execute(f"copy (from paths order by page_id) to '{dst}' (format parquet,compression zstd)")
obj['sha256']=digest(dst)
publish(obj,'仅向前查争议页的既有修订，未查到父修订不代表该版本不存在',[dst])
