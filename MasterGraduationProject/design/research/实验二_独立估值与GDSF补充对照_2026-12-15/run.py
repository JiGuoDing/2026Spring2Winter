"""Isolated extra comparisons. Never write to the formal results directory."""
import argparse
import csv
import gzip
import json
import math
from pathlib import Path
import sys
import time
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(ROOT))
from sim.run_v5_experiments import DatasetBundle, V12_DIR, V4_LOCK
import sim.unified_byte_scheduler as u

FORMAL = ROOT / "sim/results/v5_ch1"
POLICIES = {"on": "unified_independent_v5", "off": "unified_path_no_pclean_v5",
            "fixed": "fixed_quota_path_v5", "gdsf": "unified_lru_v5", "cover": "unified_lru_v5"}


class Independent(u.UnifiedByteCache):
    """Reuse the simulator's quota and discount switches, fixing both gain sites."""
    def _marginal_gain_G(self, uid, obj_type, rag_chunks, *, is_present, mode, active_state=None):
        return super()._marginal_gain_G(uid, obj_type, rag_chunks, is_present=is_present,
                                       mode="independent", active_state=active_state)


def check_formal(result):
    with (FORMAL / "exp2_summary.csv").open(encoding="utf-8-sig") as f:
        old, = [r for r in csv.DictReader(f) if r["stream"] == result["stream"]
                and r["policy"] == POLICIES["on"]]
    flat = {**result, **result["scheduler_mgmt"], **result["calls"],
            **{f"final_{k}_bytes": v for k, v in result["final_pool_bytes"].items()}}
    keys = set(old) - {"policy", "stream", "mgmt_overhead_ms_total", "shadow_audit_overhead_ms_total"}
    for k in keys:
        assert float(old[k]) == flat[k], (result["stream"], k, old[k], flat[k])
    return len(keys)


def run_one(label, stream, bundle, out):
    path = out / f"{stream}_{label}"
    if path.with_suffix(".json").exists() or path.with_suffix(".csv.gz").exists():
        raise FileExistsError(path)
    lock = json.loads((FORMAL / "v5_budget_lock.json").read_text(encoding="utf-8"))
    slo = json.loads(V4_LOCK.read_text(encoding="utf-8"))["d_slo_ms_by_profile"]["gemma-4-26b-a4b|gpu_100k"]
    cls = Independent
    if label in ("gdsf", "cover"):
        from gdsf import GDSF, GDSFCover
        cls = GDSF if label == "gdsf" else GDSFCover
    rows = {}
    orig = u.OfflineEvaluator.record_request_outcome

    def observe(self, **kw):
        key = kw["r_raw"]["req_id"]
        assert key not in rows
        prev = self.unsafe_reuses
        ret = orig(self, **kw)
        rows[key] = (kw["fg_ms"], kw["hit_kind"], int(self.accurate_flags[-1]), self.unsafe_reuses - prev)
        return ret

    with patch.object(u, "UnifiedByteCache", cls), patch.object(u.OfflineEvaluator, "record_request_outcome", observe):
        result = u.run_v5_byte_simulation(bundle, stream_name=stream, policy=POLICIES[label],
            budget_lock=lock, model_slot="gemma-4-26b-a4b", rag_mode="gpu_100k",
            act_mode="prod_c1", seed=42, d_slo_ms=float(slo), enable_shadow_audit=False)
    order = [r["req_id"] for r in bundle.get_stream(stream)]
    assert len(order) == len(set(order)) == len(rows) == result["n_requests"] == 15000
    assert len(bundle.get_updates(stream)) == 200
    assert sum(v[1] == "miss" for v in rows.values()) == result["calls"]["resp_llm_calls"]
    assert result["peak_total_bytes"] <= result["budget_bytes"] == 1064695
    if label == "fixed":
        assert all(v <= lock["fixed_pool_quotas_bytes"][k] for k, v in result["peak_pool_bytes"].items())
    if label == "on":
        result["formal_fields_checked"] = check_formal(result)
    if label in ("gdsf", "cover"):
        result["gdsf_checks"] = cls.audit()
    result["simulator_switch"] = result.pop("policy")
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
    parser.add_argument("number", choices=(4,5,6), type=int)
    parser.add_argument("labels", nargs="+", choices=POLICIES)
    parser.add_argument("--out", type=Path, default=HERE / "data")
    args = parser.parse_args()
    out = args.out.resolve()
    assert out.is_relative_to(HERE)
    out.mkdir(exist_ok=True, parents=True)
    stream = f"v1_test_{args.number}"
    bundle = DatasetBundle(V12_DIR)
    for label in args.labels:
        t = time.perf_counter()
        print(stream, label, "start", flush=True)
        r = run_one(label, stream, bundle, out)
        print(stream, label, r["fg_mean_ms"], r["accuracy_pct"], r["unsafe_reuse_rate_pct"],
              r["calls"], "checks", r.get("formal_fields_checked"), round(time.perf_counter()-t,2), flush=True)


if __name__ == "__main__":
    main()
