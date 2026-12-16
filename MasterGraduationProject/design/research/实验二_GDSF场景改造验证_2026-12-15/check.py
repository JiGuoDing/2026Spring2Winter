"""Check online score semantics and stage-level time reconciliation."""
from types import SimpleNamespace
from math import isclose
import json
from experiment import HERE, base, METHODS, ToolCost

u=base.u
cost=u.load_cost_profile()
c=METHODS["avoided"](policy="unified_lru_v5",budget_bytes=1064695,cost=cost,enable_shadow_audit=False)
q=u.QRepByteItem(req_id="q",snapshot="s",difficulty="nested_agg",
    objs=frozenset({"resp","act","plan","rag"}),resp_uid=("resp","r"),act_uid=("act","a"),
    plan_uid=("plan","p"),rag_uid=("rag","b"),rag_chunks=frozenset({"x","y"}),
    ts_s=100,has_act=True,has_plan=True,has_rag=True,act_exec_ms=cost.act_exec_by_diff_p50["nested_agg"])
c.record_q_rep(q)
resp=SimpleNamespace(uid=q.resp_uid,obj_type="resp")
act=SimpleNamespace(uid=q.act_uid,obj_type="act")
value=cost.resp_gen_ms-cost.resp_exact_hit_ms
tool=ToolCost.means["nested_agg"]
assert isclose(c._gain(act),tool-cost.act_reuse_hit_ms)
assert isclose(c._gain(resp),value+cost.plan_gen_ms+tool+cost.rag_retrieve_ms)
c.items[q.plan_uid]=True
c.items[q.act_uid]=True
c.chunk_ref_count["x"]=1
value+=cost.plan_slot_bind_hit_ms+cost.act_reuse_hit_ms
assert isclose(c._gain(resp),value+cost.rag_retrieve_ms)
c.chunk_ref_count["y"]=1
assert isclose(c._gain(resp),value+cost.rag_reuse_hit_ms)
assert isclose(c._gain(SimpleNamespace(uid=("act","unknown"),obj_type="act")),ToolCost.means["all"]-cost.act_reuse_hit_ms)
for n in (4,5,6):
    s=f"v1_test_{n}"
    for m,d in json.loads((HERE/(s+"_stages.json")).read_text()).items():
        ref=json.loads((HERE/"test"/(s+"_"+m+".json")).read_text())
        assert isclose(sum(d["elapsed_s"].values())*1000,ref["fg_sum_ms"])
        assert d["calls"]["join"]+d["calls"]["nested_agg"]==ref["calls"]["act_calls"]
print("PASS: conditional costs, partial and full coverage, fallback and 12 stage records")
