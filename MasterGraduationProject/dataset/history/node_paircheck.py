"""Resolve disputed title holders only when both title anchors and every intervening revision are accounted for."""
for f,k in [(f'refresh{n}/revised.parquet','updated'),(f'refresh{n}/review.parquet','revised_review'),
    ('population/prefix_018.parquet','prefix'),('stubmain/holders.json','holder'),('stub23/info.json','meta'),
    ('heldIdentity72/held.parquet','held'),('log27/log.jsonl.gz','log'),(f'population/xml{n}_months18.parquet','current'),
    (f'unlinked{n}/remaining.parquet','priority')]:
    assert digest(Path(f))==arg[k]
assert digest(Path('stubmain/holders.parquet'))==read('stubmain/holders.json')['sha256']
assert read('stubmain/holders.json')['prefix']==arg['prefix']
files=[]
for key,x in read('stub23/info.json')['parts'].items():
    path=Path('stub23')/key
    assert digest(path)==x['sha256']
    files.append(str(path))
events=[]
for month in ['2024-12','2025-01']:
    pin,=ROOT.glob('UPLOAD_SHA256_*_events_'+month+'.txt')
    path='partitions/events/'+month+'.parquet'
    assert digest(Path(path))+'  '+ROOT.name+'/'+path in pin.read_text().splitlines()
    events.append(path)
c.execute(f"""create temp table m as from read_json_auto({files!r},format='newline_delimited',sample_size=-1);
 create temp table allheld as select h.* from 'heldIdentity72/held.parquet' h join 'refresh{n}/review.parquet' r using(page_id)
   where r.finding='unresolved' and h.route='hold_different_anchors' and h.prior_code='hold_historical_collision';
 create temp table holders as from 'stubmain/holders.parquet';
 create temp table pool as select h.page_id,h.jan_title title,h.dec_rev,h.dec_size,h.jan_rev rev,h.jan_size nbytes,h.proposed_ts ts,
    h.proposed_hash digest,h.proposed_parent parent,h.historical_match,h.roster_ok
    from allheld h where h.dec_title=h.jan_title and h.jan_ns=0 and h.dec_ns=0
    and not h.jan_redirect and not h.dec_redirect and h.dec_rev<>h.jan_rev;
 create temp table ev as from read_parquet({events!r}) where ts>='2024-12-01' and ts<'2025-02-01'
    and (page_id in (select page_id from holders) or title in (select title from pool) or rev in (select rev from pool));
 create temp table logs as from read_json_auto('log27/log.jsonl.gz',format='newline_delimited',sample_size=-1);
 create temp table priority as from 'unlinked{n}/remaining.parquet' where hops is not null and head_matches
    and not lifecycle_flag and not other_claim and not in_pool""")
for tag,alias in [('dec01','d'),('jan23','j')]:
    path=Path('rosters')/tag/'roster_verified.json'
    assert digest(path)==arg['rosters'][tag]
    sources=[]
    for key,h in read(path)['parts'].items():
        src=path.parent/key
        assert digest(src)==h
        sources.append(str(src))
    c.execute(f"""create temp table {alias} as from read_parquet({sources!r}) where page_id in (select page_id from holders)
      or (ns=0 and title in (select title from pool))""")
c.execute(f"""create temp table rival as select a.page_id,b.page_id competitor,b.ts,
    d.page_id is not null or j.page_id is not null other_active
    from pool a join holders b on a.title=b.title and a.page_id<>b.page_id
    left join d on b.page_id=d.page_id left join j on b.page_id=j.page_id;
 create temp table audit as select a.*,case
    when not (a.roster_ok and a.historical_match and a.nbytes>0 and a.dec_size>0 and d.is_wikitext and j.is_wikitext
        and d.rev=a.dec_rev and j.rev=a.rev and d.title=a.title and j.title=a.title) is true then 'anchors'
    when not exists(select 1 from holders w where w.page_id=a.page_id and w.title=a.title and w.rev=a.rev)
      or not exists(select 1 from rival b where b.page_id=a.page_id)
      or exists(select 1 from rival b where b.page_id=a.page_id and (b.other_active or b.ts>='2024-12-01')) then 'prior_holder'
    when exists(select 1 from d where d.page_id<>a.page_id and d.title=a.title and d.ns=0)
      or exists(select 1 from j where j.page_id<>a.page_id and j.title=a.title and j.ns=0)
      or exists(select 1 from 'refresh{n}/revised.parquet' s where s.title=a.title or s.rev=a.rev) then 'competition'
    when not (m.rev=a.rev and m.nbytes=a.nbytes and m.digest=a.digest and m.parent=a.parent and m.ts=a.ts
      and m.ns=0 and m.title=a.title and not m.redirect and m.model='wikitext') is true then 'stub'
    when exists(select 1 from ev e where (e.page_id=a.page_id and (e.entity<>'revision' or e.ts>a.ts or e.created>e.ts
      or e.ns is distinct from 0 or e.title is distinct from a.title))
      or (e.page_id is distinct from a.page_id and ((e.title=a.title and e.ns=0) or (e.entity='revision' and e.rev=a.rev))))
      or exists(select 1 from logs l where (l.src=a.title or l.dst=a.title) and l.op not in ('revision','event')) then 'operation'
    else 'check_chain' end status,
    case when x.page_id is null then 'not_covered' when x.rev=a.rev and x.ts=a.ts and x.nbytes=a.nbytes and x.digest=a.digest
      and x.parent=a.parent and x.ties=1 and x.quality='ok' and x.kind='no_directive' then 'text_checked' else 'unresolved' end body,
    v.page_id is not null priority from pool a left join d using(page_id) left join j using(page_id) left join m using(page_id)
    left join 'population/xml{n}_months18.parquet' x using(page_id) left join priority v using(page_id)""")
assert one('select count(*),count(distinct page_id) from audit')==(188,188)
from collections import defaultdict
by_id=defaultdict(list)
for pid,*rec in rows("""select page_id,rev,parent,ts,nbytes,content_hash from ev semi join pool using(page_id)
 where entity='revision' order by page_id,ts,rev"""):by_id[pid].append(rec)
def chain(pid,base,base_size,rev,ts,size,h,parent):
    seq=by_id[pid]
    if not seq or seq[-1]!=[rev,parent,ts,size,h]:return 'head'
    if len(set(x[0] for x in seq))!=len(seq):return 'duplicates'
    if seq[0][0]==base:
        if seq[0][3]!=base_size or str(seq[0][2])>='2024-12-04':return 'boundary'
        seq=seq[1:]
    while seq:
        r,p,t,b,d=seq.pop(0)
        if p!=base or not d or not b:return 'gap'
        base=r
    return 'verified' if base==rev else 'gap'
verdict=[(pid,chain(pid,*a)) for pid,*a in rows("select page_id,dec_rev,dec_size,rev,ts,nbytes,digest,parent from audit where status='check_chain'")]
c.execute('create temp table checks(page_id bigint,verdict varchar)')
if verdict:c.executemany('insert into checks values (?,?)',verdict)
c.execute("""create temp table decisions as select a.*,case when verdict='verified' and body='unresolved' then 'xml_conflict'
    else coalesce(verdict,status) end decision from audit a left join checks using(page_id)""")
obj=dict(held=one("select count(*) from allheld")[0],same_name=188,
    decisions=counts("select decision,count(*) from decisions group by 1"),
    priority=counts("select decision,count(*) from decisions where priority group by 1"),
    verified=counts("select body,count(*) from decisions where decision='verified' group by 1"),
    priority_rows=one('select count(*) from priority')[0],membership_changed=False,draw_allowed=False)
obj['priority_other_routes']=one('select count(*) from priority anti join decisions using(page_id)')[0]
assert sum(obj['priority'].values())+obj['priority_other_routes']==obj['priority_rows']
out.mkdir()
dst=out/'decisions.parquet'
c.execute(f"copy decisions to '{dst}' (format parquet,compression zstd)")
obj['sha256']=digest(dst)
publish(obj,'核查曾经同名的竞争者、两端名册、完整期间修订与操作记录，独立标记正文覆盖，不按流量选页',[dst])
