"""Check archived baselines and compute pooled comparisons from run.py outputs."""
import csv
import json
import math
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
SOURCE = HERE.parents[2] / "sim/results/v5_ch1/exp2_summary.csv"
DIR = Path(sys.argv[1]) if len(sys.argv) > 1 else HERE
with SOURCE.open(encoding="utf-8-sig") as f:
    archive = {(r["stream"], r["policy"]): r for r in csv.DictReader(f)}

records = []
checks = 0
for i in (4, 5, 6):
    stream = f"v1_test_{i}"
    rec = json.loads((DIR / (stream + ".json")).read_text(encoding="utf-8"))
    assert rec["stream"] == stream and rec["seed"] == 42 and not rec["shadow"]
    runs = rec["runs"]
    for label in ("ind", "path", "blend"):
        run = runs[label]
        assert run["variant"] == label and run["stream"] == stream
        assert run["n_requests"] == 15000 and run["budget_bytes"] == 1064695
        assert math.isclose(run["fg_sum_ms"]/15000, run["fg_mean_ms"], abs_tol=0.00501)
        if label != "blend":
            old = archive[stream, run["base_policy"]]
            flat = {**run, **run["calls"], **run["scheduler_mgmt"],
                    **{f"final_{k}_bytes": v for k, v in run["final_pool_bytes"].items()}}
            for k, v in old.items():
                if k in ("policy", "stream", "mgmt_overhead_ms_total", "shadow_audit_overhead_ms_total"):
                    continue
                assert float(v) == flat[k], (stream, label, k, v, flat[k])
                checks += 1
            p = rec["blend_vs"][label]
            assert math.isclose(p["gained_ms"]-p["lost_ms"], run["fg_sum_ms"]-runs["blend"]["fg_sum_ms"], abs_tol=1e-5)
            assert p["saved_answers"]-p["extra_answers"] == run["calls"]["resp_llm_calls"]-runs["blend"]["calls"]["resp_llm_calls"]
    records.append(rec)

print("Archived numeric fields matched:", checks)
print("stream method mean p95 accuracy% unsafe% mgmt_ms/req plan rag act resp")
for i in (0, 1, 2, None):
    subset = records if i is None else [records[i]]
    for label in ("ind", "path", "blend"):
        rr = [rec["runs"][label] for rec in subset]
        n = sum(r["n_requests"] for r in rr)
        mean = sum(r["fg_sum_ms"] for r in rr) / n
        p95 = sum(r["fg_p95_ms"] for r in rr) / len(rr)
        acc, unsafe = [100*sum(round(r[k]*r["n_requests"]/100) for r in rr)/n
                       for k in ("accuracy_pct", "unsafe_reuse_rate_pct")]
        mgmt = sum(r["scheduler_mgmt"]["mgmt_overhead_ms_total"] for r in rr) / n
        print(subset[0]["stream"] if i is not None else "overall", label,
              f"{mean:.5f} {p95:.4f} {acc:.5f} {unsafe:.5f} {mgmt:.4f}",
              *(sum(r["calls"][key] for r in rr) for key in rr[0]["calls"]))
    for label in ("ind", "path"):
        pp = [rec["blend_vs"][label] for rec in subset]
        p = {k: sum(r[k] for r in pp) for k in pp[0]}
        total = sum(rec["runs"][label]["fg_sum_ms"] for rec in subset)
        net = p["gained_ms"]-p["lost_ms"]
        print("blend vs", label, f"saved {net/n:.5f} ms {100*net/total:.5f}%", p)
