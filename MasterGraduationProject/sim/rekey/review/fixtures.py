"""Small full-path control cases, separate from scored streams."""
from ..runtime import *
from .collect import D
from dataset.v1_long_v12.build_v1_long_v12 import iso_ts
from copy import deepcopy
def fixture():
    rows=requests(TEST_STREAMS[0])
    x,y=rows[0],rows[71]
    assert x['act_key']==y['act_key']
    z=next(r for r in rows if r['eval_only']['task_id']=='q061' and r['permission']=='staff')
    out=[]
    aliases=lines(V12_DIR/'paraphrases_2400.jsonl')
    ix=read(V12_DIR/'observed_retrieval_index.json')
    for n,(item,t,style) in enumerate([(x,0,0),(x,0,1),(y,120,0),(x,240,2),(x,260,2),
          (z,360,0),(z,480,1),(x,86500,0),(x,86600,1)],1):
        r=deepcopy(item)
        q=r['eval_only']['task_id']
        if n==7:r['permission']='restricted'
        r.update(req_id=f'r{n:06d}',timestamp=iso_ts(t),snapshot=dict(index='s1' if t>=86400 else 's0',as_of=iso_ts(86400 if t>=86400 else 0)),
             query_text=next(a['query_text'] for a in aliases if a['task_id']==q and a['style_id']==style))
        obs=ix[r['query_text']+'||'+r['permission']]
        for k in ('observed_doc_ids','observed_rag_chunks','rag_bundle_ids'):r[k]=obs[k]
        out.append(r)
    return out
def exercise(gate,missing):
    rows=fixture()
    s=val.VAL
    b=bundle(s)
    svc=service(s,'normal')
    policy=fc.ReusePolicy(True,ttl_minutes=1)
    trace=[]
    scope=Catalog(lines(V12_DIR/'paraphrases_2400.jsonl'))
    if missing:del scope.keys[rows[3]['query_text']]
    with active(s,gate) as log,patch.object(b,'get_stream',lambda name:rows),patch.object(b,'get_updates',lambda name:[]),patch.object(b,'result_key',scope):
        with fc.measured(b,svc,byte_gate=None if gate else policy) as meter:
            if gate:
                entry.run_simulation(b,entry.SimConfig(stream_name=s,c1_mode=fc.MODE,**fc.settings()),cost=svc.cost,
                                     reuse_policy=policy,outcomes=trace)
            else:
                byte.run_v5_byte_simulation(b,stream_name=s,policy=old.LRU,budget_lock=fc.SET['budget'],reuse_policy=policy,outcomes=trace,enable_shadow_audit=False)
            meter.verify(trace,{r['req_id']:r for r in rows})
            executed=sorted(int(r[1:]) for r,k in meter.calls if k=='sql')
            assert executed==([1,2,3,4,6,7,8] if missing else [1,2,3,6,7,8]),(trace,executed)
            assert next(z[1] for z in trace if z[0]=='r000005')=='exact'
            if missing:assert any(x[0]=='bypass' for x in log.events)
            assert any(x[0]=='drop' and x[-1]=='snapshot' for x in log.events)
            return dict(gate=gate,bypass=missing,executed=executed,trace=trace,events=log.events)
if __name__=='__main__':
    dump(D/'fixtures.json',[exercise(g,m) for g in [True,False] for m in [False,True]])
