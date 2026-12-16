"""Read-only replay of the three locked streams. Outputs are exclusive-create."""
import argparse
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


class BlendCache(u.UnifiedByteCache):
    def _marginal_gain_G(self, uid, obj_type, rag_chunks, *, is_present, mode, active_state=None):
        path, n = super()._marginal_gain_G(uid, obj_type, rag_chunks, is_present=is_present,
                                           mode=mode, active_state=active_state)
        if mode != "path" or not n or obj_type not in ("plan", "rag", "act"):
            return path, n
        rel = self._relevant_queries_for_item(uid, obj_type, rag_chunks)
        rho = sum(not q.resp_miss_at_arrival for q in rel) / n
        # All three intermediate independent gains are difficulty-invariant in v5.
        independent = self._independent_gain(obj_type)
        return (1 - rho) * independent + rho * path, n


def replay(label, bundle, stream, budget, slo):
    obs = {}
    record = u.OfflineEvaluator.record_request_outcome

    def observe(self, **kw):
        key = kw["r_raw"]["req_id"]
        assert key not in obs
        obs[key] = (kw["fg_ms"], kw["hit_kind"] == "miss")
        return record(self, **kw)

    cls = BlendCache if label == "blend" else u.UnifiedByteCache
    policy = "unified_independent_v5" if label == "ind" else "unified_path_full_v5"
    with patch.object(u, "UnifiedByteCache", cls), patch.object(u.OfflineEvaluator, "record_request_outcome", observe):
        result = u.run_v5_byte_simulation(
            bundle, stream_name=stream, policy=policy, budget_lock=budget,
            model_slot="gemma-4-26b-a4b", rag_mode="gpu_100k", act_mode="prod_c1",
            seed=42, d_slo_ms=slo, enable_shadow_audit=False)
    assert len(obs) == result["n_requests"] == 15000
    assert sum(v[1] for v in obs.values()) == result["calls"]["resp_llm_calls"]
    assert result["peak_total_bytes"] <= result["budget_bytes"]
    result["base_policy"] = result.pop("policy")
    result["variant"] = label
    result["fg_sum_ms"] = math.fsum(v[0] for v in obs.values())
    return result, obs


def paired(blend, ref):
    assert blend.keys() == ref.keys()
    ds = [ref[k][0] - blend[k][0] for k in ref]
    return dict(faster=sum(d > 1e-6 for d in ds), slower=sum(d < -1e-6 for d in ds),
                gained_ms=math.fsum(max(d, 0) for d in ds), lost_ms=math.fsum(max(-d, 0) for d in ds),
                saved_answers=sum(ref[k][1] and not blend[k][1] for k in ref),
                extra_answers=sum(blend[k][1] and not ref[k][1] for k in ref))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("number", choices=(4, 5, 6), type=int)
    parser.add_argument("--out", type=Path, default=HERE)
    args = parser.parse_args()
    stream = f"v1_test_{args.number}"
    args.out.mkdir(parents=True, exist_ok=True)
    target = args.out / (stream + ".json")
    if target.exists():
        raise FileExistsError(target)
    budget = json.loads((ROOT / "sim/results/v5_ch1/v5_budget_lock.json").read_text(encoding="utf-8"))
    slo = float(json.loads(V4_LOCK.read_text(encoding="utf-8"))["d_slo_ms_by_profile"]["gemma-4-26b-a4b|gpu_100k"])
    bundle = DatasetBundle(V12_DIR)
    labels = ["ind", "path", "blend"]
    i = args.number - 4
    runs, logs = {}, {}
    for label in labels[i:] + labels[:i]:
        start = time.perf_counter()
        print(stream, label, "started", flush=True)
        runs[label], logs[label] = replay(label, bundle, stream, budget, slo)
        print(stream, label, runs[label]["fg_mean_ms"], runs[label]["calls"],
              round(time.perf_counter() - start, 2), "s", flush=True)
    pairs = {name: paired(logs["blend"], logs[name]) for name in ("ind", "path")}
    with target.open("x", encoding="utf-8") as f:
        json.dump(dict(stream=stream, seed=42, slo_ms=slo, shadow=False, runs=runs,
                       blend_vs=pairs), f, indent=2, ensure_ascii=False)


if __name__ == "__main__":
    main()
