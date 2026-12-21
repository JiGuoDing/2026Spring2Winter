"""Opt-in adapters for two source-locked simulators. Use one replay per process at a time."""
from collections import Counter
from contextlib import ExitStack,contextmanager
import math
import threading
from unittest.mock import patch

from sim import c4_queue_and_runner as entry, unified_byte_scheduler as byte, gdsf
from sim.pilots.expired_first.trial import variant
from sim.run_safe_reuse import VAL
from .profile import enabled

_LOCK=threading.Lock()


class Residency:
    """Integrate over a fixed workload horizon, including expiry between arrivals."""
    def __init__(self,gate,start,end):
        self.gate=gate
        self.daily=dict(gate.daily_counts)
        self.start=self.last=start
        self.end=end
        self.area=Counter()
        self.notifications=Counter()

    def settle(self,cache,now):
        now=min(max(now,self.start),self.end)
        assert now>=self.last
        dt=now-self.last
        if dt:
            for pool,n in cache.pool_bytes.items():
                self.area[pool]+=dt*n
            for key,e in cache.resp_pool.items():
                item=cache.items['resp',key]
                if item.known_stale or item.suspended:
                    self.area['suspended']+=item.size_bytes*dt
                else:
                    d=e.domain
                    deadline=(e.reuse_stamp+(2*self.gate.budget-self.notifications[d])*86400)/self.daily[d]
                    self.area['expired']+=item.size_bytes*max(0,now-max(deadline,self.last))
            self.last=now

    def result(self,cache):
        self.settle(cache,self.end)
        rows={k:self.area[k]/(self.end-self.start) for k in (*cache.pool_bytes,'expired','suspended')}
        used=sum(rows[k] for k in cache.pool_bytes)
        bad=rows['expired']+rows['suspended']
        assert bad<=rows['resp']+1e-6 and used<=cache.budget_bytes+.00001
        return dict(rows,used=used,non_expired_fraction=(used-bad)/used if used else None)


class Meter:
    def __init__(self,service):
        self.service=service
        self.calls={}
        self.stages={}
        self.rag=entry.MGKPoolQueue(k_servers=4,full_load_svc_mult=1.,bg_queue_mode='preemptible_idle')
        self.active=None
        self.cache=None
        self.resident=None
        self.victims=[]

    def sample(self,ctx,tool):
        return self.service.sample(ctx['req_onl'],tool)

    def log(self,ctx,tool,sample,wait):
        rid=ctx['req_onl']['req_id']
        key=(rid,tool)
        assert key not in self.calls and sample[0]>0 and wait>=0
        self.calls[key]=dict(req_id=rid,tool=tool,ms=sample[0],source=sample[1],wait_ms=wait)

    def queue_types(self,events,sql_queue):
        meter=self
        cost=self.service.cost

        class SQL(sql_queue):
            def submit(self,arrival_ms,service_ms):
                # A stage has already missed. Replace legacy service *before* enqueue.
                ctx=meter.active
                assert ctx is not None and meter.stage=='act_exec'
                sample=meter.sample(ctx,'sql')
                wait,elapsed=super().submit(arrival_ms,sample[0])
                assert math.isclose(elapsed,sample[0]+wait,abs_tol=1e-5)
                meter.log(ctx,'sql',sample,wait)
                return wait,elapsed

        class Events(events):
            def pop(self):
                event=super().pop()
                t,_,_,_,payload=event
                if meter.resident is not None:
                    # No resident-byte changes outside store, update and snapshot boundaries.
                    if payload[0] in ('UPD','REQ_FINISH','REQ'):
                        meter.resident.settle(meter.cache,t)
                    if payload[0]=='UPD':
                        meter.resident.notifications[payload[1]['domain']]+=1
                meter.active=None
                if payload[0]=='FG_STAGE':
                    _,stage,ctx=payload
                    meter.active,meter.stage,meter.now=ctx,stage,t
                    rid=ctx['req_onl']['req_id']
                    if stage in ('rag','act','resp'):
                        # The mark is the beginning of the stage, not an LLM estimate.
                        meter.stages.setdefault(rid,{})[stage]=t
                return event

            def push(self,event_time_s,priority,round_id,entry_id,payload):
                if payload[:2]==('FG_STAGE','act'):
                    ctx=payload[2]
                    if ctx['rag_admit_info'] is not None:
                        # Map the RAG miss to a measured service at the original start.
                        # The previous estimate has not been enqueued or billed yet.
                        assert meter.active is ctx and meter.stage=='rag'
                        start=meter.now+cost.rag_stale_fallback_ms/1000
                        assert abs(event_time_s-start-cost.rag_retrieve_ms/1000)<1e-7
                        sample=meter.sample(ctx,'rag')
                        wait,elapsed=meter.rag.submit(start*1000,sample[0])
                        event_time_s=start+elapsed/1000
                        meter.log(ctx,'rag',sample,wait)
                return super().push(event_time_s,priority,round_id,entry_id,payload)
        return Events,SQL

    def verify(self,trace,requests,stage_trace=None):
        seen=set()
        for rid,kind,_,_,_,_,ms in trace:
            assert rid not in seen
            seen.add(rid)
            assert (kind=='miss')==(rid in self.stages)
            if kind!='miss':
                assert (rid,'sql') not in self.calls and (rid,'rag') not in self.calls
                continue
            marks=self.stages[rid]
            q=requests[rid]
            for tool,left,right,fallback,hit in [
                ('rag','rag','act',self.service.cost.rag_stale_fallback_ms,self.service.cost.rag_reuse_hit_ms),
                ('sql','act','resp',self.service.cost.act_stale_fallback_ms,self.service.cost.act_reuse_hit_ms)]:
                call=self.calls.get((rid,tool))
                duration=1000*(marks[right]-marks[left])
                expected=hit if left in q['obj_types'] else 0.
                if call:
                    assert left in q['obj_types']
                    expected=fallback+call['ms']+call['wait_ms']
                assert abs(duration-expected)<1e-5,(rid,tool,duration,expected)
                if stage_trace is not None:
                    row=stage_trace[rid]
                    assert bool(row[1 if tool=='rag' else 2])==bool(call)
                    assert abs(sum(row[5:])-ms)<1e-5
        assert seen==requests.keys() and set(self.stages)<=seen
        byte_audit=None
        if self.cache is not None:
            c=self.cache
            refs=Counter(x for i in c.items.values() if i.obj_type=='rag' for x in i.rag_chunks)
            assert dict(refs)==c.chunk_ref_count
            chunk_bytes={x:byte.estimate_chunk_bytes(x) for x in refs}
            assert chunk_bytes==c.chunk_bytes_res
            occupied={p:sum(i.size_bytes for i in c.items.values() if i.obj_type==p) for p in c.pool_bytes}
            occupied['rag']+=sum(chunk_bytes.values())
            assert occupied==c.pool_bytes and sum(occupied.values())==c.total_bytes
            byte_audit=dict(end_bytes=occupied,distinct=len(refs),references=sum(refs.values()),
                            shared_savings=sum(chunk_bytes[x]*(n-1) for x,n in refs.items()))
        return dict(calls=dict(Counter(x['tool'] for x in self.calls.values())),
                    source=dict(Counter(x['source'] for x in self.calls.values())),
                    end_dedup=byte_audit,
                    fallback_sql=dict(Counter(self.service.queries[requests[x['req_id']]['query_text']]
                           for x in self.calls.values() if x['tool']=='sql' and 'fallback' in x['source'])),
                    long_sql=sum(x['tool']=='sql' and x['ms']>=5000 for x in self.calls.values()),
                    total_ms={t:math.fsum(x['ms'] for x in self.calls.values() if x['tool']==t)
                              for t in ['rag','sql']},
                    wait_ms=math.fsum(x['wait_ms'] for x in self.calls.values()),
                    age_victims=len(self.victims),
                    residency=self.resident.result(self.cache) if self.resident else None)


@contextmanager
def measured(bundle,service,*,byte_gate=None,priority=False,horizon=None):
    """Bind the service only to a dedicated replay worker. Never patch files on disk."""
    enabled()
    if threading.current_thread() is not threading.main_thread() or not _LOCK.acquire(False):
        raise RuntimeError('Use an isolated process per replay')
    with ExitStack() as stack:
        stack.callback(_LOCK.release)
        meter=Meter(service)
        module=byte if byte_gate else entry
        bind=lambda obj,name,val: stack.enter_context(patch.object(obj,name,val))
        events=module.DeterministicEventQueue
        cls=gdsf.GDSF
        if priority:
            if not byte_gate:
                raise ValueError('Byte-budget gate required')
            events,cls=variant(byte_gate,bundle.whitelists['update_events'],meter.victims)
        if byte_gate:
            bind(byte,'load_cost_profile',lambda *args:service.cost)
            if horizon:
                meter.resident=Residency(byte_gate,*horizon)
            class Measured(cls):
                def __init__(self,**kw):
                    super().__init__(**kw)
                    self.means=dict(service.cost.act_exec_by_diff_mean)
                    meter.cache=self
            class LRU(byte.UnifiedByteCache):
                def __init__(self,**kw):
                    super().__init__(**kw)
                    meter.cache=self
            bind(gdsf,'GDSF',Measured)
            bind(byte,'UnifiedByteCache',LRU)
        events,sql=meter.queue_types(events,module.MGKPoolQueue)
        bind(module,'DeterministicEventQueue',events)
        bind(module,'MGKPoolQueue',sql)
        bind(bundle,'act_emp_by_diff',{})  # no legacy random draw on the measured path
        yield meter
