"""Run Fifth-Draft Ch1 Stage 1 Simulations: Exp 1 (6 new runs) & Exp 2 (15 new runs).

Outputs all verified CSV/JSON artifacts under `sim/results/v5_ch1/` without modifying
fourth-draft results or frozen `dataset/` files.
"""
from __future__ import annotations

import argparse
import csv
import dataclasses
import json
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path
from typing import Any

from .c4_queue_and_runner import DatasetBundle, SimConfig, run_simulation
from .contracts import load_cost_profile
from .unified_byte_scheduler import (
    calibrate_v5_byte_budget,
    run_v5_byte_simulation,
)

V12_DIR = Path(__file__).resolve().parents[1] / "dataset" / "v1_long_v12"
V4_CSV = Path(__file__).resolve().parent / "results" / "v1_long_v12_clean" / "summary_tables.csv"
V4_RAW_JSONL = Path(__file__).resolve().parent / "results" / "v1_long_v12_clean" / "all_metrics_raw.jsonl"
V4_LOCK = Path(__file__).resolve().parent / "results" / "v1_long_v12_clean" / "preregistered_lock.json"
DEFAULT_OUT = Path(__file__).resolve().parent / "results" / "v5_ch1"
TEST_STREAMS = ("v1_test_4", "v1_test_5", "v1_test_6")
V4_MODES = ("exact_only", "ungated_semantic", "fixed_cosine", "route_y_c1")

EXP2_POLICIES = (
    "fixed_quota_path_v5",
    "unified_independent_v5",
    "unified_lru_v5",
    "unified_path_no_pclean_v5",
    "unified_path_full_v5",
)


def _dround(val: float | Decimal, places: int = 4) -> float:
    q = Decimal(10) ** (-places)
    return float(Decimal(str(val)).quantize(q, rounding=ROUND_HALF_UP))


def _per100(count: int, n_req: int, places: int = 4) -> float:
    if n_req <= 0:
        return 0.0
    val = (Decimal(count) * Decimal(100)) / Decimal(n_req)
    return _dround(val, places)


def _load_v4_c1_baselines() -> list[dict[str, Any]]:
    rows = []
    with V4_CSV.open("r", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            if (
                r.get("suite") == "C1"
                and r.get("model_slot") == "gemma-4-26b-a4b"
                and r.get("rag_mode") == "gpu_100k"
                and r.get("tier") == "0.25"
            ):
                rows.append(r)
    return rows


def _load_v4_c1_raw_jsonl() -> dict[tuple[str, str], dict[str, Any]]:
    out: dict[tuple[str, str], dict[str, Any]] = {}
    if not V4_RAW_JSONL.is_file():
        return out
    for line in V4_RAW_JSONL.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        rec = json.loads(line)
        cfg = rec.get("config", {})
        if (
            rec.get("suite") == "C1"
            and cfg.get("model_slot") == "gemma-4-26b-a4b"
            and cfg.get("rag_mode") == "gpu_100k"
            and float(cfg.get("tier", 0.0)) == 0.25
        ):
            out[(cfg["c1_mode"], cfg["stream"])] = rec
    return out


def _extract_exp1_row(res: dict[str, Any], label: str, calib_pct: float) -> dict[str, Any]:
    rc = res["raw_counts"]
    n_req = int(rc["n_requests"])
    e_hits = int(rc["resp_exact_hits"])
    s_hits = int(rc["resp_sem_hits"])
    s_tp = int(rc["resp_sem_tp"])
    u_cnt = int(rc["unsafe_reuses"])
    sil_cnt = int(rc["silent_stale_hits"])
    ks_cnt = int(rc["known_stale_hits"])

    safe_total = _per100(e_hits + s_hits - u_cnt, n_req, 4)
    safe_sem = _per100(s_tp, n_req, 4)
    total_misuse = _per100(u_cnt, n_req, 4)
    silent_misuse = _per100(sil_cnt, n_req, 4)
    other_misuse = _per100(max(0, u_cnt - sil_cnt), n_req, 4)
    known_stale = _per100(ks_cnt, n_req, 4)
    lw = res.get("lightweight_feedback", {})
    return {
        "strategy": label,
        "c1_mode": res["config"]["c1_mode"],
        "stream": res["config"]["stream"],
        "calibration_full_gold_pct": round(calib_pct, 4),
        "n_requests": n_req,
        "resp_exact_hits": e_hits,
        "resp_sem_hits": s_hits,
        "resp_sem_tp": s_tp,
        "unsafe_reuses": u_cnt,
        "silent_stale_hits": sil_cnt,
        "known_stale_hits": ks_cnt,
        "safe_reuse_per100": safe_total,
        "safe_sem_reuse_per100": safe_sem,
        "total_misuse_per100": total_misuse,
        "silent_stale_per100": silent_misuse,
        "other_misuse_per100": other_misuse,
        "known_stale_per100": known_stale,
        "fg_mean_ms": res["fg_mean_ms"],
        "fg_p95_ms": res["fg_p95_ms"],
        "delta_acc_ucb_pct": res["delta_acc_ucb_pct"],
        "accuracy_pct": res["accuracy_pct"],
        "good_requests": int(rc.get("good_requests", res.get("good_requests", 0))),
        "fg_mean_ms_exact": res.get("raw_metrics", {}).get("fg_mean_ms_exact", res["fg_mean_ms"]),
        "fg_p95_ms_exact": res.get("raw_metrics", {}).get("fg_p95_ms_exact", res["fg_p95_ms"]),
        "delta_acc_ucb_pct_exact": res.get("raw_metrics", {}).get("delta_acc_ucb_pct_exact", res["delta_acc_ucb_pct"]),
        "accuracy_pct_exact": res.get("raw_metrics", {}).get("accuracy_pct_exact", res["accuracy_pct"]),
        "feedback_judgable": lw.get("judgable_count", 0) if label == "v5_lightweight_feedback" else None,
        "feedback_skipped": lw.get("skipped_count", 0) if label == "v5_lightweight_feedback" else None,
        "feedback_inconsistent": lw.get("inconsistent_count", 0) if label == "v5_lightweight_feedback" else None,
        "feedback_coverage_pct": lw.get("coverage_pct") if label == "v5_lightweight_feedback" else None,
        "feedback_flips_reject_to_allow": lw.get("flips_reject_to_allow", 0) if label == "v5_lightweight_feedback" else None,
        "feedback_flips_allow_to_reject": lw.get("flips_allow_to_reject", 0) if label == "v5_lightweight_feedback" else None,
        "feedback_total_flips": lw.get("total_flips", 0) if label == "v5_lightweight_feedback" else None,
    }


def _legacy_frozen_row(r: dict[str, Any], raw_rec: dict[str, Any] | None) -> dict[str, Any]:
    n_req = int(raw_rec["n_requests"]) if raw_rec else 15000
    h = raw_rec["hits"] if raw_rec else {}
    e_hits = int(h.get("resp_exact", 0))
    s_hits = int(h.get("resp_sem", 0))
    s_tp = int(h.get("resp_sem_tp", 0))
    u_cnt = int(h.get("resp_sem_unsafe", 0)) + round(float(r["silent_stale_hit_rate_pct"]) * n_req / 100.0) if not raw_rec else None
    if raw_rec:
        u_cnt = round(float(r["unsafe_reuse_rate_pct"]) * n_req / 100.0)
        sil_cnt = round(float(r["silent_stale_hit_rate_pct"]) * n_req / 100.0)
        ks_cnt = int(raw_rec.get("known_stale_hits", 0))
    else:
        sil_cnt = 0
        ks_cnt = 0
    return {
        "strategy": f"v4_{r['c1_mode']}",
        "c1_mode": r["c1_mode"],
        "stream": r["stream"],
        "calibration_full_gold_pct": 70.0,
        "n_requests": n_req,
        "resp_exact_hits": e_hits,
        "resp_sem_hits": s_hits,
        "resp_sem_tp": s_tp,
        "unsafe_reuses": u_cnt,
        "silent_stale_hits": sil_cnt,
        "known_stale_hits": ks_cnt,
        "safe_reuse_per100": _per100(e_hits + s_hits - u_cnt, n_req, 4) if raw_rec else None,
        "safe_sem_reuse_per100": _per100(s_tp, n_req, 4) if raw_rec else None,
        "total_misuse_per100": float(r["unsafe_reuse_rate_pct"]),
        "silent_stale_per100": float(r["silent_stale_hit_rate_pct"]),
        "other_misuse_per100": _per100(max(0, u_cnt - sil_cnt), n_req, 4) if raw_rec else None,
        "known_stale_per100": float(r["known_stale_hit_rate_pct"]),
        "fg_mean_ms": float(r["fg_mean_ms"]),
        "fg_p95_ms": float(r["fg_p95_ms"]),
        "delta_acc_ucb_pct": float(r["delta_acc_ucb_pct"]),
        "accuracy_pct": float(r["accuracy_pct"]),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Run Fifth-Draft Exp 1 & Exp 2 simulations.")
    parser.add_argument("--out-dir", type=Path, default=DEFAULT_OUT)
    parser.add_argument("--skip-v4-audit", action="store_true")
    parser.add_argument("--only-exp1", action="store_true")
    parser.add_argument("--only-exp2", action="store_true")
    parser.add_argument("--exp2-policies", default="", help="Optional comma-separated subset of EXP2_POLICIES to rerun & merge")
    args = parser.parse_args()
    if args.only_exp1 and args.only_exp2:
        raise SystemExit("Cannot set both --only-exp1 and --only-exp2")
    run_exp1 = not args.only_exp2
    run_exp2 = not args.only_exp1

    out_dir: Path = args.out_dir
    out_dir.mkdir(parents=True, exist_ok=True)
    summary_path = out_dir / "summary_report.json"
    existing_summary: dict[str, Any] = {}
    if summary_path.is_file():
        try:
            existing_summary = json.loads(summary_path.read_text(encoding="utf-8"))
        except Exception:
            existing_summary = {}

    bundle = DatasetBundle(V12_DIR)
    v4_lock = json.loads(V4_LOCK.read_text(encoding="utf-8"))
    hp = v4_lock["locked_hyperparams"]
    prof_key = "gemma-4-26b-a4b|gpu_100k"
    cost_g_gpu = load_cost_profile("gemma-4-26b-a4b", "gpu_100k", "prod_c1")
    calib_head_pct = round(cost_g_gpu.repair_gold_acc_full * 100.0, 4)
    d_slo_g_gpu = float(v4_lock["d_slo_ms_by_profile"][prof_key])
    common_v4_kwargs = dict(
        model_slot="gemma-4-26b-a4b",
        rag_mode="gpu_100k",
        act_mode="prod_c1",
        capacity_tier=0.25,
        c2_policy="route_y_c2",
        c3_policy="lazy_ondemand",
        tau_cls=hp["tau_cls"],
        decay_gamma=hp["decay_gamma"],
        bg_queue_mode="preemptible_idle",
        use_queue_c4=True,
        arrival_compression=float(v4_lock["operational_compression"]),
        d_slo_ms=d_slo_g_gpu,
        fixed_eval_window_s=float(v4_lock["fixed_eval_window_s"]),
        snapshot_boundaries_s=tuple(v4_lock["snapshot_boundaries_s"]),
        budget_rate_ms_per_s=float(hp["budget_rate_ms_per_s_by_profile"][prof_key]),
        bucket_cap_ms=float(hp["round_budget_ms_by_profile"][prof_key]),
        seed=42,
    )

    audit_diffs: list[dict[str, Any]] = existing_summary.get("v4_audit", [])
    calib_ablation: list[dict[str, Any]] = existing_summary.get("v4_calibration_ablation", [])
    v4_frozen_legacy_rows: list[dict[str, Any]] = existing_summary.get("v4_frozen_legacy_rows", [])
    exp1_rows: list[dict[str, Any]] = existing_summary.get("exp1_rows", [])

    exp1_unrounded_rows: list[dict[str, Any]] = existing_summary.get("exp1_unrounded_rows", [])
    exp1_single_round_means: dict[str, Any] = existing_summary.get("exp1_single_round_means", {})

    if run_exp1:
        # 1. Option 2A 3-layer audit & unified-calibration simulation over ALL 4 v4 baselines (12 runs)
        v4_rows = _load_v4_c1_baselines()
        v4_raw_map = _load_v4_c1_raw_jsonl()
        v4_frozen_legacy_rows = [
            _legacy_frozen_row(r, v4_raw_map.get((r["c1_mode"], r["stream"])))
            for r in v4_rows
            if r["c1_mode"] in V4_MODES
        ]

        v4_head_results: dict[tuple[str, str], dict[str, Any]] = {}
        audit_diffs = []
        for cm in V4_MODES:
            for s in TEST_STREAMS:
                res = run_simulation(
                    bundle,
                    SimConfig(stream_name=s, c1_mode=cm, **common_v4_kwargs),
                    cost=cost_g_gpu,
                )
                v4_head_results[(cm, s)] = res

        if not args.skip_v4_audit:
            v4_by_key = {(r["c1_mode"], r["stream"]): r for r in v4_rows}
            # Layer 1: Online trajectory exact identity (12/12) vs all_metrics_raw.jsonl + summary_tables.csv
            for cm in V4_MODES:
                for s in TEST_STREAMS:
                    res = v4_head_results[(cm, s)]
                    ref_csv = v4_by_key[(cm, s)]
                    ref_raw = v4_raw_map[(cm, s)]
                    h_sim = res["hits"]
                    h_raw = ref_raw["hits"]
                    hits_exact = (
                        h_sim["resp_exact"] == h_raw["resp_exact"]
                        and h_sim["resp_sem"] == h_raw["resp_sem"]
                        and h_sim["resp_sem_tp"] == h_raw["resp_sem_tp"]
                        and h_sim["resp_sem_unsafe"] == h_raw["resp_sem_unsafe"]
                        and h_sim["plan"] == h_raw["plan"]
                        and h_sim["rag"] == h_raw["rag"]
                        and h_sim["act"] == h_raw["act"]
                        and res["known_stale_hits"] == ref_raw["known_stale_hits"]
                    )
                    online_exact = (
                        hits_exact
                        and abs(res["fg_mean_ms"] - float(ref_csv["fg_mean_ms"])) < 0.05
                        and abs(res["fg_p95_ms"] - float(ref_csv["fg_p95_ms"])) < 0.05
                        and abs(res["unsafe_reuse_rate_pct"] - float(ref_csv["unsafe_reuse_rate_pct"])) < 1e-4
                        and abs(res["silent_stale_hit_rate_pct"] - float(ref_csv["silent_stale_hit_rate_pct"])) < 1e-4
                    )
                    audit_diffs.append({
                        "c1_mode": cm,
                        "stream": s,
                        "fg_mean_ms_sim": res["fg_mean_ms"],
                        "fg_mean_ms_v4csv": float(ref_csv["fg_mean_ms"]),
                        "fg_p95_ms_sim": res["fg_p95_ms"],
                        "fg_p95_ms_v4csv": float(ref_csv["fg_p95_ms"]),
                        "unsafe_pct_sim": res["unsafe_reuse_rate_pct"],
                        "unsafe_pct_v4csv": float(ref_csv["unsafe_reuse_rate_pct"]),
                        "accuracy_pct_head": res["accuracy_pct"],
                        "accuracy_pct_v4csv": float(ref_csv["accuracy_pct"]),
                        "ucb_head": res["delta_acc_ucb_pct"],
                        "ucb_v4csv": float(ref_csv["delta_acc_ucb_pct"]),
                        "hits_exact": hits_exact,
                        "online_exact_match": online_exact,
                    })
            assert all(d["online_exact_match"] for d in audit_diffs), f"v4 online audit mismatch: {audit_diffs}"
            print("[PASS Exp1-Audit Layer 1] 12/12 historical baseline online trajectories & hit counts match identically")

            # Layer 2: Mandatory single-variable calibration ablation (repair_gold_acc_full = 0.70)
            cost_legacy_070 = dataclasses.replace(cost_g_gpu, repair_gold_acc_full=0.70)
            calib_ablation = []
            for cm in V4_MODES:
                for s in TEST_STREAMS:
                    res_070 = run_simulation(
                        bundle,
                        SimConfig(stream_name=s, c1_mode=cm, **common_v4_kwargs),
                        cost=cost_legacy_070,
                    )
                    ref_csv = v4_by_key[(cm, s)]
                    acc_diff = abs(res_070["accuracy_pct"] - float(ref_csv["accuracy_pct"]))
                    ucb_diff = abs(res_070["delta_acc_ucb_pct"] - float(ref_csv["delta_acc_ucb_pct"]))
                    calib_match = (acc_diff <= 1e-3) and (ucb_diff <= 1e-3)
                    calib_ablation.append({
                        "c1_mode": cm,
                        "stream": s,
                        "accuracy_pct_070": res_070["accuracy_pct"],
                        "accuracy_pct_v4csv": float(ref_csv["accuracy_pct"]),
                        "ucb_070": res_070["delta_acc_ucb_pct"],
                        "ucb_v4csv": float(ref_csv["delta_acc_ucb_pct"]),
                        "calibration_match": calib_match,
                    })
            assert all(c["calibration_match"] for c in calib_ablation), f"0.70 calibration ablation mismatch: {calib_ablation}"
            print("[PASS Exp1-Audit Layer 2] 12/12 legacy 0.70 calibration ablation reproduces accuracy & UCB identically")

        # Layer 3: Unified HEAD-calibration Exp 1 main table (6 strategies x 3 streams = 18 rows)
        exp1_unrounded_rows = []
        exp1_rows = []
        csv_omit = {"good_requests", "fg_mean_ms_exact", "fg_p95_ms_exact", "delta_acc_ucb_pct_exact", "accuracy_pct_exact"}
        for cm in V4_MODES:
            label = f"v4_{cm}"
            for s in TEST_STREAMS:
                full_row = _extract_exp1_row(v4_head_results[(cm, s)], label, calib_head_pct)
                exp1_unrounded_rows.append(full_row)
                row = {k: v for k, v in full_row.items() if k not in csv_omit}
                exp1_rows.append(row)
                print(
                    f"[Exp1-Unified] {label:23s} | {s} | safe={row['safe_reuse_per100']:.2f} "
                    f"misuse={row['total_misuse_per100']:.4f} fg={row['fg_mean_ms']:.1f}ms "
                    f"acc={row['accuracy_pct']:.3f}% ucb={row['delta_acc_ucb_pct']:.3f}"
                )

        for label, cm in (("v5_structure_only", "structure_only_v5"), ("v5_lightweight_feedback", "lightweight_feedback_v5")):
            for s in TEST_STREAMS:
                res = run_simulation(
                    bundle,
                    SimConfig(stream_name=s, c1_mode=cm, **common_v4_kwargs),
                    cost=cost_g_gpu,
                )
                full_row = _extract_exp1_row(res, label, calib_head_pct)
                exp1_unrounded_rows.append(full_row)
                row = {k: v for k, v in full_row.items() if k not in csv_omit}
                exp1_rows.append(row)
                print(
                    f"[Exp1] {label:23s} | {s} | safe={row['safe_reuse_per100']:.2f} "
                    f"sem_safe={row['safe_sem_reuse_per100']:.2f} misuse={row['total_misuse_per100']:.4f} "
                    f"fg={row['fg_mean_ms']:.1f}ms acc={row['accuracy_pct']:.3f}% ucb={row['delta_acc_ucb_pct']:.3f} "
                    f"fb_cov={row['feedback_coverage_pct']} flips={row['feedback_total_flips']}"
                )

        exp1_single_round_means = {}
        by_st_unr: dict[str, list[dict[str, Any]]] = {}
        for ur in exp1_unrounded_rows:
            by_st_unr.setdefault(ur["strategy"], []).append(ur)
        for st, rs in by_st_unr.items():
            n_tot = sum(int(x["n_requests"]) for x in rs)
            good_tot = sum(int(x["good_requests"]) for x in rs)
            exp1_single_round_means[st] = {
                "safe_reuse_per100": _per100(sum(int(x["resp_exact_hits"]) + int(x["resp_sem_hits"]) - int(x["unsafe_reuses"]) for x in rs), n_tot, 2),
                "safe_sem_reuse_per100": _per100(sum(int(x["resp_sem_tp"]) for x in rs), n_tot, 2),
                "total_misuse_per100": _per100(sum(int(x["unsafe_reuses"]) for x in rs), n_tot, 4),
                "silent_stale_per100": _per100(sum(int(x["silent_stale_hits"]) for x in rs), n_tot, 4),
                "other_misuse_per100": _per100(sum(int(x["unsafe_reuses"]) - int(x["silent_stale_hits"]) for x in rs), n_tot, 4),
                "accuracy_pct": _dround((Decimal(good_tot) * Decimal(100)) / Decimal(n_tot), 3),
                "fg_mean_ms": _dround(sum((Decimal(str(x["fg_mean_ms_exact"])) for x in rs), Decimal("0")) / Decimal(len(rs)), 2),
                "fg_p95_ms": _dround(sum((Decimal(str(x["fg_p95_ms_exact"])) for x in rs), Decimal("0")) / Decimal(len(rs)), 2),
                "delta_acc_ucb_mean_pct": _dround(sum((Decimal(str(x["delta_acc_ucb_pct_exact"])) for x in rs), Decimal("0")) / Decimal(len(rs)), 3),
            }

        with (out_dir / "exp1_table1_1.csv").open("w", encoding="utf-8", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=list(exp1_rows[0].keys()))
            writer.writeheader()
            writer.writerows(exp1_rows)

    budget_lock = existing_summary.get("budget_lock", {})
    exp2_rows: list[dict[str, Any]] = existing_summary.get("exp2_rows", [])
    exp2_audits: dict[str, Any] = existing_summary.get("exp2_decision_audit", {})

    if run_exp2:
        selected_pols = [p.strip() for p in args.exp2_policies.split(",") if p.strip()] if args.exp2_policies else list(EXP2_POLICIES)
        unknown_pols = [p for p in selected_pols if p not in EXP2_POLICIES]
        if unknown_pols:
            raise SystemExit(f"Unknown --exp2-policies: {unknown_pols}")

        lock_file = out_dir / "v5_budget_lock.json"
        if args.exp2_policies and lock_file.is_file():
            budget_lock = json.loads(lock_file.read_text(encoding="utf-8"))
        else:
            # 3. Calibrate & lock 25% byte budget strictly on `v1_val_2` peak live working set
            budget_lock = calibrate_v5_byte_budget(
                bundle,
                val_stream_name="v1_val_2",
                budget_fraction=0.25,
                model_slot="gemma-4-26b-a4b",
                rag_mode="gpu_100k",
                act_mode="prod_c1",
                d_slo_ms=d_slo_g_gpu,
            )
        if not args.exp2_policies or "unified_path_full_v5" in selected_pols:
            val_probe = run_v5_byte_simulation(
                bundle,
                stream_name="v1_val_2",
                policy="unified_path_full_v5",
                budget_lock=budget_lock,
                model_slot="gemma-4-26b-a4b",
                rag_mode="gpu_100k",
                act_mode="prod_c1",
                seed=42,
                d_slo_ms=d_slo_g_gpu,
            )
            budget_lock["val_eviction_steps"] = val_probe["scheduler_mgmt"]["eviction_steps"]
            budget_lock["val_committed_eviction_steps"] = val_probe["scheduler_mgmt"].get("committed_eviction_steps", val_probe["scheduler_mgmt"]["eviction_steps"])
            budget_lock["val_pclean_observed_coverage_pct"] = val_probe["scheduler_mgmt"]["pclean_observed_coverage_pct"]
            budget_lock["val_shadow_audit"] = val_probe["shadow_audit"]
            lock_file.write_text(json.dumps(budget_lock, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(
            f"[Exp2-Lock] v1_val_2 peak_live_bytes={budget_lock['peak_live_total_bytes']} "
            f"(dedup_bytes={budget_lock['total_dedup_bytes']}) -> 25% B_max={budget_lock['budget_bytes']} | "
            f"quotas={budget_lock['fixed_pool_quotas_bytes']} | val_evict={budget_lock['val_eviction_steps']}"
        )

        # 4. Run Exp 2 (all or selected policies x 3 streams, merging in policy order)
        new_exp2_by_key: dict[tuple[str, str], dict[str, Any]] = {}
        if args.exp2_policies:
            for r in exp2_rows:
                new_exp2_by_key[(r["policy"], r["stream"])] = r
        else:
            exp2_audits = {}
        for pol in selected_pols:
            for s in TEST_STREAMS:
                res = run_v5_byte_simulation(
                    bundle,
                    stream_name=s,
                    policy=pol,
                    budget_lock=budget_lock,
                    model_slot="gemma-4-26b-a4b",
                    rag_mode="gpu_100k",
                    act_mode="prod_c1",
                    seed=42,
                    d_slo_ms=d_slo_g_gpu,
                )
                row_obj = {
                    "policy": pol,
                    "stream": s,
                    "budget_bytes": res["budget_bytes"],
                    "peak_total_bytes": res["peak_total_bytes"],
                    "final_total_bytes": res["final_total_bytes"],
                    "final_resp_bytes": res["final_pool_bytes"]["resp"],
                    "final_plan_bytes": res["final_pool_bytes"]["plan"],
                    "final_rag_bytes": res["final_pool_bytes"]["rag"],
                    "final_act_bytes": res["final_pool_bytes"]["act"],
                    "fg_mean_ms": res["fg_mean_ms"],
                    "fg_p50_ms": res["fg_p50_ms"],
                    "fg_p95_ms": res["fg_p95_ms"],
                    "act_queue_wait_mean_ms": res["act_queue_wait_mean_ms"],
                    "llm_queue_wait_mean_ms": res["llm_queue_wait_mean_ms"],
                    "accuracy_pct": res["accuracy_pct"],
                    "delta_acc_ucb_pct": res["delta_acc_ucb_pct"],
                    "known_stale_hit_rate_pct": res["known_stale_hit_rate_pct"],
                    "silent_stale_hit_rate_pct": res["silent_stale_hit_rate_pct"],
                    "unsafe_reuse_rate_pct": res["unsafe_reuse_rate_pct"],
                    "resp_exact_hit_rate_pct": res["resp_exact_hit_rate_pct"],
                    "resp_sem_hit_rate_pct": res["resp_sem_hit_rate_pct"],
                    "plan_hit_rate_pct": res["plan_hit_rate_pct"],
                    "rag_bundle_hit_rate_pct": res["rag_bundle_hit_rate_pct"],
                    "act_hit_rate_pct": res["act_hit_rate_pct"],
                    "rag_partial_block_fail_rate_pct": res["rag_partial_block_fail_rate_pct"],
                    "plan_llm_calls": res["calls"]["plan_llm_calls"],
                    "rag_calls": res["calls"]["rag_calls"],
                    "act_calls": res["calls"]["act_calls"],
                    "resp_llm_calls": res["calls"]["resp_llm_calls"],
                    "eviction_steps": res["scheduler_mgmt"]["eviction_steps"],
                    "committed_eviction_steps": res["scheduler_mgmt"].get("committed_eviction_steps", res["scheduler_mgmt"]["eviction_steps"]),
                    "trial_rollbacks": res["scheduler_mgmt"]["trial_rollbacks"],
                    "reval_req_total": res["scheduler_mgmt"]["reval_req_total"],
                    "mgmt_overhead_ms_total": res["scheduler_mgmt"]["mgmt_overhead_ms_total"],
                    "shadow_audit_overhead_ms_total": res["scheduler_mgmt"].get("shadow_audit_overhead_ms_total", 0.0),
                    "stale_rag_removed_total": res["scheduler_mgmt"].get("stale_rag_removed_total", 0),
                    "pclean_observed_coverage_pct": res["scheduler_mgmt"]["pclean_observed_coverage_pct"],
                }
                new_exp2_by_key[(pol, s)] = row_obj
                if pol == "unified_path_full_v5":
                    exp2_audits[s] = res["shadow_audit"]
                print(
                    f"[Exp2] {pol:26s} | {s} | fg_mean={res['fg_mean_ms']:.1f}ms "
                    f"p95={res['fg_p95_ms']:.1f}ms rag_calls={res['calls']['rag_calls']} "
                    f"act_calls={res['calls']['act_calls']} resp_llm={res['calls']['resp_llm_calls']} "
                    f"evict={res['scheduler_mgmt']['eviction_steps']} pclean_cov={res['scheduler_mgmt']['pclean_observed_coverage_pct']:.1f}%"
                )

        exp2_rows = [new_exp2_by_key[(pol, s)] for pol in EXP2_POLICIES for s in TEST_STREAMS if (pol, s) in new_exp2_by_key]

        with (out_dir / "exp2_summary.csv").open("w", encoding="utf-8", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=list(exp2_rows[0].keys()))
            writer.writeheader()
            writer.writerows(exp2_rows)

        (out_dir / "exp2_decision_audit.json").write_text(
            json.dumps(exp2_audits, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )

    summary_path.write_text(
        json.dumps(
            {
                "v4_audit": audit_diffs,
                "v4_calibration_ablation": calib_ablation,
                "v4_frozen_legacy_rows": v4_frozen_legacy_rows,
                "exp1_rows": exp1_rows,
                "exp1_unrounded_rows": exp1_unrounded_rows,
                "exp1_single_round_means": exp1_single_round_means,
                "budget_lock": budget_lock,
                "exp2_rows": exp2_rows,
                "exp2_decision_audit": exp2_audits,
            },
            ensure_ascii=False,
            indent=2,
        ) + "\n",
        encoding="utf-8",
    )
    print(f"Saved requested Stage 1 artifacts (run_exp1={run_exp1}, run_exp2={run_exp2}) to {out_dir}")


if __name__ == "__main__":
    main()
