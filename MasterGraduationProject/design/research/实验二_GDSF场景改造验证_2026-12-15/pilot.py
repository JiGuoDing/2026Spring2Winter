"""Single-stream mechanism screen. This module never writes to the old run folder."""
from pathlib import Path
import sys
import time
import json
import argparse
import math

HERE = Path(__file__).resolve().parent
SHARE = HERE.parent / "实验二_复用贡献分摊GDSF验证_2026-12-15"
sys.path.insert(0,str(SHARE))
import run as base
from gdsf import GDSFCover
from credit import SharedCredit, EqualCredit
from sim.unified_byte_scheduler import UnifiedByteCache


class Residual:
    """Reprice a direct answer using the most recent known request and current cached stages."""
    def _gain(self, it):
        if it.obj_type != "resp":
            return super()._gain(it)
        rel = self._inv_uid.get(it.uid)
        if not rel:
            return super()._gain(it)
        q = rel[-1]
        cost = self.cost
        total = cost.resp_gen_ms - cost.resp_exact_hit_ms
        if q.has_plan:
            total += cost.plan_slot_bind_hit_ms if q.plan_uid in self.items else cost.plan_gen_ms
        if q.has_rag:
            total += cost.rag_reuse_hit_ms if self.has_rag_complete(q.rag_chunks) else cost.rag_retrieve_ms
        if q.has_act:
            total += cost.act_reuse_hit_ms if q.act_uid in self.items else q.act_exec_ms
        return total


class Reentry:
    """Before inserting a missing tool result, recover recent demand not answered directly."""
    def _score(self,it,freq):
        if it.obj_type=="act" and it.uid not in self.items:
            freq=max(1,sum(q.resp_miss_at_arrival for q in self._inv_uid.get(it.uid,())))
            self.seed_frequency=freq
        return super()._score(it,freq)

    def _admit(self,it,now_s):
        candidate = it.obj_type=="act" and it.uid not in self.items
        ok=super()._admit(it,now_s)
        if candidate and ok:
            self.freq[it.uid]=self.seed_frequency
        return ok


class Recent:
    """Use only observed accesses within the simulator history window when repricing answers."""
    def _score(self,it,freq):
        if it.obj_type=="resp":
            freq=min(freq,1+sum(not q.resp_miss_at_arrival for q in self._inv_uid.get(it.uid,())))
        return super()._score(it,freq)


class Diagnostic(GDSFCover):
    def _admit(self,it,now_s):
        if it.obj_type=="resp" and (qs:=self._inv_uid.get(it.uid)):
            q=qs[-1]
            self.counts["answers_written"]+=1
            self.counts["no_plan_needed"]+=not q.has_plan
            self.counts["plan_cached"]+=q.has_plan and q.plan_uid in self.items
            self.counts["tool_cached"]+=q.has_act and q.act_uid in self.items
        if it.obj_type=="act":
            self.counts["tool_writes"]+=1
            self.counts["tool_repeat"]+=sum(q.resp_miss_at_arrival for q in self._inv_uid.get(it.uid,()))>1
        return super()._admit(it,now_s)


def mix(*types):
    return type("Variant",types,{})


METHODS = {"cover":GDSFCover,"share":SharedCredit,"equal":EqualCredit,"diag":Diagnostic,
           "residual":mix(Residual,GDSFCover),"reentry":mix(Reentry,GDSFCover),
           "both":mix(Residual,Reentry,GDSFCover),"recent":mix(Recent,GDSFCover)}


def execute(methods,stream,labels,out):
    assert out.resolve().is_relative_to(HERE)
    out.mkdir(parents=True,exist_ok=True)
    ds=base.DatasetBundle(base.V12_DIR)
    for m in labels:
        start=time.perf_counter()
        base.GDSF_TYPES[m]=methods[m]
        base.POLICIES[m]="unified_lru_v5"
        r=base.run_one(m,stream,ds,out)
        print(stream, m, r["fg_mean_ms"], r["unsafe_reuse_rate_pct"], r["accuracy_pct"],
              r["calls"], round(r["scheduler_mgmt"]["mgmt_overhead_ms_total"]/15000,4),round(time.perf_counter()-start,2),flush=True)


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("labels",nargs="+",choices=METHODS)
    p.add_argument("--out",type=Path,default=HERE/"validation")
    a=p.parse_args()
    execute(METHODS,"v1_val_2",a.labels,a.out)
