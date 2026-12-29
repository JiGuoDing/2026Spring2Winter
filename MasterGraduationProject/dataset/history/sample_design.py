"""Fixed quota and order-independent priority sampling. CLI audits margins, never publishes IDs."""
from base import *
from collections import Counter
import heapq,secrets
CUTOFF=datetime(2025,2,1)
GOAL=1_000_000
DESIGN=R/'sampling_design.json'
def design():
    spec=dict(snapshot='2025-02-01T00:00:00Z',site='enwiki',namespace=0,
        target=GOAL,age_days=[1,7,30,90],bytes=[4096,65536],views=[1,60,600,6000],
        traffic_start='2024-12-02',traffic_end_inclusive='2025-01-30',unknown_visits='unknown',
        allocation='minimum one then proportional largest remainder on unfixed strata',
        priority='sha256(seed|enwiki|20250201|decimal_page_id), page_id')
    if not DESIGN.exists():
        with DESIGN.open('x',encoding='utf8') as f:
            json.dump(dict(**spec,seed=secrets.token_hex(32),created=now()),f,indent=2)
    frozen=json.loads(DESIGN.read_bytes())
    assert all(frozen[k]==v for k,v in spec.items())
    return frozen

def quotas(counts,n):
    if not counts or any(type(v)!=int or v<=0 for v in counts.values()) or not len(counts)<=n<=sum(counts.values()):
        raise ValueError('invalid capacity')
    remain=dict(counts);answer={}
    while remain:
        total=sum(remain.values())
        tiny=[k for k,v in remain.items() if n*v<total]
        if not tiny:break
        for k in tiny:
            answer[k]=1
            del remain[k]
        n-=len(tiny)
    if remain:
        floor={k:n*v//total for k,v in remain.items()}
        ties=sorted(remain,key=lambda k:(-((n*remain[k])%total),k))
        for k in ties[:n-sum(floor.values())]:floor[k]+=1
        answer.update(floor)
    assert all(1<=answer[k]<=v for k,v in counts.items())
    return answer

def bucket(ts,size,visits,spec):
    if ts>=CUTOFF or size<=0 or (visits is not None and visits<0):raise ValueError('outside frame')
    return (sum(CUTOFF-ts>timedelta(days=d) for d in spec['age_days']),
            sum(size>=s for s in spec['bytes']),
            -1 if visits is None else sum(visits>=v for v in spec['views']))

def sample(records,counts,n,spec):
    """Stream certified ordinary rows sorted by ascending positive ID. Return selected IDs by stratum."""
    quota=quotas(counts,n)
    selected={k:[] for k in counts};prev=0;observed=Counter()
    for pid,ts,size,visits in records:
        if not isinstance(pid,int) or pid<=prev:raise ValueError('duplicate or unsorted page')
        prev=pid
        k=bucket(ts,size,visits,spec);observed[k]+=1
        h=int(hashlib.sha256(f"{spec['seed']}|enwiki|20250201|{pid}".encode()).hexdigest(),16)
        q=selected[k]
        if len(q)<quota[k]:heapq.heappush(q,(-h,-pid))
        else:heapq.heappushpop(q,(-h,-pid))
    if observed!=counts:raise ValueError('frame changed')
    out={k:sorted(-pid for _,pid in q) for k,q in selected.items()}
    assert sum(map(len,out.values()))==n
    return out

def audit():
    spec=design()
    pop=json.loads((R/'population_year.json').read_bytes())
    c=db(threads=1,limit='175MB')
    frame=P/'sample/annual.parquet'
    recency=' + '.join(f"(ts < timestamp '2025-02-01' - interval '{d} days')::int" for d in spec['age_days'])
    groups=dict(c.execute(f"""select ({recency}),count(*) from read_parquet('{frame.as_posix()}')
          where flag='candidate' group by 1 order by 1""").fetchall())
    assert sum(groups.values())==pop['groups']['candidate']
    q=quotas(groups,GOAL)
    assert sum(q.values())==GOAL
    labels=['0–1','(1,7]','(7,30]','(30,90]','>90']
    save(R/'quota_preview.csv',[dict(days_since_revision=labels[k],structural_candidates=v,illustration_only=q[k])
          for k,v in groups.items()])
    calendar=[r for r in rows(T/'results/calendar.csv') if spec['traffic_start']<=r['day_utc']<=spec['traffic_end_inclusive']]
    assert len(set(r['day_utc'] for r in calendar))==len(calendar)==60
    loaded=[]
    for r in calendar:
        assert r['view_assumed_release_utc']<=spec['snapshot']
        key=r['day_utc'].replace('-','')
        a,b=[P/folder/(key+'.json') for folder in ('views','view_keys')]
        if a.exists() and b.exists():
            v,j=[json.loads(p.read_bytes()) for p in (a,b)]
            assert v['ready']==r['view_assumed_release_utc'] and j['input_sha256']==v['sha256'] and not j['repeated_keys']
            loaded.append(key)
    info=dict(frame_sha256=pop['frame_sha256'],design_sha256=sha(DESIGN),structural=sum(groups.values()),
        illustration=sum(q.values()),traffic_days_checked=len(loaded),traffic_days_required=60,
        eligibility_certified=False,sample_drawn=False,dimensions_used=['age_days'])
    js(R/'quota_preview.json',info);print(info)
if __name__=='__main__':audit()
