"""Independent ordered-row calculations on daily page observations and edit instants."""
from collections import Counter, defaultdict
from datetime import date, timedelta

def rolling_reference(p, page_ids, traffic_rows, edit_rows, refs):
    start, split, stop = [date.fromisoformat(p[key]) for key in ('start','split','stop')]
    assert split-start == stop-split and start < split and p['k'] > 0
    width = (stop-split).days
    day = timedelta(days=1)
    k = p['k']
    series = defaultdict(dict)
    stamps = defaultdict(list)
    for i,d,v in traffic_rows:
        if start <= d < stop:
            assert d not in series[i] and v >= 0
            series[i][d] = v
    for i,t in edit_rows:
        if start <= t.date() < stop:
            stamps[i].append(t)
    flow, bands, totals = Counter(), Counter(), Counter()
    before, after, rises, streaks, peaks = [], [], [], [], []
    for i in page_ids:
        data = series.get(i, {})
        a = sum(d < split for d in data)
        flow[a,len(data)-a] += 1
        if len(data) >= 2:
            best, length, prev = 1, 0, None
            for d in sorted(data):
                if prev and d == prev+day and data[d] > data[prev]:
                    length += 1
                else:
                    first, length = d, 1
                if length > best:
                    best, since = length, first
                prev = d
            if best > 1:
                streaks.append((i,since.isoformat(),best))
        if len(data) != width*2:
            continue
        values = [data[start+j*day] for j in range(width*2)]
        before.append((-sum(values[:width]),i))
        after.append((-sum(values[width:]),i))
        diff = [y-x for x,y in zip(values[:width],values[width:])]
        if min(diff)>0:
            rises.append((i,min(diff),sum(diff)))
        maximum = max(values)
        peak = {d for d,v in data.items() if v==maximum}
        peaks.append((i,len(peak),len(peak & {t.date() for t in stamps.get(i,[])})))
        count = refs.get(i)
        label = ('unknown' if count is None else 'zero' if not count
                 else 'low' if count<p['threshold'] else 'high')
        bands[label] += 1
        totals[label] += sum(values)
    rank = lambda pairs: {i:j for j,(_,i) in enumerate(sorted(pairs),1)}
    b, a = rank(before), rank(after)
    moved = sorted((i,b[i],a[i]) for i in b if (a[i]<=k)!=(b[i]<=k))
    clusters, neighbors = [], []
    for i,times in stamps.items():
        ordered = sorted(times)
        d = ordered[0].date()
        v = series.get(i,{})
        left,right = v.get(d-day),v.get(d+day)
        neighbors.append((i,d.isoformat(),left,right,None if left is None or right is None else right-left))
        j = 0
        for z in range(1,len(ordered)+1):
            if z<len(ordered) and (ordered[z]-ordered[z-1]).total_seconds()<=3600:
                continue
            if z-j>=2:
                clusters.append((i,str(ordered[j]),str(ordered[z-1]),z-j))
            j = z
    return dict(rank_turnover=moved,
        paired_rises=sorted(rises,key=lambda x:(-x[1],-x[2],x[0]))[:k],
        coverage_flow=sorted((l,r,n) for (l,r),n in flow.items()),
        growth_streak=sorted(streaks,key=lambda x:(-x[2],x[0]))[:k],
        edit_clusters=sorted(clusters,key=lambda x:(-x[3],x[0],x[1]))[:k],
        edit_neighbors=sorted(neighbors), peak_overlap=sorted(peaks),
        attention_by_refs=sorted((g,bands[g],totals[g]) for g in bands))
