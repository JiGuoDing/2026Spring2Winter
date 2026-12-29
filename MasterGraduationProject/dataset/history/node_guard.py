"""Reclassify exactly the held transition group. Membership is independent of daily observations."""
tests()
for k,f in {'events':'population/jan22_31.parquet','held':'heldIdentity72/held.parquet',
 'review':'terminal108/review.parquet','scope':'scope72/candidates.parquet','residual':'residual72/unresolved.parquet',
 'xml':'population/xml108_months18.parquet','log':'log27/log.jsonl.gz','logmeta':'log27/meta.json'}.items():
    assert digest(Path(f))==arg[k]
meta=read('log27/meta.json')
assert meta['sha256']==arg['log'] and meta['observed_days']==62 and meta['unknown']==0
assert meta['source_sha1']=='4f51e29101a5f89418a7102a4ea876e9b9e4a95c'
c.execute("""create view e as from 'population/jan22_31.parquet';
create view s as from 'scope72/candidates.parquet';
create view h as from 'heldIdentity72/held.parquet';
create view xml as from 'population/xml108_months18.parquet';
create temp table g as select h.* from h join 'residual72/unresolved.parquet' u using(page_id)
 join 'terminal108/review.parquet' t using(page_id) where u.review_group='guard_chain' and t.finding='unresolved';
create temp table ge as from e semi join g using(page_id);
create temp table logs as select *,at_utc::timestamp t from read_json_auto('log27/log.jsonl.gz',
  format='newline_delimited',sample_size=-1);
create temp table lg as from logs where t>='2025-01-22';
create temp table hit as select ge.page_id,l.log_id,l.t,l.src,l.dst,l.associated
 from ge join lg l on l.associated=ge.rev where ge.entity='revision' and l.kind='move'""")
assert one('select count(*),count(distinct page_id) from g')==(1163,1163)
assert one('select count(*),count(distinct page_id) from ge')==(11354,1163)
assert one("""select count(*),count(distinct log_id),count(*) filter(t is null or t<'2024-12-01' or t>='2025-02-01') from logs""")== (sum(v for k,v in meta['counts'].items() if '/' in k),)*2+(0,)
rev=defaultdict(list);ops=defaultdict(list);hits=defaultdict(list);touch=defaultdict(set)
for pid,*v in rows("select page_id,ts,rev,parent,ns,title,nbytes,content_hash from ge where entity='revision'"):
    rev[pid].append(Revision(*v))
for pid,ts,op,title,ns in rows("select page_id,ts,action,title,ns from ge where entity='page'"):
    ops[pid].append((ts,op,title,ns))
for pid,*v in rows("from hit"):hits[pid].append(Move(*v))
for lid,src,dst in rows("select log_id,src,dst from lg where op not in ('revision','event')"):
    for name in [src,dst]:
        if name:touch[name].add(lid)
def decide(pid,why,jname,jns,jrev,jsize,jredirect,dname,dns,dredirect,early,pre,jan_ok):
    edits=rev[pid];actions=ops[pid];moves=hits[pid]
    if not edits:return 'no_revision',None,None
    if moves:
        seq=trace_moves(moves,edits)
        if not seq:return 'ambiguous_move',None,None
        last=seq[-1]
        if any(z[1] not in ('move','create','create-page') for z in actions):return 'other_actions',None,None
        if any(not any(abs((m.ts-t).total_seconds())<=1 for m in seq) for t,k,title,ns in actions if k=='move'):
            return 'unpaired_move',None,None
        if any(t>last.ts and k!='move' for t,k,_,_ in actions):return 'later_action',None,None
        ids={m.log_id for m in seq}
        if touch[last.dst]-ids:return 'other_target_log',None,None
        latest=max(z.ts for z in edits)
        ends=[z for z in edits if z.ts==latest]
        if len(ends)!=1:return 'tied_move_end',None,None
        z=ends[0]
        if z.ns==118 and last.dst=='Draft:'+str(z.title) and z.ts>=last.ts-timedelta(seconds=1):
            return 'draft_end',z,last.ts
        if not jan_ok or not jname or seq[0].src!=jname or jns!=0 or jredirect or any(k!='move' for _,k,_,_ in actions):
            return 'move_without_anchor',None,None
        if last.dst!=z.title or z.ns!=0 or touch[jname]-ids:return 'unconfirmed_target',None,None
        if any(x.ns!=0 or x.title not in {jname,last.dst} for x in edits):return 'mixed_move_titles',None,None
        end=after_anchor(edits,jrev,jsize)
        if not end or end!=z or end.ts<last.ts-timedelta(seconds=1):return 'move_gap',None,None
        return 'logged_move',end,last.ts
    if why in ('anchor_conflict','anchor_only','clock_conflict'):
        if actions or not jan_ok or not jname or jns!=0 or jredirect or dns!=0 or dredirect or dname!=jname:
            return 'weak_roster_pair',None,None
        if touch[jname] or any(x.ns!=0 or x.title!=jname for x in edits):return 'name_or_log',None,None
        end=after_anchor(edits,jrev,jsize)
        if not end:return 'no_anchor_path',None,None
        return 'stable_'+why,end,None
    if why=='overlap_birth':
        born=linked(edits,0)
        if not born or jns is not None or dns is not None or pre or not actions:return 'birth_link',None,None
        root=born[0]
        if root.ts<datetime(2025,1,24,14):return 'near_roster_time',None,None
        if not root.title or touch[root.title] or any(z.title!=root.title or z.ns!=0 for z in born):return 'birth_identity',None,None
        if {x[1] for x in actions}!={'create','create-page'} or len(actions)!=2 or len({x[0] for x in actions})!=1:return 'birth_actions',None,None
        if any(ns!=0 or title!=root.title or not 0<=(t-root.ts).total_seconds()<=5 for t,k,title,ns in actions):
            return 'birth_time',None,None
        return 'late_paired_creation',born[-1],root.ts
    return 'retain_'+why,None,None
res=[]
for rec in rows("""select page_id,chain_status,jan_title,jan_ns,jan_rev,jan_size,jan_redirect,dec_title,dec_ns,dec_redirect,
   before_birth,before_guard,jan_rev>0 and jan_size>0 from g order by 1"""):
    pid=rec[0]
    why,tail,when=decide(*rec)
    claim='draft' if why=='draft_end' else ('candidate' if tail else 'hold')
    if tail and claim=='candidate' and (not tail.digest or not tail.size or tail.size<0 or tail.ns!=0 or not tail.title):
        claim='hold';why='incomplete_terminal'
    res.append((pid,rec[1],len(rev[pid]),len(ops[pid]),len(hits[pid]),why,claim,when,
        *((tail.ts,tail.rev,tail.parent,tail.title,tail.size,tail.digest) if tail else (None,)*6)))
c.execute("""create temp table draft(page_id bigint,prior varchar,edits int,actions int,linked_logs int,
 reason varchar,claim varchar,changed timestamp,ts timestamp,rev bigint,parent bigint,title varchar,nbytes bigint,content_hash varchar)""")
c.executemany('insert into draft values (?,?,?,?,?,?,?,?,?,?,?,?,?,?)',res)
jan=read('rosters/jan23/roster_verified.json')
assert jan['complete'] and jan['source']==read('openingHistory01/reconstruction.json')['roster']
parts=[]
for name,checksum in jan['parts'].items():
    f=Path('rosters/jan23')/name
    assert digest(f)==checksum
    parts.append(str(f))
c.execute(f"""create temp table proposals as from draft where claim='candidate';
 create temp table jan as select page_id,ns,title,rev,is_wikitext from read_parquet({parts!r});
 create temp table rival as
 select a.page_id from proposals a join s b on a.title=b.title and a.page_id<>b.page_id
 union select a.page_id from proposals a join s b on a.rev=b.rev and a.page_id<>b.page_id
 union select a.page_id from proposals a join jan j on a.page_id=j.page_id and not j.is_wikitext
 union select a.page_id from proposals a join jan j on j.ns=0 and j.title=a.title and a.page_id<>j.page_id
 union select a.page_id from proposals a join jan j on j.rev=a.rev and a.page_id<>j.page_id
 union select a.page_id from proposals a join e on e.ns=0 and e.title=a.title and a.page_id<>e.page_id
 union select a.page_id from proposals a join e on e.rev=a.rev and a.page_id<>e.page_id
 union select a.page_id from proposals a join proposals b on a.page_id<>b.page_id and (a.title=b.title or a.rev=b.rev)
 union select a.page_id from proposals a join h b on a.page_id<>b.page_id and (a.title=b.proposed_title or a.rev=b.proposed_rev);
 create temp table judged as select d.*,v.page_id is not null rival,
   case when x.page_id is null then 'not_covered'
        when x.ties<>1 or x.ts is distinct from d.ts or x.rev is distinct from d.rev
          or x.nbytes is distinct from d.nbytes or x.digest is distinct from d.content_hash or x.parent is distinct from d.parent
          or x.quality<>'ok' then 'check'
        when x.kind='no_directive' then 'text_checked' when x.kind in ('direct','qualified') then 'redirect' else 'check' end body
    from draft d left join rival v using(page_id) left join xml x using(page_id);
 create temp table result as select *,case
    when claim='draft' and body<>'check' then 'outside'
    when claim<>'candidate' or rival or body='check' then 'hold'
    when body='redirect' then 'outside' else 'candidate' end decision from judged""")
assert one('select count(*),count(distinct page_id) from result')==(1163,1163)
assert one("select count(*) from result where decision='candidate' and (ts is null or ts>='2025-02-01' or content_hash is null or rival or body not in ('text_checked','not_covered'))")== (0,)
obj=dict(decisions=counts('select decision,count(*) from result group by 1'),
 prior=rows("select prior,decision,count(*) from result group by 1,2 order by 1,2"),
 reasons=rows("select reason,decision,count(*) from result group by 1,2 order by 3 desc"),
 bodies=rows("select decision,body,count(*) from result where decision<>'hold' group by 1,2 order by 1,2"),
 related=one('select count(*),count(distinct page_id) from hit'),rivals=one('select count(*) from rival')[0],
 guard_events=one("select count(*) from ge")[0],log_actions=one("select count(*) from lg")[0],read_traffic=False)
out.mkdir()
p=out/'decisions.parquet'
l=out/'move_links.parquet'
c.execute(f"copy (from result order by page_id) to '{p}' (format parquet,compression zstd)")
c.execute(f"copy (from hit order by page_id,t,log_id) to '{l}' (format parquet,compression zstd)")
obj.update(sha256=digest(p),links=digest(l))
publish(obj,'用关联修订号、名册与日志复查 1163 页，保留未闭合身份和正文缺口，不读取热度',[p,l])
