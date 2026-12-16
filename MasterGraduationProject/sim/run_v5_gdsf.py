"""Official GDSF replay. Each file is created exclusively; use a new output directory."""
import argparse
import csv
import gzip
import json
import math
from pathlib import Path

from .run_v5_experiments import DatasetBundle, V12_DIR, V4_LOCK
from .unified_byte_scheduler import GDSF_POLICIES, run_v5_byte_simulation

FORMAL = Path(__file__).resolve().parent / "results/v5_ch1"
OUT = FORMAL.with_name("v5_gdsf")
POLICIES = (*reversed(GDSF_POLICIES), "unified_lru_v5")


def run_one(label, stream, bundle, out):
    path = out / f"{stream}_{label}"
    if path.with_suffix(".json").exists() or path.with_suffix(".csv.gz").exists():
        raise FileExistsError(path)
    lock = json.loads((FORMAL / "v5_budget_lock.json").read_text(encoding="utf-8"))
    slo = json.loads(V4_LOCK.read_text(encoding="utf-8"))["d_slo_ms_by_profile"]["gemma-4-26b-a4b|gpu_100k"]
    rows = {}
    result = run_v5_byte_simulation(
        bundle, stream_name=stream, policy=label, observations=rows, budget_lock=lock,
        model_slot="gemma-4-26b-a4b", rag_mode="gpu_100k", act_mode="prod_c1",
        seed=42, d_slo_ms=float(slo), enable_shadow_audit=False)
    if label == "fixed_gdsf_avoided":
        for k, cap in lock["fixed_pool_quotas_bytes"].items():
            assert result["peak_pool_bytes"][k] <= cap
    order = [r["req_id"] for r in bundle.get_stream(stream)]
    assert len(order) == len(set(order)) == len(rows) == result["n_requests"] == 15000
    assert len(bundle.get_updates(stream)) == 200
    assert sum(v[1] == "miss" for v in rows.values()) == result["calls"]["resp_llm_calls"]
    assert result["peak_total_bytes"] <= result["budget_bytes"] == 1064695
    result.update(policy=label, seed=42, slo_ms=slo, updates=200, shadow_enabled=False,
                  fg_sum_ms=math.fsum(v[0] for v in rows.values()))
    with gzip.open(path.with_suffix(".csv.gz"), "xt", encoding="utf-8", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["stream_index", "fg_ms", "response", "correct", "unsafe"])
        writer.writerows((i, *rows[k]) for i, k in enumerate(order))
    with path.with_suffix(".json").open("x", encoding="utf-8") as f:
        json.dump(result, f, indent=2, ensure_ascii=False)
    return result


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--stream", choices=(4, 5, 6), type=int)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    args.out.mkdir(exist_ok=True, parents=True)
    bundle = DatasetBundle(V12_DIR)
    for number in ([args.stream] if args.stream else (4, 5, 6)):
        stream = f"v1_test_{number}"
        for policy in POLICIES:
            r = run_one(policy, stream, bundle, args.out)
            print(stream, policy, r["fg_mean_ms"], r["peak_pool_bytes"], flush=True)


if __name__ == "__main__":
    main()
