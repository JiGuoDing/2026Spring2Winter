"""Frozen, isolated experiment-two pilot. Do not change earlier batches."""
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
import gzip
from heapq import heappop,heappush
from pathlib import Path
import sys
from unittest.mock import patch

from sim.pilots.share_age import trial as old
from sim.pilots.share_age import audit as check
from sim.formal_costs import (TEST_STREAMS, ENV, DAILY, FULL, now, manifest, seal, stem,
                              read, write_json, write_rows, digest, write_zip)
HERE=Path(__file__).resolve().parent
C='combined'
H='shared'
G='risk_guard'
# Negative controls identify the effect of preserving ordinary rejection separately.
A='admission_only'
R='risk_only'
BASE=(old.LRU,FULL,H,C)
METHODS=(G,A,R)

def locked():
    stamp=old.guard()
    previous=old.HERE/'v1'
    review=old.HERE/'review'
    assert all(read(previous/'protocol.json')[k]==v for k,v in stamp.items())
    assert read(review/'audit.json')['audit']==digest(Path(check.__file__))
    for f in (previous,review):
        assert manifest(f)==(f/'SHA256SUMS').read_text(encoding='utf8')
    return dict(**stamp,trial=digest(Path(__file__)),prior=digest(previous/'SHA256SUMS'),
                audit=digest(review/'SHA256SUMS'))

def variant(method,log,policy,fields,records):
    Events,Pilot=old.variant(C,policy,fields,records)
    assert policy.budget==2 and policy.daily_counts==DAILY
    notices=Counter()
    class Queue(Events):
        def pop(self):
            v=super().pop()
            if v[-1][0]=='UPD':
                u=old.byte.OnlineViewGuard('update_events',v[-1][1],fields)
                notices[u['domain']]+=1
            return v

    class Guarded(Pilot):
        def _preview(self,it,need):
            # Peek at the unmodified GDSF heap. No reference changes or committed removals.
            heap=self.heaps['all']
            tmp=[]
            counts=self.counts.copy()
            lost=Counter()
            try:
                score=self._score(it,1)
                while need>0:
                    while heap and self.keys.get(heap[0][-1]) is not heap[0]:
                        heappop(heap)
                    if not heap or score<heap[0][0]:
                        return False,tmp,score
                    entry=heappop(heap)
                    tmp.append(entry)
                    v=self.items[entry[-1]]
                    need-=v.size_bytes
                    for c in v.rag_chunks:
                        lost[c]+=1
                        if lost[c]==self.chunk_ref_count[c] and c not in it.rag_chunks:
                            need-=self._chunk_size(c)
                return True,tmp,score
            finally:
                self.counts=counts
                for entry in tmp:
                    heappush(heap,entry)

        def _prepare(self,t,kind,need):
            it=self.incoming
            assert it.obj_type==kind
            ok,entries,score=self._preview(it,need)
            before=[]
            high=False
            for priority,_,gen,uid in entries:
                obj=self.items[uid]
                d=dict(gen=gen,pool=obj.obj_type,score=priority)
                if obj.obj_type=='resp':
                    e=obj.resp_entry
                    n=notices[e.domain]
                    stamp,cutoff=policy.window(e.domain,t,n)
                    exposure=(stamp-e.reuse_stamp)/172800.
                    state=('suspended' if obj.suspended or obj.known_stale else
                           'expired' if e.reuse_stamp<cutoff else
                           'risk' if exposure>=policy.budget/2 else 'low')
                    high |= state=='risk'
                    d.update(req=e.req_id,domain=e.domain,n=n,exposure=exposure,state=state)
                before.append(d)
            # Atomic transaction: never substitute away a risk-bearing ordinary victim.
            reason=('reject' if not ok and method in (G,A) else
                    'risk' if ok and high and method in (G,R) else 'combined')
            self.event=dict(t=t,kind=kind,need=need,score=score,ordinary_ok=ok,
                            ordinary=before,rule=reason,removed=[])
            if reason=='combined':
                super()._prepare(t,kind,need)

        def _remove_item_raw(self,uid):
            if getattr(self,'event',None) is not None:
                obj=self.items[uid]
                self.event['removed'].append([obj.generation,obj.obj_type,uid in self.temporary])
            return super()._remove_item_raw(uid)

        def _admit(self,it,now_s):
            self.incoming=it
            self.event=None
            result=super()._admit(it,now_s)
            if self.event is not None:
                action=self.event
                action['accepted']=bool(result)
                if action['rule']=='risk':
                    assert result and [x[0] for x in action['removed']]==[x['gen'] for x in action['ordinary']]
                if action['rule']=='reject':
                    assert not result and not action['removed']
                if method in (G,A):
                    assert bool(result)==action['ordinary_ok']
                log.append(action)
            self.event=None
            self.incoming=None
            return result
    return Queue,Guarded

def worker(args):
    out,job=args
    m=job[-1]
    log=[]
    with patch.object(old.fc,'PRIORITY',m),patch.object(old.engine,'variant',lambda *a:variant(m,log,*a)):
        row=old.fc.run((out,job))
    write_zip((out/stem(job)).with_suffix('.decisions.gz'),log)
    print(out.name,stem(job),row['unsafe_reuses'],round(row['mean_ms'],3),Counter(z['rule'] for z in log),flush=True)
    return row

def main(dest):
    lock=locked()
    dest.mkdir(exist_ok=False)
    jobs=[(s,e,'main',m) for m in METHODS for s in TEST_STREAMS for e in ENV]
    write_json(dest/'protocol.json',dict(lock=lock,start=now(),jobs=jobs,base=BASE,
        primary=G,exposure_min=1,exposure_max=2,seed=42,
        rule='Keep original GDSF rejection. If any ordinary victim is eligible with exposure >= B/2, commit the entire unaltered victim set. Otherwise retain previous combined priority.',
        diagnostics='admission_only restores GDSF rejection without risk veto. risk_only uses veto for ordinary accepted replacements but keeps combined admission on ordinary rejection. Not alternative selections.',
        limits=dict(unsafe=[872,865],vs_lru_reduction_pct=[7,6],p95='at most LRU',
                    mean='beat both LRU and original full on every stream',known_stale=0),
        confidence=dict(lengths=[500,50,1500],draws=10000,seed=42)))
    with ProcessPoolExecutor(2) as pool:
        for label,work in [('primary',jobs[:6]),('diagnostics',jobs[6:]),('repeat',jobs[:2])]:
            d=dest/label
            d.mkdir()
            rows=list(pool.map(worker,[(d,j) for j in work]))
            write_rows(d/'summary.csv',rows)
    for f in (dest/'repeat').glob('*.gz'):
        assert gzip.decompress(f.read_bytes())==gzip.decompress((dest/'primary'/f.name).read_bytes())
    assert locked()==lock
    write_json(dest/'done.json',dict(time=now(),repeats=2))
    seal(dest)
    print('SEALED',now(),flush=True)

if __name__=='__main__':
    assert __debug__ and sys.argv[1].isalnum()
    main(HERE/sys.argv[1])
