"""Prepare new terminal-version claims only. Membership and title uniqueness require a separate check."""
from datetime import datetime
from collections import namedtuple
Edit=namedtuple('Edit','ts entity action ns title rev parent size digest created',defaults=[None]*10)
Anchor=namedtuple('Anchor','ns title rev size redirect wiki')
JAN=datetime(2025,1,22)
LATE=datetime(2025,1,25)
END=datetime(2025,2,1)
def parent_order(edits,root):
    # Do not break timestamp ties with revision numbers, row order, or page IDs.
    if not edits:return [],'no_revision'
    parents={};ids=set()
    for e in edits:
        if not e.rev or e.rev<=0 or e.parent is None or e.parent<0:return [],'missing_key'
        if e.rev in ids:return [],'duplicate_revision'
        if e.parent in parents:return [],'fork'
        parents[e.parent]=e
        ids.add(e.rev)
    order=[]
    while root in parents:
        e=parents.pop(root)
        if order and e.ts<order[-1].ts:return [],'time_reversal'
        order.append(e)
        root=e.rev
    if parents or len(order)!=len(edits):return [],'broken_chain'
    return order,'ok'
def resolve(dec,jan,events):
    # Events are the complete guard period for ONE disputed page ID.
    assert events and all(JAN<=x.ts<END for x in events)
    revisions=[x for x in events if x.entity=='revision']
    ops=[x for x in events if x.entity=='page']
    if any(x.entity not in ('page','revision') for x in events):return 'unknown_action',None,0
    if any(x.action not in ('create','create-page') for x in ops):return 'complex_action',None,0
    if not all(x.ns==0 and x.title for x in events) or len({x.title for x in events})!=1:
        return 'name_or_space',None,0
    if jan and (jan.ns!=0 or jan.title!=events[0].title or jan.rev<=0):return 'january_mismatch',None,0
    if jan and dec and dec.rev==jan.rev and dec.size!=jan.size:return 'size_conflict',None,0
    if jan and not ops:
        # Require the roster revision to be in order if it occurs in the overlap.
        hits=[e for e in revisions if e.rev==jan.rev]
        if len(hits)>1:return 'duplicate_anchor',None,0
        if hits:
            h=hits[0]
            if h.size!=jan.size or h.ts>=LATE:return 'anchor_conflict',None,0
            # Only skip a prefix justified by the same anchor version.
            prefix=[e for e in revisions if e.ts<h.ts]
            same=[e for e in revisions if e.ts==h.ts]
            if len(same)>1:
                prev={e.rev:e for e in same}
                if len(prev)!=len(same):return 'duplicate_anchor_second',None,0
                e=h
                while e.parent in prev:
                    if e.parent==h.rev or e.parent in {x.rev for x in prefix}:return 'cycle',None,0
                    e=prev[e.parent];prefix.append(e)
            revisions=[e for e in revisions if e!=h and e not in prefix]
            if not revisions:return 'anchor_only',None,0
        if any(e.created and e.created>e.ts for e in revisions):return 'clock_conflict',None,0
        if any(e.rev==jan.rev for e in revisions):return 'cycle',None,0
        if dec and (dec.ns!=0 or dec.title!=jan.title):return 'earlier_transition',None,0
        chain,why=parent_order(revisions,jan.rev)
        route='anchor_chain'
    else:
        if dec or not ops or len({e.action for e in ops})!=len(ops):return 'birth_anchor',None,0
        root=[e for e in revisions if e.parent==0]
        if len(root)!=1:return 'no_unique_root',None,0
        root=root[0]
        if not jan and root.ts<LATE:return 'overlap_birth',None,0
        if len({o.ts for o in ops})!=1:return 'multiple_birth_times',None,0
        born=ops[0].ts
        if not 0<=(born-root.ts).total_seconds()<=5:return 'birth_skew',None,0
        if any(x.created!=born for x in events) or any(x.ts<born and x!=root for x in revisions):
            return 'unconfirmed_birth',None,0
        if jan and (root.rev!=jan.rev or root.size!=jan.size or born>=LATE):return 'birth_roster',None,0
        chain,why=parent_order(revisions,0)
        route='paired_birth'
    if why!='ok':return why,None,0
    tail=chain[-1]
    if tail.size is None or tail.size<=0 or not tail.digest:return 'last_content_missing',None,len(chain)
    missing=sum(e.size is None or not e.digest for e in chain[:-1])
    if missing:route='interior_hidden'
    return route,tail,len(chain)
def examples():
    from datetime import timedelta
    t=LATE
    j=Anchor(0,'A',5,8,False,True)
    a=Edit(t,'revision','create',0,'A',9,5,10,'x')
    b=a._replace(rev=7,parent=9)
    assert resolve(j,j,[b,a])[1]==b
    assert resolve(j,j,[a,b._replace(parent=5)])[0]=='fork'
    assert resolve(j,j,[b])[0]=='broken_chain'
    assert resolve(j,j,[a,b._replace(digest=None)])[0]=='last_content_missing'
    assert resolve(j,j,[a._replace(size=None,digest=None),b])[0]=='interior_hidden'
    assert resolve(j,j,[a._replace(ts=t+timedelta(seconds=1)),b])[0]=='time_reversal'
    assert resolve(j,j,[a,b._replace(title='B')])[1] is None
    assert resolve(j,j,[a,b._replace(entity='page',action='restore')])[1] is None
    t1=t+timedelta(seconds=1)
    root=a._replace(created=t1,parent=0)
    page=Edit(t1,'page','create',0,'A',created=t1)
    assert resolve(None,None,[page,root])[1]==root
    assert resolve(None,None,[page,root._replace(created=t)])[1] is None
    assert resolve(j,None,[page,root])[1] is None
    assert resolve(None,None,[page,root._replace(ts=t-timedelta(seconds=5))])[1] is None
    assert resolve(None,None,[page])[1] is None
    assert resolve(None,None,[page,root,root])[1] is None
    assert resolve(j,j,[a._replace(created=t1)])[1] is None
    print('15 chain checks passed',file=__import__('sys').stderr)
if __name__=='__main__' and __file__!='<stdin>':examples()
