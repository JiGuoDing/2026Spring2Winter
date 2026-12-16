"""Use only online stage flags and offline service calibration. No test-timing lookup."""
import statistics
from pilot import (base, HERE, METHODS, Residual, Reentry, GDSFCover, SharedCredit,
                   EqualCredit, execute, mix, argparse)
from sim.c4_queue_and_runner import load_act_empirical_records


def profile(records):
    return {k:statistics.fmean(float(x["c1_e2e_ms"]) for x in records if k=="all" or x["difficulty"]==k)
            for k in ("all","single_table","join","nested_agg")}


class ToolCost:
    means = profile(load_act_empirical_records())
    by_class = True

    def tool_ms(self, q):
        return self.means.get(q.difficulty,self.means["all"]) if self.by_class and q else self.means["all"]

    def _gain(self, it):
        if it.obj_type == "act":
            matches = self._inv_uid.get(it.uid)
            return max(0., self.tool_ms(matches[-1] if matches else None)-self.cost.act_reuse_hit_ms)
        return super()._gain(it)


class GlobalCost(ToolCost):
    by_class = False


class AvoidedCost(ToolCost,Residual):
    """One-request estimate, recomputed only on writes and hits, not global path search."""
    def _gain(self,it):
        value = super()._gain(it)
        if it.obj_type=="resp" and (qs:=self._inv_uid.get(it.uid)):
            q=qs[-1]
            if q.has_act and q.act_uid not in self.items:
                value += self.tool_ms(q)-q.act_exec_ms
        return value


METHODS.update({"global":mix(GlobalCost,GDSFCover), "group":mix(ToolCost,GDSFCover),
                "avoided":mix(AvoidedCost,GDSFCover), "avoided_history":mix(AvoidedCost,Reentry,GDSFCover),
                "group_history":mix(ToolCost,Reentry,GDSFCover),
                "avoided_share":mix(AvoidedCost,SharedCredit)})


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("number",choices=(2,4,5,6),type=int)
    p.add_argument("labels",nargs="+",choices=METHODS)
    p.add_argument("--out",type=base.Path)
    a=p.parse_args()
    stream="v1_val_2" if a.number==2 else "v1_test_"+str(a.number)
    execute(METHODS,stream,a.labels,a.out or HERE/("validation" if a.number==2 else "test"))
