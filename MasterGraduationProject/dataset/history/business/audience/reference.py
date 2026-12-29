"""Two independently built paths over complete paired days. No data window imputation."""
from collections import defaultdict
from datetime import date,timedelta
import re

def audience_answers(data,p):
    start,split,stop=[date.fromisoformat(p[k]) for k in ('start','split','stop')]
    width=stop-split
    k=p['k']
    assert width==split-start and width.days>=2 and k>0 and p['min_members']>0
    obs=defaultdict(dict)
    for i,d,v in data['traffic']:
        if start<=d<stop:
            assert d not in obs[i] and v>=0
            obs[i][d]=v
    days=[split+timedelta(days=j) for j in range(width.days)]
    pairs={i:[(series[d-width],series[d]) for d in days]
           for i,series in obs.items() if len(series)==2*width.days}
    before={i:sum(a for a,b in x) for i,x in pairs.items()}
    after={i:sum(b for a,b in x) for i,x in pairs.items()}
    growth={i:after[i]-before[i] for i in pairs}
    leaders=sorted(growth,key=lambda i:(-growth[i],i))[:k]
    reach=[]
    for name,counts_by_id in [('prior',before),('recent',after)]:
        if not counts_by_id:
            continue
        volume=sum(counts_by_id.values())
        covered=0
        threshold=None
        if volume>0:
            for n,x in enumerate(sorted(counts_by_id.values(),reverse=True),1):
                covered+=x
                if 2*covered>=volume:
                    threshold=n
                    break
        reach.append((name,volume,threshold))
    base,current=sum(before.values()),sum(after.values())
    share=[]
    if base and current:
        for i in growth:
            net=after[i]*base-before[i]*current
            if net>0:
                share.append((i,growth[i],net,base*current))
    titles={t:i for i,t in data['pages']}
    assert len(titles)==len(data['pages'])
    parsed={i for i,status in data['sources'] if status=='ok'}
    groups=defaultdict(set)
    inbound=defaultdict(set)
    for i,kind,label in data['tokens']:
        if kind=='category':
            groups[label].add(i)
        elif kind=='link' and label in titles and titles[label]!=i:
            inbound[titles[label]].add(i)
    fragile=[]
    peers=defaultdict(set)
    for cat,members in groups.items():
        for i in members.intersection(leaders):
            peers[i].update(members-{i})
        eligible=[i for i in members if i in growth]
        if len(eligible)>=p['min_members']:
            winner=min(eligible,key=lambda i:(-growth[i],i))
            net=sum(growth[i] for i in eligible)
            if net>0 and net-growth[winner]<=0:
                fragile.append((cat,len(eligible),net,winner,net-growth[winner]))
    sensitivity=[]
    for j,day in enumerate(days):
        scores={i:sum(b-a for t,(a,b) in enumerate(x) if t!=j) for i,x in pairs.items()}
        other=sorted(scores,key=lambda i:(-scores[i],i))[:k]
        if other:
            sensitivity.append((day,len(other),len(set(leaders)&set(other))))
    impact,peer_rows,source_rows,lag=[],[],[],[]
    for i in leaders:
        delta=growth[i]
        diff=[b-a for a,b in pairs[i]]
        peak=max(diff)
        impact.append((i,delta,days[diff.index(peak)],peak,delta-peak))
        comparable=[growth[o] for o in peers[i] if o in growth]
        details=(len(peers[i]),len(comparable),sum(x>0 for x in comparable))
        peer_rows.append((i,delta,*(details if i in parsed else (None,None,None))))
        amounts=[after[o] for o in inbound[i] if o in growth]
        source_rows.append((i,delta,len(inbound[i]),len(amounts),sum(amounts) if amounts else None))
        peak_day=max(days,key=lambda d:obs[i][d])
        edits=[(ts.date()-peak_day).days for o,ts in data['edits'] if o==i and peak_day<=ts.date()<stop]
        lag.append((i,delta,peak_day,min(edits,default=None)))
    return dict(half_reach=reach,share_gains=sorted(share,key=lambda x:(-x[2],x[0]))[:k],
        fragile_categories=sorted(fragile,key=lambda x:(-x[2],x[0]))[:k],
        leader_impact=impact,leader_sensitivity=sensitivity,leader_peers=peer_rows,
        leader_sources=source_rows,leader_edit_lag=lag)

def execute_query(db,sql,p):
    return db.execute(sql,{x:p[x] for x in set(re.findall(r'\$([a-z_]+)',sql))}).fetchall()

def build_stages(db,p):
    # Pair corresponding dates before aggregating. Each case has its own in-memory database scope.
    stmt="""CREATE TEMP TABLE stage_changes AS
        SELECT a.page_id,sum(a.visits) AS prior_visits,sum(b.visits) AS recent_visits,
               sum(b.visits-a.visits) AS delta
        FROM traffic a JOIN traffic b ON a.page_id=b.page_id
             AND b.day_utc-a.day_utc=$stop::DATE-$split::DATE
        WHERE a.day_utc>=$start::DATE AND a.day_utc<$split::DATE
        GROUP BY a.page_id HAVING count(*)=$split::DATE-$start::DATE"""
    execute_query(db,stmt,p)
    execute_query(db,"""CREATE TEMP TABLE stage_leaders AS
        SELECT * FROM stage_changes QUALIFY row_number() OVER (ORDER BY delta DESC,page_id)<=$k""",p)

def staged_sql(name,sql):
    # Replace just the two registered subplans. Downstream code is deliberately kept identical.
    boundary='SELECT *, recent_visits-prior_visits AS delta FROM paired\n)'
    prefix='WITH changes AS (SELECT * FROM stage_changes)'
    if name.startswith('leader_'):
        boundary='SELECT * FROM changes ORDER BY delta DESC,page_id LIMIT $k\n)'
        prefix+=', leaders AS (SELECT * FROM stage_leaders)'
    assert sql.count(boundary)==1
    return prefix+sql.split(boundary)[1]
