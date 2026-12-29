"""Recompute link, category and mixed answers from row iterators, without SQL aggregates."""
from collections import Counter, defaultdict
from datetime import date

def relation_answers(data, p):
    titles={name:i for i,name in data['pages']}
    assert len(titles)==len(data['pages'])
    parsed={i for i,state in data['sources'] if state=='ok'}
    links=defaultdict(set)
    categories=defaultdict(set)
    members=defaultdict(set)
    for i,kind,target in data['tokens']:
        if kind=='link':
            links[i].add(target)
        elif kind=='category':
            categories[i].add(target)
            members[target].add(i)
    targets=defaultdict(set)
    internal=defaultdict(set)
    buckets=defaultdict(list)
    for i,names in links.items():
        for name in names:
            targets[name].add(i)
            j=titles.get(name)
            if j is None:
                tag='outside_or_unmatched'
            elif j==i:
                tag='self'
            else:
                tag='local_checked' if j in data['checked'] else 'local_unchecked'
                internal[i].add(j)
            buckets[tag].append((i,name))
    reach=sorted((tag,len(pairs),len({i for i,_ in pairs}),len({name for _,name in pairs}))
                 for tag,pairs in buckets.items())
    mutual=[]
    via=Counter()
    for i,destinations in internal.items():
        for j in destinations:
            if i<j and i in internal.get(j,()):
                mutual.append((i,j))
            for z in internal.get(j,()):
                if z!=i and z not in destinations:
                    via[i,z]+=1
    two=sorted(((i,j,n) for (i,j),n in via.items()),key=lambda x:(-x[2],x[0],x[1]))
    start,mid,stop=(date.fromisoformat(p[key]) for key in ('start','split','stop'))
    daily=defaultdict(dict)
    for i,d,v in data['traffic']:
        if start<=d<stop:
            assert d not in daily[i] and v>=0
            daily[i][d]=v
    total={i:sum(x.values()) for i,x in daily.items() if len(x)==(stop-start).days}
    changes=Counter(i for i,t in data['edits'] if start<=t.date()<stop)
    k,minimum=p['k'],p['min_members']
    assert k>0 and minimum>0
    crowd=[]
    for name,ids in targets.items():
        if len(ids)>=minimum:
            crowd.append((name,len(ids),len({s for i in ids for s in categories[i]})))
    alone,visits,activity=[],[],[]
    for cat,ids in members.items():
        if len(ids)>=minimum:
            alone.append((cat,len(ids),sum(len(categories[i])==1 for i in ids)))
        vals=[total[i] for i in ids if i in total]
        if len(vals)>=minimum:
            visits.append((cat,len(ids),len(vals),sum(vals)))
        freqs=[changes[i] for i in ids if changes[i]]
        if len(freqs)>=minimum:
            activity.append((cat,len(ids),len(freqs),sum(freqs),max(freqs)))
    growth={i:sum(v if d>=mid else -v for d,v in daily[i].items()) for i in total}
    leaders=sorted(growth,key=lambda i:(-growth[i],i))[:k]
    evidence=[(i,growth[i],len(links[i]) if i in parsed else None,
               len(internal[i]) if i in parsed else None) for i in leaders]
    return dict(edge_reach=reach,reciprocal_links=sorted(mutual),two_hop_gap=two[:k],
        category_exclusive=sorted(alone,key=lambda x:(-x[2],-x[1],x[0]))[:k],
        topic_visits=sorted(visits,key=lambda x:(-x[3],x[0]))[:k],
        topic_edit_concentration=sorted(activity,key=lambda x:(-x[3],x[0]))[:k],
        shared_targets=sorted(crowd,key=lambda x:(-x[2],-x[1],x[0]))[:k],
        leader_link_evidence=evidence)
