"""Independent 5-layer read-only consistency auditor for Fifth-Draft Ch1 Experiments 1, 2, 3, and Docs.

Independently recalculates every metric directly from raw JSONL/CSV files without sharing
aggregation helpers from `run_v5_experiments.py` or `project_prod_latency.py`.

Layers:
  1. Calibration provenance & input SHA-256 verification (`repair_v2` 29/30 = 96.6667%)
  2. Exp 1 (6 strategies x 3 streams, feedback conservation, raw integer single-round formulas, 12/12 audits)
  3. Exp 2 (legacy 5 x 3 plus current GDSF 7 x 3, observation and capacity checks)
  4. Exp 3 (162 live + 24 short integrity, 1-to-1 re-scoring, standard medians, 18/14/13 subsets, Decimal projections)
  5. Markdown documents (`第一章_改后初稿_第五版.md`, `第五版第一章_实验设计_2026-12-11.md`, `SESSION_HANDOFF.md`)
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
import sys
from collections import defaultdict
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
ARCHIVE = ROOT / "design/archive/第五版路径估值基线_2026-12-15"


class AuditError(AssertionError):
    """Raised when any invariant across Layers 1–5 fails."""


def _read_csv(path: Path) -> list[dict[str, str]]:
    with path.open("r", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def _req(cond: bool, msg: str) -> None:
    if not cond:
        raise AuditError(msg)


def _dec(v: Any) -> Decimal:
    return Decimal(str(v))


def _qround(val: Decimal, places: int) -> Decimal:
    return val.quantize(Decimal(10) ** (-places), rounding=ROUND_HALF_UP)


def _std_median(vals: list[Decimal]) -> Decimal:
    _req(bool(vals), "Empty list passed to median")
    s = sorted(vals)
    n = len(s)
    m = n // 2
    if n % 2 == 1:
        return s[m]
    return (s[m - 1] + s[m]) / Decimal(2)


def _sha256_json(obj: Any) -> str:
    raw = json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def _strict_one_to_one_score(
    sql_summaries: dict[str, dict[str, str]],
    rag_doc_ids: dict[str, list[str]],
    eval_only: dict[str, Any],
    *,
    v0_doc_ids: set[str] | None = None,
) -> tuple[bool, int, int, list[str]]:
    exp_truth = {t["step_id"]: t["result_hash"] for t in eval_only["truth_target"]}
    exp_rows = {t["step_id"]: _sha256_json(t["rows"]) for t in eval_only["truth_target"]}
    consumed: set[str] = set()
    unmatched: list[str] = []
    matched = 0
    for sid, th in exp_truth.items():
        rh = exp_rows[sid]
        cur = sql_summaries.get(sid)
        if cur is not None and (cur["result_hash"] == th or cur["rows_hash"] == rh):
            matched += 1
            consumed.add(sid)
        else:
            unmatched.append(sid)
    for sid in unmatched:
        th = exp_truth[sid]
        rh = exp_rows[sid]
        c_ex = next((a for a in sorted(sql_summaries) if a not in consumed and sql_summaries[a]["result_hash"] == th), None)
        c_rw = None if c_ex is not None else next(
            (a for a in sorted(sql_summaries) if a not in consumed and sql_summaries[a]["rows_hash"] == rh), None
        )
        ch = c_ex if c_ex is not None else c_rw
        if ch is not None:
            matched += 1
            consumed.add(ch)

    exp_rag = eval_only["expected_doc_hits_target"]
    consumed_rag: set[str] = set()
    unmatched_rag: list[str] = []
    rag_cov = 0
    for sid, edocs in exp_rag.items():
        if sid in rag_doc_ids and set(edocs).issubset(set(rag_doc_ids[sid])):
            rag_cov += 1
            consumed_rag.add(sid)
        else:
            unmatched_rag.append(sid)
    for sid in unmatched_rag:
        edocs = exp_rag[sid]
        cand_r = next(
            (a for a in sorted(rag_doc_ids) if a not in consumed_rag and set(edocs).issubset(set(rag_doc_ids[a]))),
            None,
        )
        if cand_r is not None:
            rag_cov += 1
            consumed_rag.add(cand_r)
    non_base: list[str] = []
    if v0_doc_ids is not None:
        non_base = sorted({d for ds in rag_doc_ids.values() for d in ds if d not in v0_doc_ids})
    passed = (matched == len(exp_truth)) and (rag_cov == len(exp_rag)) and (not non_base)
    return passed, matched, rag_cov, non_base


def _recompute_controlled_short_specs(exp_dir: Path) -> dict[tuple[str, str], dict[str, Any]]:
    if str(exp_dir) not in sys.path:
        sys.path.insert(0, str(exp_dir))
    import exp3_engine as eng  # noqa: WPS433

    contract = json.loads((exp_dir / "SCHEMA_CONTRACT.json").read_text(encoding="utf-8"))
    docs_v0 = [json.loads(l) for l in (exp_dir / "docs" / "docs_v0.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
    docs_by_eid: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for l in (exp_dir / "docs" / "docs_events.jsonl").read_text(encoding="utf-8").splitlines():
        if l.strip():
            d = json.loads(l)
            docs_by_eid[d["event_id"]].append(d)
    exec_obj = eng.Exp3Executor(
        contract=contract,
        docs_v0=docs_v0,
        docs_by_eid=dict(docs_by_eid),
        retriever=eng.MetadataFilteredRetriever(use_onnx=False),
    )
    specs = json.loads((exp_dir / "short_streams.json").read_text(encoding="utf-8"))["streams"]
    comp_map = {"T1": "E01", "T2": "E04", "T5": "E13", "T6": "E16"}
    out: dict[tuple[str, str], dict[str, Any]] = {}
    for sp in specs:
        t_ev = json.loads((exp_dir / "events" / f"{sp['source_event']}.json").read_text(encoding="utf-8"))
        c_ev = json.loads((exp_dir / "events" / f"{comp_map[sp['competing_task']]}.json").read_text(encoding="utf-8"))
        for strat in sp["strategies"]:
            ctrl = exec_obj.run_short_stream(
                stream_spec=sp,
                target_ev=t_ev,
                competing_ev=c_ev,
                retention_strategy=strat,
                mode="controlled",
            )
            out[(sp["stream_id"], strat)] = ctrl
    return out


# ---------------------------------------------------------------------------
# Layer 1: Calibration & Provenance
# ---------------------------------------------------------------------------
def audit_layer1_calibration(root: Path = ROOT) -> dict[str, Any]:
    sum_p = root / "dataset" / "costs" / "repair_v2" / "repair_v2_summary.json"
    prov_p = root / "dataset" / "costs" / "repair_v2" / "repair_v2_rescored_provenance.json"
    raw_p = root / "dataset" / "costs" / "repair_v2" / "repair_v2_gemma-4-26b-a4b.jsonl"
    _req(sum_p.is_file() and prov_p.is_file() and raw_p.is_file(), "Missing repair_v2 calibration files")

    summary = json.loads(sum_p.read_text(encoding="utf-8"))
    prov = json.loads(prov_p.read_text(encoding="utf-8"))
    g_prov = prov["models"]["gemma-4-26b-a4b"]
    g_sum = summary["models"]["gemma-4-26b-a4b"]["strata"]["changed_all_30"]

    raw_sha = hashlib.sha256(raw_p.read_bytes()).hexdigest()
    _req(g_prov["raw_jsonl_sha256"] == raw_sha, "repair_v2_gemma-4-26b-a4b.jsonl SHA-256 mismatch")
    _req(g_prov["new_changed_full_pass"] == 29 and g_prov["n_changed"] == 30, f"Unexpected 29/30 rescore: {g_prov}")
    _req(abs(float(g_prov["new_changed_full_pass_pct"]) - 96.6667) < 1e-4, "Provenance pct != 96.6667")
    _req(abs(float(g_sum["full_gold_num_pass_pct_ci"]["point"]) - 96.6667) < 1e-4, "repair_v2_summary.json reverted from 96.6667%!")
    _req(bool(g_prov.get("matches_repair_v2_summary_json")), "Provenance flag false")
    return {"full_gold_pct": Decimal("96.6667"), "raw_sha256": raw_sha[:12]}


# ---------------------------------------------------------------------------
# Layer 2: Exp 1
# ---------------------------------------------------------------------------
def audit_layer2_exp1(root: Path = ROOT, results_dir: Path | None = None) -> dict[str, Any]:
    rdir = results_dir or (root / "sim" / "results" / "v5_ch1")
    csv_p = rdir / "exp1_table1_1.csv"
    rep_p = rdir / "summary_report.json"
    _req(csv_p.is_file() and rep_p.is_file(), "Missing Exp 1 output files")

    rows = _read_csv(csv_p)
    report = json.loads(rep_p.read_text(encoding="utf-8"))

    # 1. Exact 6 strategies x 3 streams = 18 unique rows, unified calibration
    strats = {"v4_exact_only", "v4_ungated_semantic", "v4_fixed_cosine", "v4_route_y_c1", "v5_structure_only", "v5_lightweight_feedback"}
    streams = {"v1_test_4", "v1_test_5", "v1_test_6"}
    _req(len(rows) == 18, f"Expected 18 Exp 1 rows, got {len(rows)}")
    keys = {(r["strategy"], r["stream"]) for r in rows}
    _req(keys == {(st, sm) for st in strats for sm in streams}, f"Exp 1 key coverage mismatch: {keys}")

    cals = {round(float(r["calibration_full_gold_pct"]), 3) for r in rows}
    _req(len(cals) == 1 and abs(next(iter(cals)) - 96.667) < 0.01, f"Cross-calibration mixing detected in Exp 1: {cals}")

    # 2. v4_audit (12/12 online exact) & v4_calibration_ablation (12/12 0.70 exact)
    audits = report.get("v4_audit", [])
    abls = report.get("v4_calibration_ablation", [])
    _req(len(audits) == 12 and all(a.get("online_exact_match") and a.get("hits_exact") for a in audits), "v4_audit 12/12 online exact match failed")
    _req(len(abls) == 12 and all(a.get("calibration_match") for a in abls), "v4_calibration_ablation 12/12 0.70 match failed")

    # 3. Verify every row's derived per-100 values strictly from raw integers + feedback conservation
    by_strat: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for r in rows:
        n_req = int(r["n_requests"])
        e_hits = int(r["resp_exact_hits"])
        s_hits = int(r["resp_sem_hits"])
        s_tp = int(r["resp_sem_tp"])
        u_cnt = int(r["unsafe_reuses"])
        sil = int(r["silent_stale_hits"])
        ks = int(r["known_stale_hits"])
        _req(n_req == 15000, f"Unexpected n_requests={n_req}")
        _req(ks == 0, f"Non-zero known stale hits in Exp 1: {ks}")

        exp_safe = _qround((Decimal(e_hits + s_hits - u_cnt) * Decimal(100)) / Decimal(n_req), 4)
        exp_sem_safe = _qround((Decimal(s_tp) * Decimal(100)) / Decimal(n_req), 4)
        exp_misuse = _qround((Decimal(u_cnt) * Decimal(100)) / Decimal(n_req), 4)
        exp_sil = _qround((Decimal(sil) * Decimal(100)) / Decimal(n_req), 4)
        exp_oth = _qround((Decimal(u_cnt - sil) * Decimal(100)) / Decimal(n_req), 4)

        _req(_dec(r["safe_reuse_per100"]) == exp_safe, f"{r['strategy']} {r['stream']} safe_reuse mismatch: {r['safe_reuse_per100']} vs {exp_safe}")
        _req(_dec(r["safe_sem_reuse_per100"]) == exp_sem_safe, f"{r['strategy']} {r['stream']} safe_sem mismatch: {r['safe_sem_reuse_per100']} vs {exp_sem_safe}")
        _req(_dec(r["total_misuse_per100"]) == exp_misuse, f"{r['strategy']} {r['stream']} misuse mismatch: {r['total_misuse_per100']} vs {exp_misuse}")
        _req(_dec(r["silent_stale_per100"]) == exp_sil, f"{r['strategy']} {r['stream']} silent mismatch: {r['silent_stale_per100']} vs {exp_sil}")
        _req(_dec(r["other_misuse_per100"]) == exp_oth, f"{r['strategy']} {r['stream']} other mismatch: {r['other_misuse_per100']} vs {exp_oth}")

        if r["strategy"] == "v5_lightweight_feedback":
            j = int(r["feedback_judgable"])
            sk = int(r["feedback_skipped"])
            inc = int(r["feedback_inconsistent"])
            fl_r2a = int(r["feedback_flips_reject_to_allow"])
            fl_a2r = int(r["feedback_flips_allow_to_reject"])
            fl_tot = int(r["feedback_total_flips"])
            cov = _dec(r["feedback_coverage_pct"])
            _req(j + sk == s_hits, f"Feedback conservation failed on {r['stream']}: {j}+{sk} != {s_hits}")
            _req(inc <= j, f"Inconsistent > judgable on {r['stream']}")
            _req(fl_r2a + fl_a2r == fl_tot, f"Flip sum mismatch on {r['stream']}")
            exp_cov = _qround(Decimal(100) * Decimal(j) / Decimal(s_hits), 3)
            _req(cov == exp_cov, f"Coverage pct mismatch on {r['stream']}: {cov} vs {exp_cov}")

        by_strat[r["strategy"]].append(r)

    # Pooled lightweight feedback stats
    lw_rows = by_strat["v5_lightweight_feedback"]
    lw_j = sum(int(x["feedback_judgable"]) for x in lw_rows)
    lw_sk = sum(int(x["feedback_skipped"]) for x in lw_rows)
    lw_s = sum(int(x["resp_sem_hits"]) for x in lw_rows)
    lw_inc = sum(int(x["feedback_inconsistent"]) for x in lw_rows)
    lw_r2a = sum(int(x["feedback_flips_reject_to_allow"]) for x in lw_rows)
    lw_a2r = sum(int(x["feedback_flips_allow_to_reject"]) for x in lw_rows)
    lw_fl = sum(int(x["feedback_total_flips"]) for x in lw_rows)

    means = {}
    unrounded_rows = report.get("exp1_unrounded_rows", [])
    sr_means_rep = report.get("exp1_single_round_means", {})
    by_unr: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for ur in unrounded_rows:
        by_unr[ur["strategy"]].append(ur)

    for st, rs in by_strat.items():
        n_tot = sum(int(x["n_requests"]) for x in rs)
        urs = by_unr.get(st, [])
        if len(urs) == len(rs) and urs and "good_requests" in urs[0]:
            good_tot = sum(int(x["good_requests"]) for x in urs)
            acc_val = float(_qround(Decimal(100) * Decimal(good_tot) / Decimal(n_tot), 3))
            fg_mean_val = float(_qround(sum((_dec(x["fg_mean_ms_exact"]) for x in urs), Decimal("0")) / Decimal(len(urs)), 2))
            fg_p95_val = float(_qround(sum((_dec(x["fg_p95_ms_exact"]) for x in urs), Decimal("0")) / Decimal(len(urs)), 2))
            ucb_val = float(_qround(sum((_dec(x["delta_acc_ucb_pct_exact"]) for x in urs), Decimal("0")) / Decimal(len(urs)), 3))
        else:
            acc_val = float(_qround(sum((_dec(x["accuracy_pct"]) for x in rs), Decimal("0")) / Decimal(len(rs)), 3))
            fg_mean_val = float(_qround(sum((_dec(x["fg_mean_ms"]) for x in rs), Decimal("0")) / Decimal(len(rs)), 2))
            fg_p95_val = float(_qround(sum((_dec(x["fg_p95_ms"]) for x in rs), Decimal("0")) / Decimal(len(rs)), 2))
            ucb_val = float(_qround(sum((_dec(x["delta_acc_ucb_pct"]) for x in rs), Decimal("0")) / Decimal(len(rs)), 3))

        means[st] = {
            "safe_reuse_per100": float(_qround(Decimal(100) * Decimal(sum(int(x["resp_exact_hits"]) + int(x["resp_sem_hits"]) - int(x["unsafe_reuses"]) for x in rs)) / Decimal(n_tot), 2)),
            "safe_sem_reuse_per100": float(_qround(Decimal(100) * Decimal(sum(int(x["resp_sem_tp"]) for x in rs)) / Decimal(n_tot), 2)),
            "total_misuse_per100": float(_qround(Decimal(100) * Decimal(sum(int(x["unsafe_reuses"]) for x in rs)) / Decimal(n_tot), 4)),
            "silent_stale_per100": float(_qround(Decimal(100) * Decimal(sum(int(x["silent_stale_hits"]) for x in rs)) / Decimal(n_tot), 4)),
            "other_misuse_per100": float(_qround(Decimal(100) * Decimal(sum(int(x["unsafe_reuses"]) - int(x["silent_stale_hits"]) for x in rs)) / Decimal(n_tot), 4)),
            "fg_mean_ms": fg_mean_val,
            "fg_p95_ms": fg_p95_val,
            "accuracy_pct": acc_val,
            "delta_acc_ucb_mean_pct": ucb_val,
        }
        if st in sr_means_rep:
            for k_m, v_m in means[st].items():
                if k_m in sr_means_rep[st]:
                    _req(abs(float(sr_means_rep[st][k_m]) - float(v_m)) < 1e-6, f"Single-round mean mismatch for {st}.{k_m}: {v_m} vs {sr_means_rep[st][k_m]}")
    return {
        "rows": rows,
        "means": means,
        "lw_pooled": {
            "resp_sem_hits": lw_s,
            "judgable": lw_j,
            "skipped": lw_sk,
            "inconsistent": lw_inc,
            "pooled_coverage_pct": float(_qround(Decimal(100) * Decimal(lw_j) / Decimal(lw_s), 3)),
            "macro_coverage_pct": float(_qround(sum((_dec(x["feedback_coverage_pct"]) for x in lw_rows), Decimal("0")) / Decimal(3), 3)),
            "flips_reject_to_allow": lw_r2a,
            "flips_allow_to_reject": lw_a2r,
            "total_flips": lw_fl,
        },
    }


# ---------------------------------------------------------------------------
# Layer 3: Exp 2
# ---------------------------------------------------------------------------
def audit_layer3_exp2(root: Path = ROOT, results_dir: Path | None = None) -> dict[str, Any]:
    rdir = results_dir or (root / "sim" / "results" / "v5_ch1")
    csv_p = rdir / "exp2_summary.csv"
    lock_p = rdir / "v5_budget_lock.json"
    aud_p = rdir / "exp2_decision_audit.json"
    _req(csv_p.is_file() and lock_p.is_file() and aud_p.is_file(), "Missing Exp 2 files")

    rows = _read_csv(csv_p)
    lock = json.loads(lock_p.read_text(encoding="utf-8"))
    aud = json.loads(aud_p.read_text(encoding="utf-8"))
    policies = {"fixed_quota_path_v5", "unified_independent_v5", "unified_lru_v5", "unified_path_no_pclean_v5", "unified_path_full_v5"}
    streams = {"v1_test_4", "v1_test_5", "v1_test_6"}
    _req(len(rows) == 15 and {(r["policy"], r["stream"]) for r in rows} == {(p, s) for p in policies for s in streams}, "Exp 2 coverage mismatch")

    bmax = int(lock["budget_bytes"])
    _req(sum(int(v) for v in lock["fixed_pool_quotas_bytes"].values()) == bmax, "Fixed quotas do not sum to B_max")
    by_pol: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for r in rows:
        _req(int(r["budget_bytes"]) == bmax, f"Budget drift in Exp 2 row: {r['budget_bytes']} != {bmax}")
        _req(int(r["peak_total_bytes"]) <= bmax, f"Budget exceeded in {r['policy']} {r['stream']}")
        pool_sum = int(r["final_resp_bytes"]) + int(r["final_plan_bytes"]) + int(r["final_rag_bytes"]) + int(r["final_act_bytes"])
        _req(pool_sum == int(r["final_total_bytes"]), f"Pool bytes sum mismatch in {r['policy']} {r['stream']}")
        _req(float(r["known_stale_hit_rate_pct"]) == 0.0, f"Non-zero known stale in Exp 2 {r['policy']}")
        _req(int(r.get("stale_rag_removed_total", 0)) > 0, f"RAG invalidation inactive in {r['policy']} {r['stream']}!")
        if r["policy"] == "unified_path_full_v5":
            _req(float(r.get("shadow_audit_overhead_ms_total", 0.0)) > 0.0, "Missing positive shadow audit timing isolation")
        by_pol[r["policy"]].append(r)

    audit_pcts: dict[str, dict[str, float]] = {}
    for st in streams:
        a = aud.get(st, {})
        if a:
            audit_pcts[st] = {
                "trial_resp": float(_qround(Decimal(100) * Decimal(a["resp_vs_intermediate_diff"]) / Decimal(max(1, a["resp_vs_intermediate_opportunities"])), 1)),
                "committed_resp": float(_qround(Decimal(100) * Decimal(a["committed_resp_vs_intermediate_diff"]) / Decimal(max(1, a["committed_resp_vs_intermediate_opportunities"])), 1)),
                "shared_chunk": float(_qround(Decimal(100) * Decimal(a["shared_chunk_diff"]) / Decimal(max(1, a["shared_chunk_opportunities"])), 1)),
                "trial_mu": float(_qround(Decimal(100) * Decimal(a["high_mu_reordered"]) / Decimal(max(1, a["high_mu_opportunities"])), 1)),
                "committed_mu": float(_qround(Decimal(100) * Decimal(a["committed_high_mu_reordered"]) / Decimal(max(1, a["committed_high_mu_opportunities"])), 1)),
            }

    means = {}
    for pol, rs in by_pol.items():
        means[pol] = {
            "fg_mean_ms": float(_qround(sum((_dec(x["fg_mean_ms"]) for x in rs), Decimal("0")) / Decimal(3), 2)),
            "fg_p95_ms": float(_qround(sum((_dec(x["fg_p95_ms"]) for x in rs), Decimal("0")) / Decimal(3), 2)),
            "accuracy_pct": float(_qround(sum((_dec(x["accuracy_pct"]) for x in rs), Decimal("0")) / Decimal(3), 3)),
            "mgmt_overhead_ms": float(_qround(sum((_dec(x["mgmt_overhead_ms_total"]) for x in rs), Decimal("0")) / Decimal(3), 1)),
            "shadow_overhead_ms": float(_qround(sum((_dec(x.get("shadow_audit_overhead_ms_total", 0.0)) for x in rs), Decimal("0")) / Decimal(3), 1)),
            "committed_eviction_steps": float(_qround(sum((_dec(x["committed_eviction_steps"]) for x in rs), Decimal("0")) / Decimal(3), 1)),
            "trial_eviction_steps": float(_qround(sum((_dec(x["eviction_steps"]) for x in rs), Decimal("0")) / Decimal(3), 1)),
            "plan_calls": float(_qround(sum((_dec(x["plan_llm_calls"]) for x in rs), Decimal("0")) / Decimal(3), 1)),
            "rag_calls": float(_qround(sum((_dec(x["rag_calls"]) for x in rs), Decimal("0")) / Decimal(3), 1)),
            "act_calls": float(_qround(sum((_dec(x["act_calls"]) for x in rs), Decimal("0")) / Decimal(3), 1)),
            "resp_calls": float(_qround(sum((_dec(x["resp_llm_calls"]) for x in rs), Decimal("0")) / Decimal(3), 1)),
        }
    return {"budget_lock": lock, "means": means, "audit": aud, "audit_pcts": audit_pcts}


# ---------------------------------------------------------------------------
# Layer 4: Exp 3
# ---------------------------------------------------------------------------
def audit_layer4_exp3(
    root: Path = ROOT,
    live_dir: Path | None = None,
    short_dir: Path | None = None,
) -> dict[str, Any]:
    exp_dir = root / "dataset" / "darp_eval" / "exp3_multiscene"
    ldir = live_dir or (exp_dir / "runs" / "live_162_gemma26b_fp8")
    sdir = short_dir or (exp_dir / "runs" / "short_24_gemma26b_fp8")

    live_jsonl = ldir / "runs.jsonl"
    live_sum_csv = ldir / "table1_2_summary.csv"
    live_proj_csv = ldir / "table1_2_prod_projection.csv"
    canon_p = ldir / "canonical_exp3_summary.json"
    short_jsonl = sdir / "short_streams_runs.jsonl"
    short_sum_csv = sdir / "table1_3_short_streams.csv"
    short_proj_csv = sdir / "table1_3_prod_projection.csv"
    for p in (live_jsonl, live_sum_csv, live_proj_csv, canon_p, short_jsonl, short_sum_csv, short_proj_csv):
        _req(p.is_file(), f"Missing Exp 3 artifact: {p}")

    recs = [json.loads(l) for l in live_jsonl.read_text(encoding="utf-8").splitlines() if l.strip()]
    evs = [f"E{i:02d}" for i in range(1, 19)]
    arms = ["Full-Reexec", "DepGraph-Base", "DARP"]
    _req(len(recs) == 162, f"Expected 162 live runs, got {len(recs)}")
    lkeys = {(r["event_id"], str(r["arm"]), int(r["round"])) for r in recs}
    _req(lkeys == {(e, a, rd) for e in evs for a in arms for rd in (1, 2, 3)}, "162-run key grid incomplete or duplicated")

    # Verify strict 1-to-1 re-scoring and total_calls == rag_calls + sql_calls
    events_eval = {e: json.loads((exp_dir / "events" / f"{e}.json").read_text(encoding="utf-8"))["eval_only"] for e in evs}
    for r in recs:
        _req(int(r["total_calls"]) == int(r["rag_calls"]) + int(r["sql_calls"]), f"Call sum mismatch in {r['event_id']} r{r['round']} {r['arm']}")
        _req("sql_step_summaries" in r and "rag_step_doc_ids" in r, f"Missing persisted step evidence in {r['event_id']}")
        _req(isinstance(r["sql_step_summaries"], dict) and isinstance(r["rag_step_doc_ids"], dict), f"Invalid step evidence in {r['event_id']}")
        re_pass, re_sql, re_rag, _ = _strict_one_to_one_score(r["sql_step_summaries"], r["rag_step_doc_ids"], events_eval[r["event_id"]])
        _req(re_pass == bool(r["quality_pass"]) and re_sql == int(r["sql_matched"]) and re_rag == int(r["rag_covered"]),
             f"Re-scoring mismatch on {r['event_id']} r{r['round']} {r['arm']}")

    # Independently reconstruct ALL 18 rows of table1_2_summary.csv from runs.jsonl (plus tie rule)
    tie_cfg = json.loads((exp_dir / "SCHEMA_CONTRACT.json").read_text(encoding="utf-8"))["tie_threshold"]
    by_ev_arm_raw: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    by_ev_rd_raw: dict[tuple[str, int], dict[str, dict[str, Any]]] = defaultdict(dict)
    for r in recs:
        by_ev_arm_raw[(r["event_id"], str(r["arm"]))].append(r)
        by_ev_rd_raw[(r["event_id"], int(r["round"]))][str(r["arm"])] = r
    sum_rows = _read_csv(live_sum_csv)
    _req(len(sum_rows) == 18, "table1_2_summary.csv must have 18 rows")
    for sr in sum_rows:
        ev = sr["event_id"]
        f_r = sorted(by_ev_arm_raw[(ev, "Full-Reexec")], key=lambda x: int(x["round"]))
        b_r = sorted(by_ev_arm_raw[(ev, "DepGraph-Base")], key=lambda x: int(x["round"]))
        d_r = sorted(by_ev_arm_raw[(ev, "DARP")], key=lambda x: int(x["round"]))
        _req(int(sr["full_pass_cnt"]) == sum(1 for x in f_r if x["quality_pass"]), f"{ev} full_pass_cnt mismatch")
        _req(int(sr["base_pass_cnt"]) == sum(1 for x in b_r if x["quality_pass"]), f"{ev} base_pass_cnt mismatch")
        _req(int(sr["darp_pass_cnt"]) == sum(1 for x in d_r if x["quality_pass"]), f"{ev} darp_pass_cnt mismatch")
        _req(int(sr["full_med_calls"]) == int(_std_median([_dec(x["total_calls"]) for x in f_r])), f"{ev} full_med_calls mismatch")
        _req(int(sr["base_med_calls"]) == int(_std_median([_dec(x["total_calls"]) for x in b_r])), f"{ev} base_med_calls mismatch")
        _req(int(sr["darp_med_calls"]) == int(_std_median([_dec(x["total_calls"]) for x in d_r])), f"{ev} darp_med_calls mismatch")
        _req(_dec(sr["full_med_wall_ms"]) == _qround(_std_median([_dec(x["wall_ms"]) for x in f_r]), 2), f"{ev} full_med_wall mismatch")
        _req(_dec(sr["base_med_wall_ms"]) == _qround(_std_median([_dec(x["wall_ms"]) for x in b_r]), 2), f"{ev} base_med_wall mismatch")
        _req(_dec(sr["darp_med_wall_ms"]) == _qround(_std_median([_dec(x["wall_ms"]) for x in d_r]), 2), f"{ev} darp_med_wall mismatch")
        b_med_w = _std_median([_dec(x["wall_ms"]) for x in b_r])
        p_diff_med = _std_median([_dec(d["wall_ms"]) - _dec(b["wall_ms"]) for d, b in zip(d_r, b_r)])
        _req(_dec(sr["paired_med_diff_ms"]) == _qround(p_diff_med, 2), f"{ev} paired_med_diff_ms mismatch")
        tie_lim = max(_dec(tie_cfg["wall_ms_abs"]), _dec(tie_cfg["wall_ms_rel"]) * b_med_w)
        exp_tie = (
            int(sr["base_pass_cnt"]) == 3
            and int(sr["darp_pass_cnt"]) == 3
            and all(int(d["total_calls"]) == int(b["total_calls"]) for d, b in zip(d_r, b_r))
            and abs(p_diff_med) <= tie_lim
        )
        if sr["tie_classification"] == "True":
            _req(int(sr["base_pass_cnt"]) == 3 and int(sr["darp_pass_cnt"]) == 3,
                 f"Failed event marked as tie_classification=True: {ev}")
        _req((sr["tie_classification"] == "True") == exp_tie, f"{ev} tie_classification mismatch: {sr['tie_classification']} vs {exp_tie}")

    # Independently check canonical_exp3_summary.json standard medians & subsets
    canon = json.loads(canon_p.read_text(encoding="utf-8"))
    for arm in arms:
        ar = [r for r in recs if r["arm"] == arm]
        med_wall = float(_qround(_std_median([_dec(x["wall_ms"]) for x in ar]), 3))
        med_idx = float(_qround(_std_median([_dec(x["index_build_ms"]) for x in ar]), 3))
        med_upd = float(_qround(_std_median([_dec(x["update_handling_ms"]) for x in ar]), 4))
        med_dep = float(_qround(_std_median([_dec(x["dependency_bytes"]) for x in ar]), 1))
        c_arm = canon["live"]["overall_std_medians"][arm]
        _req(abs(c_arm["wall_ms_std_median"] - med_wall) < 1e-3, f"{arm} std median wall mismatch: {c_arm['wall_ms_std_median']} vs {med_wall}")
        _req(abs(c_arm["index_build_ms_std_median"] - med_idx) < 1e-3, f"{arm} std median index_build mismatch")
        _req(abs(c_arm["update_handling_ms_std_median"] - med_upd) < 1e-4, f"{arm} std median update mismatch")
        _req(abs(c_arm["dependency_bytes_std_median"] - med_dep) < 0.11, f"{arm} std median dep bytes mismatch: {c_arm['dependency_bytes_std_median']} vs {med_dep}")

    # Independently recompute all 18 event P3 projections & subsets from runs.jsonl
    prof_p = root / "dataset" / "costs" / "deployment_profiles.json"
    p3_data = json.loads(prof_p.read_text(encoding="utf-8"))
    p3_entry = next(p for p in p3_data["profiles"] if p["id"] == "P3_fast_modern_rag_prod_act")
    rag_p50 = _dec(p3_entry["rag_stage"]["p50_ms"])
    act_p50 = _dec(p3_entry["act_stage"]["p50_ms"])
    rag_mean = _dec(p3_entry["rag_stage"]["mean_ms"])
    act_mean = _dec(p3_entry["act_stage"]["mean_ms"])

    by_ev_arm_r: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    by_ev_rd: dict[tuple[str, int], dict[str, dict[str, Any]]] = defaultdict(dict)
    for r in recs:
        base_nt = _dec(r["wall_ms"]) - _dec(r["local_rag_ms"]) - _dec(r["local_sql_ms"])
        r_en = dict(r)
        r_en["p50_d"] = base_nt + Decimal(int(r["rag_calls"])) * rag_p50 + Decimal(int(r["sql_calls"])) * act_p50
        r_en["mean_d"] = base_nt + Decimal(int(r["rag_calls"])) * rag_mean + Decimal(int(r["sql_calls"])) * act_mean
        by_ev_arm_r[(r["event_id"], str(r["arm"]))].append(r_en)
        by_ev_rd[(r["event_id"], int(r["round"]))][str(r["arm"])] = r_en

    live_proj_rows = _read_csv(live_proj_csv)
    _req(len(live_proj_rows) == 18, "table1_2_prod_projection.csv must have 18 rows")
    ev_p3_exact: dict[str, dict[str, Decimal]] = {}
    for pr in live_proj_rows:
        ev = pr["event_id"]
        f_p50 = _std_median([x["p50_d"] for x in by_ev_arm_r[(ev, "Full-Reexec")]])
        b_p50 = _std_median([x["p50_d"] for x in by_ev_arm_r[(ev, "DepGraph-Base")]])
        d_p50 = _std_median([x["p50_d"] for x in by_ev_arm_r[(ev, "DARP")]])
        df_p50 = _std_median([by_ev_rd[(ev, rd)]["DARP"]["p50_d"] - by_ev_rd[(ev, rd)]["Full-Reexec"]["p50_d"] for rd in (1, 2, 3)])
        db_p50 = _std_median([by_ev_rd[(ev, rd)]["DARP"]["p50_d"] - by_ev_rd[(ev, rd)]["DepGraph-Base"]["p50_d"] for rd in (1, 2, 3)])
        f_mn = _std_median([x["mean_d"] for x in by_ev_arm_r[(ev, "Full-Reexec")]])
        b_mn = _std_median([x["mean_d"] for x in by_ev_arm_r[(ev, "DepGraph-Base")]])
        d_mn = _std_median([x["mean_d"] for x in by_ev_arm_r[(ev, "DARP")]])
        ev_p3_exact[ev] = {
            "f_p50": f_p50, "b_p50": b_p50, "d_p50": d_p50,
            "f_mn": f_mn, "b_mn": b_mn, "d_mn": d_mn,
            "df_p50_pct": _qround(Decimal(100) * df_p50 / f_p50, 2),
            "db_p50_pct": _qround(Decimal(100) * db_p50 / b_p50, 2),
            "df_p50_pct_exact": Decimal(100) * df_p50 / f_p50,
            "db_p50_pct_exact": Decimal(100) * db_p50 / b_p50,
        }
        _req(_dec(pr["p3_p50_full_med_ms"]) == _qround(f_p50, 2), f"{ev} P3 full mismatch")
        _req(_dec(pr["p3_p50_base_med_ms"]) == _qround(b_p50, 2), f"{ev} P3 base mismatch")
        _req(_dec(pr["p3_p50_darp_med_ms"]) == _qround(d_p50, 2), f"{ev} P3 darp mismatch")
        _req(_dec(pr["p3_p50_pct_vs_full"]) == _qround(Decimal(100) * df_p50 / f_p50, 2), f"{ev} P3 vs full pct mismatch")
        _req(_dec(pr["p3_p50_pct_vs_base"]) == _qround(Decimal(100) * db_p50 / b_p50, 2), f"{ev} P3 vs base pct mismatch")

    pass_bd = [e for e in evs if all(x["quality_pass"] for x in by_ev_arm_r[(e, "DepGraph-Base")]) and all(x["quality_pass"] for x in by_ev_arm_r[(e, "DARP")])]
    pass_all3 = [e for e in pass_bd if all(x["quality_pass"] for x in by_ev_arm_r[(e, "Full-Reexec")])]
    subset_p3_exact: dict[str, dict[str, Decimal]] = {}
    for skey, s_evs in [("all_18", evs), ("common_pass_base_darp", pass_bd), ("common_pass_all3", pass_all3)]:
        c_sub = canon["live"]["subsets"][skey]
        _req(c_sub["event_ids"] == s_evs, f"Subset {skey} event list mismatch")
        s_recs = [r for r in recs if r["event_id"] in set(s_evs)]
        for arm in arms:
            exp_calls_arm = sum(int(r["total_calls"]) for r in s_recs if r["arm"] == arm)
            _req(int(c_sub["calls_total"][arm]) == exp_calls_arm, f"{skey} canon {arm} calls_total mismatch")
        fp50_m = sum((ev_p3_exact[e]["f_p50"] for e in s_evs), Decimal("0")) / Decimal(len(s_evs))
        bp50_m = sum((ev_p3_exact[e]["b_p50"] for e in s_evs), Decimal("0")) / Decimal(len(s_evs))
        dp50_m = sum((ev_p3_exact[e]["d_p50"] for e in s_evs), Decimal("0")) / Decimal(len(s_evs))
        fmn_m = sum((ev_p3_exact[e]["f_mn"] for e in s_evs), Decimal("0")) / Decimal(len(s_evs))
        bmn_m = sum((ev_p3_exact[e]["b_mn"] for e in s_evs), Decimal("0")) / Decimal(len(s_evs))
        dmn_m = sum((ev_p3_exact[e]["d_mn"] for e in s_evs), Decimal("0")) / Decimal(len(s_evs))
        subset_p3_exact[skey] = {
            "f_p50": fp50_m, "b_p50": bp50_m, "d_p50": dp50_m,
            "pct_full": Decimal(100) * (dp50_m - fp50_m) / fp50_m,
            "pct_base": Decimal(100) * (dp50_m - bp50_m) / bp50_m,
        }
        _req(_dec(c_sub["p3_p50_mean_ms"]["Full-Reexec"]) == _qround(fp50_m, 2), f"{skey} canon P3 full mean mismatch")
        _req(_dec(c_sub["p3_p50_mean_ms"]["DepGraph-Base"]) == _qround(bp50_m, 2), f"{skey} canon P3 base mean mismatch")
        _req(_dec(c_sub["p3_p50_mean_ms"]["DARP"]) == _qround(dp50_m, 2), f"{skey} canon P3 darp mean mismatch")
        _req(_dec(c_sub["p3_p50_change_vs_full_pct"]) == _qround(subset_p3_exact[skey]["pct_full"], 2), f"{skey} canon P3 vs full pct mismatch")
        _req(_dec(c_sub["p3_p50_change_vs_base_pct"]) == _qround(subset_p3_exact[skey]["pct_base"], 2), f"{skey} canon P3 vs base pct mismatch")
        _req(_dec(c_sub["p3_mean_mean_ms"]["Full-Reexec"]) == _qround(fmn_m, 2), f"{skey} canon P3 mean-full mismatch")
        _req(_dec(c_sub["p3_mean_mean_ms"]["DepGraph-Base"]) == _qround(bmn_m, 2), f"{skey} canon P3 mean-base mismatch")
        _req(_dec(c_sub["p3_mean_mean_ms"]["DARP"]) == _qround(dmn_m, 2), f"{skey} canon P3 mean-darp mismatch")
        _req(_dec(c_sub["p3_mean_change_vs_full_pct"]) == _qround(Decimal(100) * (dmn_m - fmn_m) / fmn_m, 2), f"{skey} canon P3 mean vs full pct mismatch")
        _req(_dec(c_sub["p3_mean_change_vs_base_pct"]) == _qround(Decimal(100) * (dmn_m - bmn_m) / bmn_m, 2), f"{skey} canon P3 mean vs base pct mismatch")

    # Verify short streams 24/24 + independent controlled budget/retention + strict 1-to-1 target & competing truth_v0/docs_v0 rescoring + P3 projection
    comp_map = {"T1": "E01", "T2": "E04", "T5": "E13", "T6": "E16"}
    v0_doc_ids = {json.loads(l)["doc_id"] for l in (exp_dir / "docs" / "docs_v0.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()}
    ctrl_short = _recompute_controlled_short_specs(exp_dir)
    srecs = [json.loads(l) for l in short_jsonl.read_text(encoding="utf-8").splitlines() if l.strip()]
    sids = {"SS01", "SS02", "SS03", "SS04"}
    strats = {"unified_independent_value", "unified_path_value"}
    _req(len(srecs) == 24, f"Expected 24 short-stream runs, got {len(srecs)}")
    _req({(r["stream_id"], r["retention_strategy"], int(r["round"])) for r in srecs} == {(s, st, rd) for s in sids for st in strats for rd in (1, 2, 3)}, "Short stream 24-run grid incomplete")
    by_short_sr: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    by_short_srd: dict[tuple[str, int], dict[str, dict[str, Any]]] = defaultdict(dict)
    for r in srecs:
        ctrl = ctrl_short[(r["stream_id"], r["retention_strategy"])]
        _req(int(r["budget_bytes"]) == int(ctrl["budget_bytes"]), f"Short stream locked budget mismatch on {r['stream_id']} {r['retention_strategy']}: {r['budget_bytes']} vs {ctrl['budget_bytes']}")
        _req(int(r["used_bytes"]) == int(ctrl["used_bytes"]), f"Short stream used_bytes mismatch on {r['stream_id']} {r['retention_strategy']}")
        _req(sorted(r["retained_before_update"]) == sorted(ctrl["retained_before_update"]), f"Short stream retained set mismatch on {r['stream_id']} {r['retention_strategy']}")
        _req(sorted(r["valid_after_update"]) == sorted(ctrl["valid_after_update"]), f"Short stream valid_after_update mismatch on {r['stream_id']} {r['retention_strategy']}")
        exp_hit = ("competing::resp" in ctrl["retained_before_update"])
        _req(bool(ctrl["comp_res"]["competing_resp_hit"]) == exp_hit, f"Controlled competing_resp_hit inconsistent with retained set on {r['stream_id']}")
        _req(bool(r.get("competing_resp_hit")) == exp_hit,
             f"Short stream competing_resp_hit mismatch on {r['stream_id']} r{r['round']}: {r.get('competing_resp_hit')} vs {exp_hit}")
        exp_ev_src = "pre_cache_v0_warmup" if exp_hit else "base_v0_replay"
        _req(r.get("competing_evidence_source") == exp_ev_src,
             f"Short stream competing_evidence_source mismatch on {r['stream_id']} r{r['round']}: {r.get('competing_evidence_source')} vs {exp_ev_src}")
        _req(r.get("scorer_version") == "one_to_one_v3",
             f"Short stream scorer_version mismatch on {r['stream_id']} r{r['round']}: {r.get('scorer_version')}")
        if exp_hit:
            _req(int(r["competing_total_calls"]) == 0 and float(r.get("competing_llm_ms", -1.0)) == 0.0,
                 f"Cached competing hit must have 0 calls and 0.0 llm_ms on {r['stream_id']} r{r['round']}")
        else:
            _req(float(r.get("competing_llm_ms", 0.0)) > 0.0,
                 f"Replayed competing task (including zero-call regeneration) must record positive competing_llm_ms on {r['stream_id']} r{r['round']}")
        _req("cache_build_ms" in r and "retention_select_ms" in r, f"Missing build/retention timing in {r['stream_id']}")
        exp_wall = round(float(r["cache_build_ms"]) + float(r["retention_select_ms"]) + float(r["update_handling_ms"]) + float(r["target_wall_ms"]) + float(r["competing_wall_ms"]), 2)
        _req(abs(float(r["stream_total_wall_ms"]) - exp_wall) <= 0.02, f"Short stream wall sum mismatch in {r['stream_id']} r{r['round']}: {r['stream_total_wall_ms']} vs {exp_wall}")

        # Target SQL & RAG strict 1-to-1 rescore (require persisted evidence)
        _req(bool(r.get("target_sql_step_summaries")) and bool(r.get("target_rag_step_doc_ids")),
             f"Missing target step evidence in {r['stream_id']} r{r['round']} {r['retention_strategy']}")
        t_eval = events_eval[r["source_event"]]
        t_pass, t_matched, t_rag_cov, _ = _strict_one_to_one_score(
            r["target_sql_step_summaries"], r["target_rag_step_doc_ids"], t_eval
        )
        _req(f"{t_matched}/{len(t_eval['truth_target'])}" == str(r.get("target_sql_matched")),
             f"Target SQL mismatch in {r['stream_id']} r{r['round']}: {t_matched}/{len(t_eval['truth_target'])} vs {r.get('target_sql_matched')}")
        _req(bool(r["target_quality_pass"]) == t_pass,
             f"Target quality mismatch in {r['stream_id']} r{r['round']}: {r['target_quality_pass']} vs {t_pass} (sql={t_matched}, rag={t_rag_cov})")

        # Competing SQL & RAG strict 1-to-1 rescore against truth_v0 & docs_v0 on ALL 24 runs (including competing_resp_hit=True!)
        _req(bool(r.get("competing_sql_step_summaries")) and bool(r.get("competing_rag_step_doc_ids")),
             f"Missing competing step evidence in {r['stream_id']} r{r['round']} {r['retention_strategy']}")
        c_ev_id = comp_map[r["competing_task"]]
        exp_v0_rag = ctrl["comp_base_rag_expected"]
        c_eo_v0 = {"truth_target": events_eval[c_ev_id]["truth_v0"], "expected_doc_hits_target": exp_v0_rag}
        c_pass, c_matched, c_rag_cov, non_base = _strict_one_to_one_score(
            r["competing_sql_step_summaries"],
            r["competing_rag_step_doc_ids"],
            c_eo_v0,
            v0_doc_ids=v0_doc_ids,
        )
        _req(not non_base, f"Non-base doc leakage in {r['stream_id']} r{r['round']} competing replay: {non_base}")
        _req(f"{c_matched}/{len(c_eo_v0['truth_target'])}" == str(r.get("competing_sql_matched")),
             f"Competing truth_v0 SQL mismatch in {r['stream_id']} r{r['round']}: {c_matched}/{len(c_eo_v0['truth_target'])} vs {r.get('competing_sql_matched')}")
        _req(bool(r["competing_quality_pass"]) == c_pass,
             f"Competing truth_v0 quality mismatch in {r['stream_id']} r{r['round']}: {r['competing_quality_pass']} vs {c_pass} (sql={c_matched}, rag={c_rag_cov}/{len(exp_v0_rag)})")

        # Short stream P3 Decimal projection
        ltool = _dec(r["target_local_rag_ms"]) + _dec(r["target_local_sql_ms"]) + _dec(r.get("competing_local_rag_ms", 0)) + _dec(r.get("competing_local_sql_ms", 0))
        tot_rag = Decimal(int(r["target_rag_calls"]) + int(r["competing_rag_calls"]))
        tot_sql = Decimal(int(r["target_sql_calls"]) + int(r["competing_sql_calls"]))
        r_en = dict(r)
        r_en["p50_d"] = _dec(r["stream_total_wall_ms"]) - ltool + tot_rag * rag_p50 + tot_sql * act_p50
        r_en["mean_d"] = _dec(r["stream_total_wall_ms"]) - ltool + tot_rag * rag_mean + tot_sql * act_mean
        by_short_sr[(r["stream_id"], r["retention_strategy"])].append(r_en)
        by_short_srd[(r["stream_id"], int(r["round"]))][r["retention_strategy"]] = r_en

    for sid in sids:
        sr_sub = [r for r in srecs if r["stream_id"] == sid]
        budgets = {int(r["budget_bytes"]) for r in sr_sub}
        _req(len(budgets) == 1, f"Short stream budget drift on {sid}: {budgets}")
        for r in sr_sub:
            _req(int(r["used_bytes"]) <= int(r["budget_bytes"]), f"Short stream budget overflow on {sid}")
            _req(int(r["stream_total_calls"]) == int(r["target_total_calls"]) + int(r["competing_total_calls"]), "Short call sum mismatch")

    short_sum_rows = _read_csv(short_sum_csv)
    _req(len(short_sum_rows) == 4, "table1_3_short_streams.csv must have 4 rows")
    for ss in short_sum_rows:
        sid = ss["stream_id"]
        ind_r = by_short_sr[(sid, "unified_independent_value")]
        pat_r = by_short_sr[(sid, "unified_path_value")]
        _req(int(ss["budget_bytes"]) == int(ind_r[0]["budget_bytes"]), f"{sid} summary budget_bytes mismatch")
        _req(int(ss["ind_target_med_calls"]) == int(_std_median([_dec(x["target_total_calls"]) for x in ind_r])), f"{sid} ind_target_med_calls mismatch")
        _req(int(ss["path_target_med_calls"]) == int(_std_median([_dec(x["target_total_calls"]) for x in pat_r])), f"{sid} path_target_med_calls mismatch")
        _req(int(ss["ind_comp_med_calls"]) == int(_std_median([_dec(x["competing_total_calls"]) for x in ind_r])), f"{sid} ind_comp_med_calls mismatch")
        _req(int(ss["path_comp_med_calls"]) == int(_std_median([_dec(x["competing_total_calls"]) for x in pat_r])), f"{sid} path_comp_med_calls mismatch")
        _req(int(ss["ind_total_med_calls"]) == int(_std_median([_dec(x["stream_total_calls"]) for x in ind_r])), f"{sid} ind_total_med_calls mismatch")
        _req(int(ss["path_total_med_calls"]) == int(_std_median([_dec(x["stream_total_calls"]) for x in pat_r])), f"{sid} path_total_med_calls mismatch")
        _req(_dec(ss["ind_med_wall_ms"]) == _qround(_std_median([_dec(x["stream_total_wall_ms"]) for x in ind_r]), 2), f"{sid} ind_med_wall_ms mismatch")
        _req(_dec(ss["path_med_wall_ms"]) == _qround(_std_median([_dec(x["stream_total_wall_ms"]) for x in pat_r]), 2), f"{sid} path_med_wall_ms mismatch")
        _req(int(ss["ind_pass_cnt"]) == sum(1 for x in ind_r if x["target_quality_pass"] and x["competing_quality_pass"]), f"{sid} ind_pass_cnt mismatch")
        _req(int(ss["path_pass_cnt"]) == sum(1 for x in pat_r if x["target_quality_pass"] and x["competing_quality_pass"]), f"{sid} path_pass_cnt mismatch")

    short_proj_rows = _read_csv(short_proj_csv)
    short_p3_exact: dict[str, dict[str, Decimal]] = {}
    for sp_row in short_proj_rows:
        sid = sp_row["stream_id"]
        ind_p50_d = _std_median([x["p50_d"] for x in by_short_sr[(sid, "unified_independent_value")]])
        pat_p50_d = _std_median([x["p50_d"] for x in by_short_sr[(sid, "unified_path_value")]])
        pct_d = Decimal(100) * _std_median([by_short_srd[(sid, rd)]["unified_path_value"]["p50_d"] - by_short_srd[(sid, rd)]["unified_independent_value"]["p50_d"] for rd in (1, 2, 3)]) / ind_p50_d
        short_p3_exact[sid] = {"ind_p50": ind_p50_d, "pat_p50": pat_p50_d, "pct_p50": pct_d}
        _req(_dec(sp_row["p3_p50_ind_med_ms"]) == _qround(ind_p50_d, 2), f"{sid} short P3 ind mismatch")
        _req(_dec(sp_row["p3_p50_path_med_ms"]) == _qround(pat_p50_d, 2), f"{sid} short P3 path mismatch")
        _req(_dec(sp_row["p3_p50_pct"]) == _qround(pct_d, 2), f"{sid} short P3 pct mismatch")

    return {
        "live_canon": canon["live"],
        "short_canon": canon["short_streams"],
        "live_summary_csv": sum_rows,
        "live_proj_csv": live_proj_rows,
        "ev_p3_exact": ev_p3_exact,
        "subset_p3_exact": subset_p3_exact,
        "short_summary_csv": short_sum_rows,
        "short_proj_csv": short_proj_rows,
        "short_p3_exact": short_p3_exact,
    }


# ---------------------------------------------------------------------------
# Layer 5: Document Cross-Check
# ---------------------------------------------------------------------------
def _extract_md_table(lines: list[str], header_prefix: str) -> list[list[str]]:
    start = None
    for idx, l in enumerate(lines):
        if l.strip().startswith(header_prefix):
            start = idx
            break
    _req(start is not None, f"Markdown table not found for prefix: {header_prefix}")
    rows: list[list[str]] = []
    for l in lines[start + 2:]:
        s = l.strip()
        if not s.startswith("|"):
            break
        cells = [c.strip().replace("*", "") for c in s.strip("|").split("|")]
        rows.append(cells)
    return rows


def _num_from_cell(cell: str) -> float:
    m = re.search(r"-?\d[\d,]*(?:\.\d+)?", cell.replace("−", "-"))
    _req(m is not None, f"No number found in cell: {cell!r}")
    return float(m.group(0).replace(",", ""))


def audit_layer5_docs(
    root: Path = ROOT,
    e1: dict[str, Any] | None = None,
    e2: dict[str, Any] | None = None,
    e3: dict[str, Any] | None = None,
) -> None:
    thesis_p = root / "thesis" / "ch1" / "第一章_改后初稿_第五版.md"
    design_p = root / "design" / "research" / "第五版第一章_实验设计_2026-12-11.md"
    handoff_p = root / "SESSION_HANDOFF.md"
    readme_p = root / "README.md"
    for p in (thesis_p, design_p, handoff_p):
        _req(p.is_file(), f"Missing doc: {p}")

    t_text = thesis_p.read_text(encoding="utf-8")
    t_lines = t_text.splitlines()
    d_text = design_p.read_text(encoding="utf-8")
    h_text = handoff_p.read_text(encoding="utf-8")

    if e1 is not None:
        # Check no stale contaminated / erroneous strings remain in thesis
        _req("19,938 次语义放行" not in t_text and "92.444%" not in t_text, "Stale contaminated Exp 1 feedback counts still in thesis!")
        _req("第五版同步计入路径执行与反馈后改判" not in t_text, "Erroneous Exp 1 accuracy divergence explanation still in thesis!")
        _req("五种安全复用策略" not in t_text, "Table 1-1 title still says 五种 instead of 六种!")

        t11 = _extract_md_table(t_lines, "| 策略配置 | 测试流 |")
        _req(len(t11) == 12, f"Table 1-1 must have 12 rows, got {len(t11)}")
        for prefix, st_key in [
            ("精确匹配", "v4_exact_only"),
            ("宽松语义召回", "v4_ungated_semantic"),
            ("固定高阈值", "v4_fixed_cosine"),
            ("原版完整门控", "v4_route_y_c1"),
            ("第五版仅结构校验", "v5_structure_only"),
            ("第五版轻量反馈完整门控", "v5_lightweight_feedback"),
        ]:
            row = next((r for r in t11 if r[0].startswith(prefix) and "均值" in r[1]), None)
            _req(row is not None, f"Missing Table 1-1 mean row for {prefix}")
            m = e1["means"][st_key]
            _req(abs(_num_from_cell(row[2]) - m["safe_reuse_per100"]) < 0.005, f"T1-1 {prefix} safe mismatch: {row[2]} vs {m['safe_reuse_per100']}")
            _req(abs(_num_from_cell(row[3]) - m["safe_sem_reuse_per100"]) < 0.005, f"T1-1 {prefix} sem_safe mismatch: {row[3]} vs {m['safe_sem_reuse_per100']}")
            _req(abs(_num_from_cell(row[4]) - m["total_misuse_per100"]) < 0.0001, f"T1-1 {prefix} misuse mismatch")
            _req(abs(_num_from_cell(row[5]) - m["silent_stale_per100"]) < 0.0001, f"T1-1 {prefix} silent mismatch")
            _req(abs(_num_from_cell(row[6]) - m["other_misuse_per100"]) < 0.0001, f"T1-1 {prefix} other mismatch")
            _req(abs(_num_from_cell(row[7]) - m["fg_mean_ms"]) < 0.005, f"T1-1 {prefix} fg_mean mismatch: {row[7]} vs {m['fg_mean_ms']}")
            _req(abs(_num_from_cell(row[8]) - m["fg_p95_ms"]) < 0.005, f"T1-1 {prefix} fg_p95 mismatch: {row[8]} vs {m['fg_p95_ms']}")
            _req(abs(_num_from_cell(row[9]) - m["accuracy_pct"]) < 0.0005, f"T1-1 {prefix} acc mismatch: {row[9]} vs {m['accuracy_pct']}")
            _req(abs(_num_from_cell(row[10]) - m["delta_acc_ucb_mean_pct"]) < 0.0005, f"T1-1 {prefix} ucb mismatch")

    if e2 is not None:
        bmax_str = f"{e2['budget_lock']['budget_bytes']:,}"
        _req(bmax_str in t_text or str(e2["budget_lock"]["budget_bytes"]) in t_text, f"Missing Exp 2 B_max={bmax_str} in thesis!")
        _req(bmax_str in d_text or str(e2["budget_lock"]["budget_bytes"]) in d_text, f"Missing Exp 2 B_max={bmax_str} in design doc!")
        if readme_p.is_file():
            r_text = readme_p.read_text(encoding="utf-8")
            _req("1,119,944 B" not in r_text and bmax_str in r_text, f"README.md budget mismatch (expected {bmax_str})!")
        full_fg = f"{e2['means']['unified_path_full_v5']['fg_mean_ms']:,.2f}"
        _req(full_fg in t_text or str(e2["means"]["unified_path_full_v5"]["fg_mean_ms"]) in t_text, f"Missing Exp 2 full fg_mean={full_fg} in thesis!")
        for pol_k in ("fixed_quota_path_v5", "unified_independent_v5", "unified_lru_v5", "unified_path_no_pclean_v5", "unified_path_full_v5"):
            mv = e2["means"][pol_k]["mgmt_overhead_ms"]
            m_str = f"{mv:,.1f}"
            _req(m_str in t_text or str(mv) in t_text, f"Missing Exp 2 {pol_k} mgmt_overhead={m_str} in thesis!")
        sh_v = e2["means"]["unified_path_full_v5"]["shadow_overhead_ms"]
        sh_str = f"{sh_v:,.1f}"
        _req(sh_str in t_text or str(sh_v) in t_text, f"Missing Exp 2 shadow_overhead={sh_str} in thesis!")
        per_req = float(_qround(_dec(e2["means"]["unified_path_full_v5"]["mgmt_overhead_ms"]) / Decimal(15000), 2))
        _req(f"{per_req:.2f} ms" in t_text, f"Missing Exp 2 per-req mgmt overhead {per_req:.2f} ms in thesis!")
        for st_k, pcts in e2.get("audit_pcts", {}).items():
            for mk in ("trial_resp", "committed_resp", "shared_chunk", "committed_mu"):
                p_str = f"{pcts[mk]:.1f}%"
                _req(p_str in t_text, f"Missing Exp 2 audit pct {p_str} ({st_k}.{mk}) in thesis!")
        if "v1_test_5" in e2.get("audit_pcts", {}):
            mu5_str = f"{e2['audit_pcts']['v1_test_5']['trial_mu']:.1f}%"
            _req(mu5_str in t_text and mu5_str in d_text and mu5_str in h_text, f"Missing Exp 2 v1_test_5 trial_mu={mu5_str} across docs!")

    if e3 is not None:
        std_dep = e3["live_canon"]["overall_std_medians"]["DARP"]["dependency_bytes_std_median"]
        std_idx = e3["live_canon"]["overall_std_medians"]["DARP"]["index_build_ms_std_median"]
        std_upd = e3["live_canon"]["overall_std_medians"]["DARP"]["update_handling_ms_std_median"]
        if abs(std_dep - 958.0) > 0.1:
            _req("958 B" not in t_text, "Stale upper-median 958 B still in thesis!")
        if abs(std_idx - 8.089) > 1e-3:
            _req("8.089 ms" not in t_text, "Stale upper-median 8.089 ms still in thesis!")
        _req("缩短四倍以上" not in t_text, "Inaccurate >4x 12B speedup overclaim still in thesis!")
        t12 = _extract_md_table(t_lines, "| 事件 |")
        _req(len(t12) == 21, f"Table 1-2 must have 21 rows (18 events + 3 summaries), got {len(t12)}")
        # Check EVERY ONE of the 18 event rows in Table 1-2 against live_summary_csv & live_proj_csv
        for idx in range(18):
            row_e = t12[idx]
            ls = e3["live_summary_csv"][idx]
            lp = e3["live_proj_csv"][idx]
            pass_nums = [int(x.strip()) for x in row_e[3].split("/")]
            _req(pass_nums == [int(ls["full_pass_cnt"]), int(ls["base_pass_cnt"]), int(ls["darp_pass_cnt"])], f"T1-2 {ls['event_id']} pass_cnt mismatch")
            call_nums = [int(x.strip()) for x in row_e[4].split("/")]
            _req(call_nums == [int(ls["full_med_calls"]), int(ls["base_med_calls"]), int(ls["darp_med_calls"])], f"T1-2 {ls['event_id']} med_calls mismatch")
            _req(abs(_num_from_cell(row_e[5]) - float(ls["paired_med_diff_ms"])) < 0.015, f"T1-2 {ls['event_id']} local diff mismatch")
            p3_parts = [_num_from_cell(x) for x in row_e[6].split("/")]
            ev_ex = e3["ev_p3_exact"][ls["event_id"]]
            exp_p3 = [float(_qround(ev_ex[k], 0)) for k in ("f_p50", "b_p50", "d_p50")]
            _req(p3_parts == exp_p3, f"T1-2 {ls['event_id']} P3 projection mismatch: {p3_parts} vs {exp_p3}")
            pct_parts = [_num_from_cell(x) for x in row_e[7].split("/")]
            exp_pcts = [float(_qround(ev_ex["df_p50_pct_exact"], 1)), float(_qround(ev_ex["db_p50_pct_exact"], 1))]
            _req(pct_parts == exp_pcts, f"T1-2 {ls['event_id']} P3 pct mismatch: {pct_parts} vs {exp_pcts}")

        row_all = next((r for r in t12 if "全部 18" in r[0] or "全部18" in r[0]), None)
        row_cbd = next((r for r in t12 if "基本" in r[0] and "动态" in r[0] and "共同通过" in r[0]), None)
        row_ca3 = next((r for r in t12 if "三组" in r[0] and "共同通过" in r[0]), None)
        _req(row_all is not None and row_cbd is not None and row_ca3 is not None, "Table 1-2 missing all_18 / common_pass_base_darp / common_pass_all3 rows!")
        full_p_tot = sum(int(sr["full_pass_cnt"]) for sr in e3["live_summary_csv"])
        base_p_tot = sum(int(sr["base_pass_cnt"]) for sr in e3["live_summary_csv"])
        darp_p_tot = sum(int(sr["darp_pass_cnt"]) for sr in e3["live_summary_csv"])
        pass_cbd_n = 3 * len(e3["live_canon"]["subsets"]["common_pass_base_darp"]["event_ids"])
        pass_ca3_n = 3 * len(e3["live_canon"]["subsets"]["common_pass_all3"]["event_ids"])
        exp_sub_passes = {
            "all_18": [full_p_tot, base_p_tot, darp_p_tot],
            "common_pass_base_darp": [pass_cbd_n, pass_cbd_n],
            "common_pass_all3": [pass_ca3_n, pass_ca3_n, pass_ca3_n],
        }
        for row_sub, sub_key in [
            (row_all, "all_18"),
            (row_cbd, "common_pass_base_darp"),
            (row_ca3, "common_pass_all3"),
        ]:
            sub_c = e3["live_canon"]["subsets"][sub_key]
            sub_ex = e3["subset_p3_exact"][sub_key]
            pass_parts = [int(_num_from_cell(x)) for x in row_sub[3].split("/")]
            _req(pass_parts == exp_sub_passes[sub_key], f"Table 1-2 {sub_key} pass counts mismatch: {pass_parts} vs {exp_sub_passes[sub_key]}")
            call_parts = [int(_num_from_cell(x)) for x in row_sub[4].split("/")]
            exp_calls = [int(sub_c["calls_total"][a]) for a in ("Full-Reexec", "DepGraph-Base", "DARP")]
            _req(call_parts == exp_calls, f"Table 1-2 {sub_key} calls mismatch: {call_parts} vs {exp_calls}")
            p3_sub_parts = [_num_from_cell(x) for x in row_sub[6].split("/")]
            exp_sub_p3 = [float(_qround(sub_ex[k], 0)) for k in ("f_p50", "b_p50", "d_p50")]
            _req(p3_sub_parts == exp_sub_p3, f"Table 1-2 {sub_key} P3 means mismatch: {p3_sub_parts} vs {exp_sub_p3}")
            pct_sub_parts = [_num_from_cell(x) for x in row_sub[7].split("/")]
            exp_sub_pcts = [float(_qround(sub_ex["pct_full"], 2)), float(_qround(sub_ex["pct_base"], 2))]
            _req(pct_sub_parts == exp_sub_pcts, f"Table 1-2 {sub_key} P3 pct mismatch: {pct_sub_parts} vs {exp_sub_pcts}")

        # Check Table 1-3 all 4 short-stream rows completely
        if "short_summary_csv" in e3 and "short_proj_csv" in e3:
            t13 = _extract_md_table(t_lines, "| 短流场景")
            _req(len(t13) == 4, f"Table 1-3 must have 4 rows, got {len(t13)}")
            for idx in range(4):
                r13 = t13[idx]
                ss = e3["short_summary_csv"][idx]
                sp_ex = e3["short_p3_exact"][ss["stream_id"]]
                _req(int(_num_from_cell(r13[1])) == int(ss["budget_bytes"]), f"T1-3 {ss['stream_id']} budget mismatch")
                call_ints = [int(x) for x in re.findall(r"\d+", r13[3])]
                exp_call_ints = [
                    int(ss["ind_total_med_calls"]), int(ss["ind_target_med_calls"]), int(ss["ind_comp_med_calls"]),
                    int(ss["path_total_med_calls"]), int(ss["path_target_med_calls"]), int(ss["path_comp_med_calls"]),
                ]
                _req(call_ints == exp_call_ints, f"T1-3 {ss['stream_id']} calls mismatch: {call_ints} vs {exp_call_ints}")
                t13_passes = [int(_num_from_cell(x)) for x in r13[4].split("/")]
                _req(t13_passes == [int(ss["ind_pass_cnt"]), int(ss["path_pass_cnt"])], f"T1-3 {ss['stream_id']} pass counts mismatch")
                t13_walls = [float(x.replace(",", "")) for x in re.findall(r"-?\d[\d,]*(?:\.\d+)?", r13[5].replace("−", "-"))]
                _req(len(t13_walls) == 2 and abs(t13_walls[0] - float(ss["ind_med_wall_ms"])) < 0.015 and abs(t13_walls[1] - float(ss["path_med_wall_ms"])) < 0.015,
                     f"T1-3 {ss['stream_id']} local wall mismatch: {t13_walls} vs {[ss['ind_med_wall_ms'], ss['path_med_wall_ms']]}")
                t13_p3 = [float(x.replace(",", "")) for x in re.findall(r"-?\d[\d,]*(?:\.\d+)?", r13[6].replace("−", "-"))]
                exp_t13_p3 = [float(_qround(sp_ex["ind_p50"], 0)), float(_qround(sp_ex["pat_p50"], 0))]
                _req(len(t13_p3) >= 3 and t13_p3[:2] == exp_t13_p3, f"T1-3 {ss['stream_id']} P3 means mismatch: {t13_p3[:2]} vs {exp_t13_p3}")
                _req(abs(t13_p3[2] - float(_qround(sp_ex["pct_p50"], 2))) < 0.02, f"T1-3 {ss['stream_id']} P3 pct mismatch")

        _req(f"{int(round(std_dep))} B" in t_text or f"{std_dep}" in t_text, f"Standard median dep bytes {std_dep} missing from thesis!")
        _req(f"{std_idx:.3f} ms" in t_text, f"Standard median index build {std_idx:.3f} ms missing from thesis!")
        _req(f"{std_upd:.4f} ms" in t_text, f"Standard median update handling {std_upd:.4f} ms missing from thesis!")

        if abs(std_dep - 958.0) > 0.1:
            _req("958 B" not in d_text, "Stale upper-median 958 B still in design doc!")
        if abs(std_idx - 8.089) > 1e-3:
            _req("8.089 ms" not in d_text, "Stale upper-median 8.089 ms still in design doc!")
        _req("<= 0.011%" not in d_text and "≤ 0.011%" not in d_text, "Overstated <=0.011% audit claim still in design doc!")
        if abs(std_dep - 958.0) > 0.1:
            _req("958 B" not in h_text, "Stale upper-median 958 B still in SESSION_HANDOFF.md!")
        _req("92.444%" not in h_text and "<= 0.011%" not in h_text and "≤ 0.011%" not in h_text, "Stale pre-audit claims still in SESSION_HANDOFF.md!")
        _req("5 项引擎单测通过" in h_text and "4 项引擎单测" not in h_text and "4 项核心单测" not in h_text, "SESSION_HANDOFF.md must report 5 Exp 3 engine tests!")

        if "short_summary_csv" in e3:
            obsolete_tokens = (
                "36.58%–43.54%", "36.58%-43.54%", "-36.58%", "-43.54%", "-38.09%", "+96.08%",
                "目标任务 `24/24`", "目标任务 24/24", "路径组 `SS01`–`SS03` 全通", "路径组 SS01–SS03 全通",
            )
            for doc_label, doc_text in (("thesis", t_text), ("design doc", d_text)):
                for tok in obsolete_tokens:
                    _req(tok not in doc_text, f"Obsolete short-stream token {tok!r} still in {doc_label}!")
                for m18 in re.finditer(r"18/24", doc_text):
                    ctx_before = doc_text[max(0, m18.start() - 12):m18.start()]
                    _req("目标任务" in ctx_before,
                         f"Obsolete or contradictory joint-pass 18/24 claim in {doc_label}: {doc_text[max(0, m18.start() - 20):m18.end() + 10]!r}")
            sec15_idx = t_text.find("## 1.5 本章小结")
            t_sec15 = t_text[sec15_idx:] if sec15_idx >= 0 else t_text
            _req("15/24" in t_sec15 and "33.55%–41.06%" in t_sec15,
                 "Thesis Sec 1.5 missing updated short-stream 15/24 or 33.55%–41.06%!")
            d_top = "\n".join(d_text.splitlines()[:25])
            _req("15/24" in d_top, "Design doc overview missing updated short-stream 15/24!")

        exp3_readme_p = root / "dataset" / "darp_eval" / "exp3_multiscene" / "README.md"
        _req(exp3_readme_p.is_file(), f"Missing {exp3_readme_p}")
        er_text = exp3_readme_p.read_text(encoding="utf-8")
        _req("5 项引擎单测" in er_text and "5/5 单测通过" in er_text and "4 项引擎单测" not in er_text and "4/4 单测通过" not in er_text,
             "exp3_multiscene/README.md must report 5 tests and 5/5!")

        # Verify ALL 26 SHA-256 hashes (exact S-01..S-26) listed in SESSION_HANDOFF.md Section 6 against actual files on disk
        h_lines = h_text.splitlines()
        sha_rows = [r for r in _extract_md_table(h_lines, "| 编号 | 产物或源码路径 |") if len(r) >= 4]
        _req([r[0].strip() for r in sha_rows] == [f"S-{i:02d}" for i in range(1, 27)],
             f"SHA-256 inventory IDs must match exact S-01..S-26, got {[r[0].strip() for r in sha_rows]}")
        for r in sha_rows:
            m_path = re.search(r"\(([^)]+)\)", r[1])
            _req(m_path is not None, f"Cannot parse path in handoff row {r[0]}")
            rel = m_path.group(1)
            if rel.startswith("runs/"):
                rel = f"dataset/darp_eval/exp3_multiscene/{rel}"
            fpath = root / rel
            _req(fpath.is_file(), f"Missing hashed file in handoff {r[0]}: {rel}")
            listed_sha = r[3].strip("` ").upper()
            actual_sha = hashlib.sha256(fpath.read_bytes()).hexdigest().upper()
            _req(len(listed_sha) == 64 and listed_sha == actual_sha, f"SHA-256 mismatch for {r[0]} ({rel}): {listed_sha} != {actual_sha}")


def verify_manifest(base: Path, manifest: Path) -> dict[str, str]:
    files = {}
    for line in manifest.read_text(encoding="utf8").splitlines():
        digest, rel = line.split("  ", 1)
        path = base / rel
        _req(rel not in files and path.resolve().is_relative_to(base.resolve()), f"Invalid entry: {rel}")
        _req(path.is_file() and hashlib.sha256(path.read_bytes()).hexdigest() == digest,
             f"SHA-256 mismatch in {manifest}: {rel}")
        files[rel] = digest
    return files


def verify_archive() -> None:
    files = verify_manifest(ARCHIVE, ARCHIVE / "SHA256SUMS")
    _req(len(files) == 43, "Incomplete path-valuation snapshot")
    for rel, digest in files.items():
        if rel.startswith(("sim/results/", "dataset/", "thesis/ch1/figures/")):
            _req(hashlib.sha256((ROOT / rel).read_bytes()).hexdigest() == digest,
                 f"Original evidence differs from archived copy: {rel}")


def main() -> int:
    ap = argparse.ArgumentParser(description="Independent 5-layer consistency auditor for Fifth-Draft Ch1.")
    scope = ap.add_mutually_exclusive_group()
    scope.add_argument("--check-all", action="store_true", help="Check both research baselines (default)")
    scope.add_argument("--legacy-only", action="store_true", help="Check the archived chapter and original evidence only")
    ap.add_argument("--skip-docs", action="store_true")
    args = ap.parse_args()

    c = audit_layer1_calibration(ROOT)
    print(f"[PASS Layer 1] Calibration provenance verified (29/30 = {c['full_gold_pct']}%, raw_sha={c['raw_sha256']})")
    e1 = audit_layer2_exp1(ROOT)
    print(f"[PASS Layer 2] Exp 1 verified (18 rows, 12/12 audits, pooled fb_cov={e1['lw_pooled']['pooled_coverage_pct']}%)")
    e2 = audit_layer3_exp2(ROOT)
    print(f"[PASS Layer 3] Original Exp 2 verified (15 runs, B_max={e2['budget_lock']['budget_bytes']} B)")
    if not args.legacy_only:
        if not __package__:
            sys.path.insert(0, str(ROOT))
        from sim.audit_v5_gdsf import verify, verify_documents
        current = verify()
        print("[PASS Layer 3] Current Exp 2 verified (21 runs, 315000 observations)")
    e3 = audit_layer4_exp3(ROOT)
    s14 = e3["live_canon"]["subsets"]["common_pass_base_darp"]
    print(f"[PASS Layer 4] Exp 3 verified (162 live + 24 short, Base+DARP common={s14['n_events']} events)")
    if not args.skip_docs:
        verify_archive()
        audit_layer5_docs(ARCHIVE, e1=e1, e2=e2, e3=e3)
        print("[PASS Layer 5] Original chapter, design, handoff and 43 archived files")
        if not args.legacy_only:
            audit_layer5_docs(ROOT, e1=e1, e2=None, e3=e3)
            files = verify_manifest(ROOT, ROOT / "sim/results/v5_gdsf/SHA256SUMS")
            verify_documents(current, files)
            print(f"[PASS Layer 5] Current chapter, design, figures, handoff and {len(files)} baseline files")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
