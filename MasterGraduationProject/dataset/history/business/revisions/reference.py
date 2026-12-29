"""Row-wise calculations for matched revision history. Inputs have one row per child revision."""
from collections import defaultdict
from datetime import datetime,timedelta
from typing import NamedTuple
import hashlib,json,re

class Event(NamedTuple):
    page:int
    rev:int
    ts:datetime
    parent:int
    status:str
    prev:int
    now:int
    old_refs:int
    new_refs:int

    def delta(self):
        return self.now-self.prev if self.status=='paired' else None

def sign(x):
    return None if x is None else (x>0)-(x<0)

def answers(raw,traffic,p):
    start,stop=[datetime.fromisoformat(p[key]) for key in ('start','stop')]
    k,m=p['k'],p['min_bytes']
    assert start<stop and k>0 and m>0
    visits={(page,d):v for page,d,v in traffic}
    assert len(visits)==len(traffic)
    pages=defaultdict(list)
    matrix=defaultdict(list)
    for row in raw:
        event=Event(*row)
        if start<=event.ts<stop:
            assert (event.status=='paired')==(None not in (event.prev,event.now))
            pages[event.page].append(event)
            change=event.new_refs-event.old_refs if None not in (event.new_refs,event.old_refs) else None
            matrix[sign(event.delta()),sign(change)].append(event.page)
    def order(pair):
        return tuple(2 if x is None else x for x in pair)
    directions=[(*key,len(matrix[key]),len(set(matrix[key]))) for key in sorted(matrix,key=order)]
    counts=defaultdict(lambda:[0,0,0])
    refs,reverse,gaps,bounds,activity=[],[],[],[],[]
    for page,items in sorted(pages.items()):
        index={e.rev:e for e in items}
        assert len(index)==len(items)
        known=[e for e in items if None not in (e.old_refs,e.new_refs)]
        refs.append((page,min((e.ts for e in known if e.old_refs==0<e.new_refs),default=None),
                     min((e.ts for e in known if e.new_refs==0<e.old_refs),default=None),len(items)-len(known)))
        up=down=offset=0
        linked=[]
        for e in items:
            a=index.get(e.parent)
            if a and a.ts<e.ts and a.status==e.status=='paired':
                x,y=a.delta(),e.delta()
                up+=int(x>0>y)
                down+=int(x<0<y)
                if x*y<0:
                    offset+=min(abs(x),abs(y))
                linked.append((-int((e.ts-a.ts).total_seconds()),a.ts,a.rev,e.rev))
            day=counts[e.ts.date()]
            day[0]+=1
            limit=e.ts+timedelta(days=1)
            if any(e.ts<b.ts<limit for b in items):
                day[1]+=1
            elif limit>stop:
                day[2]+=1
        if linked:
            reverse.append((page,len(linked),up,down,offset))
            seconds,_,first,last=min(linked)
            gaps.append((page,first,last,-seconds))
        complete=[e for e in items if e.status=='paired']
        enters=sum(e.prev<m<=e.now for e in complete)
        exits=sum(e.now<m<=e.prev for e in complete)
        if enters+exits:
            bounds.append((page,enters,exits))
        if len(complete)==len(items)>=2:
            net=sum(e.delta() for e in items)
            motion=sum(abs(e.delta()) for e in items)
            activity.append((page,len(items),motion,net,motion-abs(net)))
    top=sorted(activity,key=lambda x:(-x[2],x[0]))[:k]
    observed=[]
    for page,*_ in top:
        peak=min(pages[page],key=lambda e:(-abs(e.delta()),e.ts,e.rev))
        d=peak.ts.date()
        observed.append((page,peak.rev,d,peak.delta(),visits.get((page,d))))
    return dict(direction_matrix=directions,citation_transitions=refs,linked_reversals=reverse,
        longest_revision_gap=sorted(gaps,key=lambda x:(-x[3],x[0]))[:k],
        length_boundary=sorted(bounds,key=lambda x:(-x[1]-x[2],x[0])),byte_turnover=top,
        attention_on_change=observed,followup_day=[(d,*v) for d,v in sorted(counts.items())])

def audit(db,queries,p):
    raw=db.execute('from pairs').fetchall()
    daily=db.execute('select page_id,day_utc,visits from traffic').fetchall()
    expected=answers(raw,daily,p)
    assert set(queries)==set(expected)
    result={}
    for name,sql in queries.items():
        bound={key:p[key] for key in set(re.findall(r'\$([a-z_]+)',sql))}
        actual=db.execute(sql,bound).fetchall()
        assert actual==expected[name],(name,len(actual),len(expected[name]))
        encoded=json.dumps(actual,default=str,separators=(',',':')).encode()
        result[name]=dict(rows=len(actual),sha256=hashlib.sha256(encoded).hexdigest())
    assert [x[0] for x in expected['byte_turnover']]==[x[0] for x in expected['attention_on_change']]
    return dict(outputs=result,events=sum(x[2] for x in expected['direction_matrix']),
        followup=[sum(x[i] for x in expected['followup_day']) for i in (1,2,3)],
        missing_visits=sum(x[-1] is None for x in expected['attention_on_change']),
        reversals=sum(x[2]+x[3] for x in expected['linked_reversals']),
        linked=sum(x[1] for x in expected['linked_reversals']),
        raised=sum(x[1] is not None for x in expected['citation_transitions']),
        cleared=sum(x[2] is not None for x in expected['citation_transitions']),
        missing_refs=sum(x[3] for x in expected['citation_transitions']))
