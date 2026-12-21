"""Isolated pilot. Uses the frozen service and byte scheduler; no writes to prior batches."""
from collections import Counter,defaultdict
from concurrent.futures import ProcessPoolExecutor
from contextlib import ExitStack
from heapq import heappop,heappush
import gzip, json, math, sys
from pathlib import Path
from unittest.mock import patch

from sim import formal_costs as fc, gdsf, unified_byte_scheduler as byte
from sim.tool_costs import engine
from sim.formal_costs import (ENV,TEST_STREAMS,ROOT,FULL,PRIORITY,SET,VALDIR,DAILY,read,
                            write_json,write_rows,digest,stem,seal,manifest,now,ReusePolicy)
HERE=Path(__file__).resolve().parent
OLD=ROOT/'sim/results/v5_tool_formal_20261221'
REVIEW=OLD.with_name(OLD.name+'_review')
LRU='unified_lru_v5'
BASE=(LRU,FULL,PRIORITY)
NEW=('selective','shared','combined')
VAL=SET['validation']

def guard():
    locked=read(OLD/'protocol.json')
    assert all(locked[k]==v for k,v in fc.guard().items())
    assert locked['validation']==SET and locked['settings']['seed']==42
    for p in (OLD,REVIEW):
        assert manifest(p)==(p/'SHA256SUMS').read_text(encoding='utf8')
    assert digest(OLD/'SHA256SUMS')==read(REVIEW/'delivery.json')['batch']
    return dict(old=digest(OLD/'SHA256SUMS'),review=digest(REVIEW/'SHA256SUMS'),
                source=digest(Path(__file__)),profile=SET['profile'],gate=SET['shared'],
                capacity=SET['budget']['budget_bytes'],validation=fc.ACCEPT)

def gate(b):
    return ReusePolicy(True,budget=b,daily_counts=DAILY)

def effective_bytes(item,refs,chunk_size,resident):
    # Evaluate the item in a state that includes its own references exactly once.
    extra=0 if resident else 1
    return item.size_bytes+math.fsum(chunk_size(c)/(refs.get(c,0)+extra) for c in item.rag_chunks)

def variant(name,policy,event_fields,records):
    share=name in ('shared','combined')
    selective=name in ('selective','combined')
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

    class Pilot(gdsf.GDSF):
        def __init__(self,**kw):
            super().__init__(**kw)
            assert self.policy==FULL and not self.fixed
            self.domains=defaultdict(list)
            self.expired=[]
            self.temporary={}

        def _score(self,it,freq):
            if not share or it.obj_type!='rag':
                return super()._score(it,freq)
            resident=it.uid in self.items
            sz=effective_bytes(it,self.chunk_ref_count,self._chunk_size,resident)
            self.counts['shared_rescore' if resident else 'shared_new']+=1
            return self.clocks['all']+freq*self._gain(it)/max(1,sz)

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
            assert sum(notices.values())==200 and not self.temporary
            assert all(k[0]!=-.5 for k in self.keys.values())
            assert self.counts['temporary_promotions']==self.counts['restored']+len(records)
            assert selective or not records
            assert share==bool(self.counts['shared_new'])
            out=super().audit()
            out['age_evicted']=len(records)
            out['suspended_evictions']=out.get('suspended_evictions',0)-len(records)
            assert out['suspended_evictions']>=0
            if share:
                total=math.fsum(effective_bytes(it,self.chunk_ref_count,self._chunk_size,True)
                                for it in self.items.values() if it.obj_type=='rag')
                assert abs(total-self.pool_bytes['rag'])<1e-6
                out['end_apportioned_rag_bytes']=total
            return out
    return Events,Pilot

def replay(task):
    folder,job,budget=task
    name=job[-1]
    with ExitStack() as stack:
        stack.enter_context(patch.dict(fc.GATES,adaptive=gate(budget)))
        if name in NEW:
            # Route only this job through the formal runner's isolated variant hook.
            stack.enter_context(patch.object(fc,'PRIORITY',name))
            stack.enter_context(patch.object(engine,'variant',lambda *a:variant(name,*a)))
        return fc.run((folder,job))

def tasks(streams,methods):
    return [(s,e,'main',m) for s in streams for e in ENV for m in methods]

def batch(pool,folder,streams,methods,budget):
    folder.mkdir(exist_ok=False)
    todo=tasks(streams,methods)
    rows=[]
    for v in pool.map(replay,[(folder,j,budget) for j in todo]):
        print(folder.name,v['stream'],v['env'],v['method'],v['unsafe_reuses'],round(v['mean_ms'],2),flush=True)
        rows.append(v)
    write_rows(folder/'summary.csv',rows)
    return rows

def run(out):
    stamps=guard()
    caps={e:read(VALDIR/f'exp2_{e}_{FULL}.json')['row']['unsafe_reuses'] for e in ENV}
    assert caps=={'normal':194,'heavy':194}
    out.mkdir(exist_ok=False)
    write_json(out/'protocol.json',dict(**stamps,start=now(),jobs=tasks(TEST_STREAMS,NEW),references=BASE,
        pooled_limits=dict(normal=872,heavy=865),validation_limits=caps,
        calibration='Try combined on validation at 2, then 1.75, then 1.5. First satisfying both validation caps only. No test selection.',
        alternate='If tightened, compare combined with both matched baselines plus frozen baselines.',
        confidence=dict(seed=42,draws=10000,blocks=[500,50,1500]),goal='both means down vs LRU by 5%, each stream faster, paired interval below zero, no additional unsafe vs full; report tails and LRU risk separately'))
    selected=None
    with ProcessPoolExecutor(2) as pool:
        for budget in (2,1.75,1.5):
            vals=batch(pool,out/('val_'+str(budget)),[VAL],['combined'],budget)
            if all(v['unsafe_reuses']<=caps[v['env']] for v in vals):
                selected=budget
                break
        write_json(out/'selection.json',dict(selected=selected,time=now()))
        batch(pool,out/'primary',TEST_STREAMS,NEW,2)
        if selected and selected!=2:
            batch(pool,out/'calibrated',TEST_STREAMS,[LRU,FULL,'combined'],selected)
    with ProcessPoolExecutor(2) as pool:
        batch(pool,out/'repeat',TEST_STREAMS[:1],['combined'],2)
    for f in (out/'repeat').glob('*.gz'):
        assert gzip.decompress(f.read_bytes())==gzip.decompress((out/'primary'/f.name).read_bytes())
    assert guard()==stamps
    write_json(out/'done.json',dict(time=now(),selected=selected,deterministic_repeats=2))
    seal(out)
    print('DONE',now())

if __name__=='__main__':
    assert __debug__ and sys.argv[1].isalnum()
    run(HERE/sys.argv[1])
