"""Re-evaluate the entire unresolved cohort, keeping same-second XML evidence before aggregation."""
from collections import defaultdict,Counter
from datetime import datetime
import zlib,hashlib
raw=zlib.decompress(compressed)
assert hashlib.sha256(raw).hexdigest()==arg['raw']
for f,k in [(f'reframe{n}/combined.parquet','combined'),(f'reframe{n}/reviewed.parquet','reviewed'),
 ('reframe180/detail.parquet','fixed'),('heldIdentity72/held.parquet','held'),('ownership108/review_needed.parquet','flags'),
 (f'population/xml{n}_months18.parquet','current'),('dispute_inputs/actions.parquet','actions'),
 ('dispute_inputs/extra.parquet','earlier'),('log27/log.jsonl.gz','log'),('stub23/info.json','meta')]:
    assert digest(Path(f))==arg[k]
stubs=[]
for key,m in read('stub23/info.json')['parts'].items():
    p=Path('stub23')/key
    assert digest(p)==m['sha256']
    stubs.append(str(p))
events=[]
for month in ['2024-12','2025-01']:
    pin,=ROOT.glob('UPLOAD_SHA256_*_events_'+month+'.txt')
    p='partitions/events/'+month+'.parquet'
    assert digest(Path(p))+'  '+ROOT.name+'/'+p in pin.read_text().splitlines()
    events.append(p)
c.execute(f"""create view b as from 'reframe{n}/combined.parquet';
create temp table g as select h.*,coalesce(f.reason,'later_dispute') category from 'reframe{n}/reviewed.parquet' a
 join 'heldIdentity72/held.parquet' h using(page_id) left join 'reframe180/detail.parquet' f using(page_id)
 where a.finding='unresolved';
create temp table v as from 'dispute_inputs/actions.parquet' semi join g using(page_id)
 union all by name from 'dispute_inputs/extra.parquet' semi join g using(page_id);
create temp table m as from read_json_auto({stubs!r},format='newline_delimited',sample_size=-1) semi join g using(page_id);
create temp table lg as select *,at_utc::timestamp tm from read_json_auto('log27/log.jsonl.gz',sample_size=-1);
create temp table focus as select last_title title from g union select jan_title from g union select edit_title from g;
create temp table peer as select page_id,title,max(ts) last_seen from read_parquet({events!r})
  where ns=0 and title in (select title from focus) and ts>='2024-12-01' and ts<'2025-02-01' group by 1,2;
create temp table y as select page_id,rev,ts,parent,nbytes,quality,digest,kind,ties from
  'population/xml{n}_months18.parquet' semi join g using(page_id);
create temp table px(page_id bigint,rev bigint,ts timestamp,parent bigint,nbytes bigint,quality varchar,digest varchar,kind varchar)""")
if n<229:
    for p,spec in arg['priority'].items():
        assert digest(Path(p))==spec['sha256']
        c.execute(f"""copy px from '{p}' (format csv,header false,compression gzip,delim '\t',quote '',escape '')""")
    c.execute("""insert into y select *,count(*) over(partition by page_id) from px semi join g using(page_id)
        qualify row_number() over(partition by page_id order by rev)=1""")
assert one('select count(*)-count(distinct page_id) from y')==(0,)
assert one("select count(*) from g where category='tied_xml'")== (43,)
for table,col in [('lg','tm'),('v','ts'),('y','ts'),('m','ts')]:
    assert one(f"select count(*) from {table} where {col} is null or {col}>='2025-02-01'")== (0,)
def records(sql):
    cur=c.execute(sql)
    names=[v[0] for v in cur.description]
    from collections import namedtuple
    record=namedtuple('Row',names,rename=True)
    return [record(*r) for r in cur.fetchall()]
ns={0:'',1:'Talk',2:'User',3:'User_talk',4:'Wikipedia',5:'Wikipedia_talk',6:'File',7:'File_talk',8:'MediaWiki',
    9:'MediaWiki_talk',10:'Template',11:'Template_talk',12:'Help',13:'Help_talk',14:'Category',15:'Category_talk',
    100:'Portal',101:'Portal_talk',118:'Draft',119:'Draft_talk',126:'MOS',127:'MOS_talk',710:'TimedText',711:'TimedText_talk',828:'Module',829:'Module_talk'}
def full(space,title):
    if space not in ns or not title:return None
    return (ns[space]+':' if space else '')+title
byid=defaultdict(list)
for z in records('from v order by page_id,ts,rev'):byid[z.page_id].append(z)
G=records('from g order by page_id')
names={full(z.ns,z.title) for seq in byid.values() for z in seq}|{a.jan_title for a in G}
logs=defaultdict(list)
for l in records('from lg'):
    for title in {l.src,l.dst}:
        if title and title in names:logs[title].append(l)
peers=defaultdict(list)
for pid,title,stamp in rows('from peer'):peers[title].append((pid,stamp))
M={r.page_id:r for r in records('from m')}
Y={r.page_id:r for r in records('from y')}
flagged={r[0] for r in rows('select page_id from \'ownership108/review_needed.parquet\'')}
collisions={x[0] for x in rows("select title from b semi join focus using(title)")}
used={x[0] for x in rows("select rev from b where rev in (select rev from v union select rev from m)")}
many=defaultdict(list)
for i,pid,rev,ts,parent,size,quality,h,kind in json.loads(raw):
    if int(pid) in Y:
        many[int(pid)].append((int(rev),datetime.fromisoformat(ts),int(parent),int(size) if size else None,h,kind,quality))
assert set(many)=={pid for pid,r in Y.items() if r.ties>1}
def order(rows):
    """Demand a single directed path, no cycle, fork or disconnected component."""
    ids={r[0] for r in rows}
    root=[r for r in rows if r[2] not in ids]
    if len(ids)!=len(rows) or len(root)!=1:return []
    seq=root
    byparent={r[2]:r for r in rows}
    if len(byparent)!=len(rows):return []
    while seq[-1][0] in byparent and len(seq)<len(rows):
        seq.append(byparent[seq[-1][0]])
    return seq if len(seq)==len(rows) and seq[-1][0] not in byparent else []
assert order([(3,0,2),(2,0,1)])[-1][0]==3
for test in [[(1,0,2),(2,0,1)],[(1,0,0),(2,0,1),(3,0,1)],[(1,0,0),(3,0,2)]]:
    assert not order(test)
def signature(r):return (r.rev,r.ts,r.parent or 0,r.nbytes,r.content_hash)
def resolve(a):
    pid=a.page_id
    seq=byid[pid]
    xml=Y.get(pid)
    m=M.get(pid)
    time=None
    head=None
    name=None
    tie='single' if xml else 'no_xml'
    def verdict(reason,status='unresolved'):
        return (pid,a.category,tie,status,reason,name,head[0] if head else None,head[1] if head else None,
                head[3] if head else None,time,xml.ties if xml else None)
    if pid in flagged:return verdict('ownership')
    if xml and xml.ties>1:
        chain=order(many[pid])
        assert len(many[pid])==xml.ties and all(x[1]==xml.ts for x in many[pid])
        tie='not_linear'
        if not chain:return verdict('ambiguous_parent')
        tie='bad_fields'
        if any(not r[4] or r[6]!='ok' for r in chain):return verdict('unavailable_version')
        edits=[signature(z) for z in seq if z.entity=='revision' and z.ts==xml.ts]
        tie='different_events'
        if sorted(edits)!=sorted(z[:5] for z in chain):return verdict('events_disagree')
        tie='linked'
        head=chain[-1]
    elif xml:
        if xml.quality!='ok' or not xml.digest:return verdict('unavailable_version')
        head=(xml.rev,xml.ts,xml.parent,xml.nbytes,xml.digest,xml.kind,xml.quality)
    elif m and m.ns==0 and not m.redirect and m.model=='wikitext' and m.digest and m.nbytes and m.nbytes>0 and (
        a.jan_ns==0 and not a.jan_redirect and m.title==a.jan_title and m.rev==a.jan_rev and m.nbytes==a.jan_size):
        head=(m.rev,m.ts,m.parent,m.nbytes,m.digest,'no_directive','metadata')
    else:return verdict('no_verified_head')
    rev,ts,parent,size,h,kind,source=head
    if not size or size<=0 or rev in used:return verdict('size_or_owner')
    if not seq or seq[-1].ts!=ts:return verdict('last_time')
    anchors=[r for r in seq if r.entity=='revision' and signature(r)==head[:5]]
    if len(anchors)!=1:return verdict('different_head')
    z=anchors[0]
    title=full(z.ns,z.title)
    if not title or a.last_space!=z.ns or a.last_title!=z.title:return verdict('ambiguous_title')
    name=z.title
    if any(l.tm>ts for l in logs[title]):return verdict('later_operation')
    if any(r.entity=='page' and r.action not in ('move','create','create-page') and r.ts==ts for r in seq):return verdict('same_second_action')
    if kind in ('direct','qualified'):return verdict('xml_redirect','outside')
    if kind!='no_directive':return verdict('directive')
    if m and (m.ts>ts or (m.ts==ts and (m.rev!=rev or m.nbytes!=size or m.ns!=z.ns or m.redirect or m.digest!=h))):return verdict('stub_conflict')
    moves=[r for r in seq if r.entity=='page' and r.action=='move' and r.ts>=datetime(2024,12,1)]
    edits={r.rev:r for r in seq if r.entity=='revision'}
    bound=[]
    for mv in moves:
        hit=[l for l in logs[full(mv.ns,mv.title)] if l.kind=='move' and l.dst==full(mv.ns,mv.title)
             and l.tm==mv.ts and l.associated in edits and abs((l.tm-edits[l.associated].ts).total_seconds())<=1]
        if len(hit)!=1:return verdict('move_not_linked')
        bound.append(hit[0])
    if z.ns!=0:
        if not xml or ts<datetime(2025,1,22):return verdict('nonmain_history')
        if moves and bound[-1].dst==title and all(full(r.ns,r.title)==title for r in seq if r.ts>moves[-1].ts):
            return verdict('nonmain_move','outside')
        if not moves and a.period_main==0 and a.period_changes==0 and all(r.ns==z.ns for r in seq if r.ts>=datetime(2024,12,1)):
            return verdict('nonmain_stable','outside')
        return verdict('nonmain_transition')
    if title in collisions:return verdict('occupied')
    if any(other!=pid and tm>=ts for other,tm in peers[title]):return verdict('other_claim')
    if any(r.entity=='page' and r.action not in ('move','create','create-page') and r.ts>=datetime(2024,12,1) for r in seq):
        return verdict('other_action')
    if any(l.kind in ('delete','merge','import') and l.tm>=ts for l in logs[title]):return verdict('title_operation')
    if a.same_pair and a.after_dec==0 and m and m.rev==a.jan_rev==rev and m.title==a.jan_title==title and not m.redirect and (
        m.ns==0 and m.ts==ts and m.digest==h and m.nbytes==size and m.parent==parent and not logs[title]):
        return verdict('paired_stable','text_checked' if xml else 'not_covered')
    # Trace back through every parent to the December version or the page birth.
    dec=a.dec_rev
    if dec and (a.dec_ns!=0 or not a.dec_title):return verdict('december_scope')
    path=[]
    current=rev
    visited=set()
    while current and current!=dec:
        if current in visited or current not in edits:return verdict('gap')
        visited.add(current)
        row=edits[current]
        if row.ts<datetime(2024,12,1) or not row.content_hash or not row.nbytes:return verdict('prior_or_hidden')
        path.append(row)
        current=row.parent or 0
    if not path or (dec and current!=dec):return verdict('no_start')
    path.reverse()
    if not dec and (a.dec_ns is not None or path[0].parent not in (None,0)):return verdict('birth_gap')
    if set(r.rev for r in edits.values() if r.ts>=datetime(2024,12,1) and r.rev!=dec)!=visited:return verdict('other_branch')
    if a.jan_rev and a.jan_rev!=dec and a.jan_rev not in visited:return verdict('january_gap')
    if a.jan_rev in edits and a.jan_size!=edits[a.jan_rev].nbytes:return verdict('january_size')
    if not dec:
        created=[r for r in seq if r.entity=='page' and r.action in ('create','create-page')]
        if not created or any(abs((r.ts-path[0].ts).total_seconds())>1 or r.ns!=path[0].ns or r.title!=path[0].title for r in created):
            return verdict('birth_conflict')
    elif any(r.entity=='page' and r.action in ('create','create-page') and r.ts>=datetime(2024,12,2) for r in seq):
        return verdict('rebirth')
    transitions={l.associated:l for l in bound}
    if len(transitions)!=len(bound) or not set(transitions).issubset(visited):return verdict('unordered_moves')
    live=a.dec_title if dec else full(path[0].ns,path[0].title)
    if not live:return verdict('unmapped')
    first=path[0].ts
    if not dec:time=first.date()
    prev=first
    traces={live}
    for row in path:
        if row.ts<prev:return verdict('backwards')
        prev=row.ts
        nowtitle=full(row.ns,row.title)
        move=transitions.get(row.rev)
        if move:
            if move.src!=live or nowtitle not in (live,move.dst):return verdict('discontinuous_move')
            live=move.dst
            traces.add(live)
            time=move.tm.date()
        elif live!=nowtitle:return verdict('name_change')
    if live!=title:return verdict('wrong_end')
    matched={l.log_id for l in bound}
    since=first if not dec else datetime(2024,12,1)
    for s in traces:
        if any(l.tm>=since and l.log_id not in matched for l in logs[s]):return verdict('other_log')
    if not xml and (a.jan_rev!=rev or a.jan_title!=title or m.parent!=parent or m.ts!=ts or m.redirect):
        return verdict('no_january_version')
    if not time and (a.dec_redirect or a.dec_title!=title or not a.dec_size or a.dec_size<=0):return verdict('prior_role')
    if not time and any(other!=pid for other,_ in peers[title]):return verdict('prior_owner')
    return verdict('moved' if bound else 'created' if not dec else 'anchored','text_checked' if xml else 'not_covered')
c.execute("""create temp table decisions(page_id bigint,prior varchar,tie varchar,finding varchar,reason varchar,title varchar,
 rev bigint,ts timestamp,nbytes bigint,last_day date,row_count int)""")
c.executemany('insert into decisions values (?,?,?,?,?,?,?,?,?,?,?)',[resolve(a) for a in G])
c.execute("""create temp table results as with claims as (select page_id,count(*) over(partition by title) holders,
 count(*) over(partition by rev) versions from decisions where finding in ('text_checked','not_covered'))
 select a.* replace(case when holders>1 or versions>1 then 'unresolved' else finding end as finding,
 case when holders>1 or versions>1 then 'competing' else reason end as reason)
 from decisions a left join claims using(page_id)""")
assert one('select count(*),count(distinct page_id) from results')==(len(G),len(G))
assert one("select count(*) from results where finding in ('text_checked','not_covered') and (title is null or rev is null or ts is null or nbytes<=0)")== (0,)
assert one("select count(*) from results where tie not in ('no_xml','single','linked') and finding<>'unresolved'")== (0,)
obj=dict(before=len(G),summary=counts('select finding,count(*) from results group by 1'),
    buckets=rows("select prior,finding,count(*) from results group by all order by 1,2"),
    tied=rows("select prior,tie,finding,reason,count(*) from results where row_count>1 group by all order by all"),
    reasons=rows("select finding,reason,count(*) from results group by all order by all"),
    after_opening=False,draw_allowed=False)
out.mkdir()
p=out/'results.parquet'
c.execute(f"copy (from results order by page_id) to '{p}' (format parquet,compression zstd)")
obj['sha256']=digest(p)
publish(obj,'重建同秒父子顺序，核查跨空间迁移与版本归属，保留未验证页和全部不一致原因',[p])
