"""Bound to the frozen projections in five single-snapshot SQL statements."""
def bucket(refs,threshold):
    if refs is None:return 'unknown'
    if refs==0:return 'zero'
    return 'low' if refs<threshold else 'high'
def invalidations(pid,old,new,p,leaders,complete,edits):
    # State = (revision ID, byte length, explicit ref count). Missing evidence is not zero.
    a,b=old[2],new[2]
    uncertain=a is None or b is None
    def long_row(v):
        if v[2]==0 and v[1] is not None and v[1]>=p['min_bytes']:return v[:2]
        return None
    candidate=pid in complete and edits.get(pid,0)>=p['min_edits']
    return dict(
        growth_top=False,
        rank_then_check=pid in leaders and (uncertain or a!=b),
        check_then_rank=candidate and (uncertain or (a==0)!=(b==0)),
        ref_distribution=uncertain or bucket(a,p['threshold'])!=bucket(b,p['threshold']),
        long_uncited=uncertain or long_row(old)!=long_row(new))
