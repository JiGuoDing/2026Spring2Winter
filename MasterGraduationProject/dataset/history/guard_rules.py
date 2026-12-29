"""Identity decisions using only pre-opening rosters, log actions and revisions. No traffic."""
from collections import namedtuple,defaultdict
from datetime import datetime,timedelta
Revision=namedtuple('Revision','ts rev parent ns title size digest')
Move=namedtuple('Move','log_id ts src dst rev')
def linked(seq,root):
    children={}
    ids=set()
    for z in seq:
        if not z.rev or z.rev<=0 or z.rev==root or z.rev in ids or z.parent is None or z.parent in children:return None
        children[z.parent]=z
        ids.add(z.rev)
    result=[]
    while root in children:
        item=children.pop(root)
        if result and result[-1].ts>item.ts:return None
        root=item.rev
        result.append(item)
    return None if children else result
def after_anchor(seq,anchor,size):
    by_id={z.rev:z for z in seq}
    if len(by_id)!=len(seq):return None
    a=by_id.get(anchor)
    if a:
        if a.ts>=datetime(2025,1,25) or a.size not in (None,size):return None
        seen=set()
        z=a
        while z:
            if z.rev in seen or z.ts>a.ts:return None
            seen.add(z.rev)
            z=by_id.get(z.parent)
        seq=[z for z in seq if z.rev not in seen]
    chain=linked(seq,anchor)
    if chain is None or (a and chain and chain[0].ts<a.ts):return None
    return (chain[-1] if chain else a)
def trace_moves(moves,seq):
    if not moves:return None
    by_id={z.rev:z for z in seq}
    log=sorted(moves,key=lambda m:(m.ts,m.log_id))
    if len({m.ts for m in log})!=len(log) or len({m.rev for m in log})!=len(log):return None
    current=log[0].src
    for m in log:
        if not m.src or not m.dst or m.src!=current or m.rev not in by_id:return None
        if abs((m.ts-by_id[m.rev].ts).total_seconds())>1:return None
        current=m.dst
    return log
def tests():
    t=datetime(2025,1,23)
    a=Revision(t,10,1,0,'A',10,'hash')
    b=a._replace(rev=8,parent=10)
    assert linked([b,a],1)==[a,b]
    assert linked([a,b._replace(parent=1)],1) is None
    assert linked([a,b,b],1) is None
    assert linked([a,b._replace(ts=t-timedelta(seconds=1))],1) is None
    assert linked([b],1) is None
    assert after_anchor([b,a],10,10)==b
    assert after_anchor([a],10,9) is None
    assert after_anchor([a._replace(size=None),b],10,10)==b
    assert after_anchor([a._replace(parent=8),b],10,10) is None
    m=Move(1,t,'A','B',10)
    assert trace_moves([m],[a])==[m]
    assert trace_moves([m._replace(ts=t+timedelta(seconds=2))],[a]) is None
    assert trace_moves([m,m._replace(rev=8)],[a,b]) is None
    assert trace_moves([m._replace(rev=5)],[a]) is None
if __name__=='__main__' and __file__!='<stdin>':
    tests()
    print('13 checks passed')
