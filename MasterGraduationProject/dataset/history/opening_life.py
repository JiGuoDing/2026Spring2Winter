"""Attribute the state just before 2025-02-01. No post-cutoff inputs, no sample selection."""
from itertools import groupby
from collections import Counter
from datetime import datetime
START=datetime(2025,1,22)
END=datetime(2025,2,1)
OVERLAP_END=datetime(2025,1,25)
def fold(rows):
    # ts, entity, action, ns, title, rev, parent, nbytes, created
    cells=[]
    for t,g in groupby(rows,lambda x:x[0]):
        assert START<=t<END
        r=list(g)
        names={(x[3],x[4]) for x in r}
        ns,title=next(iter(names)) if len(names)==1 else (None,None)
        acts=Counter(x[2] for x in r if x[1]=='page')
        revs=[x for x in r if x[1]=='revision']
        rev,parent,size=revs[0][5:8] if len(revs)==1 else (None,None,None)
        born=bool(acts['create'] or acts['create-page'])
        if any(x[8] and x[8]>t for x in r):kind='bad_creation_time'
        elif ns is None or not title:kind='name_conflict'
        elif len(revs)>1 or any(n>1 for n in acts.values()):kind='tied'
        elif acts['merge']:kind='merge'
        elif acts['restore']:kind='restore'
        elif acts['delete']:kind='delete' if len(r)==1 else 'tied'
        elif revs and (not rev or rev<1 or size is None or size<0):kind='bad_revision'
        elif set(acts)-{'move','create','create-page'}:kind='unknown_event'
        elif born:
            if acts['move']:kind='tied'
            elif not revs or parent!=0:kind='unproven_birth'
            else:kind='birth'
        elif acts['move']:kind='move_edit' if revs else 'move'
        else:kind='edit'
        cells.append((t,kind,ns,title,rev,parent,size))
    return cells

def resolve(anchor,rows):
    # anchor: ns, title (NULL outside main), rev, nbytes, is_redirect, is_wikitext
    cells=fold(rows)
    paths=set(x[1] for x in cells)
    events='|'.join(sorted(paths))
    root='roster' if anchor else 'absent'
    cut=-1
    state=anchor
    generation=0 if not anchor else 1
    def result(status,reason,st=None):
        return (status,reason,root,events,cut+1,generation)+((st[0],st[1],st[2],st[3],st[4],st[5]) if st else (None,)*6)
    if anchor:
        matches=[i for i,(t,kind,ns,title,rev,parent,size) in enumerate(cells)
                 if rev and rev==anchor[2]]
        if len(matches)>1:return result('review','duplicate_anchor')
        if matches:
            cut=matches[0]
            t,kind,ns,title,rev,parent,size=cells[cut]
            if t>=OVERLAP_END:return result('review','late_anchor')
            if size!=anchor[3]:return result('review','anchor_size')
            if kind not in ('edit','birth','move_edit'):return result('review','anchor_'+kind)
            if ns!=anchor[0] or (ns==0 and title!=anchor[1]):
                return result('review','anchor_name')
            root='in_chain'
        elif not anchor[2] or anchor[2]<1:return result('review','invalid_anchor')
    else:
        # A missing row can corroborate a deletion during the export interval.
        deaths=[i for i,(t,k,*_) in enumerate(cells) if t<OVERLAP_END and k=='delete']
        if deaths:
            cut=deaths[-1];root='absent_after_delete'
    for t,kind,ns,title,rev,parent,size in cells[cut+1:]:
        if kind=='delete':
            if state is None:return result('review','delete_without_anchor')
            if state[0]!=ns or (ns==0 and state[1]!=title):return result('review','delete_name')
            state=None
            continue
        if kind=='birth':
            if state is not None:return result('review','birth_on_live')
            if root=='absent' and t<datetime(2025,1,23):return result('review','birth_before_export')
            generation+=1
            state=(ns,title,rev,size,None,None)
            continue
        if kind not in ('edit','move','move_edit'):return result('review',kind)
        if state is None:return result('review','no_anchor')
        same=state[0]==ns and (ns!=0 or state[1]==title)
        if kind=='edit' and not same:return result('review','unlogged_rename')
        if kind=='move':
            if same and ns==0:return result('review','ambiguous_move')
            state=(ns,title,*state[2:])
            continue
        if parent!=state[2]:return result('review','parent_gap')
        state=(ns,title,rev,size,None,None)
    if state is None:return result('deleted','last_delete')
    if state[0]!=0:return result('outside','other_namespace',state)
    return result('live','matched',state)

def examples():
    def e(a,rev=None,p=None,sec=1,title='A',day=27,ns=0):
        return (datetime(2025,1,day,0,0,sec),'revision' if rev else 'page',a,ns,title,rev,p,10,None)
    anchor=(0,'A',10,10,False,True)
    def status(rows,base=anchor):return resolve(base,rows)[:2]
    assert status([e('create',11,10)])==('live','matched')
    assert status([e('create',11,9)])[1]=='parent_gap'
    assert status([e('move',title='B'),e('create',11,10,title='B')])[0]=='live'
    assert resolve(anchor,[e('move',title='B')])[7:9]==('B',10)
    assert status([e('create',11,10,title='B')])[1]=='unlogged_rename'
    assert status([e('delete')])[0]=='deleted'
    assert status([e('delete'),e('restore',sec=2)])[1]=='restore'
    assert status([e('delete'),e('create',11,10)])[1]=='tied'
    assert status([e('merge')])[1]=='merge'
    assert status([e('create'),e('create-page'),e('create',11,0)],None)[0]=='live'
    assert status([e('create',10,9,day=23),e('create',11,10)])[0]=='live'
    assert status([e('create',10,9)])[1]=='late_anchor'
    assert status([e('create',11,10),e('create',12,11)])[1]=='tied'
    assert status([e('create',11,10)],None)[1]=='no_anchor'
    assert status([e('move',ns=1)])[0]=='outside'
    assert status([e('create-page')],None)[1]=='unproven_birth'
    try:resolve(anchor,[(END,)+e('create',11,10)[1:]])
    except AssertionError:pass
    else:raise AssertionError('future event accepted')
    print('17 lifecycle cases passed',flush=True)
if __name__=='__main__':examples()
