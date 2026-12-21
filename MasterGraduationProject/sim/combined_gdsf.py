"""Experiment two: avoided-work GDSF with shared RAG bytes and selective expiry."""
from collections import Counter, defaultdict
from contextlib import contextmanager
from heapq import heappop, heappush
import math
from unittest.mock import patch
from . import formal_costs as fc, gdsf, unified_byte_scheduler as byte
from .tool_costs import engine

COMBINED = "unified_gdsf_combined"
FIXED = "fixed_gdsf_combined"
SHARED = "unified_gdsf_shared"
SELECTIVE = "unified_gdsf_selective"
NEW = (COMBINED,FIXED,SHARED,SELECTIVE)

@contextmanager
def bind(method):
    """Scope the policy registry and the measured engine's extension hook to one worker."""
    if method not in NEW:
        yield
        return
    def factory(*args):
        return variant(method,*args)
    with (patch.object(byte,"VALID_EXP2_POLICIES",byte.VALID_EXP2_POLICIES|set(NEW)),
          patch.object(byte,"GDSF_POLICIES",(*byte.GDSF_POLICIES,*NEW)),
          patch.object(fc,"PRIORITY",method), patch.object(fc,"FULL",method),
          patch.object(engine,"variant",factory)):
        yield

def effective_bytes(item,refs,chunk_size,resident):
    # Evaluate the item in a state that includes its own references exactly once.
    extra=0 if resident else 1
    return item.size_bytes+math.fsum(chunk_size(c)/(refs.get(c,0)+extra) for c in item.rag_chunks)

def variant(name,policy,event_fields,records):
    share=name in (SHARED,COMBINED,FIXED)
    selective=name in (SELECTIVE,COMBINED)
    assert name in NEW
    notices=Counter()
    class Events(byte.DeterministicEventQueue):
        def pop(self):
            v=super().pop()
            payload=v[-1]
            if payload[0]=='UPD':
                u=byte.OnlineViewGuard('update_events',payload[1],event_fields)
                notices[u['domain']]+=1
            return v

    class CombinedGDSF(gdsf.GDSF):
        def __init__(self,**kw):
            assert kw['policy']==name
            # Reuse the original pool topology, aging clocks and avoided-cost estimator.
            kw['policy']='fixed_gdsf_avoided' if name==FIXED else 'unified_gdsf_avoided'
            super().__init__(**kw)
            self.policy=name
            assert self.mode=='avoided' and self.fixed==(name==FIXED)
            self.domains=defaultdict(list)
            self.expired=[]
            self.temporary={}

        def _score(self,it,freq):
            if not share or it.obj_type!='rag':
                return super()._score(it,freq)
            resident=it.uid in self.items
            sz=effective_bytes(it,self.chunk_ref_count,self._chunk_size,resident)
            self.counts['shared_rescore' if resident else 'shared_new']+=1
            return self.clocks[self._pool(it)]+freq*self._gain(it)/max(1,sz)

        def _prepare(self,now_s,kind,need):
            # A notification or time can expire a response, never renew it.
            for d,q in self.domains.items():
                cutoff=policy.window(d,now_s,notices[d])[1]
                while q and q[0][0]<cutoff:
                    stamp,seq,uid=heappop(q)
                    obj=self.items.get(uid)
                    if obj and obj.resp_entry.store_seq==seq and not (obj.suspended or obj.known_stale):
                        assert obj.resp_entry.reuse_stamp==stamp
                        heappush(self.expired,(obj.last_access_step,obj.generation,seq,uid))
            while need>0 and self.expired:
                queued=heappop(self.expired)
                _,gen,seq,uid=queued
                obj=self.items.get(uid)
                if not obj or obj.generation!=gen or obj.resp_entry.store_seq!=seq or obj.suspended or obj.known_stale:
                    continue
                entry=obj.resp_entry
                assert entry.reuse_stamp<policy.window(entry.domain,now_s,notices[entry.domain])[1]
                assert self.keys[uid][0]>=self.clocks['all']
                self.temporary[uid]=(self.keys[uid][0],queued,now_s,kind)
                # Suspended items (-1) first. No clock advance on these removals.
                self._push(obj,-.5)
                need-=obj.size_bytes
                self.counts['temporary_promotions']+=1

        def _remove_item_raw(self,uid):
            if uid in self.temporary:
                _,_,t,k=self.temporary.pop(uid)
                obj=self.items[uid]
                e=obj.resp_entry
                assert k in ('rag','act','plan') and self.keys[uid][0]==-.5
                assert not (obj.known_stale or obj.suspended)
                assert e.reuse_stamp<policy.window(e.domain,t,notices[e.domain])[1]
                records.append((t,e.req_id,e.domain,notices[e.domain],obj.size_bytes,k))
                self.counts['age_to_'+k]+=1
            return super()._remove_item_raw(uid)

        def _admit(self,it,now_s):
            if not selective:
                return super()._admit(it,now_s)
            assert not self.temporary
            try:
                if it.obj_type in ('rag','act','plan') and it.uid not in self.items:
                    need=self.total_bytes+self.incremental_bytes(it.uid,it.obj_type,it.size_bytes,it.rag_chunks)-self.budget_bytes
                    if need>0:
                        self._prepare(now_s,it.obj_type,need)
                result=super()._admit(it,now_s)
            finally:
                # Restore even on rollback or if suspended removals covered the deficit.
                for uid,(score,queued,_,_) in self.temporary.items():
                    assert score>=self.clocks['all'] and self.keys[uid][0]==-.5
                    self._push(self.items[uid],score)
                    heappush(self.expired,queued)
                    self.counts['restored']+=1
                self.temporary.clear()
            if result and it.obj_type=='resp':
                e=it.resp_entry
                heappush(self.domains[e.domain],(e.reuse_stamp,e.store_seq,it.uid))
            return result

        def audit(self):
            assert not self.temporary
            assert all(k[0]!=-.5 for k in self.keys.values())
            assert self.counts['temporary_promotions']==self.counts['restored']+len(records)
            assert selective or not records
            assert share or not self.counts['shared_new']
            out=super().audit()
            out.update(age_evicted=len(records),selective_enabled=selective,shared_enabled=share,
                       fixed_partition=self.fixed,notifications=sum(notices.values()))
            out['suspended_evictions']=out.get('suspended_evictions',0)-len(records)
            assert out['suspended_evictions']>=0
            if share:
                total=math.fsum(effective_bytes(it,self.chunk_ref_count,self._chunk_size,True)
                                for it in self.items.values() if it.obj_type=='rag')
                assert abs(total-self.pool_bytes['rag'])<1e-6
                out['end_apportioned_rag_bytes']=total
            return out
    return Events,CombinedGDSF
