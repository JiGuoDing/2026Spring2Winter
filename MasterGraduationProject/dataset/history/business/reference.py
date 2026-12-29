"""Independent row-wise reduction of the same input facts. No SQL aggregations."""
from collections import Counter,defaultdict
from datetime import date,timedelta
def independent(data,params):
    start,split,stop=[date.fromisoformat(params[k]) for k in ('start','split','stop')]
    assert start<split<stop and stop-split==split-start
    k=params['k']
    assert k>0 and params['min_edits']>0
    pages={i:(title,rev,b) for i,title,rev,b,*_ in data['pages']}
    refs={i:count for i,rev,ts,h,count,state in data['sources']}
    assert len(refs)==len(data['sources'])
    days=[start+timedelta(days=j) for j in range((stop-start).days)]
    by_day=defaultdict(list)
    by_page=defaultdict(list)
    roots=[]
    for i,rev,ts,par in data['edits']:
        day=ts.date()
        if start<=day<stop:
            by_day[day].append(i)
            by_page[i].append(day)
            if par==0 and pages[i][0].startswith(params['prefix']):
                roots.append((i,rev,ts.isoformat(timespec='seconds')))
    bands=Counter()
    long_pages=[]
    for i,(_,rev,b) in pages.items():
        r=refs.get(i)
        bands['unknown' if r is None else 'zero' if r==0 else 'low' if r<params['threshold'] else 'high']+=1
        if b>=params['min_bytes'] and r==0:long_pages.append((i,rev,b))
    cats=defaultdict(set)
    links=defaultdict(set)
    for i,rev,kind,target,lo,hi in data['tokens']:
        assert pages[i][1]==rev and hi>lo>=0
        if kind=='category':cats[target].add(i)
        if kind=='link':links[i].add(target)
    common=[]
    for cat,ids in cats.items():
        if len(ids)<params['min_members']:continue
        for t,v in Counter(t for i in ids for t in links[i]).items():
            if v>=params['min_members']:common.append((cat,t,v))
    visits=defaultdict(dict)
    daily=defaultdict(list)
    for i,d,ready,v in data['traffic']:
        if start<=d<stop:
            assert d not in visits[i] and v>=0
            visits[i][d]=v
            daily[d].append((-v,i))
    streak=defaultdict(list)
    for d in days:
        for j,(_,i) in enumerate(sorted(daily[d])[:k],1):streak[i].append(j)
    growth=[]
    for i,record in visits.items():
        if any(d not in record for d in days):continue
        before=sum(record[d] for d in days if d<split)
        after=sum(record[d] for d in days if d>=split)
        growth.append((i,before,after,after-before))
    growth.sort(key=lambda x:(-x[3],x[0]))
    qualified=[]
    checked=[]
    for i,_,_,delta in growth:
        edits=sum(d>=split for d in by_page.get(i,[]))
        r=refs.get(i)
        if edits<params['min_edits']:state='below'
        elif r is None:state='unknown'
        elif r>0:state='cited'
        else:state='match';qualified.append((i,delta,edits))
        checked.append((i,delta,edits,r,state))
    return dict(
        prefix_roots=sorted(roots,key=lambda x:(x[2],x[0],x[1])),
        edit_days=[(str(d),len(set(by_day[d])),len(by_day[d])) for d in days],
        repeat_edits=sorted([(i,len(set(v)),len(v)) for i,v in by_page.items()
            if len(set(v))>=params['min_days']],key=lambda x:(-x[1],-x[2],x[0])),
        ref_distribution=sorted(bands.items()),
        long_uncited=sorted(long_pages,key=lambda x:(-x[2],x[0]))[:k],
        growth_top=growth[:k],
        repeat_leaders=sorted([(i,len(v),min(v)) for i,v in streak.items() if len(v)>=params['min_days']],
            key=lambda x:(-x[1],x[2],x[0])),
        category_counts=sorted([(cat,len(v)) for cat,v in cats.items()],key=lambda x:(-x[1],x[0]))[:k],
        shared_links=sorted(common,key=lambda x:(-x[2],x[0],x[1]))[:k],
        rank_then_check=checked[:k],check_then_rank=qualified[:k]
    )
