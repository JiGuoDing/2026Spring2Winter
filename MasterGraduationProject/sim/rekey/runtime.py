"""Versioned adapter. Only specialize the three reviewed functions in memory.
The frozen source files and the measured-service guard remain byte-for-byte intact.
"""
import inspect, difflib, functools, gzip, json, hashlib, marshal
from unittest.mock import patch
from contextlib import contextmanager
import numpy as np
from .base import *
from sim import unified_byte_scheduler as byte, c4_queue_and_runner as entry

def signature(sql, bindings=(), tool='sql.read/1', source='business/v12', readonly=True):
    # Only the pre-approved read-only catalog may supply this flag.
    if not (readonly and sql and sql.strip() and source and tool) or bindings is None:
        return None
    if any(not t or type(v).__name__!=t for t,v in bindings):
        return None
    data=json.dumps(['result/v2',tool,source,sql,bindings],ensure_ascii=False,
                    allow_nan=False,separators=(',',':')).encode()
    return hashlib.sha256(data).hexdigest()

class Catalog:
    def __init__(self,aliases):
        self.keys={}
        for x in aliases:
            q=x['task_id']
            if q not in SQL: continue
            k=signature(SQL[q])
            assert k and self.keys.setdefault(x['query_text'],k)==k
    def __call__(self,r,snap):
        if 'act' not in r['obj_types']:return None
        sig=self.keys.get(r['query_text'])
        if not sig or r['permission'] not in ('restricted','staff','public') or not snap:
            return None
        return sig,r['permission'],snap

class Ledger:
    def __init__(self,gate):
        self.active={}
        self.events=[]
        self.gate=gate
        self.gen=0
        self.attempt=None
        self.space=[]
    def sync(self,c,t,why):
        keys=c.act_pool.keys() if self.gate else c.act_keys
        if not self.gate:
            self.space.append((t,*[c.pool_bytes[k] for k in ('resp','plan','act','rag')]))
        if self.gate: keys=set(keys)
        for k in sorted(self.active.keys()-keys):
            self.events.append(('drop',t,*self.active.pop(k),why))
        assert len(keys)==len(self.active)
    def lookup(self,rid,t,k,hit):
        row=self.active.get(k)
        assert hit==(row is not None)
        if hit:self.events.append(('hit',t,rid,*row,*k))
        else:self.events.append(('miss' if k else 'bypass',t,rid))
    def write(self,rid,t,k,ok):
        self.attempt=rid
        if ok:
            self.gen+=1
            self.events.append(('refresh' if k in self.active else 'write',t,rid,self.gen,*k))
            self.active[k]=(rid,t,self.gen)
        else:self.events.append(('reject',t,rid))
    def finish(self,c,t,wb):
        rid=wb['req_onl_data']['req_id']
        if wb['act_admit_info'] and self.attempt!=rid:
            self.events.append(('invalidated',t,rid))
        self.attempt=None
        self.sync(c,t,'capacity')
    def save(self,p):
        fc.write_zip(Path(str(p)+'.events.gz'),self.events)
        if self.space:
            with Path(str(p)+'.space.npz').open('xb') as f:
                np.savez_compressed(f,space=np.array(self.space))

def specialized(fn,gate=False,calibrate=False):
    original=src=inspect.getsource(fn)
    def change(a,b):
        nonlocal src
        assert src.count(a)==1,(fn.__name__,a)
        src=src.replace(a,b)
    change('(req_onl["act_key"], req_onl["permission"], snap)','bundle.result_key(req_onl, snap)')
    if not calibrate:
        pool='act_pool' if gate else 'act_keys'
        lookup='if a_key in cache.'+pool+':'
        change(lookup,'bundle.ledger.lookup(rctx["req_onl"]["req_id"], ev_t_s, a_key, a_key in cache.'+pool+')\n                    '+lookup)
        a='rctx["act_admit_info"] = '
        change(a,a+'None if a_key is None else ')
        call='cache.admit_act(*act_admit_info)' if gate else 'cache.admit_or_replace(a_item, finish_ts_s)'
        change(call,'accepted = '+call+'\n            bundle.ledger.write(req_onl_data["req_id"], finish_ts_s, act_admit_info[0], accepted)')
        commit=('_commit_fg_response' if gate else '_commit_fg_wb')+'(**wb_payload)'
        change(commit,commit+'\n                bundle.ledger.finish(cache, ev_t_s, wb_payload)')
        purge='cache.purge_superseded_snapshot('+('snap)' if gate else 'f"snap_{snap}", snap, ev_t_s)')
        change(purge,purge+'\n            bundle.ledger.sync(cache, ev_t_s, "snapshot")')
        if not gate:
            change('cache.on_update_event(u_online["event_id"], doc_id, changed_chunks, ev_t_s)',
                   'cache.on_update_event(u_online["event_id"], doc_id, changed_chunks, ev_t_s)\n            bundle.ledger.sync(cache, ev_t_s, "update")')
    space={}
    exec(compile(src,'<result-v2/'+fn.__name__+'>','exec'),fn.__globals__,space)
    return space[fn.__name__],''.join(difflib.unified_diff(original.splitlines(True),src.splitlines(True),fn.__name__,fn.__name__+'.v2'))

RUN,DR=specialized(entry.run_simulation,True)
BYTE,DB=specialized(byte.run_v5_byte_simulation)
CAL,DC=specialized(byte.calibrate_v5_byte_budget,calibrate=True)

@functools.lru_cache(maxsize=1)
def bundle(s):
    b=entry.DatasetBundle(V12_DIR)
    b.result_key=Catalog(lines(source(s)/'paraphrases_2400.jsonl'))
    if s in NEW:
        b.v1_long_dir=DATA
        with np.load(DATA/'query_embeddings_v1.npz') as z:
            b.emb_map.update(zip(z['query_texts'].tolist(),z['embeddings']))
    for r in b.get_stream(s):
        if 'act' in r['obj_types'] and not b.result_key(r,r['snapshot']['index']):
            raise ValueError(('Missing required call or scope',r['req_id'],r['permission']))
    return b

@functools.lru_cache(maxsize=2)
def service(s,e):
    svc=fc.Service.load(PROFILE,e,s)
    if s in NEW:
        svc.queries={x['query_text']:x['task_id'] for x in lines(DATA/'paraphrases_2400.jsonl')}
    return svc

@contextmanager
def active(s,gate):
    b=bundle(s)
    b.ledger=Ledger(gate)
    with (patch.object(entry,'run_simulation',RUN),patch.object(byte,'run_v5_byte_simulation',BYTE),
          patch.object(byte,'calibrate_v5_byte_budget',CAL),patch.object(fc,'dataset',bundle),
          patch.object(fc,'service',service),patch.object(val,'bundle',lambda:b)):
        yield b.ledger
