"""Revisit every still-tied matching candidate using all raw rows, never the summary's representative row."""
assert n in (84,108)
for path,key in [(f'review{n}/review.parquet','review'),(f'review{n}/delta.parquet','delta'),
    ('heldIdentity72/held.parquet','held'),('population/jan22_31.parquet','events'),('scope72/candidates.parquet','scope')]:
    assert digest(Path(path))==arg[key]
c.execute(f"""create temp table base as from 'review{n}/review.parquet';
  create temp table change as from 'review{n}/delta.parquet';
  create view h as from 'heldIdentity72/held.parquet';
  create view events as from 'population/jan22_31.parquet';
  create temp table evidence(page_id bigint,rev bigint,ts timestamp,parent bigint,nbytes bigint,
        quality varchar,digest varchar,kind varchar)""")
for f,info in arg['source'].items():
    assert digest(Path(f))==info[0]
    c.execute(f"""copy evidence from '{f}' (format csv,header false,compression gzip,delim '\t',quote '',escape '')""")
assert one("select count(*),count(distinct rev) from evidence")== (sum(i[1] for i in arg['source'].values()),)*2
resolved=[]
for pid,rev,ts,parent,size,h0 in rows("""select h.page_id,proposed_rev,proposed_ts,proposed_parent,proposed_size,proposed_hash
   from h join change a using(page_id) where a.assessment='tied' and h.decision='check' and not h.rival_claim
     and h.route='candidate_anchor_chain' and h.proposed_rev=a.rev order by 1"""):
    obs=rows(f"""select rev,ts,parent,nbytes,content_hash from events where page_id={pid}
       and entity='revision' and ts>=timestamp '{ts}' order by rev""")
    pairs=rows(f"""select rev,ts,parent,nbytes,digest from evidence where page_id={pid} order by rev""")
    if len(pairs)!=2 or pairs!=obs or (rev,ts,parent,size,h0) not in pairs:continue
    if one(f"""select count(*) from evidence where page_id={pid} and quality='ok' and kind='no_directive'
        and ts=timestamp '{ts}'""")!=(2,):continue
    if not any(x[0]==parent and x[2] not in (rev,parent) for x in pairs):continue
    resolved.append([pid,parent,rev])
    c.execute("update base set finding='text_checked' where page_id=? and finding='unresolved'",[pid])
    c.execute("update change set assessment='text_checked' where page_id=? and assessment='tied'",[pid])
a=counts("select finding,count(*) from base group by 1")
b=counts("select assessment,count(*) from change where not new_claim group by 1")
mismatches=rows("""select d.page_id,d.rev,e.rev,s.nbytes,e.nbytes from change d join evidence e using(page_id)
  join 'scope72/candidates.parquet' s using(page_id) where d.assessment='mismatch' order by 1""")
verified=one("select count(*) from 'scope72/candidates.parquet' where body='text_checked'")[0]
added=one("select count(*) from change where new_claim and assessment='text_checked'")[0]
assert one("select count(*),count(distinct page_id) from base")== (4994,4994)
assert a['unresolved']+len(resolved)==one(f"select count(*) from 'review{n}/review.parquet' where finding='unresolved'")[0]
assert one("select count(*),count(distinct page_id) from change")== (sum(b.values())+added,)*2
obj=dict(archives=n,review=a,extension_within_fixed_list=b,resolved=resolved,mismatches=mismatches,
    review_candidates=a['text_checked']+a['not_covered'],checked_in_fixed_list=verified+b['text_checked'],
    checked_beyond_fixed_list=added,total_checked_text=verified+b['text_checked']+added,
    needs_daily_recount=True,complete_history=False,draw_allowed=False)
out.mkdir()
p=out/'review.parquet'
d=out/'delta.parquet'
for table,target in [('base',p),('change',d)]:
    c.execute(f"copy (from {table} order by page_id) to '{target}' (format parquet,compression zstd)")
obj.update(sha256=digest(p),delta=digest(d))
publish(obj,'对新增同秒争议回读全部原行并按父链核对，保留无法解释的版本差异',[p,d])
