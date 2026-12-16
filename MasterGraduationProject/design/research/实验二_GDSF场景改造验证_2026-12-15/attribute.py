"""Separate read-only simulation of stage times. No scores see these measurements."""
import json
from collections import Counter
from unittest.mock import patch
from experiment import base, METHODS, HERE, load_act_empirical_records, argparse

u=base.u
def attribute(num,folder):
    stream=f"v1_test_{num}"
    ds=base.DatasetBundle(base.V12_DIR)
    reverse={}
    for r in load_act_empirical_records():
        t=float(r["c1_e2e_ms"])
        assert t not in reverse or reverse[t]==r["difficulty"]
        reverse[t]=r["difficulty"]
    cost=u.load_cost_profile()
    types={cost.resp_gen_ms:"resp",cost.plan_gen_ms:"plan"}
    lock=json.loads((base.FORMAL/"v5_budget_lock.json").read_text(encoding="utf8"))
    act=u.MGKPoolQueue.submit
    llm=u.LLMConcurrencyQueue.submit
    output={}
    for m in ["cover","global","group","avoided"]:
        ref=json.loads((folder/"test"/f"{stream}_{m}.json").read_text(encoding="utf8"))
        seconds, calls=Counter(),Counter()
        def tool(q,arrival_ms,service_ms):
            ret=act(q,arrival_ms,service_ms)
            k=reverse[service_ms]
            seconds[k]+=ret[1]/1000
            calls[k]+=1
            return ret
        def model(q,arrival_ms,base_service_ms):
            ret=llm(q,arrival_ms,base_service_ms)
            k=types[base_service_ms]
            seconds[k]+=ret[1]/1000
            calls[k]+=1
            return ret
        with patch.object(u,"UnifiedByteCache",METHODS[m]), patch.object(u.MGKPoolQueue,"submit",tool), patch.object(u.LLMConcurrencyQueue,"submit",model):
            replay=u.run_v5_byte_simulation(ds,stream_name=stream,policy="unified_lru_v5",budget_lock=lock,
                  d_slo_ms=ref["slo_ms"],seed=42,enable_shadow_audit=False)
        METHODS[m].audit()
        for k,v in replay.items():
            if k not in ("policy","scheduler_mgmt"):
                assert v==ref[k], (stream,m,k)
        assert calls["plan"]==ref["calls"]["plan_llm_calls"] and calls["resp"]==ref["calls"]["resp_llm_calls"]
        assert sum(calls[k] for k in ("join","nested_agg","single_table"))==ref["calls"]["act_calls"]
        seconds["rest"]=ref["fg_sum_ms"]/1000-sum(seconds.values())
        output[m]=dict(calls=calls,elapsed_s=seconds)
        print(stream,m,calls,flush=True)
    with (folder/f"{stream}_stages.json").open("x",encoding="utf8") as f:
        json.dump(output,f,indent=2)


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("num",type=int,choices=(4,5,6))
    p.add_argument("--folder",type=base.Path,default=HERE)
    args=p.parse_args()
    assert args.folder.resolve().is_relative_to(HERE)
    attribute(args.num,args.folder)
