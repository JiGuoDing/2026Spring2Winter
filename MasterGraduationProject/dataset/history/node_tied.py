"""Resolve all three tied checks at 76 archives against the unsummarized opening rows."""
for f,k in [('heldIdentity72/held.parquet','held'),('extension76/matches.parquet','extension'),
            ('population/jan22_31.parquet','events')]:
    assert digest(Path(f))==arg[k]
c.execute("""create view held as from 'heldIdentity72/held.parquet';
create view events as from 'population/jan22_31.parquet';
create view ext as from 'extension76/matches.parquet'""")
ids=rows("""select page_id from held where body='mismatch' union all
    select page_id from ext where assessment='tied'""")
assert len(ids)==3 and {str(p[0]) for p in ids}==set(arg['xml'])
resolved=[]
for (pid,) in sorted(ids):
    rev,ts,parent,size,h,decision,rival,route=one(f"""select proposed_rev,proposed_ts,proposed_parent,proposed_size,
        proposed_hash,decision,rival_claim,route from held where page_id={pid}""")
    assert not rival and route=='candidate_anchor_chain' and decision in ('hold','check')
    original=arg['xml'][str(pid)]['entries']
    assert all(len(x)==8 and int(x[0])==pid and x[5]=='ok' and x[7]=='no_directive' for x in original)
    pairs=[(int(x[1]),x[2],int(x[3]),int(x[4]),x[6]) for x in original]
    observed=rows(f"""select rev,cast(ts as varchar),parent,nbytes,content_hash from events
       where page_id={pid} and entity='revision' and ts>=timestamp '{ts}'""")
    assert sorted(observed)==sorted(pairs) and all(x[1]==str(ts) for x in pairs)
    assert (rev,str(ts),parent,size,h) in pairs
    first,=[x for x in pairs if x[0]==parent]
    assert first[2] not in (parent,rev) and parent!=rev
    resolved.append([pid,decision,parent,rev])
missing=one("select count(*) from ext where assessment='mismatch' and quality='missing'")[0]
assert missing==one("select count(*) from ext where assessment='mismatch'")[0]==4
assert sum(x[1]=='hold' for x in resolved)==2
obj=dict(resolved=resolved,opening_initial=4994,new_checks=1380,outside=371,still_held=3243,
    checked_text_in_review=54,uncovered_in_review=1326,missing_within_extension=missing,
    text_in_fixed_scope=149884,text_outside_fixed_scope=2,changed_daily_denominator=False)
assert obj['new_checks']+obj['outside']+obj['still_held']==obj['opening_initial']
assert obj['checked_text_in_review']+obj['uncovered_in_review']==obj['new_checks']
publish(obj,'回到原分卷逐行比对同秒修订及唯一父链，单列尚未进入日统计的两页')
