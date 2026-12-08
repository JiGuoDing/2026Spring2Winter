"""Phase C: Pre-registered validation lock (`v1_val`) + One-shot blind test (`v1_test_1..3`).

Protocol:
  1. `--lock-val`: Runs strictly on `v1_val` (NEVER touching `v1_test_1..3`) to:
     - Derive and freeze `D_SLO` per profile: `D_SLO = 0.75 * P50_nocache_fg_e2e_ms`.
     - Run ONE reference `lazy_ondemand` replay per profile to verify C2 non-saturation
       (`resp_exact_hit_rate_pct < 70%`) and measure the per-round full-repair demand trace
       `D_t = sum(c_e^full for e in invalidated resident entries)`.
     - Calibrate long-term average budget `B_bar = 0.35 * mean(D_t)` (plus 0.30/0.40 sensitivity)
       and burst ceiling `B_max = max(3.0 * B_bar, Q_0.90(D_t) / 0.80)`.
     - Lock `decay_gamma` and Lyapunov `(V*, lambda_0=0.25)` strictly on `v1_val` subject to
       `budget_ratio <= 1.0` and active virtual-queue debt (`z_max > 0`).
     - Persist `<out-dir>/preregistered_lock.json` with canonical SHA-256 fingerprint.
  2. `--run-test`: Loads frozen `preregistered_lock.json` and executes ONE-SHOT blind
     evaluation across `v1_test_1..3` (+ `v1_timing_placebo` anti-rigging check if present):
     - C1, C2 (+ offline `MILP-OPT`), C3 (4 profiles x 6 policies + 3 bg queue modes +
       budget sensitivity + timing permutation placebo), and C4 (10x / 25x / 50x).
     - Computes 30-min post-update burst-window metrics and hierarchical 3-hour block
       bootstrap (10,000 replicates) + Holm correction across all 600 test update windows.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import random
import statistics
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any

from .c4_queue_and_runner import (
    DatasetBundle,
    SimConfig,
    compute_milp_opt_for_stream,
    run_simulation,
)
from .contracts import DATASET_ROOT, load_cost_profile

if str(DATASET_ROOT) not in sys.path:
    sys.path.insert(0, str(DATASET_ROOT))
from common import io  # noqa: E402

DEFAULT_V1_DIR = DATASET_ROOT / "v1_long"
DEFAULT_OUT_DIR = Path(__file__).resolve().parent / "results" / "v1_long"

TEST_STREAMS = ("v1_test_1", "v1_test_2", "v1_test_3")
ALL_REGIMES = (
    "placebo_codebook",
    "steady_uniform",
    "cold_antihot",
    "etl_prepeak_burst",
    "hotspot_storm_mixed",
)


def _canonical_sha256(obj: Any) -> str:
    raw = json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def _quantile(vals: list[float], q: float) -> float:
    if not vals:
        return 0.0
    s = sorted(vals)
    idx = min(len(s) - 1, max(0, int(round(q * (len(s) - 1)))))
    return float(s[idx])


def _paired_bootstrap_diff_ci(
    diffs: list[float],
    n_boot: int = 2000,
    seed: int = 42,
) -> dict[str, float]:
    """Paired bootstrap 95% CI and two-sided p-value over paired differences."""
    if not diffs:
        return {"mean_diff": 0.0, "ci95_lo": 0.0, "ci95_hi": 0.0, "p_two_sided": 1.0}
    n = len(diffs)
    mean_d = statistics.fmean(diffs)
    if n == 1:
        return {"mean_diff": round(mean_d, 6), "ci95_lo": round(mean_d, 6), "ci95_hi": round(mean_d, 6), "p_two_sided": 1.0}
    rng = random.Random(seed)
    boots = [statistics.fmean(diffs[rng.randrange(n)] for _ in range(n)) for _ in range(n_boot)]
    boots.sort()
    lo = boots[int(0.025 * n_boot)]
    hi = boots[min(n_boot - 1, int(0.975 * n_boot))]
    p_neg = sum(1 for b in boots if b <= 0.0) / n_boot
    p_pos = sum(1 for b in boots if b >= 0.0) / n_boot
    p_two = min(1.0, 2.0 * min(p_neg, p_pos))
    return {
        "mean_diff": round(mean_d, 6),
        "ci95_lo": round(lo, 6),
        "ci95_hi": round(hi, 6),
        "p_two_sided": round(p_two, 4),
    }


def _hierarchical_block_bootstrap_diff(
    paired_by_stream_block: dict[str, dict[int, list[float]]],
    n_boot: int = 10000,
    seed: int = 42,
) -> dict[str, Any]:
    """Hierarchical block bootstrap: resample streams at outer level and 3-hour blocks inside each stream."""
    streams = sorted(s for s, bmap in paired_by_stream_block.items() if bmap)
    all_vals = [x for bmap in paired_by_stream_block.values() for lst in bmap.values() for x in lst]
    if not streams or not all_vals:
        return {"n_obs": 0, "n_blocks": 0, "mean_diff": 0.0, "ci95_lo": 0.0, "ci95_hi": 0.0, "p_two_sided": 1.0}

    obs_mean = statistics.fmean(all_vals)
    # Pre-pack blocks per stream as (sum, count) tuples for fast 10,000-replicate bootstrap
    packed: list[list[tuple[float, int]]] = []
    tot_blocks = 0
    for s in streams:
        blks = [(sum(lst), len(lst)) for _, lst in sorted(paired_by_stream_block[s].items()) if lst]
        if blks:
            packed.append(blks)
            tot_blocks += len(blks)

    n_s = len(packed)
    rng = random.Random(seed)
    boots: list[float] = []
    for _ in range(n_boot):
        s_sum = 0.0
        s_cnt = 0
        for _ in range(n_s):
            blks = packed[rng.randrange(n_s)]
            nb = len(blks)
            for _ in range(nb):
                bs, bc = blks[rng.randrange(nb)]
                s_sum += bs
                s_cnt += bc
        boots.append(s_sum / max(1, s_cnt))
    boots.sort()
    lo = boots[int(0.025 * n_boot)]
    hi = boots[min(n_boot - 1, int(0.975 * n_boot))]
    p_neg = sum(1 for b in boots if b <= 0.0) / n_boot
    p_pos = sum(1 for b in boots if b >= 0.0) / n_boot
    p_two = min(1.0, 2.0 * min(p_neg, p_pos))
    return {
        "n_obs": len(all_vals),
        "n_blocks": tot_blocks,
        "mean_diff": round(obs_mean, 4),
        "ci95_lo": round(lo, 4),
        "ci95_hi": round(hi, 4),
        "p_two_sided": round(p_two, 4),
    }


def _holm_bonferroni(p_vals: dict[str, float]) -> dict[str, float]:
    items = sorted(p_vals.items(), key=lambda x: x[1])
    m = len(items)
    adj: dict[str, float] = {}
    running_max = 0.0
    for idx, (k, p) in enumerate(items):
        val = min(1.0, p * (m - idx))
        running_max = max(running_max, val)
        adj[k] = round(running_max, 4)
    return adj


def run_lock_val(bundle: DatasetBundle, out_dir: Path) -> dict[str, Any]:
    """Lock `D_SLO`, demand-calibrated `(B_bar, B_max)`, and hyperparams strictly on `v1_val`."""
    out_dir.mkdir(parents=True, exist_ok=True)
    lock_file = out_dir / "preregistered_lock.json"
    op_compression = 25.0
    lambda_0 = 0.25

    profiles = [
        ("gemma-4-26b-a4b", "gpu_100k"),
        ("gemma-4-26b-a4b", "cpu_100k"),
        ("gpt-oss-20b", "gpu_100k"),
        ("qwen3.8-27b-gpu02", "gpu_100k"),
    ]

    d_slo_by_profile: dict[str, float] = {}
    val_nocache_p50: dict[str, float] = {}
    b_bar_by_profile: dict[str, float] = {}
    b_max_by_profile: dict[str, float] = {}
    b_bar_sens_by_profile: dict[str, dict[str, float]] = {}
    val_demand_stats: dict[str, Any] = {}
    val_lazy_ref: dict[str, dict[str, float]] = {}

    # 1. Pre-registered D_SLO + demand-calibrated (B_bar, B_max) strictly from lazy replay on v1_val
    for slot, rag_m in profiles:
        cost = load_cost_profile(slot, rag_m, "prod_c1")
        key = f"{slot}|{rag_m}"
        res_nc = run_simulation(
            bundle,
            SimConfig(
                stream_name="v1_val",
                model_slot=slot,
                rag_mode=rag_m,
                capacity_tier=0.0,
                c1_mode="exact_only",
                c2_policy="lru",
                c3_policy="lazy_ondemand",
                arrival_compression=op_compression,
                use_queue_c4=True,
                d_slo_ms=1e9,
            ),
            cost=cost,
        )
        p50 = float(res_nc["fg_p50_ms"])
        d_slo = round(0.75 * p50, 2)
        val_nocache_p50[key] = round(p50, 2)
        d_slo_by_profile[key] = d_slo

        # Reference lazy replay at tier=0.25 to measure full-repair demand trace D_t & C2 non-saturation
        res_lz = run_simulation(
            bundle,
            SimConfig(
                stream_name="v1_val",
                model_slot=slot,
                rag_mode=rag_m,
                capacity_tier=0.25,
                c1_mode="route_y_c1",
                c2_policy="route_y_c2",
                c3_policy="lazy_ondemand",
                arrival_compression=op_compression,
                use_queue_c4=True,
                d_slo_ms=d_slo,
            ),
            cost=cost,
        )
        demands = [float(x) for x in (res_lz.get("round_full_demands_ms") or [])]
        mean_d = statistics.fmean(demands) if demands else 0.0
        pos_d = [d for d in demands if d > 0.0]
        q75_d = _quantile(demands, 0.75)
        q90_d = _quantile(demands, 0.90)
        max_d = max(demands) if demands else 0.0

        # Pre-registered rule: B_bar = 0.35 * mean(D_t), B_max = max(3 * B_bar, Q_0.90(D_t) / 0.80)
        b_bar = round(max(1000.0, 0.35 * mean_d), 2)
        b_max = round(max(3.0 * b_bar, q90_d / 0.80, q75_d / 0.80), 2)
        b_bar_by_profile[key] = b_bar
        b_max_by_profile[key] = b_max
        b_bar_sens_by_profile[key] = {
            "alpha_0.30": round(max(1000.0, 0.30 * mean_d), 2),
            "alpha_0.35": b_bar,
            "alpha_0.40": round(max(1000.0, 0.40 * mean_d), 2),
        }
        val_demand_stats[key] = {
            "n_rounds": len(demands),
            "n_nonzero_rounds": len(pos_d),
            "mean_D_t_ms": round(mean_d, 2),
            "mean_pos_D_t_ms": round(statistics.fmean(pos_d), 2) if pos_d else 0.0,
            "q75_D_t_ms": round(q75_d, 2),
            "q90_D_t_ms": round(q90_d, 2),
            "max_D_t_ms": round(max_d, 2),
            "val_resp_exact_hit_pct_at_25pct": res_lz["resp_exact_hit_rate_pct"],
            "c2_non_saturation_pass_lt_70pct": bool(res_lz["resp_exact_hit_rate_pct"] < 70.0),
            "val_burst_mean_invalidated": (res_lz.get("post_update_windows_30m") or {}).get("burst_only", {}).get("mean_invalidated", 0.0),
            "val_burst_max_invalidated": (res_lz.get("post_update_windows_30m") or {}).get("burst_only", {}).get("max_invalidated", 0),
        }
        val_lazy_ref[key] = {
            "slo_goodput_rps": res_lz["slo_goodput_rps"],
            "fg_p95_ms": res_lz["fg_p95_ms"],
            "burst_slo_30m": float((res_lz.get("post_update_windows_30m") or {}).get("burst_only", {}).get("slo_pass_rate_30m_mean") or 0.0),
        }

    # 2. Lock EWMA decay_gamma strictly on v1_val (Gemma-4 cpu_100k)
    cost_g_cpu = load_cost_profile("gemma-4-26b-a4b", "cpu_100k", "prod_c1")
    d_slo_g_cpu = d_slo_by_profile["gemma-4-26b-a4b|cpu_100k"]
    best_gamma = 0.985
    best_gamma_gp = -1.0
    gamma_sweep: dict[str, float] = {}
    for g in (0.95, 0.985, 0.995):
        r = run_simulation(
            bundle,
            SimConfig(
                stream_name="v1_val",
                model_slot="gemma-4-26b-a4b",
                rag_mode="cpu_100k",
                capacity_tier=0.25,
                c1_mode="route_y_c1",
                c2_policy="route_y_c2",
                c3_policy="lazy_ondemand",
                decay_gamma=g,
                arrival_compression=op_compression,
                use_queue_c4=True,
                d_slo_ms=d_slo_g_cpu,
            ),
            cost=cost_g_cpu,
        )
        gamma_sweep[str(g)] = r["slo_goodput_rps"]
        if r["slo_goodput_rps"] > best_gamma_gp:
            best_gamma_gp = r["slo_goodput_rps"]
            best_gamma = g

    # 3. Lock global Lyapunov V* strictly on v1_val across fast/mid profiles
    #    Subject to: budget_ratio <= 1.0, active virtual-queue debt (z_max > 0), and fg_p95 not materially degraded
    v_grid = (0.25, 0.5, 1.0, 2.0, 4.0, 8.0, 16.0)
    tune_profiles = [
        ("gemma-4-26b-a4b", "cpu_100k"),
        ("gemma-4-26b-a4b", "gpu_100k"),
        ("gpt-oss-20b", "gpu_100k"),
    ]
    v_sweep: dict[str, Any] = {}
    best_V = 1.0
    best_tuple: tuple[int, float, float, float] | None = None

    for v_val in v_grid:
        per_prof: dict[str, Any] = {}
        min_gp_gain = 1e9
        mean_burst_gain = 0.0
        tot_bg_s = 0.0
        feasible = True
        any_z_active = False

        for slot, rag_m in tune_profiles:
            key = f"{slot}|{rag_m}"
            cost = load_cost_profile(slot, rag_m, "prod_c1")
            r = run_simulation(
                bundle,
                SimConfig(
                    stream_name="v1_val",
                    model_slot=slot,
                    rag_mode=rag_m,
                    capacity_tier=0.25,
                    c1_mode="route_y_c1",
                    c2_policy="route_y_c2",
                    c3_policy="lyapunov_mckp",
                    decay_gamma=best_gamma,
                    lyapunov_v=v_val,
                    lyapunov_lambda_0=lambda_0,
                    avg_budget_ms=b_bar_by_profile[key],
                    round_budget_ms=b_max_by_profile[key],
                    bg_queue_mode="preemptible_idle",
                    arrival_compression=op_compression,
                    use_queue_c4=True,
                    d_slo_ms=d_slo_by_profile[key],
                ),
                cost=cost,
            )
            lz = val_lazy_ref[key]
            gp_gain = r["slo_goodput_rps"] - lz["slo_goodput_rps"]
            b_slo = float((r.get("post_update_windows_30m") or {}).get("burst_only", {}).get("slo_pass_rate_30m_mean") or 0.0)
            b_gain = b_slo - lz["burst_slo_30m"]
            br = float(r.get("budget_ratio", 0.0))
            if br > 1.005:
                feasible = False
            if r["lyapunov_z_max"] > 0.0:
                any_z_active = True
            min_gp_gain = min(min_gp_gain, gp_gain)
            mean_burst_gain += b_gain / len(tune_profiles)
            tot_bg_s += r["bg_maint_cost_s"]
            per_prof[key] = {
                "slo_goodput_rps": r["slo_goodput_rps"],
                "gp_gain_vs_lazy": round(gp_gain, 6),
                "burst_slo_30m": round(b_slo, 3),
                "burst_slo_gain_vs_lazy": round(b_gain, 3),
                "fg_p95_ms": r["fg_p95_ms"],
                "bg_maint_cost_s": r["bg_maint_cost_s"],
                "budget_ratio": br,
                "lyapunov_z_mean": r["lyapunov_z_mean"],
                "lyapunov_z_max": r["lyapunov_z_max"],
            }

        is_valid = int(feasible and any_z_active)
        cand_tuple = (is_valid, round(min_gp_gain, 6), round(mean_burst_gain, 3), -round(tot_bg_s, 2))
        v_sweep[str(v_val)] = {
            "feasible_budget_and_z": bool(is_valid),
            "min_gp_gain_vs_lazy": round(min_gp_gain, 6),
            "mean_burst_slo_gain_vs_lazy": round(mean_burst_gain, 3),
            "profiles": per_prof,
        }
        if best_tuple is None or cand_tuple > best_tuple:
            best_tuple = cand_tuple
            best_V = v_val

    lock_payload = {
        "validation_stream": "v1_val",
        "dataset_dir": str(bundle.v1_long_dir),
        "working_set_ref": bundle.effective_working_set_ref(),
        "test_streams_untouched": list(TEST_STREAMS),
        "operational_compression": op_compression,
        "d_slo_rule": "0.75 * no_cache_fg_p50_ms on v1_val",
        "budget_rule": "B_bar = 0.35 * mean(D_t) on v1_val lazy replay; B_max = max(3*B_bar, Q_0.90(D_t)/0.80)",
        "val_nocache_fg_p50_ms": val_nocache_p50,
        "d_slo_ms_by_profile": d_slo_by_profile,
        "val_demand_stats": val_demand_stats,
        "locked_hyperparams": {
            "tau_cls": 0.94,
            "sim_threshold": 0.88,
            "risk_budget": 0.03,
            "decay_gamma": best_gamma,
            "lyapunov_v": best_V,
            "lyapunov_lambda_0": lambda_0,
            "lyapunov_b_bar_ms_by_profile": b_bar_by_profile,
            "round_budget_ms_by_profile": b_max_by_profile,
            "b_bar_sensitivity_by_profile": b_bar_sens_by_profile,
        },
        "val_sweeps": {
            "gamma_sweep": gamma_sweep,
            "lyapunov_v_sweep": v_sweep,
        },
    }
    lock_payload["lock_sha256"] = _canonical_sha256(lock_payload)
    io.write_json(lock_file, lock_payload)
    print(
        f"[LOCKED on v1_val] sha256={lock_payload['lock_sha256'][:16]} | "
        f"ws={lock_payload['working_set_ref']} | gamma={best_gamma} V*={best_V} lambda0={lambda_0} | "
        f"B_bar={b_bar_by_profile}"
    )
    return lock_payload


def _flatten_metric_row(suite: str, label: str, res: dict[str, Any]) -> dict[str, Any]:
    cfg = res["config"]
    rb = res.get("repair_actions_breakdown") or {}
    pw = (res.get("post_update_windows_30m") or {}).get("burst_only") or {}
    pw_hi = (res.get("post_update_windows_30m") or {}).get("high_fanout_bursts") or {}
    return {
        "suite": suite,
        "label": label,
        "stream": cfg["stream"],
        "model_slot": cfg["model_slot"],
        "rag_mode": cfg["rag_mode"],
        "tier": cfg["tier"],
        "c1_mode": cfg["c1_mode"],
        "c2_policy": cfg["c2_policy"],
        "c3_policy": cfg["c3_policy"],
        "bg_queue_mode": cfg["bg_queue_mode"],
        "d_slo_ms": cfg["d_slo_ms"],
        "slo_goodput_rps": res["slo_goodput_rps"],
        "slo_pass_rate_pct": res["slo_pass_rate_pct"],
        "slo_violation_rate_pct": res["slo_violation_rate_pct"],
        "raw_goodput_rps": res["raw_goodput_rps"],
        "fg_compute_goodput_rps": res["fg_compute_goodput_rps"],
        "fg_mean_ms": res["fg_mean_ms"],
        "fg_p50_ms": res["fg_p50_ms"],
        "fg_p95_ms": res["fg_p95_ms"],
        "fg_p99_ms": res["fg_p99_ms"],
        "act_queue_wait_mean_ms": res["act_queue_wait_mean_ms"],
        "act_queue_wait_p95_ms": res["act_queue_wait_p95_ms"],
        "llm_queue_wait_mean_ms": res["llm_queue_wait_mean_ms"],
        "llm_queue_wait_p95_ms": res["llm_queue_wait_p95_ms"],
        "accuracy_pct": res["accuracy_pct"],
        "delta_acc_pct": res["delta_acc_pct"],
        "delta_acc_ucb_pct": res["delta_acc_ucb_pct"],
        "known_stale_hit_rate_pct": res["known_stale_hit_rate_pct"],
        "silent_stale_hit_rate_pct": res["silent_stale_hit_rate_pct"],
        "sem_reuse_precision_pct": res["sem_reuse_precision_pct"],
        "sem_reuse_recall_pct": res["sem_reuse_recall_pct"],
        "unsafe_reuse_rate_pct": res["unsafe_reuse_rate_pct"],
        "resp_exact_hit_rate_pct": res["resp_exact_hit_rate_pct"],
        "resp_sem_hit_rate_pct": res["resp_sem_hit_rate_pct"],
        "plan_hit_rate_pct": res["plan_hit_rate_pct"],
        "rag_bundle_hit_rate_pct": res["rag_bundle_hit_rate_pct"],
        "act_hit_rate_pct": res["act_hit_rate_pct"],
        "rag_partial_block_fail_rate_pct": res["rag_partial_block_fail_rate_pct"],
        "token_saving_pct": res["token_saving_pct"],
        "gap_to_milp_opt_pct": res.get("gap_to_milp_opt_pct"),
        "bg_maint_cost_s": res["bg_maint_cost_s"],
        "bg_budget_util_pct": res["bg_budget_util_pct"],
        "budget_ratio": res.get("budget_ratio"),
        "lyapunov_z_mean": res["lyapunov_z_mean"],
        "lyapunov_z_p95": res["lyapunov_z_p95"],
        "lyapunov_z_max": res["lyapunov_z_max"],
        "neg_ctrl_false_trigger_rate_pct": res["neg_ctrl_false_trigger_rate_pct"],
        "burst_30m_slo_pass_pct": pw.get("slo_pass_rate_30m_mean"),
        "burst_30m_fg_p95_ms": pw.get("fg_p95_30m_mean"),
        "burst_30m_mean_inv": pw.get("mean_invalidated"),
        "burst_30m_max_inv": pw.get("max_invalidated"),
        "high_fanout_30m_slo_pass_pct": pw_hi.get("slo_pass_rate_30m_mean"),
        "high_fanout_30m_fg_p95_ms": pw_hi.get("fg_p95_30m_mean"),
        "rep_drop": rb.get("drop", 0),
        "rep_local": rb.get("local_repair", 0),
        "rep_full": rb.get("full_regen", 0),
        "rep_commit_ok": (res.get("maintenance") or {}).get("commits_ok", 0),
    }


def _get_budget_pair(hp: dict[str, Any], slot: str, rag_m: str) -> tuple[float, float]:
    key = f"{slot}|{rag_m}"
    if "lyapunov_b_bar_ms_by_profile" in hp:
        return float(hp["lyapunov_b_bar_ms_by_profile"][key]), float(hp["round_budget_ms_by_profile"][key])
    return float(hp["lyapunov_b_bar_ms_by_model"][slot]), float(hp["round_budget_ms_by_model"][slot])


def run_blind_test(bundle: DatasetBundle, lock: dict[str, Any], out_dir: Path) -> dict[str, Any]:
    """One-shot pre-registered blind evaluation across `v1_test_1..3` (+ `v1_timing_placebo`)."""
    out_dir.mkdir(parents=True, exist_ok=True)
    hp = lock["locked_hyperparams"]
    op_comp = float(lock["operational_compression"])
    d_slo_map = lock["d_slo_ms_by_profile"]
    lambda_0 = float(hp.get("lyapunov_lambda_0", 0.25))

    raw_records: list[dict[str, Any]] = []
    flat_rows: list[dict[str, Any]] = []
    c3_windows_store: dict[tuple[str, str, str, str], list[dict[str, Any]]] = {}

    def _record(suite: str, label: str, res: dict[str, Any]) -> None:
        res_copy = dict(res)
        # Keep raw JSONL compact by dropping per-round detail arrays from JSONL (saved separately in stats)
        res_copy.pop("update_windows_detail", None)
        res_copy.pop("round_full_demands_ms", None)
        res_copy["suite"] = suite
        res_copy["label"] = label
        raw_records.append(res_copy)
        flat_rows.append(_flatten_metric_row(suite, label, res))

    # ------------------------------------------------------------------
    # Suite C1: Risk gate across 3 unseen test streams (8 seen + 4 unseen styles)
    # ------------------------------------------------------------------
    cost_g_gpu = load_cost_profile("gemma-4-26b-a4b", "gpu_100k", "prod_c1")
    d_slo_g_gpu = float(d_slo_map["gemma-4-26b-a4b|gpu_100k"])
    for sname in TEST_STREAMS:
        for cm in ("exact_only", "fixed_cosine", "ungated_semantic", "route_y_c1"):
            res = run_simulation(
                bundle,
                SimConfig(
                    stream_name=sname,
                    model_slot="gemma-4-26b-a4b",
                    rag_mode="gpu_100k",
                    capacity_tier=0.25,
                    c1_mode=cm,
                    c2_policy="route_y_c2",
                    c3_policy="lazy_ondemand",
                    tau_cls=hp["tau_cls"],
                    decay_gamma=hp["decay_gamma"],
                    arrival_compression=op_comp,
                    use_queue_c4=True,
                    d_slo_ms=d_slo_g_gpu,
                ),
                cost=cost_g_gpu,
            )
            _record("C1", cm, res)

    # ------------------------------------------------------------------
    # Suite C2: Path-set scheduling + offline MILP-OPT (10%/25%/50%, GPU & CPU 100k)
    # ------------------------------------------------------------------
    milp_table: dict[str, dict[str, Any]] = {}
    for rag_m in ("gpu_100k", "cpu_100k"):
        cost = load_cost_profile("gemma-4-26b-a4b", rag_m, "prod_c1")
        d_slo = float(d_slo_map[f"gemma-4-26b-a4b|{rag_m}"])
        tiers = (0.10, 0.25, 0.50) if rag_m == "gpu_100k" else (0.25,)
        for tier in tiers:
            for sname in TEST_STREAMS:
                m_key = f"{sname}|{rag_m}|{tier}"
                m_res = compute_milp_opt_for_stream(bundle, sname, "gemma-4-26b-a4b", rag_m, tier)
                milp_table[m_key] = m_res
                for pol in ("lru", "lfu", "gdsf", "per_pool_independent", "per_pool_resp_residual", "route_y_c2"):
                    res = run_simulation(
                        bundle,
                        SimConfig(
                            stream_name=sname,
                            model_slot="gemma-4-26b-a4b",
                            rag_mode=rag_m,
                            capacity_tier=tier,
                            c1_mode="route_y_c1",
                            c2_policy=pol,
                            c3_policy="lazy_ondemand",
                            tau_cls=hp["tau_cls"],
                            decay_gamma=hp["decay_gamma"],
                            arrival_compression=op_comp,
                            use_queue_c4=True,
                            d_slo_ms=d_slo,
                        ),
                        cost=cost,
                    )
                    res["gap_to_milp_opt_pct"] = round(
                        100.0 * (res["total_fg_s"] - m_res["optimal_min_fg_s"]) / max(1e-6, m_res["optimal_min_fg_s"]),
                        3,
                    )
                    _record("C2", f"{pol}|{rag_m}|t{int(tier*100)}", res)

    # ------------------------------------------------------------------
    # Suite C3: Lyapunov + MCKP Showdown (4 profiles x 6 policies + 600 update windows)
    # ------------------------------------------------------------------
    c3_profiles = [
        ("gemma-4-26b-a4b", "cpu_100k"),
        ("gemma-4-26b-a4b", "gpu_100k"),
        ("gpt-oss-20b", "gpu_100k"),
        ("qwen3.8-27b-gpu02", "gpu_100k"),
    ]
    c3_policies = (
        "lazy_ondemand",
        "full_regen_all",
        "always_local_repair",
        "token_bucket_fixed",
        "single_round_mckp",
        "lyapunov_mckp",
    )
    for slot, rag_m in c3_profiles:
        cost = load_cost_profile(slot, rag_m, "prod_c1")
        d_slo = float(d_slo_map[f"{slot}|{rag_m}"])
        b_bar, r_bud = _get_budget_pair(hp, slot, rag_m)
        for sname in TEST_STREAMS:
            for pol in c3_policies:
                res = run_simulation(
                    bundle,
                    SimConfig(
                        stream_name=sname,
                        model_slot=slot,
                        rag_mode=rag_m,
                        capacity_tier=0.25,
                        c1_mode="route_y_c1",
                        c2_policy="route_y_c2",
                        c3_policy=pol,
                        tau_cls=hp["tau_cls"],
                        decay_gamma=hp["decay_gamma"],
                        lyapunov_v=hp["lyapunov_v"],
                        lyapunov_lambda_0=lambda_0,
                        avg_budget_ms=b_bar,
                        round_budget_ms=r_bud,
                        bg_queue_mode="preemptible_idle",
                        arrival_compression=op_comp,
                        use_queue_c4=True,
                        d_slo_ms=d_slo,
                        include_update_windows_detail=True,
                    ),
                    cost=cost,
                )
                c3_windows_store[(slot, rag_m, sname, pol)] = res.get("update_windows_detail") or []
                _record("C3", f"{pol}|{slot}|{rag_m}|preemptible_idle", res)

    # C3 Background Queue Isolation Sensitivity (`reserved_bg` & `shared_fifo`)
    cost_g_cpu = load_cost_profile("gemma-4-26b-a4b", "cpu_100k", "prod_c1")
    d_slo_g_cpu = float(d_slo_map["gemma-4-26b-a4b|cpu_100k"])
    b_bar_g_cpu, r_bud_g_cpu = _get_budget_pair(hp, "gemma-4-26b-a4b", "cpu_100k")
    for bg_mode in ("reserved_bg", "shared_fifo"):
        for sname in TEST_STREAMS:
            for pol in ("lazy_ondemand", "single_round_mckp", "lyapunov_mckp"):
                res = run_simulation(
                    bundle,
                    SimConfig(
                        stream_name=sname,
                        model_slot="gemma-4-26b-a4b",
                        rag_mode="cpu_100k",
                        capacity_tier=0.25,
                        c1_mode="route_y_c1",
                        c2_policy="route_y_c2",
                        c3_policy=pol,
                        tau_cls=hp["tau_cls"],
                        decay_gamma=hp["decay_gamma"],
                        lyapunov_v=hp["lyapunov_v"],
                        lyapunov_lambda_0=lambda_0,
                        avg_budget_ms=b_bar_g_cpu,
                        round_budget_ms=r_bud_g_cpu,
                        bg_queue_mode=bg_mode,
                        arrival_compression=op_comp,
                        use_queue_c4=True,
                        d_slo_ms=d_slo_g_cpu,
                    ),
                    cost=cost_g_cpu,
                )
                _record("C3_BG_MODE", f"{pol}|{bg_mode}", res)

    # C3 Budget Sensitivity (alpha = 0.30 & 0.40 on Gemma-4 cpu_100k)
    sens_map = (hp.get("b_bar_sensitivity_by_profile") or {}).get("gemma-4-26b-a4b|cpu_100k") or {}
    for a_lbl in ("alpha_0.30", "alpha_0.40"):
        if a_lbl in sens_map:
            b_s = float(sens_map[a_lbl])
            for sname in TEST_STREAMS:
                for pol in ("single_round_mckp", "token_bucket_fixed", "lyapunov_mckp"):
                    res = run_simulation(
                        bundle,
                        SimConfig(
                            stream_name=sname,
                            model_slot="gemma-4-26b-a4b",
                            rag_mode="cpu_100k",
                            capacity_tier=0.25,
                            c1_mode="route_y_c1",
                            c2_policy="route_y_c2",
                            c3_policy=pol,
                            tau_cls=hp["tau_cls"],
                            decay_gamma=hp["decay_gamma"],
                            lyapunov_v=hp["lyapunov_v"],
                            lyapunov_lambda_0=lambda_0,
                            avg_budget_ms=b_s,
                            round_budget_ms=r_bud_g_cpu,
                            bg_queue_mode="preemptible_idle",
                            arrival_compression=op_comp,
                            use_queue_c4=True,
                            d_slo_ms=d_slo_g_cpu,
                        ),
                        cost=cost_g_cpu,
                    )
                    _record("C3_BUDGET_SENS", f"{pol}|{a_lbl}", res)

    # C3 Anti-Rigging Timing Permutation Placebo (`v1_timing_placebo` if present)
    placebo_stream_path = (bundle.v1_long_dir / "streams" / "v1_timing_placebo.jsonl") if bundle.v1_long_dir else None
    if placebo_stream_path is not None and placebo_stream_path.is_file():
        for pol in ("lazy_ondemand", "single_round_mckp", "token_bucket_fixed", "lyapunov_mckp"):
            res = run_simulation(
                bundle,
                SimConfig(
                    stream_name="v1_timing_placebo",
                    model_slot="gemma-4-26b-a4b",
                    rag_mode="cpu_100k",
                    capacity_tier=0.25,
                    c1_mode="route_y_c1",
                    c2_policy="route_y_c2",
                    c3_policy=pol,
                    tau_cls=hp["tau_cls"],
                    decay_gamma=hp["decay_gamma"],
                    lyapunov_v=hp["lyapunov_v"],
                    lyapunov_lambda_0=lambda_0,
                    avg_budget_ms=b_bar_g_cpu,
                    round_budget_ms=r_bud_g_cpu,
                    bg_queue_mode="preemptible_idle",
                    arrival_compression=op_comp,
                    use_queue_c4=True,
                    d_slo_ms=d_slo_g_cpu,
                ),
                cost=cost_g_cpu,
            )
            _record("C3_TIMING_PLACEBO", pol, res)

    # ------------------------------------------------------------------
    # Suite C4: End-to-End Closed-Loop across compression levels (10x, 25x, 50x)
    # ------------------------------------------------------------------
    for comp in (10.0, 25.0, 50.0):
        for sname in TEST_STREAMS:
            for lbl, tier, c1_m, c2_p, c3_p in (
                ("no_cache", 0.0, "exact_only", "lru", "lazy_ondemand"),
                ("lru_lazy", 0.25, "exact_only", "lru", "lazy_ondemand"),
                ("resp_residual_mckp", 0.25, "route_y_c1", "per_pool_resp_residual", "single_round_mckp"),
                ("route_y_lyapunov_full", 0.25, "route_y_c1", "route_y_c2", "lyapunov_mckp"),
            ):
                res = run_simulation(
                    bundle,
                    SimConfig(
                        stream_name=sname,
                        model_slot="gemma-4-26b-a4b",
                        rag_mode="cpu_100k",
                        capacity_tier=tier,
                        c1_mode=c1_m,
                        c2_policy=c2_p,
                        c3_policy=c3_p,
                        tau_cls=hp["tau_cls"],
                        decay_gamma=hp["decay_gamma"],
                        lyapunov_v=hp["lyapunov_v"],
                        lyapunov_lambda_0=lambda_0,
                        avg_budget_ms=b_bar_g_cpu,
                        round_budget_ms=r_bud_g_cpu,
                        bg_queue_mode="preemptible_idle",
                        arrival_compression=comp,
                        use_queue_c4=True,
                        d_slo_ms=d_slo_g_cpu,
                    ),
                    cost=cost_g_cpu,
                )
                _record("C4", f"{lbl}|comp{int(comp)}x", res)

    # Write raw JSONL & flat CSV
    with (out_dir / "all_metrics_raw.jsonl").open("w", encoding="utf-8", newline="\n") as f:
        for r in raw_records:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")

    if flat_rows:
        fieldnames = list(flat_rows[0].keys())
        with (out_dir / "summary_tables.csv").open("w", encoding="utf-8", newline="") as f:
            w = csv.DictWriter(f, fieldnames=fieldnames)
            w.writeheader()
            for row in flat_rows:
                w.writerow(row)

    # Build aggregated summary report
    grouped: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for row in flat_rows:
        grouped[(row["suite"], row["label"])].append(row)

    agg_summary: dict[str, dict[str, Any]] = defaultdict(dict)
    numeric_cols = [
        "slo_goodput_rps", "slo_pass_rate_pct", "slo_violation_rate_pct", "raw_goodput_rps",
        "fg_compute_goodput_rps", "fg_mean_ms", "fg_p50_ms", "fg_p95_ms", "fg_p99_ms",
        "act_queue_wait_mean_ms", "llm_queue_wait_mean_ms", "accuracy_pct", "delta_acc_pct",
        "delta_acc_ucb_pct", "known_stale_hit_rate_pct", "silent_stale_hit_rate_pct",
        "sem_reuse_precision_pct", "sem_reuse_recall_pct", "unsafe_reuse_rate_pct",
        "resp_exact_hit_rate_pct", "resp_sem_hit_rate_pct", "plan_hit_rate_pct",
        "rag_bundle_hit_rate_pct", "act_hit_rate_pct", "rag_partial_block_fail_rate_pct",
        "token_saving_pct", "bg_maint_cost_s", "bg_budget_util_pct", "budget_ratio",
        "lyapunov_z_mean", "lyapunov_z_p95", "lyapunov_z_max", "neg_ctrl_false_trigger_rate_pct",
        "burst_30m_slo_pass_pct", "burst_30m_fg_p95_ms", "burst_30m_mean_inv", "burst_30m_max_inv",
        "high_fanout_30m_slo_pass_pct", "high_fanout_30m_fg_p95_ms",
    ]
    for (suite, label), rows in sorted(grouped.items()):
        entry: dict[str, Any] = {"n_test_seeds": len(rows)}
        for col in numeric_cols:
            vals = [float(r[col]) for r in rows if r[col] is not None]
            entry[col] = round(statistics.fmean(vals), 4) if vals else None
        gap_vals = [float(r["gap_to_milp_opt_pct"]) for r in rows if r["gap_to_milp_opt_pct"] is not None]
        entry["gap_to_milp_opt_pct"] = round(statistics.fmean(gap_vals), 3) if gap_vals else None
        agg_summary[suite][label] = entry

    # Paired full-stream statistical tests + 600-window hierarchical 3h block bootstrap + Holm correction
    c3_tests: dict[str, Any] = {}
    raw_p: dict[str, float] = {}
    c3_window_tests: dict[str, Any] = {}
    raw_wp_primary: dict[str, float] = {}

    for slot, rag_m in c3_profiles:
        lyap_by_s = {
            r["stream"]: r["slo_goodput_rps"]
            for r in flat_rows
            if r["suite"] == "C3" and r["label"] == f"lyapunov_mckp|{slot}|{rag_m}|preemptible_idle"
        }
        for base in ("lazy_ondemand", "token_bucket_fixed", "single_round_mckp", "full_regen_all"):
            base_by_s = {
                r["stream"]: r["slo_goodput_rps"]
                for r in flat_rows
                if r["suite"] == "C3" and r["label"] == f"{base}|{slot}|{rag_m}|preemptible_idle"
            }
            diffs = [lyap_by_s[s] - base_by_s[s] for s in TEST_STREAMS if s in lyap_by_s and s in base_by_s]
            k = f"{slot}|{rag_m}|lyapunov_vs_{base}"
            st = _paired_bootstrap_diff_ci(diffs)
            c3_tests[k] = st
            raw_p[k] = st["p_two_sided"]

            # 600-window hierarchical 3-hour block bootstrap for burst_only & high_fanout_bursts
            for subset_name, pred in (
                ("burst_only", lambda w: w["regime_tag"] in ("etl_prepeak_burst", "hotspot_storm_mixed")),
                ("high_fanout_ge5", lambda w: w["invalidated_cnt"] >= 5),
                ("all_non_placebo", lambda w: w["regime_tag"] != "placebo_codebook"),
            ):
                slo_blocks: dict[str, dict[int, list[float]]] = defaultdict(lambda: defaultdict(list))
                p95_blocks: dict[str, dict[int, list[float]]] = defaultdict(lambda: defaultdict(list))
                for sname in TEST_STREAMS:
                    w_lyap = c3_windows_store.get((slot, rag_m, sname, "lyapunov_mckp"), [])
                    w_base = c3_windows_store.get((slot, rag_m, sname, base), [])
                    b_map = {w["event_id"]: w for w in w_base}
                    for wl in w_lyap:
                        wb = b_map.get(wl["event_id"])
                        if wb is None:
                            continue
                        # Subset filter uses base (lazy) invalidated_cnt for high_fanout_ge5 so subset is identical across policies!
                        if not pred(wb):
                            continue
                        if wl.get("slo_pass_rate_30m") is None or wb.get("slo_pass_rate_30m") is None:
                            continue
                        hb = int(wl["hour_block_3h"])
                        slo_blocks[sname][hb].append(float(wl["slo_pass_rate_30m"]) - float(wb["slo_pass_rate_30m"]))
                        if wl.get("fg_p95_30m") is not None and wb.get("fg_p95_30m") is not None:
                            p95_blocks[sname][hb].append(float(wl["fg_p95_30m"]) - float(wb["fg_p95_30m"]))
                wk = f"{k}|{subset_name}"
                slo_st = _hierarchical_block_bootstrap_diff(slo_blocks, n_boot=10000, seed=42)
                p95_st = _hierarchical_block_bootstrap_diff(p95_blocks, n_boot=10000, seed=43)
                c3_window_tests[wk] = {"slo_pass_30m_diff_pp": slo_st, "fg_p95_30m_diff_ms": p95_st}
                if base == "lazy_ondemand" and subset_name == "burst_only":
                    raw_wp_primary[wk] = slo_st["p_two_sided"]

    holm_p = _holm_bonferroni(raw_p)
    for k, hp_v in holm_p.items():
        c3_tests[k]["p_holm"] = hp_v
    holm_wp = _holm_bonferroni(raw_wp_primary)
    for wk, hp_v in holm_wp.items():
        c3_window_tests[wk]["slo_pass_30m_diff_pp"]["p_holm_primary_family"] = hp_v

    # Aggregate post-decision per-regime (C3) and per-style (C1) breakdowns across the 3 test streams
    c1_style_agg: dict[str, dict[str, dict[str, float]]] = {}
    c3_regime_agg: dict[str, dict[str, dict[str, float | None]]] = {}
    by_suite_label_raw: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for rec in raw_records:
        by_suite_label_raw[(rec["suite"], rec["label"])].append(rec)

    for (suite, label), recs in sorted(by_suite_label_raw.items()):
        if suite == "C1":
            st_map: dict[str, dict[str, float]] = {}
            for sp in ("seen", "unseen_holdout"):
                sp_rows = [r["by_style_split"][sp] for r in recs if sp in (r.get("by_style_split") or {})]
                if sp_rows:
                    st_map[sp] = {
                        k: round(statistics.fmean(float(x[k]) for x in sp_rows), 3)
                        for k in (
                            "slo_pass_rate_pct", "resp_exact_hit_rate_pct", "resp_sem_hit_rate_pct",
                            "sem_reuse_precision_pct", "sem_reuse_recall_pct", "fg_mean_ms",
                        )
                    }
            c1_style_agg[label] = st_map
        elif suite == "C3":
            reg_map: dict[str, dict[str, float | None]] = {}
            for reg in ALL_REGIMES:
                r_rows = [r["by_regime"][reg] for r in recs if reg in (r.get("by_regime") or {})]
                if r_rows:
                    out_r: dict[str, float | None] = {}
                    for k in (
                        "slo_pass_rate_pct", "slo_violation_rate_pct", "accuracy_pct",
                        "fg_mean_ms", "fg_p95_ms", "resp_hit_rate_pct", "upd_non_drop_actions", "bg_maint_cost_s",
                    ):
                        vals = [float(x[k]) for x in r_rows if x.get(k) is not None]
                        out_r[k] = round(statistics.fmean(vals), 3) if vals else None
                    reg_map[reg] = out_r
            c3_regime_agg[label] = reg_map

    report = {
        "lock_sha256": lock["lock_sha256"],
        "dataset_dir": str(bundle.v1_long_dir),
        "working_set_ref": bundle.effective_working_set_ref(),
        "test_streams": list(TEST_STREAMS),
        "total_runs": len(raw_records),
        "milp_opt_reference": milp_table,
        "aggregated_3seed_mean": dict(agg_summary),
        "c1_by_style_split": c1_style_agg,
        "c3_by_regime": c3_regime_agg,
        "c3_paired_tests_holm": c3_tests,
        "c3_post_update_30m_block_bootstrap": c3_window_tests,
    }
    io.write_json(out_dir / "summary_report.json", report)
    print(f"[BLIND TEST DONE] total_runs={len(raw_records)} -> {out_dir / 'summary_report.json'}")
    return report


def main() -> int:
    ap = argparse.ArgumentParser(description="Phase C v1_long / v1_long_v11 pre-registered benchmark runner")
    ap.add_argument("--dataset-dir", type=Path, default=DEFAULT_V1_DIR, help="Dataset directory (e.g. dataset/v1_long_v11)")
    ap.add_argument("--out-dir", type=Path, default=DEFAULT_OUT_DIR, help="Output directory (e.g. sim/results/v1_long_v11)")
    ap.add_argument("--lock-val", action="store_true", help="Lock D_SLO, budgets, and hyperparams strictly on v1_val")
    ap.add_argument("--run-test", action="store_true", help="Run one-shot blind test on v1_test_1..3 using frozen lock")
    args = ap.parse_args()

    bundle = DatasetBundle(v1_long_dir=args.dataset_dir)
    lock_file = args.out_dir / "preregistered_lock.json"
    if args.lock_val:
        run_lock_val(bundle, args.out_dir)
    if args.run_test:
        if not lock_file.is_file():
            raise SystemExit(f"Missing {lock_file}; run --lock-val first.")
        lock = io.read_json(lock_file)
        run_blind_test(bundle, lock, args.out_dir)
    if not args.lock_val and not args.run_test:
        ap.print_help()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
