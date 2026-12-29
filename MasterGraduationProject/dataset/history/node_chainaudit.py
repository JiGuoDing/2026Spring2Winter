"""Audit the 467 event graphs without consulting post-cutoff metadata, visits or performance."""
for f,k in [('childguard252/held_all.parquet','queue'),('bridgegap252/decisions.parquet','decisions'),
 ('heldIdentity72/held.parquet','held'),('incident156/evidence.parquet','history'),
 ('integrate228/reviewed.parquet','fixed'),('log27/log.jsonl.gz','log'),('population/xml252_months18.parquet','current')]:
    assert digest(Path(f))==arg[k]
events=[]
for m in ['2024-12','2025-01']:
    pin,=ROOT.glob('UPLOAD_SHA256_*_events_'+m+'.txt')
    p='partitions/events/'+m+'.parquet'
    assert digest(Path(p))+'  '+ROOT.name+'/'+p in pin.read_text().splitlines()
    events.append(p)
c.execute("""create temp table g as select h.*,d.prior,d.reason why from 'heldIdentity72/held.parquet' h join 'bridgegap252/decisions.parquet' d using(page_id) semi join 'childguard252/held_all.parquet' using(page_id) semi join (from 'integrate228/reviewed.parquet' where finding='unresolved') using(page_id);
create view i as from 'incident156/evidence.parquet';
create view l as from read_json_auto('log27/log.jsonl.gz',sample_size=-1)""")

assert one("select count(*),count(distinct page_id) from g")== (1909,1909)

from collections import defaultdict,Counter
c.execute(f"""create temp table focus as from g where prior='check_chain';
create temp table ev as select page_id,ns,title,ts,rev,parent,nbytes,content_hash,action,entity
 from read_parquet({events!r}) where ts>='2024-12-01' and ts<'2025-02-01';
create temp table local_events as from ev semi join focus using(page_id);
create temp table links as select page_id,rev,parent,ts,title,ns,nbytes,content_hash from ev where entity='revision'
 and (page_id in (from focus select page_id) or rev in (from local_events select parent)
 or parent in (from local_events select rev));
create temp table actions as select page_id,countif(entity='page' and action not in ('create','create-page')) changes,
 countif(entity='page' and action='create-page') created_log from local_events group by 1""")
assert one("select count(*),count(distinct page_id) from focus")== (467,467)
assert one("select count(*) from links where ts>='2025-02-01' or ts is null")== (0,)
versions=defaultdict(list)
children=defaultdict(list)
for v in rows('from links order by rev,page_id'):
    versions[v[1]].append(v)
    if v[2]:children[v[2]].append(v)
def trace(pid,tip,jan,dec,title):
    steps=0
    current=tip
    seen=set()
    missing=False
    differs=False
    side=False
    cross=False
    when=None
    while current:
        if current in seen:return ('cycle',steps,missing,differs,side,cross)
        if len(versions[current])>1:return ('ambiguous',steps,missing,differs,side,cross)
        if versions[current] and versions[current][0][0]!=pid:return ('other_owner',steps,missing,differs,side,cross)
        if current==jan:return ('jan',steps,missing,differs,side,cross)
        if current==dec:return ('dec',steps,missing,differs,side,cross)
        if not versions[current]:return ('outside_or_missing' if not steps else 'gap',steps,missing,differs,side,cross)
        owner,rev,parent,ts,name,ns,size,h=versions[current][0]
        if when and ts>when:return ('clock',steps,missing,differs,side,cross)
        when=ts
        missing|=not h or not size
        differs|=ns!=0 or name!=title
        side|=any(row[1] not in seen for row in children[rev])
        cross|=any(row[0]!=pid for row in children[rev])
        current=parent
        seen.add(rev)
        steps+=1
    return ('root' if steps else 'no_tip',steps,missing,differs,side,cross)
c.execute("""create temp table traced(page_id bigint,endpoint varchar,steps int,hidden bool,
 name_shift bool,extra_child bool,other_child bool)""")
c.executemany("insert into traced values (?,?,?,?,?,?,?)",[(x[0],*trace(*x)) for x in rows(
    "select page_id,edit_rev,jan_rev,dec_rev,coalesce(jan_title,last_title) from focus order by page_id")])
c.execute("""create temp table evidence as select t.*,a.changes as actions,a.created_log,
 f.chain_status,f.why,f.edit_title is distinct from f.jan_title and f.jan_title is not null as changed_title,
 f.edit_rev as tip,f.jan_rev,f.dec_rev,f.proposed_ts,f.last_event,
 x.page_id is not null as xml_present,x.quality,x.kind,
 case when a.page_id is null then 'no_dec_jan_events'
 when t.endpoint in ('gap','outside_or_missing','clock','ambiguous','no_tip','cycle','other_owner') then 'broken_or_external'
 when a.changes>0 then 'lifecycle'
 when t.other_child or t.extra_child then 'competing'
 when (f.jan_title is not null and f.edit_title is distinct from f.jan_title) or t.name_shift then 'title'
 when t.hidden then 'hidden'
 when t.endpoint='root' then 'birth'
 when t.endpoint='dec' and f.jan_rev is not null then 'bypasses_january'
 else 'check_terminal' end as followup
 from focus f join traced t using(page_id) left join actions a using(page_id)
 left join 'population/xml252_months18.parquet' x using(page_id)""")
assert one("select count(*),count(distinct page_id) from evidence")== (467,467)
obj=dict(rows=467,pre_cutoff=True,draw_allowed=False,used_for_selection=False,
 endpoints=counts('select endpoint,count(*) from evidence group by 1'),
 groups=counts('select followup,count(*) from evidence group by 1'),
 columns=['endpoint','rows','positive_steps','different_title','actions','hidden','other_child','xml_present'],
 breakdown=rows("""select endpoint,count(*),countif(steps>0),countif(changed_title),countif(actions>0),
 countif(hidden),countif(other_child),countif(xml_present) from evidence group by 1 order by 1"""),
 operations=rows("select action,count(distinct page_id) from local_events where entity='page' group by 1 order by 1"),
 xml=counts("select if(xml_present,'seen','absent'),count(*) from evidence group by 1"))
out.mkdir()
dst=out/'chains.parquet'
c.execute(f"copy (from evidence order by page_id) to '{dst}' (format parquet,compression zstd)")
obj['sha256']=digest(dst)
publish(obj,'按同号父版本回溯至一月或十二月名册或根修订，单列断链、生命周期与标题冲突，不改变候选资格',[dst])
