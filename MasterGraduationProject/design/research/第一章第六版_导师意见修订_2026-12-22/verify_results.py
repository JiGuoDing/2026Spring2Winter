"""Read-only, independent recalculation. No simulator, plotting or original review modules."""
from pathlib import Path
from collections import defaultdict, Counter
from hashlib import sha256
import csv, gzip, json, zipfile
import numpy as np

H=Path(__file__).resolve().parent
root=H.parents[2]
R=root/'sim/results/result_key_v2_20261221'
E=root/'docs/operations/exp3_formal_20261220_1553'
M=root/'exp_motivation/review_20261222/evidence'
prior='design/research/第一章第六版_2026-12-21/'
chapter='thesis/ch1/第一章_改后初稿_第六版.md'
def rows(path):
    with path.open(encoding='utf-8-sig') as f:return list(csv.DictReader(f))
def check(got,expected):
    assert np.isclose(float(got),float(expected),rtol=0,atol=1e-6),(got,expected)
def sha(x):return sha256(x).hexdigest()
def verify_files():
    for folder,name in [(R,'SHA256SUMS'),(E,'SHA256SUMS.txt')]:
        lines=(folder/name).read_text(encoding='utf-8-sig').splitlines()
        for line in lines:
            h,k=line.split('  ',1)
            assert sha((folder/k).read_bytes())==h,k
        print('PASS',folder.name,len(lines),'checksums',flush=True)
    with zipfile.ZipFile(H/'before.zip') as z:
        assert z.testzip() is None
        for line in z.read(prior+'SHA256SUMS.txt').decode().splitlines():
            h,k=line.split('  ',1)
            assert sha(z.read(k))==h,k
        assert sha(z.read(chapter))=='163097f474dbabceb2c75b03900626f9b25ec4f13a532eb5120f4dc78f61635e'
    with zipfile.ZipFile(root/prior/'history/before-section-1.1.zip') as z:
        for k,h in json.loads((M/'inputs.json').read_bytes())['files'].items():
            assert sha(z.read(k) if k==chapter else (root/k).read_bytes())==h,k
    for k,h in json.loads((M/'manifest.json').read_bytes())['hashes'].items():
        assert sha((root/k).read_bytes())==h,k
    totals=[x for x in rows(M/'totals.csv') if x['method']=='v4_exact_only']
    assert [tuple(int(x[k]) for k in ['requests','miss','any','act','act_eligible']) for x in totals]==[(45000,36024,13036,5644,26155),(45000,35756,9492,5276,23847)]
    assert len(rows(M/'pairs.csv'))==2791
    print('PASS two manuscript snapshots, motivation hashes and denominators',flush=True)

def recalc(group):
    runs=rows(R/(group+'.csv'))
    assert len(runs)==351 and sum(v['case']=='gate' for v in runs)==63
    matrix=defaultdict(list)
    for v in runs:matrix[v['env'],v['case'],v['method']].append(v)
    assert len(matrix)==117
    expected={(v['env'],v['case'],v['method']):v for v in rows(R/'review'/(group+'_metrics.csv')) if v['sample']==group}
    blocks={};ids={}
    fields='unsafe stale fg_ms plan rag act llm_wait_ms act_wait_ms plan_ms rag_ms act_ms resp_ms'.split()
    for key,settings in matrix.items():
        merged=[]
        assert len(settings)==3
        for run in sorted(settings,key=lambda x:x['stream']):
            stream=run['stream']
            with gzip.open(R/'runs'/('__'.join((stream,*key))+'.csv.gz'),'rt',encoding='utf-8-sig') as f:
                src=csv.reader(f)
                header=next(src)
                indexes=[header.index(k) for k in fields]
                assert header[:2]==['req_id','kind'] and indexes==[3,4,*range(6,16)]
                data=list(src)
            seq=[v[0] for v in data]
            assert len(seq)==15000 and ids.setdefault(stream,seq)==seq
            a=np.array([[v[1]=='miss',*v[3:5],*v[6:16]] for v in data],dtype=np.float64)
            assert a.shape==(15000,13)
            check(a[:,3].mean(),run['mean_ms'])
            check(a[:,1].sum(),run['unsafe_reuses'])
            merged.append(a)
        a=np.concatenate(merged)
        t=expected[key]
        miss,bad,stale,_,plan,rag,sql=a[:,:7].sum(axis=0)
        safe=45000-miss-bad
        for col,value in dict(safe=safe,unsafe_reuses=bad,stale=stale,safe100=safe/450,risk100=bad/450,
           hit_risk_pct=100*bad/(45000-miss),plan=plan,rag=rag,sql=sql,resp=miss,
           mean_ms=a[:,3].mean(),p95_ms=sorted(a[:,3])[42749]).items():
            check(value,t[col])
        for col,value in zip(fields[6:],a[:,7:].mean(axis=0)):check(value,t[col])
        blocks[key]=a[:,[3,1,0]].reshape(3,30,500,3).sum(axis=2)
    rng=np.random.default_rng(42)
    picks=rng.integers(30,size=(3,10000,30))
    def paired(k):
        return sum(blocks[k][j,picks[j]].sum(axis=1) for j in range(3))
    count=0
    for row in rows(R/'review'/(group+'_pairs.csv')):
        if row['sample']!=group:continue
        if row['contrast']=='strategy' and row['reference'] in ('unified_lru_v5','unified_gdsf_avoided','priority','fixed_gdsf_combined'):pass
        elif row['contrast']=='gate' and row['reference'] in ('fixed60','fixed120','v5_lightweight_feedback'):pass
        else:continue
        k=(row['env'],row['case'],row['target'])
        l=(row['env'],row['ref_case'],row['reference'])
        x,y=paired(k),paired(l)
        v,w=blocks[k].sum(axis=(0,1)),blocks[l].sum(axis=(0,1))
        check(100*(w[0]-v[0])/w[0],row['saved_pct'])
        check(v[1]-w[1],row['bad_change'])
        check(w[1:].sum()-v[1:].sum(),row['safe_change'])
        for label,vals in [('saved_pct',100*(y[:,0]-x[:,0])/y[:,0]),('risk100',(x[:,1]-y[:,1])/450)]:
            for suffix,num in zip(('lo','hi'),np.percentile(vals,[2.5,97.5])):check(num,row[label+'_500_'+suffix])
        count+=1
    assert count==38,count
    print('PASS',group,'351 runs, 5265000 requests, 117 aggregates,',count,'paired contrasts including 95% intervals',flush=True)

def real():
    data=rows(E/'tables/deliveries.csv')
    assert len(data)==704 and sum(v['role']=='target' for v in data)==640
    arms=['Full-Reexec','DepGraph-Base','DepGraph-Strong','DARP']
    auto=[v for v in data if v['phase']=='autonomous']
    valid=set(v['event'] for v in auto)-set(v['event'] for v in auto if v['steps']!='True' or v['answer']!='True')
    assert len(valid)==13
    for phase,total in [('controlled',[548,268,216,168]),('autonomous',[548,280,248,200]),('qualified',[360,200,172,140])]:
        for j,arm in enumerate(arms):
            sample=[v for v in data if v['arm']==arm and (v['phase']==phase or (phase=='qualified' and v['phase']=='autonomous' and v['event'] in valid))]
            assert len(sample)==(52 if phase=='qualified' else 72) and all(v['steps']=='True' for v in sample)
            assert sum(int(v['sql'])+int(v['rag']) for v in sample)==total[j]
            if phase!='controlled':
                assert sum(v['answer']=='True' for v in sample)==52
                time=sum(float(v['wall_ms']) for v in sample)/1000
                assert round(time,2)==([789.93,752.38,736.28,715.06] if phase=='qualified' else [1216.70,1157.71,1137.23,1109.17])[j]
                if phase=='qualified':
                    assert round(sum(float(v['backend_ms']) for v in sample)/1000,2)==[151.53,115.30,99.53,78.61][j]
    p=[v for v in rows(E/'tables/pairs.csv') if v['phase']=='autonomous' and v['four_dual']=='True' and v['baseline']=='Full-Reexec' and v['method']=='DARP']
    assert len(p)==52
    # Non-base columns of pairs.csv are paired savings, not measured totals.
    base=sum(float(v['base_inclusive_ms']) for v in p)/1000
    method=base-sum(float(v['inclusive_ms']) for v in p)/1000
    assert [round(base,2),round(method,2),round(100*(method/base-1),2)]==[789.94,859.99,8.87]
    short=defaultdict(list)
    for v in data:
        if v['phase']=='short':short[v['arm']].append(v)
    assert len(short)==4
    for stream in short.values():
        assert sum(int(v['calls']) for v in stream)==68
        assert len({(v['event'],v['round']) for v in stream if v['dual']!='True'})==4
    hits=[v for v in rows(E/'audit/branch_hits.csv') if v['event']=='E14' and v['phase']=='controlled' and v['cross']=='True']
    assert Counter(x['step'] for x in hits)=={'rag_t5_ops_overview':8,'sql_t5_inv':8}
    print('PASS backend 640 targets, 704 deliveries, 13 qualified events, initial state, short streams, branch migration')

if __name__=='__main__':
    assert __debug__
    verify_files()
    real()
    for group in ('original','independent'):recalc(group)
