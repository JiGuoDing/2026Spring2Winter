"""Report the original six-stream criterion once per schedule panel."""
from .analyze import *
import statistics as st

def by(rows,*keys):
    groups=defaultdict(list)
    for v in rows:groups[tuple(v[k] for k in keys)].append(v)
    return groups
def totals(rows,key):return sum(int(v[key]) for v in rows)
def block_stats(rows):
    h,b,l,d=[totals(rows,key) for key in ['high_n','high_bad','low_n','low_bad']]
    auc=[float(v['auc']) for v in rows]
    return dict(high_n=h,high_bad=b,low_n=l,low_bad=d,high_pct=100*b/h,low_pct=100*d/l,
                ratio=(b/h)/(d/l) if d else None,coverage=100*h/(h+l),recall=100*b/(b+d),
                mean_auc=st.mean(auc),min_auc=min(auc),max_auc=max(auc),
                mean_ap=st.mean(float(v['ap']) for v in rows))
def main(root):
    design=f.read(root/'design.json')
    cfg=f.read(BASE/'locked.json')
    assert f.digest(f.CHAPTER)==design['chapter']==cfg['chapter']
    runs=csvread(root/'runs.csv')
    assert len(runs)==78
    cohorts=[]
    for v in runs:
        seed=int(v['seed']);s=v['sample'];c=v['condition']
        _,path,p=locate(root,s,seed,c)
        m=f.read(root/'features'/f'{seed}_{s}_{c}.json')
        assert m['updates']==v['updates']==f.digest(path)
        assert m['trace']==v['trace']==f.digest(p.with_suffix('.csv.gz'))
        assert m['requests']==f.digest(f.paths(s,c)[0])
        assert m['hits']==int(v['hits']) and m['stale']==int(v['stale'])
        group=next(k for k,w in f.STYLES.items() if s in w)
        cohorts.append(dict(group=group,**m))
    f.table(root/'cohorts.csv',cohorts)
    files=sorted((root/'panels').iterdir())
    assert len(files)==13
    def allrows(key):return [row for p in files for row in csvread(p/(key+'.csv'))]
    pool=allrows('pooled')
    metrics=[];stable=[];combined=[];strata=[];xy=[];sensitive=[]
    for (c,seed,k),rows in by(pool,'condition','seed','feature').items():
        assert len(rows)==2
        pos=totals(rows,'positive')
        stable.append(dict(condition=c,seed=int(seed),feature=k,positive=pos,auc_wins=totals(rows,'auc_wins'),
                stable=int(pos==6 and all(float(v['lo500'])>0 for v in rows)),
                longer=int(pos==6 and all(float(v['lo1500'])>0 for v in rows))))
    f.table(root/'stability_by_seed.csv',stable)
    def mainrows(rows):return [v for v in rows if v['condition']=='primary' and int(v['seed']) in SEEDS]
    for (k,),rows in by(mainrows(stable),'feature').items():
        assert len(rows)==10
        combined.append(dict(feature=k,name=f.FEATURES.get(k,k),positive=totals(rows,'positive'),
               auc_wins=totals(rows,'auc_wins'),stable=totals(rows,'stable'),longer=totals(rows,'longer')))
    f.table(root/'stability.csv',combined)
    for (k,g),rows in by(mainrows(pool),'feature','group').items():
        before=next(row for row in pool if row['feature']==k and row['group']==g and row['seed']=='0')
        assert len(rows)==10
        metrics.append(dict(feature=k,group=g,original_auc=before['auc'],original_high=before['high_pct'],
            original_low=before['low_pct'],**block_stats(rows),positive=totals(rows,'positive'),
            auc_wins=totals(rows,'auc_wins'),panels_positive=sum(float(v['gap_pp'])>0 for v in rows),
            lower_positive=sum(float(v['lo500'])>0 for v in rows)))
    f.table(root/'summary.csv',metrics)
    matched=mainrows(allrows('matched'))
    for (k,g,w),rows in by(matched,'feature','group','minutes').items():
        a=[sum(float(v['wins']) for v in group)/totals(group,'pairs') for group in by(rows,'seed').values()]
        strata.append(dict(feature=k,group=g,minutes=w,mean_auc=st.mean(a),min_auc=min(a),max_auc=max(a),
                        auc_wins=sum(float(v['within_auc'])>.5 for v in rows),
                        comparable_cases=totals(rows,'comparable_cases')))
    f.table(root/'matched.csv',strata)
    for (g,k,i,j),rows in by(mainrows(allrows('cross')),'group','second','global_high','second_high').items():
        n=totals(rows,'n');b=totals(rows,'bad')
        xy.append(dict(group=g,second=k,global_high=i,second_high=j,n=n,bad=b,pct=100*b/n if n else None))
    f.table(root/'cross.csv',xy)
    for (g,k,m),rows in by(mainrows(allrows('sensitivity')),'group','feature','mode').items():
        sensitive.append(dict(group=g,feature=k,mode=m,**block_stats(rows)))
    f.table(root/'sensitivity.csv',sensitive)
    ranges=[]
    for (g,seed,c),rows in by(cohorts,'group','seed','condition').items():
        assert len(rows)==3
        v={k:totals(rows,k) for k in ['hits','stale','late','omitted','requests_high','clock_high','both_high']}
        ranges.append(dict(group=g,seed=seed,condition=c,**v,misuse_pct=100*v['stale']/v['hits']))
    f.table(root/'counts.csv',ranges)
    print('Validated',len(runs),'runs and',len(combined),'signals including diagnostics')
if __name__=='__main__':
    assert __debug__ and sys.argv[1].isidentifier()
    main(HERE/sys.argv[1])
