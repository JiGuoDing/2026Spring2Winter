"""Two disjoint, stratified cost checks. Preserve the simulator's fixed constants."""
from experiment import HERE, METHODS, ToolCost, base, profile, load_act_empirical_records
from collections import Counter, defaultdict
import json
import sys


def split():
    seen = Counter()
    parts = [[], []]
    for r in load_act_empirical_records():
        k = r["difficulty"]
        parts[seen[k] % 2].append(r)
        seen[k] += 1
    assert len(parts[0])+len(parts[1])==300
    assert not ({r["req_id"] for r in parts[0]} & {r["req_id"] for r in parts[1]})
    return parts


def cross(num, target=HERE/"sensitivity"):
    assert target.resolve().is_relative_to(HERE)
    stream=f"v1_test_{num}"
    for train,rows in enumerate(split()):
        test=split()[1-train]
        ds=base.DatasetBundle(base.V12_DIR)
        ToolCost.means=profile(rows)
        emp=defaultdict(list)
        for r in test:
            emp[r["difficulty"]].append(float(r["c1_e2e_ms"]))
            emp["all"].append(float(r["c1_e2e_ms"]))
        ds.act_emp_by_diff=emp
        out=target/f"fit_{train}"
        out.mkdir(exist_ok=True,parents=True)
        for name in ("cover","group","avoided"):
            base.GDSF_TYPES[name]=METHODS[name]
            base.POLICIES[name]="unified_lru_v5"
            result=base.run_one(name,stream,ds,out)
            print(num,train,name,result["fg_mean_ms"],result["unsafe_reuse_rate_pct"],flush=True)


if __name__=="__main__":
    import argparse
    p=argparse.ArgumentParser()
    p.add_argument("num",type=int,choices=(4,5,6))
    p.add_argument("--out",type=base.Path,default=HERE/"sensitivity")
    args=p.parse_args()
    cross(args.num,args.out)
