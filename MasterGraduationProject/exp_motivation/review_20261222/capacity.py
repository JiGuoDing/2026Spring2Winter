"""Passively instrument fixed GDSF, including rejected transactions and physical removals."""
from .common import *
from sim.gdsf import GDSF
from unittest.mock import patch
from bisect import bisect_right
import hashlib
import numpy as np

def identity(uid):
    def norm(x):
        if isinstance(x,tuple): return [norm(y) for y in x]
        if isinstance(x,frozenset): return sorted(norm(y) for y in x)
        return x
    return hashlib.sha256(json.dumps(norm(uid),ensure_ascii=False).encode()).hexdigest()

def observe():
    dest=D/'capacity'
    dest.mkdir()
    original,remove,record=GDSF._admit,GDSF._remove_item_raw,GDSF.record_q_rep
    admissions,victims,lookups=[],[],defaultdict(list)
    active=[]
    def demand(c,item):
        for k in ('resp','act','plan','rag'):
            uid=getattr(item,k+'_uid')
            if uid is not None and (k=='resp' or item.resp_miss_at_arrival):
                lookups[uid].append((item.ts_s,item.req_id))
        return record(c,item)
    def removed(c,uid):
        obj=remove(c,uid)
        if active:
            x=active[0]
            assert uid[0]==x['pool'] and obj is not None
            victims.append((x['id'],uid,int(obj.suspended or obj.known_stale)))
        return obj
    def admit(c,it,now_s):
        assert c.fixed and not active
        k=it.obj_type
        free={p:v-c.pool_bytes[p] for p,v in c.fixed_pool_quotas.items()}
        total=sum(free.values())
        refresh=it.uid in c.items
        inc=0 if refresh else c.incremental_bytes(it.uid,k,it.size_bytes,it.rag_chunks)
        pressure=inc>free[k]
        r=dict(id=len(admissions),t=now_s,pool=k,key=identity(it.uid),increment=inc,
              local=free[k],total=total,**{'free_'+p:v for p,v in free.items()},
              deficit=max(0,inc-free[k]),pressure=int(pressure),cover=int(pressure and inc<=total))
        trial=c.eviction_steps_total
        n=len(victims)
        active.append(r)
        ok=original(c,it,now_s)
        active.pop()
        r['trials']=c.eviction_steps_total-trial
        r['victims']=len(victims)-n
        r['result']=('refresh' if refresh else 'oversize' if inc>c.fixed_pool_quotas[k] else
            'reject' if not ok else 'evict' if r['victims'] else 'insert')
        assert r['victims']==(r['trials'] if ok else 0)
        assert pressure==(r['result'] in ('reject','oversize','evict'))
        admissions.append(r)
        return ok
    with patch.object(GDSF,'_admit',admit),patch.object(GDSF,'_remove_item_raw',removed),patch.object(GDSF,'record_q_rep',demand):
        replay((dest,FIX))
    p=dest/stem(FIX)
    old.identical(p,REF)
    with gzip.open(p.with_suffix('.events.gz')) as f,gzip.open(REF.with_suffix('.events.gz')) as g:
        assert f.read()==g.read()
    assert np.array_equal(*(np.load(x.with_suffix('.space.npz'))['space'] for x in (p,REF)))
    m=read(REF.with_suffix('.json'))['simulator']['scheduler_mgmt']
    assert [len(admissions),len(victims),sum(x['trials'] for x in admissions),sum(x['result']=='reject' for x in admissions)]==[
        m[k] for k in ('trial_admissions','committed_eviction_steps','eviction_steps','trial_rollbacks')]
    later=[]
    for i,uid,bad in victims:
        x=admissions[i]
        t=x['t']
        seq=lookups[uid]
        j=bisect_right(seq,(t,chr(0x10ffff)))
        row=dict(id=i,pool=uid[0],key=identity(uid),suspended_or_stale=bad,
                 next_t=seq[j][0] if j<len(seq) else '',req=seq[j][1] if j<len(seq) else '')
        later.append(row)
        x['asked_again']=x.get('asked_again',0)+int(j<len(seq))
    table(dest/'admissions.csv',admissions)
    table(dest/'victims.csv',later)
    rows=[]
    for k in ('all','resp','plan','rag','act'):
        a=[x for x in admissions if 86400<=x['t']<172800 and (k=='all' or x['pool']==k)]
        b=[x for x in a if x['cover']]
        rows.append(dict(pool=k,total=len(a),new=sum(x['result']!='refresh' for x in a),
            pressure=sum(x['pressure'] for x in a),cover=len(b),
            **{op:sum(x['result']==op for x in a) for op in ('refresh','evict','reject','oversize')},
            **{'cover_'+op:sum(x['result']==op for x in b) for op in ('evict','reject','oversize')},
            victims=sum(x['victims'] for x in a),cover_victims=sum(x['victims'] for x in b),
            cover_requested=sum(x.get('asked_again',0) for x in b)))
    table(D/'capacity.csv',rows)
    print(rows[0])
if __name__=='__main__': observe()
