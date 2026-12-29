"""A last revision with a child in the observation window cannot be accepted on silence under its own ID."""
for path,key in [(f'bridgegap{n}/combined.parquet','combined'),(f'bridgegap{n}/reviewed.parquet','reviewed'),
    (f'bridgegap{n}/decisions.parquet','decisions'),('integrate228/reviewed.parquet','fixed')]:
    assert digest(Path(path))==arg[key]
events=[]
for month in ['2024-12','2025-01']:
    pin,=ROOT.glob('UPLOAD_SHA256_*_events_'+month+'.txt')
    p='partitions/events/'+month+'.parquet'
    assert digest(Path(p))+'  '+ROOT.name+'/'+p in pin.read_text().splitlines()
    events.append(p)
design=arg['design']
assert design['target']==1000000 and design['age_days']==[1,7,30,90] and design['bytes']==[4096,65536]
assert design['views']==[1,60,600,6000] and design['snapshot']=='2025-02-01T00:00:00Z'

c.execute(f"""create view b as from 'bridgegap{n}/combined.parquet';
create view u as from 'bridgegap{n}/reviewed.parquet';
create view d as from 'bridgegap{n}/decisions.parquet';
create view fixed as select page_id from 'integrate228/reviewed.parquet' where finding='unresolved';
create temp table ev as select page_id,rev,parent,ts,ns,title from read_parquet({events!r})
 where entity='revision' and ts>='2024-12-01' and ts<'2025-02-01' and parent>0;
create temp table edges as select a.page_id,a.rev,e.page_id child_id,e.rev child_rev,e.ts child_time,
 e.ns child_space,e.title child_title from b a join ev e on a.rev=e.parent;
create temp table blocked as select b.*,u.page_id is not null in_ledger,f.page_id is not null in_fixed
 from b semi join edges using(page_id) left join u using(page_id) left join fixed f using(page_id);
create temp table combined as from b anti join blocked using(page_id);
create temp table reviewed as select u.page_id,u.finding previous,
 if(q.page_id is not null,'unresolved',u.finding) finding from u left join blocked q using(page_id);
create temp table held_all as select page_id from reviewed where finding='unresolved'
 union select page_id from blocked where not in_ledger""")
assert one("select count(*) from ev join combined b on b.rev=ev.parent")== (0,)
assert one("select count(*),count(distinct page_id) from reviewed")== (4994,4994)
assert one("select count(*) from fixed")== (2348,)
assert one("""select count(*) from reviewed r left join combined b using(page_id) where
 (r.finding in ('text_checked','not_covered') and r.finding is distinct from b.body)
 or (r.finding in ('outside','unresolved') and b.page_id is not null)""")== (0,)
assert one("select count(*) from held_all join combined using(page_id)")== (0,)
before,excluded=one("select (select count(*) from b),(select count(*) from blocked)")
total=before-excluded
assert one('select count(*),count(distinct page_id),count(distinct title),count(distinct rev) from combined')==(total,)*4
assert one("""select count(*) from combined where recency is null or recency='unknown' or active_days>observed_days
 or same_title>visits or ((heat_band is null)<>(evidence not in ('robust','sensitive')))""")== (0,)
def traffic(tbl):return one('select coalesce(sum(visits),0),coalesce(sum(same_title),0) from '+tbl)
assert tuple(x-y for x,y in zip(traffic('b'),traffic('blocked')))==traffic('combined')
cells=rows("""select recency,size_bin,coalesce(heat_band,-1),count(*),count(*)filter(body='text_checked'),
   count(*)filter(evidence='sensitive'),sum(visits) from combined group by 1,2,3 order by 1,2,3""")
left=design['target']-len(cells)
quota=[1+left*g[3]//total for g in cells]
for i in sorted(range(len(cells)),key=lambda j:(-(left*cells[j][3]%total),j)):
    if sum(quota)>=design['target']:break
    if quota[i]<cells[i][3]:quota[i]+=1
assert sum(quota)==design['target'] and all(q<=g[3] for q,g in zip(quota,cells))
projected=[list(g)+[q] for g,q in zip(cells,quota)]
obj=dict(baseline=before,rows=total,removed=excluded,loss=traffic('blocked'),
    disputes=counts('select finding,count(*) from reviewed group by 1'),
    fixed=counts('select finding,count(*) from reviewed semi join fixed using(page_id) group by 1'),
    removed_body=counts('select body,count(*) from blocked group by 1'),
    removed_quality=counts('select evidence,count(*) from blocked group by 1'),
    other_unresolved=one('select count(*) from blocked where not in_ledger')[0],
    audit_queue=one("select count(*) from held_all")[0],
    review_groups=rows('select d.prior,r.finding,count(*) from d join reviewed r using(page_id) semi join fixed using(page_id) group by all order by all'),
    link_counts=rows('select child_id=page_id,count(*) from edges group by 1 order by 1'),
    admitted_quality=counts("select evidence,count(*) from combined semi join d using(page_id) group by 1"),
    pre_cutoff=True,
    bodies=counts('select body,count(*) from combined group by 1'),days=60,traffic=traffic('combined'),
    quality=counts('select evidence,count(*) from combined group by 1'),
    age=counts('select recency,count(*) from combined group by 1'),groups=len(cells),quota_sum=sum(quota),
    heat_unassigned_preview=sum(g[-1] for g in projected if g[2]==-1),
    expected_checked_if_uniform=sum(g[-1]*g[4]/g[3] for g in projected),
    columns=['recency','size_bin','heat_or_minus_one','pages','text_checked','sensitive','visits','preview_quota'],
    preview=projected,preliminary=True,full_history=False,draw_allowed=False)

out.mkdir()
paths=[]
for table in ('combined','reviewed','blocked','edges','held_all'):
    p=out/(table+'.parquet')
    c.execute(f"copy {table} to '{p}' (format parquet,compression zstd)")
    obj[table+'_sha256']=digest(p)
    paths.append(p)
publish(obj,'全候选跨页追踪子修订，单列新争议，复算配额，不使用期初后信息',paths)
