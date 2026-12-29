"""Row-based calculations with no SQL reducers. Date intervals are half open."""
from collections import Counter,defaultdict
from itertools import combinations
from datetime import date,timedelta
def reduce_facts(data,p):
    lo,mid,end=[date.fromisoformat(p[k]) for k in ('start','split','stop')]
    k=p['k']
    assert mid-lo==end-mid and lo<mid and k>0
    days=[lo+timedelta(days=i) for i in range((end-lo).days)]
    def nullable_sum(xs):
        present=[a for a in xs if a is not None]
        return sum(present) if present else None
    page_edits=defaultdict(list)
    steps=defaultdict(list)
    sizes={rev:(i,t,b) for i,rev,t,_,b in data['edit_size'] if lo<=t.date()<end}
    for i,rev,t,parent,b in data['edit_size']:
        if lo<=t.date()<end:
            page_edits[i].append(t)
            v=sizes.get(parent)
            steps[i].append(b-v[2] if v and v[0]==i and v[1]<=t and v[2] is not None and b is not None else None)
    changes=[]
    for i,diffs in sorted(steps.items()):
        known=[x for x in diffs if x is not None]
        changes.append((i,len(known),len(diffs)-len(known),nullable_sum(max(x,0) for x in known),nullable_sum(known)))
    refs={row[0]:row[4] for row in data['sources']}
    sizes_by_group=defaultdict(list)
    for i,_,_,b,*_ in data['pages']:
        sizes_by_group['short' if b<p['min_bytes'] else 'long'].append((refs.get(i),b))
    groups=[]
    for label,items in sorted(sizes_by_group.items()):
        known=[(r,b) for r,b in items if r is not None]
        groups.append((label,len(items),len(known),nullable_sum(r for r,b in known),nullable_sum(b for r,b in known)))
    cats=defaultdict(set)
    bypage=defaultdict(set)
    edges=[]
    for i,rev,kind,target,*_ in data['tokens']:
        if kind=='category':
            cats[target].add(i)
            bypage[i].add(target)
        if kind=='link' and target.startswith(p['prefix']):edges.append((i,target))
    pairs=Counter()
    for labels in bypage.values():pairs.update(combinations(sorted(labels),2))
    coverage=[]
    for label,ids in cats.items():
        if len(ids)>=p['min_members']:
            coverage.append((label,len(ids),sum(refs[i]==0 for i in ids),sum(refs[i] is None for i in ids)))
    series=defaultdict(dict)
    counts=defaultdict(list)
    active=defaultdict(list)
    for i,d,v,u,other,alias,unstable,state in data['cells']:
        if not lo<=d<end:continue
        assert d not in series[i]
        series[i][d]=v
        counts[d,state].append((v,u))
        if any(ts.date()==d for ts in page_edits.get(i,[])):active[state].append(i)
    peaks=[];gaps=[];leaders=[]
    for i,obs in series.items():
        assert set(obs)==set(days)
        run=0
        for j,d in enumerate(days):
            if obs[d] is None:run+=1
            if obs[d] is not None or j==len(days)-1:
                if run>=p['min_days']:
                    first=j-run+int(obs[d] is None)
                    gaps.append((i,str(days[first]),run))
                run=0
        if None in obs.values():continue
        hi=max(obs.values())
        peaks.append((i,str(next(d for d in days if obs[d]==hi)),hi,len(days)))
        delta=sum(obs[d] if d>=mid else -obs[d] for d in days)
        times=page_edits.get(i,[])
        early=sum(t.date()<mid for t in times)
        leaders.append((i,delta,early,len(times)-early))
    return dict(
        first_seen=sorted([(i,min(ts).isoformat(timespec='seconds'),len(ts)) for i,ts in page_edits.items()],key=lambda x:(x[1],x[0]))[:k],
        byte_changes=changes,ref_per_size=groups,
        category_uncited=sorted(coverage,key=lambda x:(-x[2],-x[1],x[0]))[:k],
        singleton_categories=sorted((label,min(ids)) for label,ids in cats.items() if len(ids)==1)[:k],
        category_overlap=sorted([(a,b,t) for (a,b),t in pairs.items() if t>=p['min_members']],key=lambda x:(-x[2],x[0],x[1]))[:k],
        link_prefix=[(len(edges),len({i for i,t in edges}),len({t for i,t in edges}),len(set(edges)))],
        unmatched_runs=sorted(gaps,key=lambda x:(-x[2],x[0],x[1]))[:k],
        peak_day=sorted(peaks,key=lambda x:(-x[2],x[0]))[:k],
        daily_coverage=[(str(d),s,len(v),nullable_sum(x for x,u in v),nullable_sum(u for x,u in v)) for (d,s),v in sorted(counts.items())],
        leader_edits=sorted(leaders,key=lambda x:(-x[1],x[0]))[:k],
        edited_missing=sorted((s,len(ids),len(set(ids))) for s,ids in active.items()))
