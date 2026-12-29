"""Diagnostics only. No seeded order and no sample selected from the available XML."""
for f,k in [(f'refresh{n}/revised.parquet','updated'),('strata108/strata.parquet','strata'),
            (arg['tag']+'/dated.parquet','dated')]:
    assert digest(Path(f))==arg[k]
design=arg['design']
assert design['age_days']==[1,7,30,90] and design['bytes']==[4096,65536] and design['views']==[1,60,600,6000]
assert design['target']==1000000 and design['snapshot']=='2025-02-01T00:00:00Z'
c.execute(f"""create temp table data as select p.page_id,case when d.assessment='older_exact' then '05_gt90' else s.recency end age_band,
    s.size_bin,coalesce(p.heat_band,-1) heat,p.body='text_checked' and not p.owner_flag as checked,
    p.evidence,p.visits,p.owner_flag from 'refresh{n}/revised.parquet' p join 'strata108/strata.parquet' s using(page_id,rev)
    left join '{arg["tag"]}/dated.parquet' d using(page_id,rev)""")
assert one('select count(*),count(distinct page_id) from data')==(read(f'refresh{n}/audit.json')['rows'],)*2
groups=rows("""select age_band,size_bin,heat,count(*),count(*)filter(checked),count(*)filter(owner_flag),
    count(*)filter(evidence='sensitive'),sum(visits) from data group by 1,2,3 order by 1,2,3""")
target=design['target']
remain=target-len(groups)
total=sum(g[3] for g in groups)
q=[min(g[3],1+remain*g[3]//total) for g in groups]
for i in sorted(range(len(groups)),key=lambda i:(-(remain*groups[i][3]%total),i)):
    if sum(q)==target:break
    if q[i]<groups[i][3]:q[i]+=1
assert sum(q)==target and all(1<=v<=g[3] for v,g in zip(q,groups))
trial=[list(g)+[v] for g,v in zip(groups,q)]
expected=sum(g[-1]*g[4]/g[3] for g in trial)
obj=dict(rows=total,groups=len(groups),quota_sum=sum(q),preliminary=True,draw_allowed=False,
    no_date_preview=sum(x[-1] for x in trial if x[0]=='unknown'),
    heat_unassigned_preview=sum(x[-1] for x in trial if x[2]==-1),
    checked_unflagged=sum(g[4] for g in trial),insufficient_groups=sum(g[4]<g[-1] for g in trial),
    expected_checked_if_uniform=expected,expected_need_if_uniform=target-expected,
    columns=['recency','size_bin','heat_or_minus_one','pages','checked_unflagged','owner_flags','sensitive','visits','preview_quota'],
    by_size=rows('select size_bin,count(*),count(*)filter(checked) from data group by 1 order by 1'),
    preview=trial)
publish(obj,'试算各层均匀抽取时已有正文覆盖的期望数，未按可得正文改变名额或生成抽样名单')
