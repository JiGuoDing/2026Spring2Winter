"""Verify every missing parent against its signed monthly lookup. Disallow cross-owner splicing."""
for fname,k in [('longtrace252/paths.parquet','parents'),('exclusion324/reviewed_safe.parquet','held'),
    ('chainaudit252/chains.parquet','chains'),('childguard324/combined.parquet','combined'),
    ('population/xml324_months18.parquet','source')]:
    assert digest(Path(fname))==arg[k]
stamp=ROOT.parent/arg['manifest']
hits=[]
seen=set()
for line in stamp.read_text().splitlines():
    hh,fn=line.split('  ',1)
    p=ROOT.parent/fn
    assert p.parent==ROOT/'parent_months252' and digest(p)==hh
    data=read(p)
    if p.name=='summary.json':
        assert data==arg['months']
        continue
    assert data['target']==arg['parents'] and p.stem not in seen
    seen.add(p.stem)
    for owner,rev,parent,ts in data['hits']:
        assert ts[:7]==p.stem
        hits.append([owner,rev,parent,ts])
assert seen=={f'{i//12:04}-{i%12+1:02}' for i in range(2015*12+4,2024*12+11)}
c.execute("create temp table hits(owner_id bigint,rev bigint,parent bigint,tm timestamp)")
c.executemany('insert into hits values (?,?,?,?)',hits)
c.execute("""create temp table linkage as select p.page_id,p.stop_id,h.owner_id,h.parent,h.tm,
 h.owner_id=p.page_id same_owner,coalesce(h.parent,0)=0 root_parent,v.finding,s.tip,
 x.page_id is not null covered,x.rev=s.tip matches,x.quality,x.kind,x.ties
 from 'longtrace252/paths.parquet' p left join hits h on p.stop_id=h.rev
 join 'exclusion324/reviewed_safe.parquet' v using(page_id)
 join 'chainaudit252/chains.parquet' s using(page_id)
 left join 'population/xml324_months18.parquet' x using(page_id) where p.extended='outside_subset'""")
assert one("select count(*),count(distinct page_id),count(owner_id),countif(same_owner) from linkage")== (58,58,58,54)
assert one("select count(*) from linkage where not same_owner and finding in ('not_covered','text_checked')")== (0,)
obj=dict(months=len(seen),records=len(hits),by_owner=rows("""select same_owner,finding,count(*),
 countif(root_parent),countif(covered),countif(matches),countif(ties=1 and quality='ok' and matches)
 from linkage group by 1,2 order by 1,2"""),link_status='direct parent only',draw_allowed=False,used_for_selection=False)
out.mkdir()
dst=out/'linkage.parquet'
c.execute(f"copy (from linkage order by page_id) to '{dst}' (format parquet,compression zstd)")
obj['sha256']=digest(dst)
publish(obj,'按断点修订号回查115个月。异号关系单列，不能补到原页号名下',[dst])
