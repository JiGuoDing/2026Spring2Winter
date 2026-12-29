"""Compare 52 cross-ID revisions with dated page ledgers and pre-cutoff events.

The February export is strictly a held-out comparison. Neither table can
resolve identity, change the sampling frame or authorize cross-ID reuse.
"""
assert n==612
for k,f in [('problem','revtransfer588/review.parquet'),('frame588','childguard588/combined.parquet'),
            ('current','population/xml612_months18.parquet'),('ops','log27/log.jsonl.gz')]:
    assert digest(Path(f))==arg[k]
c.execute("""create temp table cohort52 as select p.page_id,p.rev,p.ts,p.event_id,p.nbytes,p.route,f.title
 from 'revtransfer588/review.parquet' p join 'childguard588/combined.parquet' f using(page_id,rev,nbytes)
 where p.owner_status='other' and p.ts<'2025-02-01';
 create temp table ids as select page_id from cohort52 union select event_id from cohort52""")
assert one("select count(*),count(distinct page_id),count(distinct event_id),count(distinct rev) from cohort52")== (52,)*4

def roster(code,h):
    pin=Path('rosters')/code/'roster_verified.json'
    assert digest(pin)==h and read(pin)['complete']
    parts=[]
    for name,v in read(pin)['parts'].items():
        p=pin.parent/name
        assert digest(p)==v
        parts.append(str(p))
    c.execute(f"""create temp table {code} as
        select page_id,rev,title,ns,is_redirect,is_wikitext,nbytes from read_parquet({parts!r})
        where page_id in (from ids) or rev in (select rev from cohort52)""")
    assert one(f"select count(*)-count(distinct page_id) from {code}")== (0,)
    assert one(f"""select count(*) from (select rev from {code} semi join cohort52 using(rev)
        group by rev having count(*)>1)""")== (0,)
    c.execute(f"""create temp table {code}_check as select p.page_id,
       case when h.page_id=p.page_id then 'candidate' when h.page_id=p.event_id then 'event'
            when h.page_id is null then 'not_head' else 'third' end holder,
       h.page_id holder_id,a.rev candidate_rev,b.rev other_rev,b.is_redirect other_redirect,
       a.title=p.title and a.ns=0 and a.is_wikitext and not a.is_redirect and a.nbytes=p.nbytes
           and a.rev=p.rev as exact_candidate
       from cohort52 p left join {code} h on h.rev=p.rev
       left join {code} a on a.page_id=p.page_id left join {code} b on b.page_id=p.event_id""")

for code in ('dec01','jan23'):
    roster(code,arg['rosters'][code])
parts=[]
for i in range(1,28):
    v=arg['files'][str(i)]
    p=Path(f'stubmain/part{i:02}.parquet')
    meta=p.with_suffix('.json')
    assert digest(p)==v['sha256'] and digest(meta)==v['meta'] and read(meta)['source']==v['source']
    parts.append(str(p))
c.execute(f"""create temp table st as select page_id,rev,ts,parent,nbytes,wiki,redirect
 from read_parquet({parts!r}) semi join cohort52 using(rev)""")
files={Path('partitions/events/'+m+'.parquet'):h for m,h in arg['base'].items()}
for g in arg['groups']:
    for line in (ROOT.parent/g).read_text().splitlines():
        h,rel=line.split('  ',1)
        if not rel.endswith('.parquet'):continue
        p=Path(rel).relative_to(ROOT.name)
        assert p.parent==Path('history289/events') and p not in files
        files[p]=h
assert sorted(p.stem for p in files)==[f'{2001+i//12:04}-{1+i%12:02}' for i in range(289)]
for p,h in files.items():assert digest(p)==h
paths=[str(p) for p in sorted(files)]
c.execute(f"""create temp table ev as select page_id,rev,entity,action,ts,parent,nbytes,content_hash,title,ns,created
 from read_parquet({paths!r},union_by_name=true)
 where ts<'2025-02-01' and (page_id in (from ids) or
 (entity='revision' and parent in (select rev from cohort52)));
 create temp table logs as select log_id,at_utc::timestamp t,kind,op,src,dst,associated
 from read_json_auto('log27/log.jsonl.gz',sample_size=-1);
 create temp table paired as select p.page_id,p.event_id,e.page_id actor_id,e.action,e.ts,l.log_id,
 l.associated=p.rev as linked_revision,l.src=p.title or l.dst=p.title as named_candidate
 from cohort52 p join ev e on e.page_id in (p.page_id,p.event_id) and e.entity='page' and e.ns=0
 join logs l on e.ts=l.t and (l.src=e.title or l.dst=e.title)
 and ((l.kind=e.action and e.action in ('move','merge'))
 or (l.kind='delete' and l.op='restore' and e.action='restore')
 or (l.kind='delete' and l.op in ('delete','delete_redir','delete_redir2') and e.action='delete'));
 create temp table activity as select p.page_id,
 countif(e.entity='revision' and e.page_id=p.page_id) original_revs,
 countif(e.entity='revision' and e.page_id=p.event_id) rival_revs,
 countif(e.entity='revision' and e.ts>p.ts) later_revs,
 countif(e.entity='page' and e.ts>=p.ts and e.action in ('move','delete','merge','restore')) actions_since,
 countif(e.entity='revision' and e.parent=p.rev) children
 from cohort52 p left join ev e on e.page_id in (p.page_id,p.event_id) or e.parent=p.rev group by p.page_id;
 create temp table evidence as select p.page_id,p.rev,p.event_id,p.route,p.ts,
 d.holder december,j.holder january,d.exact_candidate december_exact,j.exact_candidate january_exact,
 d.candidate_rev dec_rev,j.candidate_rev jan_rev,d.other_rev dec_rival,j.other_rev jan_rival,
 j.other_redirect jan_rival_redirect,
 s.page_id stub_owner,s.page_id=p.page_id and s.nbytes=p.nbytes and s.ts=p.ts and s.wiki
 and not s.redirect and coalesce(e.parent,0)=coalesce(s.parent,0) as stub_match,
 x.page_id xml_owner,x.page_id=p.event_id and x.nbytes=e.nbytes and x.ts=e.ts and x.digest=e.content_hash
 and coalesce(x.parent,0)=coalesce(e.parent,0) as xml_match,
 e.created,e.created>e.ts as created_after_revision,e.created>='2025-02-01' as created_after_opening,
 e.title=p.title and e.ns=0 same_title,a.original_revs,a.rival_revs,a.later_revs,a.actions_since,a.children,
 (select count(*) from paired l where l.page_id=p.page_id) log_hits
 from cohort52 p join ev e on e.rev=p.rev and e.page_id=p.event_id and e.ts=p.ts
 and e.nbytes=p.nbytes and e.entity='revision'
 join dec01_check d on d.page_id=p.page_id join jan23_check j on j.page_id=p.page_id
 join activity a on a.page_id=p.page_id left join st s on s.rev=p.rev
 left join 'population/xml612_months18.parquet' x on x.rev=p.rev""")
assert one("select count(*),count(distinct page_id) from evidence")== (52,52)
assert one("select count(*) from logs where t is null or t<'2024-12-01' or t>='2025-02-01'")== (0,)
obj=dict(months=len(paths),rows=52,eligibility_changed=False,draw_allowed=False,assigned=0,
    ledgers=rows("""select route,december,january,count(*),countif(december_exact),countif(january_exact),
        countif(stub_match),countif(xml_match),countif(january_exact and stub_match and xml_match)
        from evidence group by all order by 1,2,3"""),
    clocks=rows("""select route,count(*),countif(created_after_revision),countif(created_after_opening),
        countif(created is null),countif(same_title),countif(jan_rival is not null),countif(jan_rival_redirect)
        from evidence group by 1 order by 1"""),
    history=rows("""select route,count(*),countif(original_revs>0),countif(later_revs>0),countif(children>0),
        countif(actions_since>0),countif(log_hits>0) from evidence group by 1 order by 1"""),
    log_candidates=rows("""select action,count(*),count(distinct page_id),count(distinct log_id),
        countif(linked_revision),countif(named_candidate) from paired group by 1 order by 1"""))
# Only now read the export completed after the boundary. Never feed it back.
roster('feb01',arg['feb'])
c.execute("""create temp table after_cutoff as select e.page_id,e.rev,e.event_id,e.route,e.january,
 f.holder,f.holder_id,f.candidate_rev,f.other_rev,f.other_redirect,f.exact_candidate,
 e.january_exact and e.stub_match and f.exact_candidate as repeated,
 e.january_exact and e.stub_match and f.exact_candidate and e.xml_match as conflict_repeated
 from evidence e join feb01_check f using(page_id)""")
assert one("select count(*),count(distinct page_id) from after_cutoff")== (52,52)
obj['post_only']=rows("""select route,january,holder,count(*),countif(exact_candidate),countif(repeated),
 countif(conflict_repeated) from after_cutoff group by all order by 1,2,3""")
obj['post_used_for_selection']=False
obj['tables']={}
out.mkdir()
outputs=[]
for table,order in [('evidence','page_id'),('paired','page_id,ts,log_id,actor_id'),('after_cutoff','page_id')]:
    dest=out/(table+'.parquet')
    c.execute(f"copy (from {table} order by {order}) to '{dest}' (format parquet,compression zstd)")
    obj['tables'][table]=digest(dest)
    outputs.append(dest)
publish(obj,'对照 52 个跨号版本在历史名册、主空间快照、全期事件及 XML 的归属，期初后导出单列，不自动判定',outputs)
