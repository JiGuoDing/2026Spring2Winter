"""Tabulate the joint strata for a provisional population. Do not rank, select or reject pages."""
for f,k in [('aligned108/provisional.parquet','aligned'),('population/prefix_018.parquet','prefix'),
            ('population/xml108_months18.parquet','xml'),('age52/older.parquet','older'),('age52/pins.json','pins')]:
    assert digest(Path(f))==arg[k]
design=arg['design']
assert design['target']==1000000 and design['age_days']==[1,7,30,90]
assert design['bytes']==[4096,65536] and design['views']==[1,60,600,6000]
assert design['snapshot']=='2025-02-01T00:00:00Z' and len(read('age52/pins.json')['months'])==52
sources=[]
for month in ['2024-11','2024-12','2025-01']:
    name='nov24' if month=='2024-11' else 'events_'+month
    proof,=ROOT.glob('UPLOAD_SHA256_*_'+name+'.txt')
    path='partitions/events/'+month+'.parquet'
    assert digest(Path(path))+'  '+ROOT.name+'/'+path in proof.read_text().splitlines()
    sources.append(path)
c.execute(f"""create temp table p as select page_id,rev,nbytes,body,evidence,visits,active_days,heat_band,other_id,
    same_title,absent_id from 'aligned108/provisional.parquet';
 create temp table recent as select e.page_id,e.rev,e.ts,e.nbytes from read_parquet({sources!r}) e
   where entity='revision' and ts>=timestamp '2024-11-03' and ts<timestamp '2025-02-01' and e.rev is not null;
 create temp table direct as select p.page_id,min(e.ts) ts,count(*) multiplicity,
     count(*) filter(e.nbytes is not null and e.nbytes<>p.nbytes) badsize
   from p join recent e using(page_id,rev) group by 1;
 create temp table clocks as select p.page_id,p.rev,d.ts as recent_ts,d.multiplicity,d.badsize,
    x.ts as xml_ts,f.ts as historical_ts,b.ts as earlier_ts
    from p left join direct d using(page_id)
     left join 'population/xml108_months18.parquet' x using(page_id,rev)
     left join 'population/prefix_018.parquet' f using(page_id,rev)
     left join 'age52/older.parquet' b using(page_id,rev);
 create temp table time_ref as with k as (
   select page_id,least(recent_ts,xml_ts,historical_ts,earlier_ts) lo,
     greatest(recent_ts,xml_ts,historical_ts,earlier_ts) hi,multiplicity,badsize,
     recent_ts,xml_ts,historical_ts,earlier_ts from clocks)
   select page_id,case when hi is null then 'no_date' when hi<>lo or hi>='2025-02-01'
     or multiplicity>1 or badsize>0 then 'conflict'
     when hi>='2024-11-03' and recent_ts is null then 'recent_gap'
     when recent_ts is not null then 'recent' when historical_ts is not null then 'older_18'
     when earlier_ts is not null then 'older_52' else 'xml' end as source_type,lo as obs from k;
 create temp table data as select p.*,t.source_type,
    case when source_type in ('no_date','conflict','recent_gap') then 'unknown'
         when obs>=timestamp '2025-01-31' then '01_le1'
         when obs>=timestamp '2025-01-25' then '02_1to7'
         when obs>=timestamp '2025-01-02' then '03_7to30'
         when obs>=timestamp '2024-11-03' then '04_30to90' else '05_gt90' end as recency,
    case when p.nbytes<4096 then 1 when p.nbytes<65536 then 2 else 3 end as size_bin
    from p join time_ref t using(page_id);
 create macro band(v) as case when v=0 then 0 when v<60 then 1 when v<600 then 2 when v<6000 then 3 else 4 end""")
assert one("select count(*),count(distinct page_id),count(*) filter(nbytes<=0 or nbytes is null) from data")== (6970850,6970850,0)
def allocate(groups):
    # Minimum one, then largest remainder. In this frame no nonempty stratum hits the cap.
    target=design['target']
    remain=target-len(groups)
    total=sum(x[3] for x in groups)
    q=[min(x[3],1+remain*x[3]//total) for x in groups]
    order=sorted(range(len(groups)),key=lambda i:(-(remain*groups[i][3]%total),i))
    for i in order:
        if sum(q)>=target:break
        if q[i]<groups[i][3]:q[i]+=1
    assert sum(q)==target and all(1<=z<=x[3] for x,z in zip(groups,q))
    return [list(x)+[z] for x,z in zip(groups,q)]
groups=rows("""select recency,size_bin,coalesce(heat_band,-1),count(*),count(*)filter(body='text_checked'),
   count(*)filter(evidence='sensitive'),sum(visits) from data group by 1,2,3 order by 1,2,3""")
trial=allocate(groups)
assert sum(g[3] for g in trial)==6970850 and sum(g[4] for g in trial)==227566
obj=dict(rows=6970850,groups=len(trial),no_date_preview=sum(x[-1] for x in trial if x[0]=='unknown'),
    heat_unassigned_preview=sum(x[-1] for x in trial if x[2]==-1),quota_sum=sum(x[-1] for x in trial),
    preliminary=True,sample_drawn=False,source=counts('select source_type,count(*) from data group by 1'),
    age=rows("select recency,count(*),count(*)filter(body='text_checked'),sum(visits) from data group by 1 order by 1"),
    quality=rows("""select evidence,count(*),sum(visits),count(*)filter(visits=0),
       count(*) filter(body='text_checked') from data group by 1 order by 1"""),
    conflict_bounds=one("""select count(*),count(*)filter(band(same_title)=band(visits+absent_id+other_id)),
        count(*)filter(other_id<=10),sum(other_id) from data where evidence='title_conflict'"""),
    recent_in_old=one("select count(*) from data where recency='05_gt90' and source_type='older_52'")[0],
    shortages=sum(max(x[-1]-x[4],0) for x in trial),insufficient_groups=sum(x[4]<x[-1] for x in trial),
    columns=['recency','size_bin','heat_or_minus_one','pages','text_checked','sensitive','visits','preview_quota'],
    preview=trial)
out.mkdir()
p=out/'strata.parquet'
c.execute(f"""copy (select page_id,rev,source_type,recency,size_bin,heat_band,evidence,body from data)
  to '{p}' (format parquet,compression zstd)""")
obj['sha256']=digest(p)
publish(obj,'仅试算修订时间、正文长度及热度交叉配额，未确定日期的页面单列，无样本页号清单',[p])
