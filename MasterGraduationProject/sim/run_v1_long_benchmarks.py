"""Phase C: Pre-registered validation lock (`v1_val`) + One-shot blind test (`v1_test_1..3`).

Protocol:
  1. `--lock-val`: Runs strictly on `v1_val` (NEVER touching `v1_test_1..3`) to:
     - Derive and freeze `D_SLO` per model from an explicit pre-registered rule:
       `D_SLO(model, rag_mode) = 0.75 * P50_nocache_fg_e2e_ms` (a hit must beat a
       fresh miss with comfortable margin, whereas synchronous full miss violates SLO
       under queueing load).
     - Lock hyperparameters (`tau_cls`, `decay_gamma`, Lyapunov `V`, `B_bar_ms`, `B_max_round_ms`).
     - Persist `sim/results/v1_long/preregistered_lock.json` with SHA-256 fingerprint.
  2. `--run-test`: Loads frozen `preregistered_lock.json` and executes ONE-SHOT blind
     evaluation across all 3 unseen test streams (`v1_test_1`, `v1_test_2`, `v1_test_3`):
     - C1: `exact_only`, `fixed_cosine`, `ungated_semantic`, `route_y_c1` (seen vs unseen styles).
     - C2: `lru`, `lfu`, `gdsf`, `per_pool_independent`, `per_pool_resp_residual`, `route_y_c2`
           vs offline `MILP-OPT` across capacities `10%/25%/50%` and `gpu_100k`/`cpu_100k`.
     - C3 (Lyapunov Core Showdown): `lazy_ondemand`, `full_regen_all`, `always_local_repair`,
           `token_bucket_fixed`, `single_round_mckp`, `lyapunov_mckp` across all 3 models
           (`Gemma-4` gpu/cpu, `gpt-oss-20b`, `Qwen3.8-27B`), 3 bg queue modes
           (`preemptible_idle`, `reserved_bg`, `shared_fifo`), AND stratified by the 5
           pre-registered regimes (`placebo_codebook`, `steady_uniform`, `cold_antihot`,
           `etl_prepeak_burst`, `hotspot_storm_mixed`).
     - C4: End-to-end closed-loop under diurnal + burst arrivals (multi-compression).
  3. Exports ALL 23 metrics per run to:
     - `sim/results/v1_long/all_metrics_raw.jsonl`
     - `sim/results/v1_long/summary_tables.csv`
     - `sim/results/v1_long/summary_report.json` (with cluster/seed Bootstrap 95% CI + Holm correction).
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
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

V1_LONG_DIR = DATASET_ROOT / "v1_long"
OUT_DIR = Path(__file__).resolve().parent / "results" / "v1_long"
LOCK_FILE = OUT_DIR / "preregistered_lock.json"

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


def _paired_bootstrap_diff_ci(
    diffs: list[float],
    n_boot: int = 2000,
    seed: int = 42,
) -> dict[str, float]:
    """Paired bootstrap 95% CI and two-sided p-value over seed/unit paired differences."""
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


def run_lock_val(bundle: DatasetBundle) -> dict[str, Any]:
    """Lock `D_SLO` and hyperparameters strictly on `v1_val` (zero access to `v1_test_1..3`)."""
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    # 1. Pre-registered D_SLO rule on v1_val no_cache run at operational concurrency compression=25x
    #    (compresses 7 days into realistic active load so diurnal peaks actually stress M/G/4 & LLM queues)
    op_compression = 25.0
    d_slo_by_profile: dict[str, float] = {}
    val_nocache_p50: dict[str, float] = {}

    profiles = [
        ("gemma-4-26b-a4b", "gpu_100k"),
        ("gemma-4-26b-a4b", "cpu_100k"),
        ("gpt-oss-20b", "gpu_100k"),
        ("qwen3.8-27b-gpu02", "gpu_100k"),
    ]
    for slot, rag_m in profiles:
        cost = load_cost_profile(slot, rag_m, "prod_c1")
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
        # Pre-registered rule: D_SLO = 0.75 * no-cache P50 (so cached hits & fast partial hits meet SLO,
        # while synchronous full misses under diurnal burst violate SLO)
        key = f"{slot}|{rag_m}"
        val_nocache_p50[key] = round(p50, 2)
        d_slo_by_profile[key] = round(0.75 * p50, 2)

    # 2. Lock EWMA decay_gamma & Lyapunov (V, B_bar) on v1_val (Gemma-4 cpu_100k)
    cost_g_cpu = load_cost_profile("gemma-4-26b-a4b", "cpu_100k", "prod_c1")
    d_slo_g_cpu = d_slo_by_profile["gemma-4-26b-a4b|cpu_100k"]

    best_gamma = 0.985
    best_gamma_gp = -1.0
    gamma_sweep = {}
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

    best_V = 1.0
    best_lyap_gp = -1.0
    v_sweep = {}
    for v_val in (0.5, 1.0, 2.5, 5.0):
        r = run_simulation(
            bundle,
            SimConfig(
                stream_name="v1_val",
                model_slot="gemma-4-26b-a4b",
                rag_mode="cpu_100k",
                capacity_tier=0.25,
                c1_mode="route_y_c1",
                c2_policy="route_y_c2",
                c3_policy="lyapunov_mckp",
                decay_gamma=best_gamma,
                lyapunov_v=v_val,
                avg_budget_ms=8000.0,
                round_budget_ms=40000.0,
                bg_queue_mode="preemptible_idle",
                arrival_compression=op_compression,
                use_queue_c4=True,
                d_slo_ms=d_slo_g_cpu,
            ),
            cost=cost_g_cpu,
        )
        v_sweep[str(v_val)] = {
            "slo_goodput_rps": r["slo_goodput_rps"],
            "slo_pass_rate_pct": r["slo_pass_rate_pct"],
            "bg_maint_cost_s": r["bg_maint_cost_s"],
            "lyapunov_z_mean": r["lyapunov_z_mean"],
        }
        if r["slo_goodput_rps"] > best_lyap_gp:
            best_lyap_gp = r["slo_goodput_rps"]
            best_V = v_val

    lock_payload = {
        "validation_stream": "v1_val",
        "test_streams_untouched": list(TEST_STREAMS),
        "operational_compression": op_compression,
        "d_slo_rule": "0.75 * no_cache_fg_p50_ms on v1_val",
        "val_nocache_fg_p50_ms": val_nocache_p50,
        "d_slo_ms_by_profile": d_slo_by_profile,
        "locked_hyperparams": {
            "tau_cls": 0.94,
            "sim_threshold": 0.88,
            "risk_budget": 0.03,
            "decay_gamma": best_gamma,
            "lyapunov_v": best_V,
            "lyapunov_b_bar_ms_by_model": {
                "gemma-4-26b-a4b": 8000.0,
                "gpt-oss-20b": 15000.0,
                "qwen3.8-27b-gpu02": 120000.0,
            },
            "round_budget_ms_by_model": {
                "gemma-4-26b-a4b": 40000.0,
                "gpt-oss-20b": 75000.0,
                "qwen3.8-27b-gpu02": 450000.0,
            },
        },
        "val_sweeps": {
            "gamma_sweep": gamma_sweep,
            "lyapunov_v_sweep": v_sweep,
        },
    }
    lock_payload["lock_sha256"] = _canonical_sha256(lock_payload)
    io.write_json(LOCK_FILE, lock_payload)
    print(f"[LOCKED on v1_val] sha256={lock_payload['lock_sha256'][:16]} | gamma={best_gamma} V={best_V} | D_SLO={d_slo_by_profile}")
    return lock_payload


def _flatten_metric_row(suite: str, label: str, res: dict[str, Any]) -> dict[str, Any]:
    cfg = res["config"]
    rb = res.get("repair_actions_breakdown") or {}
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
        "lyapunov_z_mean": res["lyapunov_z_mean"],
        "lyapunov_z_p95": res["lyapunov_z_p95"],
        "lyapunov_z_max": res["lyapunov_z_max"],
        "neg_ctrl_false_trigger_rate_pct": res["neg_ctrl_false_trigger_rate_pct"],
        "rep_drop": rb.get("drop", 0),
        "rep_local": rb.get("local_repair", 0),
        "rep_full": rb.get("full_regen", 0),
        "rep_commit_ok": (res.get("maintenance") or {}).get("commits_ok", 0),
    }


def run_blind_test(bundle: DatasetBundle, lock: dict[str, Any]) -> dict[str, Any]:
    """One-shot pre-registered blind evaluation across `v1_test_1`, `v1_test_2`, `v1_test_3`."""
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    hp = lock["locked_hyperparams"]
    op_comp = float(lock["operational_compression"])
    d_slo_map = lock["d_slo_ms_by_profile"]

    raw_records: list[dict[str, Any]] = []
    flat_rows: list[dict[str, Any]] = []

    def _record(suite: str, label: str, res: dict[str, Any]) -> None:
        res_copy = dict(res)
        res_copy["suite"] = suite
        res_copy["label"] = label
        raw_records.append(res_copy)
        flat_rows.append(_flatten_metric_row(suite, label, res))

    # ------------------------------------------------------------------
    # Suite C1: Risk gate across 3 unseen test streams (12 styles: 8 seen + 4 unseen)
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
    # Suite C3: Lyapunov + MCKP Showdown (3 models × 6 policies + 3 bg queue modes)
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
        b_bar = float(hp["lyapunov_b_bar_ms_by_model"][slot])
        r_bud = float(hp["round_budget_ms_by_model"][slot])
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
                        avg_budget_ms=b_bar,
                        round_budget_ms=r_bud,
                        bg_queue_mode="preemptible_idle",
                        arrival_compression=op_comp,
                        use_queue_c4=True,
                        d_slo_ms=d_slo,
                    ),
                    cost=cost,
                )
                _record("C3", f"{pol}|{slot}|{rag_m}|preemptible_idle", res)

    # C3 Background Queue Isolation Sensitivity (`preemptible_idle` vs `reserved_bg` vs `shared_fifo`)
    cost_g_cpu = load_cost_profile("gemma-4-26b-a4b", "cpu_100k", "prod_c1")
    d_slo_g_cpu = float(d_slo_map["gemma-4-26b-a4b|cpu_100k"])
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
                        avg_budget_ms=float(hp["lyapunov_b_bar_ms_by_model"]["gemma-4-26b-a4b"]),
                        round_budget_ms=float(hp["round_budget_ms_by_model"]["gemma-4-26b-a4b"]),
                        bg_queue_mode=bg_mode,
                        arrival_compression=op_comp,
                        use_queue_c4=True,
                        d_slo_ms=d_slo_g_cpu,
                    ),
                    cost=cost_g_cpu,
                )
                _record("C3_BG_MODE", f"{pol}|{bg_mode}", res)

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
                        avg_budget_ms=float(hp["lyapunov_b_bar_ms_by_model"]["gemma-4-26b-a4b"]),
                        round_budget_ms=float(hp["round_budget_ms_by_model"]["gemma-4-26b-a4b"]),
                        bg_queue_mode="preemptible_idle",
                        arrival_compression=comp,
                        use_queue_c4=True,
                        d_slo_ms=d_slo_g_cpu,
                    ),
                    cost=cost_g_cpu,
                )
                _record("C4", f"{lbl}|comp{int(comp)}x", res)

    # Write raw JSONL & flat CSV
    with (OUT_DIR / "all_metrics_raw.jsonl").open("w", encoding="utf-8", newline="\n") as f:
        for r in raw_records:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")

    if flat_rows:
        fieldnames = list(flat_rows[0].keys())
        with (OUT_DIR / "summary_tables.csv").open("w", encoding="utf-8", newline="") as f:
            w = csv.DictWriter(f, fieldnames=fieldnames)
            w.writeheader()
            for row in flat_rows:
                w.writerow(row)

    # Build aggregated summary report with paired bootstrap CI & Holm correction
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
        "token_saving_pct", "bg_maint_cost_s", "bg_budget_util_pct",
        "lyapunov_z_mean", "lyapunov_z_p95", "lyapunov_z_max", "neg_ctrl_false_trigger_rate_pct",
    ]
    for (suite, label), rows in sorted(grouped.items()):
        entry: dict[str, Any] = {"n_test_seeds": len(rows)}
        for col in numeric_cols:
            vals = [float(r[col]) for r in rows if r[col] is not None]
            entry[col] = round(statistics.fmean(vals), 4) if vals else None
        gap_vals = [float(r["gap_to_milp_opt_pct"]) for r in rows if r["gap_to_milp_opt_pct"] is not None]
        entry["gap_to_milp_opt_pct"] = round(statistics.fmean(gap_vals), 3) if gap_vals else None
        agg_summary[suite][label] = entry

    # Paired statistical tests for C3 (lyapunov_mckp vs lazy_ondemand / token_bucket / single_round_mckp)
    c3_tests: dict[str, Any] = {}
    raw_p: dict[str, float] = {}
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
    holm_p = _holm_bonferroni(raw_p)
    for k, hp_v in holm_p.items():
        c3_tests[k]["p_holm"] = hp_v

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
                        for k in ("slo_pass_rate_pct", "resp_exact_hit_rate_pct", "resp_sem_hit_rate_pct",
                                  "sem_reuse_precision_pct", "sem_reuse_recall_pct", "fg_mean_ms")
                    }
            c1_style_agg[label] = st_map
        elif suite == "C3":
            reg_map: dict[str, dict[str, float | None]] = {}
            for reg in ALL_REGIMES:
                r_rows = [r["by_regime"][reg] for r in recs if reg in (r.get("by_regime") or {})]
                if r_rows:
                    out_r: dict[str, float | None] = {}
                    for k in ("slo_pass_rate_pct", "slo_violation_rate_pct", "accuracy_pct",
                              "fg_mean_ms", "fg_p95_ms", "resp_hit_rate_pct", "upd_non_drop_actions", "bg_maint_cost_s"):
                        vals = [float(x[k]) for x in r_rows if x.get(k) is not None]
                        out_r[k] = round(statistics.fmean(vals), 3) if vals else None
                    reg_map[reg] = out_r
            c3_regime_agg[label] = reg_map

    report = {
        "lock_sha256": lock["lock_sha256"],
        "test_streams": list(TEST_STREAMS),
        "total_runs": len(raw_records),
        "milp_opt_reference": milp_table,
        "aggregated_3seed_mean": dict(agg_summary),
        "c1_by_style_split": c1_style_agg,
        "c3_by_regime": c3_regime_agg,
        "c3_paired_tests_holm": c3_tests,
    }
    io.write_json(OUT_DIR / "summary_report.json", report)
    print(f"[BLIND TEST DONE] total_runs={len(raw_records)} -> {OUT_DIR / 'summary_report.json'}")
    return report


def main() -> int:
    ap = argparse.ArgumentParser(description="Phase C v1_long pre-registered benchmark runner")
    ap.add_argument("--lock-val", action="store_true", help="Lock D_SLO and hyperparams strictly on v1_val")
    ap.add_argument("--run-test", action="store_true", help="Run one-shot blind test on v1_test_1..3 using frozen lock")
    args = ap.parse_args()

    bundle = DatasetBundle(v1_long_dir=V1_LONG_DIR)
    if args.lock_val:
        run_lock_val(bundle)
    if args.run_test:
        if not LOCK_FILE.is_file():
            raise SystemExit(f"Missing {LOCK_FILE}; run --lock-val first.")
        lock = io.read_json(LOCK_FILE)
        run_blind_test(bundle, lock)
    if not args.lock_val and not args.run_test:
        ap.print_help()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
