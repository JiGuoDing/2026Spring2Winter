"""Isolated clock intervention. Only updates are replaced in each independent replay."""
from experiments.feedback_ablation_20261224.run import inputs,r
from experiments.staleness_predictability_20261224 import features as f
from pathlib import Path
from datetime import datetime,timezone
from concurrent.futures import ProcessPoolExecutor,as_completed
from unittest.mock import patch
from collections import defaultdict
import random,sys,gzip,os,json

HERE=Path(__file__).resolve().parent
BASE=f.HERE/'batch'
STREAMS=sum(f.STYLES.values(),[])
SEEDS=list(range(20261225,20261235))
T0=f.ts('2024-05-15T00:00:00Z')
H=48*3600
GROUPS={'steady_obs':'steady','steady_gap':'steady','cold_night':'cold',
        'etl_d0_am':'burst1','etl_d0_pm':'burst2','storm_d0_pm':'burst2',
        'etl_d1_am':'burst3','storm_d1_am':'burst3','etl_d1_pm':'burst4','storm_d1_pm':'burst4'}
def secs(v):return f.ts(v)-T0
def iso(t):return datetime.fromtimestamp(t+T0,timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
def block(x):return GROUPS.get(x['eval_only']['burst_window_id'],'placebo')
def eff(x):return secs(x['eval_only']['effective_at'])
def notice(x):return secs(x['timestamp'])

def shuffle(old,seed,s):
    rng=random.Random(seed*100+int(s.split('_')[-1]))
    blocks=defaultdict(list)
    for x in old:blocks[block(x)].append(x)
    assert [len(blocks[k]) for k in ['steady','cold','burst1','burst2','burst3','burst4','placebo']]==[36,30,14,30,30,30,30]
    order=['steady','burst1','burst2','burst3','burst4']
    order.insert(rng.randrange(6),'cold')
    bounds={k:(min(map(eff,blocks[k])),max(map(notice,blocks[k]))) for k in order}
    free=H-sum(b-a+1 for a,b in bounds.values())
    # Random gaps, including head and tail, without overlapping blocks.
    cuts=sorted(rng.sample(range(1,free),len(order)))
    occupied=0;move={}
    for k,gap in zip(order,cuts):
        a,b=bounds[k];move[k]=occupied+gap-a
        occupied+=b-a+1
    # Negative controls are a sparse background; circular shift on the full
    # timeline, rejecting offsets that would split effect and receipt.
    while True:
        phase=rng.randrange(1,H)
        if all((eff(x)+phase)%H<= (notice(x)+phase)%H for x in blocks['placebo']):break
    new=[]
    for x in old:
        a=x['eval_only'];k=block(x)
        delta=move[k] if k!='placebo' else (eff(x)+phase)%H-eff(x)
        t=eff(x)+delta;u=notice(x)+delta
        assert 0<=t<=u<H and u-t==a['notification_delay_s']
        y=dict(x,timestamp=iso(u),eval_only=dict(a,effective_at=iso(t),day_idx=t//86400,hour_idx=t//3600))
        new.append(y)
    new.sort(key=lambda x:(x['timestamp'],x['event_id']))
    validate(old,new)
    return new

def stable(x):
    return {**x,'eval_only':{k:v for k,v in x['eval_only'].items() if k not in ['effective_at','hour_idx','day_idx']},'timestamp':None}
def validate(old,new):
    a={x['event_id']:x for x in old}
    assert len(a)==len(new)==len(set(x['event_id'] for x in new))==200
    last={};shifts=defaultdict(set)
    for x in new:
        y=a[x['event_id']]
        assert stable(x)==stable(y)
        assert 0<=eff(x)<=notice(x)<H and notice(x)-eff(x)==notice(y)-eff(y)
        doc=x['doc_id'];v,t,z=last.get(doc,(1,-1,-1))
        assert v==x['old_ver']==x['new_ver']-1 and t<=eff(x) and z<=notice(x)
        last[doc]=(v+1,eff(x),notice(x))
        shifts[block(x)].add(eff(x)-eff(y))
    assert all(len(v)==1 for k,v in shifts.items() if k!='placebo')

def locate(root,s,seed,c):
    env,method=f.CONDITIONS[c]
    job=(s,env,'gate',method)
    dest=root/str(seed)
    return job,dest/(s+'.json'),dest/r.stem(job)

def worker(task):
    root,s,seed,c=task
    job,path,p=locate(root,s,seed,c)
    b=r.bundle(s)
    old=b.get_updates(s)
    updates=f.read(path)
    validate(old,updates)
    assert not p.with_suffix('.pass').exists()
    with patch.dict(b._updates_cache,{s:updates}):
        assert b.get_updates(s)==updates
        row=r.replay((p.parent,job))
    assert b.get_updates(s)==old
    ref=r.OUT/'runs'/p.name
    info=f.read(p.with_suffix('.json'));orig=f.read(ref.with_suffix('.json'))
    for k in ['gate','config','job']:assert info[k]==orig[k]
    if seed==0:
        for ext in ['.csv.gz','.tools.gz','.events.gz']:
            with gzip.open(str(p)+ext) as a,gzip.open(str(ref)+ext) as b0:assert a.read()==b0.read()
    return dict(seed=seed,sample=s,condition=c,hits=row['safe']+row['unsafe_reuses'],stale=row['unsafe_reuses'],
                trace=f.digest(p.with_suffix('.csv.gz')),updates=f.digest(path))

def run(root,n):
    src=inputs()
    locked=f.read(BASE/'locked.json')
    assert src['chapter']==locked['chapter'] and f.digest(BASE/'locked.json')==f.read(BASE/'audit.json')['lock']
    assert all(f.digest(f.ROOT/k)==v for k,v in f.read(BASE/'audit.json')['inputs'].items())
    root.mkdir()
    f.save(root/'design.json',dict(seeds=SEEDS,control=0,main='primary all 10 seeds',
        sensitivity='first seed heavy and uncapped',lock=f.digest(BASE/'locked.json'),chapter=src['chapter'],
        protocol=src['reference_protocol'],script=f.digest(Path(__file__)),started=r.fc.now(),
        rule=locked['stability'],clock='validation timeline unchanged',blocks=GROUPS))
    tasks=[];timeline=[]
    for seed in [0,*SEEDS]:
        (root/str(seed)).mkdir()
        for s in STREAMS:
            a=f.lines(f.paths(s,'primary')[1])
            b=shuffle(a,seed,s) if seed else a
            validate(a,b)
            f.save(locate(root,s,seed,'primary')[1],b)
            times={x['event_id']:eff(x) for x in a}
            for k in sorted(set(GROUPS.values())):
                sub=[x for x in b if block(x)==k]
                timeline.append(dict(seed=seed,sample=s,block=k,events=len(sub),start=iso(min(map(eff,sub))),
                       end=iso(max(map(notice,sub))),shift_s=eff(sub[0])-times[sub[0]['event_id']]))
            tasks.append((root,s,seed,'primary'))
    tasks.extend((root,s,SEEDS[0],c) for c in ['heavy','uncapped'] for s in STREAMS)
    f.table(root/'schedule.csv',timeline)
    rows=[]
    with ProcessPoolExecutor(n) as pool:
        for stage in (tasks[:6],tasks[6:]):
            for future in as_completed([pool.submit(worker,t) for t in stage]):
                row=future.result();rows.append(row)
                print(len(rows),row['seed'],row['sample'],row['condition'],row['stale'],flush=True)
    f.table(root/'runs.csv',sorted(rows,key=lambda x:(x['condition'],x['seed'],x['sample'])))

if __name__=='__main__':
    assert __debug__ and sys.argv[1].isidentifier() and os.environ['PYTHONHASHSEED']=='0'
    run(HERE/sys.argv[1],int(sys.argv[2]))
