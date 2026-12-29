"""Determine scope only from evidence strictly before opening. Keep isolated records as unresolved."""
import sqlite3,datetime
for f,k in [('adjust156/reviewed.parquet','reviewed'),('heldIdentity72/held.parquet','held'),
 ('population/jan22_31.parquet','events'),('incident156/evidence.parquet','incident'),
 ('population/xml180_months18.parquet','xml'),('log27/log.jsonl.gz','log'),
 ('adjust180/reviewed.parquet','reviewed180'),('adjust180/combined.parquet','combined180'),
 ('aligned108/provisional.parquet','aligned'),('strata108/strata.parquet','strata'),
 ('ownership108/review_needed.parquet','flags')]:
    assert digest(Path(f))==arg[k]
c.execute("""create temp table addxml(page_id bigint,rev bigint,ts timestamp,parent bigint,nbytes bigint,quality varchar,digest varchar,kind varchar);
 create view orig as from 'incident156/evidence.parquet';
 create view e as from 'population/jan22_31.parquet';
 create view h as from 'heldIdentity72/held.parquet';
 create view b as from 'adjust180/combined.parquet';
 create view u as from 'adjust180/reviewed.parquet';
 create temp table lg as select *,at_utc::timestamp t from read_json_auto('log27/log.jsonl.gz',format='newline_delimited',sample_size=-1)""")
for path,f in arg['priority'].items():
    assert digest(Path(path))==f['sha256']
    c.execute(f"""copy addxml from '{path}' (format csv,header false,compression gzip,delim '\t',quote '',escape '')""")
    assert one(f"select count(*) from addxml where page_id between {f['lo']} and {f['hi']}")== (f['rows'],)
assert one("select count(*)-count(distinct rev),countif(ts>='2025-02-01') from addxml")== (0,0)
assert one("select count(*) from addxml semi join 'population/xml180_months18.parquet' using(page_id)")== (0,)
assert one("select count(*),countif(u.finding='unresolved') from orig join u using(page_id)")== (2994,2994)
assert one("select count(*) from orig join b using(page_id)")== (0,)
c.execute("""create temp table xml as select page_id,rev,ts,parent,nbytes,quality,digest,kind,ties,'continuous' src
   from 'population/xml180_months18.parquet' semi join orig using(page_id) union all
   select *,count(*) over(partition by page_id) as ties,'priority' src from addxml semi join orig using(page_id)
   qualify row_number() over(partition by page_id order by rev)=1;
 create temp table checked as select a.*,x.* exclude(page_id),
    (x.quality='ok' and x.ties=1 and x.rev=a.head_rev and x.rev=a.edit_rev and a.at_head=1
     and x.ts=a.edit_ts and x.ts=a.last_event and x.digest=a.edit_hash and x.parent=coalesce(a.edit_parent,0)
     and x.nbytes=a.edit_size and x.nbytes>0 and a.later=0 and a.edit_ns=a.last_space and a.same_name) is true verified
    from orig a left join xml x using(page_id);
 create temp table prospects as select c.page_id,h.last_title title,c.rev,c.ts,c.nbytes,g.ts moved,l.dst,l.associated,v.page_id peer
   from checked c join h using(page_id) join e g on g.page_id=c.page_id and g.action='create' and g.entity='page'
   join lg l on l.t=g.ts and l.src=g.title and l.kind='move' and l.no_redirect=0
   join e v on v.rev=l.associated and v.page_id<>g.page_id and v.ns=0 and v.title=g.title and v.entity='revision'
   join e z on z.entity='page' and z.action='move' and z.ts=l.t and z.title=l.dst and z.ns=0 and z.page_id=v.page_id
   where c.route='candidate_paired_birth' and c.verified and c.kind='no_directive' and c.last_space=0
     and g.title=h.last_title and g.ns=0 and c.ts>g.ts and abs(epoch(v.ts-l.t))<=1
     and h.proposed_rev=c.rev and h.proposed_size=c.nbytes and h.proposed_hash=c.digest
     and h.dec_ns is null and h.jan_ns is null and h.before_guard=0 and h.period_changes=0
     and not exists(select 1 from lg l2 where (l2.src=l.src or l2.dst=l.src) and l2.log_id<>l.log_id)
     and not exists(select 1 from e w where w.ns=0 and w.title=l.src and w.page_id<>c.page_id and w.ts>l.t)
     and not exists(select 1 from b where b.title=h.last_title)
     and not exists(select 1 from b where b.rev=c.rev)""")
# Check each revision, including the precise target in the first redirect. SQLite is immutable.
idx=Path('shards/p229/index.sqlite')
manifest=arg['priority']['shards/p229/opening.tsv.gz']['manifest']
assert digest(idx)+'  '+ROOT.name+'/'+str(idx) in Path(manifest).read_text().splitlines()
db=sqlite3.connect(idx.resolve().as_uri()+'?mode=ro&immutable=1',uri=True)
def pathcheck(pid,title,rev,moved,dst):
    actual=db.execute("""select rev,ts,parent,bytes,digest,status,kind,target from revision
        where page=? and ts<'2025-02-01' order by ts,rev""",(pid,)).fetchall()
    edits=c.execute("""select rev,ts::varchar,coalesce(parent,0),nbytes,content_hash,ns,title from e
        where page_id=? and entity='revision' order by ts,rev""",[pid]).fetchall()
    if len(actual)<2 or [r[:5] for r in actual]!=[r[:5] for r in edits]:return 'different_edits'
    if not all(r[5:]==(0,title) for r in edits) or not all(r[5]=='ok' for r in actual):return 'identity'
    if actual[0][6:]!=('direct',dst) or actual[-1][6]!='no_directive':return 'target'
    if not 0<=(moved-datetime.datetime.fromisoformat(actual[0][1])).total_seconds()<=1:return 'time'
    parent=0
    for r in actual:
        if r[2]!=parent:return 'gap'
        parent=r[0]
    return 'accepted' if parent==rev else 'head'
check=[(pid,pathcheck(pid,*values)) for pid,*values in rows('select page_id,title,rev,moved,dst from prospects')]
db.close()
c.execute("create temp table decisions(page_id bigint,verdict varchar)")
if check:c.executemany("insert into decisions values (?,?)",check)
# The new tied review ID is outside the frozen 2,994. It re-enters only after both XML rows match.
pairs=[(int(p[1]),p[2],int(p[3]),int(p[4]),p[6]) for p in arg['tied']]
assert all(int(p[0])==4289456 and p[5]=='ok' and p[7]=='no_directive' for p in arg['tied'])
assert pairs[1][2]==pairs[0][0] and pairs[0][2] not in [pairs[1][0],pairs[0][0]] and pairs[0][1]==pairs[1][1]
assert pairs==rows("""select rev,ts::varchar,parent,nbytes,content_hash from e where page_id=4289456
  and entity='revision' and ts>='2025-01-31 03:20:06' order by rev""")
assert pairs[1]==one("""select proposed_rev,proposed_ts::varchar,proposed_parent,proposed_size,proposed_hash
  from h join u using(page_id) where page_id=4289456 and u.finding='unresolved' and not rival_claim
   and route='candidate_anchor_chain'""")
assert one("select count(*) from 'ownership108/review_needed.parquet' where page_id=4289456")== (0,)
assert one("select count(*) from u where finding='unresolved'")== (2995,)
c.execute("""create temp table resolved as select c.*,case
  when verdict='accepted' then 'moved_then_text'
  when verified and kind in ('direct','qualified') then 'xml_redirect'
  when verified and last_space>0 and main_or_null=0 and distinct_spaces=1 and stub_rev is null
    and (jan_ns is null or jan_ns=last_space) and (dec_ns is null or dec_ns=last_space)
    and period_changes=0 and kind='no_directive' then 'xml_nonmain'
  when nonmain and rev is null then 'roster_nonmain'
  when lone_create and rev is null and deletion is not null then 'delete_peer_only'
  when lone_create and rev is null and no_redirect=1 and destination_edit then 'move_peer_only'
  when rev is not null and quality<>'ok' then 'bad_xml'
  when rev is not null and ties>1 then 'tied_xml'
  when rev is not null and not verified then 'check_version'
  when rev is not null then 'check_identity'
  when last_space>0 then 'space_or_move'
  when edits=0 then 'no_revision'
  when edit_hash is null then 'missing_digest'
  when same_pair then 'check_anchors'
  else 'check_chain' end reason from checked c left join decisions using(page_id);
 create temp table reviewed as select u.page_id,u.finding previous,case
   when reason in ('xml_redirect','xml_nonmain','roster_nonmain') then 'outside'
   when reason='moved_then_text' or u.page_id=4289456 then 'text_checked'
   else u.finding end finding from u left join resolved using(page_id);
 create temp table changes as select p.page_id,p.title,p.rev,p.nbytes,p.moved::date last_day,p.ts
   from prospects p join decisions using(page_id) where verdict='accepted'""")
assert one('select count(*),count(distinct page_id) from resolved')==(2994,2994)
assert one('select count(*),count(distinct page_id) from reviewed')==(4994,4994)
assert one("select count(*) from reviewed where previous<>'unresolved' and previous<>finding")== (0,)
assert one("select count(*) from reviewed where finding='unresolved'")==one("""select count(*) from resolved
 where reason not in ('xml_redirect','xml_nonmain','roster_nonmain','moved_then_text')""")
obj=dict(fixed=2994,others_tied=1,scope=counts("select reason,count(*) from resolved group by 1"),
  checked=rows("select src,count(*),countif(verified) from resolved group by all order by 1"),
  prospects=counts("select verdict,count(*) from decisions group by 1"),
  paired=rows("""select kind,reason,count(*) from resolved where route='candidate_paired_birth' group by all order by 1,2"""),
  original=counts('select previous,count(*) from reviewed group by 1'),disputes=counts('select finding,count(*) from reviewed group by 1'),
  draw_allowed=False,post_opening_roster=False)
out.mkdir()
paths=[]
for table in ['resolved','changes','reviewed']:
    p=out/(table+'.parquet')
    c.execute(f"copy (from {table} order by page_id) to '{p}' (format parquet,compression zstd)")
    obj[table+'_sha256']=digest(p)
    paths.append(p)
obj['sha256']=obj['resolved_sha256']
publish(obj,'按历史正文、修订父链、移动来源与实际空间复查争议页，孤立创建保留未定，另核对新增同秒页',paths)
