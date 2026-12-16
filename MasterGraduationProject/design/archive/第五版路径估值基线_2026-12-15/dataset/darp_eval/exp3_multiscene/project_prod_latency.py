"""Read-only post-hoc P3 measured-component production latency projection & canonical summary for Exp 3.

Uses exact Decimal arithmetic with single final ROUND_HALF_UP rounding and unified component replacement:
  T_proj = T_measured_wall - T_local_RAG - T_local_SQL + rag_calls * C_rag + sql_calls * C_sql

Reads:
  - dataset/costs/deployment_profiles.json (`P3_fast_modern_rag_prod_act`, status="measured")
  - <live_dir>/runs.jsonl & table1_2_summary.csv
  - <short_dir>/short_streams_runs.jsonl & table1_3_short_streams.csv
  - dataset/darp_eval/exp3_multiscene/runs/live_162_gemma12b/runs.jsonl (archived 12B reference)

Writes:
  - <live_dir>/table1_2_prod_projection.csv
  - <short_dir>/table1_3_prod_projection.csv
  - <live_dir>/canonical_exp3_summary.json
"""
from __future__ import annotations

import argparse
import csv
import json
from collections import defaultdict
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[3]
DATASET_DIR = ROOT / "dataset"
EXP_DIR = Path(__file__).resolve().parent


def _dec(val: Any) -> Decimal:
    return Decimal(str(val))


def _dround(val: Decimal, places: int = 2) -> float:
    q = Decimal(10) ** (-places)
    return float(val.quantize(q, rounding=ROUND_HALF_UP))


def _dround_str(val: Decimal, places: int = 2) -> str:
    q = Decimal(10) ** (-places)
    return str(val.quantize(q, rounding=ROUND_HALF_UP))


def _dmedian(vals: list[Decimal]) -> Decimal:
    if not vals:
        return Decimal("0")
    s = sorted(vals)
    n = len(s)
    mid = n // 2
    if n % 2 == 1:
        return s[mid]
    return (s[mid - 1] + s[mid]) / Decimal(2)


def _dmean(vals: list[Decimal]) -> Decimal:
    if not vals:
        return Decimal("0")
    return sum(vals, Decimal("0")) / Decimal(len(vals))


def _dpct(diff: Decimal, base: Decimal, places: int = 2) -> float:
    if base <= Decimal("0"):
        return 0.0
    return _dround((Decimal(100) * diff) / base, places)


def _dpct_change(treat: Decimal, base: Decimal, places: int = 2) -> float:
    """Return signed percent change (treat - base) / base * 100 using exact Decimals."""
    return _dpct(treat - base, base, places)


def load_p3_components(profiles_path: Path) -> dict[str, Decimal]:
    """Extract verified measured SQL gateway & neural rerank RAG latencies from P3 as exact Decimals."""
    data = json.loads(profiles_path.read_text(encoding="utf-8"))
    p3 = next((p for p in data["profiles"] if p["id"] == "P3_fast_modern_rag_prod_act"), None)
    if p3 is None:
        raise ValueError("Missing P3_fast_modern_rag_prod_act in deployment_profiles.json")
    act = p3["act_stage"]
    rag = p3["rag_stage"]
    if act.get("status") != "measured" or rag.get("status") != "measured":
        raise ValueError("P3 act_stage and rag_stage must both have status='measured'")
    return {
        "act_p50_ms": _dec(act["p50_ms"]),
        "act_mean_ms": _dec(act["mean_ms"]),
        "rag_p50_ms": _dec(rag["p50_ms"]),
        "rag_mean_ms": _dec(rag["mean_ms"]),
    }


def _live_proj_decimal(r: dict[str, Any], rag_c: Decimal, act_c: Decimal) -> Decimal:
    if "local_rag_ms" in r and "local_sql_ms" in r:
        non_tool = _dec(r["wall_ms"]) - _dec(r["local_rag_ms"]) - _dec(r["local_sql_ms"])
    else:
        non_tool = _dec(r["llm_ms"]) + _dec(r["update_handling_ms"])
    return non_tool + Decimal(int(r["rag_calls"])) * rag_c + Decimal(int(r["sql_calls"])) * act_c


def _short_proj_decimal(r: dict[str, Any], rag_c: Decimal, act_c: Decimal) -> tuple[Decimal, str]:
    tot_rag = Decimal(int(r["target_rag_calls"]) + int(r["competing_rag_calls"]))
    tot_sql = Decimal(int(r["target_sql_calls"]) + int(r["competing_sql_calls"]))
    if "target_local_rag_ms" in r and "target_local_sql_ms" in r:
        local_tool = (
            _dec(r["target_local_rag_ms"])
            + _dec(r["target_local_sql_ms"])
            + _dec(r.get("competing_local_rag_ms", 0))
            + _dec(r.get("competing_local_sql_ms", 0))
        )
        return (_dec(r["stream_total_wall_ms"]) - local_tool + tot_rag * rag_c + tot_sql * act_c), "P3_measured_components"
    return (_dec(r["stream_total_wall_ms"]) + tot_rag * rag_c + tot_sql * act_c), "P3_additive_over_local_wall"


def project_live_runs(live_dir: Path, p3: dict[str, Decimal]) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Project per-event median latencies & compute canonical subset / median statistics."""
    runs_path = live_dir / "runs.jsonl"
    summary_path = live_dir / "table1_2_summary.csv"
    rows = [json.loads(line) for line in runs_path.read_text(encoding="utf-8").splitlines() if line.strip()]
    meta_by_ev: dict[str, dict[str, str]] = {}
    with summary_path.open("r", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            meta_by_ev[r["event_id"]] = r

    by_ev_arm: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    by_ev_round: dict[tuple[str, int], dict[str, dict[str, Any]]] = defaultdict(dict)
    for r in rows:
        enriched = dict(r)
        enriched["proj_p50_d"] = _live_proj_decimal(r, p3["rag_p50_ms"], p3["act_p50_ms"])
        enriched["proj_mean_d"] = _live_proj_decimal(r, p3["rag_mean_ms"], p3["act_mean_ms"])
        by_ev_arm[(r["event_id"], r["arm"])].append(enriched)
        by_ev_round[(r["event_id"], int(r["round"]))][r["arm"]] = enriched

    out_rows: list[dict[str, Any]] = []
    event_exact_meds: dict[str, dict[str, Decimal]] = {}
    for ev in sorted(meta_by_ev.keys()):
        m = meta_by_ev[ev]
        full_rs = by_ev_arm[(ev, "Full-Reexec")]
        base_rs = by_ev_arm[(ev, "DepGraph-Base")]
        darp_rs = by_ev_arm[(ev, "DARP")]
        rounds = sorted({int(x["round"]) for x in darp_rs})

        f_p50_d = _dmedian([x["proj_p50_d"] for x in full_rs])
        b_p50_d = _dmedian([x["proj_p50_d"] for x in base_rs])
        d_p50_d = _dmedian([x["proj_p50_d"] for x in darp_rs])

        f_mean_d = _dmedian([x["proj_mean_d"] for x in full_rs])
        b_mean_d = _dmedian([x["proj_mean_d"] for x in base_rs])
        d_mean_d = _dmedian([x["proj_mean_d"] for x in darp_rs])

        df_p50_d = _dmedian([by_ev_round[(ev, rd)]["DARP"]["proj_p50_d"] - by_ev_round[(ev, rd)]["Full-Reexec"]["proj_p50_d"] for rd in rounds])
        db_p50_d = _dmedian([by_ev_round[(ev, rd)]["DARP"]["proj_p50_d"] - by_ev_round[(ev, rd)]["DepGraph-Base"]["proj_p50_d"] for rd in rounds])
        df_mean_d = _dmedian([by_ev_round[(ev, rd)]["DARP"]["proj_mean_d"] - by_ev_round[(ev, rd)]["Full-Reexec"]["proj_mean_d"] for rd in rounds])
        db_mean_d = _dmedian([by_ev_round[(ev, rd)]["DARP"]["proj_mean_d"] - by_ev_round[(ev, rd)]["DepGraph-Base"]["proj_mean_d"] for rd in rounds])

        event_exact_meds[ev] = {
            "p3_p50_full": f_p50_d,
            "p3_p50_base": b_p50_d,
            "p3_p50_darp": d_p50_d,
            "p3_mean_full": f_mean_d,
            "p3_mean_base": b_mean_d,
            "p3_mean_darp": d_mean_d,
            "local_paired_diff": _dmedian([_dec(by_ev_round[(ev, rd)]["DARP"]["wall_ms"]) - _dec(by_ev_round[(ev, rd)]["DepGraph-Base"]["wall_ms"]) for rd in rounds]),
        }

        out_rows.append({
            "event_id": ev,
            "task_id": m["task_id"],
            "structure": m["structure"],
            "impact": m["impact"],
            "projection_basis": "P3_measured_components",
            "local_full_med_wall_ms": m["full_med_wall_ms"],
            "local_base_med_wall_ms": m["base_med_wall_ms"],
            "local_darp_med_wall_ms": m["darp_med_wall_ms"],
            "local_paired_med_diff_ms": m["paired_med_diff_ms"],
            "p3_p50_full_med_ms": _dround(f_p50_d, 2),
            "p3_p50_base_med_ms": _dround(b_p50_d, 2),
            "p3_p50_darp_med_ms": _dround(d_p50_d, 2),
            "p3_p50_diff_vs_full_ms": _dround(df_p50_d, 2),
            "p3_p50_pct_vs_full": _dpct(df_p50_d, f_p50_d, 2),
            "p3_p50_diff_vs_base_ms": _dround(db_p50_d, 2),
            "p3_p50_pct_vs_base": _dpct(db_p50_d, b_p50_d, 2),
            "p3_mean_full_med_ms": _dround(f_mean_d, 2),
            "p3_mean_base_med_ms": _dround(b_mean_d, 2),
            "p3_mean_darp_med_ms": _dround(d_mean_d, 2),
            "p3_mean_diff_vs_full_ms": _dround(df_mean_d, 2),
            "p3_mean_pct_vs_full": _dpct(df_mean_d, f_mean_d, 2),
            "p3_mean_diff_vs_base_ms": _dround(db_mean_d, 2),
            "p3_mean_pct_vs_base": _dpct(db_mean_d, b_mean_d, 2),
        })

    out_csv = live_dir / "table1_2_prod_projection.csv"
    with out_csv.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(out_rows[0].keys()))
        writer.writeheader()
        writer.writerows(out_rows)

    # Canonical subsets: all_18, common_pass_base_darp, common_pass_all3
    all_evs = sorted(meta_by_ev.keys())
    pass_bd_evs = [
        ev for ev in all_evs
        if all(x["quality_pass"] for x in by_ev_arm[(ev, "DepGraph-Base")])
        and all(x["quality_pass"] for x in by_ev_arm[(ev, "DARP")])
    ]
    pass_all3_evs = [
        ev for ev in pass_bd_evs
        if all(x["quality_pass"] for x in by_ev_arm[(ev, "Full-Reexec")])
    ]

    def _subset_stats(ev_list: list[str]) -> dict[str, Any]:
        sub_rows = [r for r in rows if r["event_id"] in set(ev_list)]
        calls_by_arm = {}
        rag_by_arm = {}
        sql_by_arm = {}
        for arm in ("Full-Reexec", "DepGraph-Base", "DARP"):
            ar = [r for r in sub_rows if r["arm"] == arm]
            calls_by_arm[arm] = sum(int(r["total_calls"]) for r in ar)
            rag_by_arm[arm] = sum(int(r["rag_calls"]) for r in ar)
            sql_by_arm[arm] = sum(int(r["sql_calls"]) for r in ar)

        f_p50_m = _dmean([event_exact_meds[e]["p3_p50_full"] for e in ev_list])
        b_p50_m = _dmean([event_exact_meds[e]["p3_p50_base"] for e in ev_list])
        d_p50_m = _dmean([event_exact_meds[e]["p3_p50_darp"] for e in ev_list])

        f_mean_m = _dmean([event_exact_meds[e]["p3_mean_full"] for e in ev_list])
        b_mean_m = _dmean([event_exact_meds[e]["p3_mean_base"] for e in ev_list])
        d_mean_m = _dmean([event_exact_meds[e]["p3_mean_darp"] for e in ev_list])

        local_diffs = [event_exact_meds[e]["local_paired_diff"] for e in ev_list]
        return {
            "event_ids": ev_list,
            "n_events": len(ev_list),
            "rounds_per_arm": len(ev_list) * 3,
            "calls_total": calls_by_arm,
            "rag_calls_total": rag_by_arm,
            "sql_calls_total": sql_by_arm,
            "call_change_vs_full_pct": _dpct_change(_dec(calls_by_arm["DARP"]), _dec(calls_by_arm["Full-Reexec"]), 2),
            "call_change_vs_base_pct": _dpct_change(_dec(calls_by_arm["DARP"]), _dec(calls_by_arm["DepGraph-Base"]), 2),
            "p3_p50_mean_ms": {
                "Full-Reexec": _dround(f_p50_m, 2),
                "DepGraph-Base": _dround(b_p50_m, 2),
                "DARP": _dround(d_p50_m, 2),
            },
            "p3_p50_change_vs_full_pct": _dpct_change(d_p50_m, f_p50_m, 2),
            "p3_p50_change_vs_base_pct": _dpct_change(d_p50_m, b_p50_m, 2),
            "p3_mean_mean_ms": {
                "Full-Reexec": _dround(f_mean_m, 2),
                "DepGraph-Base": _dround(b_mean_m, 2),
                "DARP": _dround(d_mean_m, 2),
            },
            "p3_mean_change_vs_full_pct": _dpct_change(d_mean_m, f_mean_m, 2),
            "p3_mean_change_vs_base_pct": _dpct_change(d_mean_m, b_mean_m, 2),
            "local_paired_diff_min_ms": _dround(min(local_diffs), 2) if local_diffs else 0.0,
            "local_paired_diff_max_ms": _dround(max(local_diffs), 2) if local_diffs else 0.0,
            "local_paired_diff_med_ms": _dround(_dmedian(local_diffs), 2) if local_diffs else 0.0,
        }

    # Standard n=54 / n=162 medians (strict average of middle two on even n!)
    overall_medians: dict[str, Any] = {}
    for arm in ("Full-Reexec", "DepGraph-Base", "DARP"):
        ar = [r for r in rows if r["arm"] == arm]
        overall_medians[arm] = {
            "n": len(ar),
            "wall_ms_std_median": _dround(_dmedian([_dec(r["wall_ms"]) for r in ar]), 3),
            "wall_ms_mean": _dround(_dmean([_dec(r["wall_ms"]) for r in ar]), 2),
            "index_build_ms_std_median": _dround(_dmedian([_dec(r["index_build_ms"]) for r in ar]), 3),
            "update_handling_ms_std_median": _dround(_dmedian([_dec(r["update_handling_ms"]) for r in ar]), 4),
            "dependency_bytes_std_median": _dround(_dmedian([_dec(r["dependency_bytes"]) for r in ar]), 1),
            "quality_pass_count": sum(1 for r in ar if r["quality_pass"]),
            "quality_pass_pct": _dround(Decimal(100) * Decimal(sum(1 for r in ar if r["quality_pass"])) / Decimal(len(ar)), 1),
        }
    overall_medians["all_162"] = {
        "n": len(rows),
        "wall_ms_std_median": _dround(_dmedian([_dec(r["wall_ms"]) for r in rows]), 3),
    }

    # Round-stratified sensitivity on common-pass Base+DARP subset
    round_sens: dict[str, Any] = {}
    for rd in (1, 2, 3):
        diffs_r = [
            _dec(by_ev_round[(ev, rd)]["DARP"]["wall_ms"]) - _dec(by_ev_round[(ev, rd)]["DepGraph-Base"]["wall_ms"])
            for ev in pass_bd_evs
        ]
        darp_more_cached = sum(
            1 for ev in pass_bd_evs
            if int(by_ev_round[(ev, rd)]["DARP"].get("cached_tokens", 0))
            > int(by_ev_round[(ev, rd)]["DepGraph-Base"].get("cached_tokens", 0))
        )
        round_sens[f"round_{rd}"] = {
            "n_events": len(pass_bd_evs),
            "paired_wall_diff_std_median_ms": _dround(_dmedian(diffs_r), 3),
            "darp_higher_cached_tokens_events": darp_more_cached,
        }

    # 12B vs 26B archived ratio check
    p_12b = EXP_DIR / "runs" / "live_162_gemma12b" / "runs.jsonl"
    speedup_vs_12b: dict[str, Any] = {}
    if p_12b.is_file():
        rows_12 = [json.loads(line) for line in p_12b.read_text(encoding="utf-8").splitlines() if line.strip()]
        for arm in ("Full-Reexec", "DepGraph-Base", "DARP"):
            m12 = _dmedian([_dec(r["wall_ms"]) for r in rows_12 if r["arm"] == arm])
            m26 = _dmedian([_dec(r["wall_ms"]) for r in rows if r["arm"] == arm])
            speedup_vs_12b[arm] = {
                "gemma12b_std_med_ms": _dround(m12, 3),
                "gemma26b_std_med_ms": _dround(m26, 3),
                "ratio_12b_over_26b": _dround(m12 / m26, 2) if m26 > 0 else None,
            }
        m12_all = _dmedian([_dec(r["wall_ms"]) for r in rows_12])
        m26_all = _dmedian([_dec(r["wall_ms"]) for r in rows])
        speedup_vs_12b["all_162"] = {
            "gemma12b_std_med_ms": _dround(m12_all, 3),
            "gemma26b_std_med_ms": _dround(m26_all, 3),
            "ratio_12b_over_26b": _dround(m12_all / m26_all, 2) if m26_all > 0 else None,
        }

    live_summary = {
        "n_runs": len(rows),
        "overall_std_medians": overall_medians,
        "subsets": {
            "all_18": _subset_stats(all_evs),
            "common_pass_base_darp": _subset_stats(pass_bd_evs),
            "common_pass_all3": _subset_stats(pass_all3_evs),
        },
        "round_sensitivity_common_pass_base_darp": round_sens,
        "speedup_vs_archived_12b": speedup_vs_12b,
    }
    return out_rows, live_summary


def project_short_streams(short_dir: Path, p3: dict[str, Decimal]) -> list[dict[str, Any]]:
    """Project P3 production end-to-end latencies for the 4 short streams with exact Decimals."""
    runs_path = short_dir / "short_streams_runs.jsonl"
    summary_path = short_dir / "table1_3_short_streams.csv"
    rows = [json.loads(line) for line in runs_path.read_text(encoding="utf-8").splitlines() if line.strip()]
    meta_rows = list(csv.DictReader(summary_path.open("r", encoding="utf-8")))

    by_sr: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    by_srd: dict[tuple[str, int], dict[str, dict[str, Any]]] = defaultdict(dict)
    for r in rows:
        p50_d, basis = _short_proj_decimal(r, p3["rag_p50_ms"], p3["act_p50_ms"])
        mean_d, _ = _short_proj_decimal(r, p3["rag_mean_ms"], p3["act_mean_ms"])
        enr = dict(r)
        enr["proj_p50_d"] = p50_d
        enr["proj_mean_d"] = mean_d
        enr["projection_basis"] = basis
        by_sr[(r["stream_id"], r["retention_strategy"])].append(enr)
        by_srd[(r["stream_id"], int(r["round"]))][r["retention_strategy"]] = enr

    out_rows: list[dict[str, Any]] = []
    for m in meta_rows:
        sid = m["stream_id"]
        ind_rs = by_sr[(sid, "unified_independent_value")]
        pat_rs = by_sr[(sid, "unified_path_value")]
        rounds = sorted({int(x["round"]) for x in pat_rs})

        ind_p50_d = _dmedian([x["proj_p50_d"] for x in ind_rs])
        pat_p50_d = _dmedian([x["proj_p50_d"] for x in pat_rs])
        diff_p50_d = _dmedian([by_srd[(sid, rd)]["unified_path_value"]["proj_p50_d"] - by_srd[(sid, rd)]["unified_independent_value"]["proj_p50_d"] for rd in rounds])

        ind_mean_d = _dmedian([x["proj_mean_d"] for x in ind_rs])
        pat_mean_d = _dmedian([x["proj_mean_d"] for x in pat_rs])
        diff_mean_d = _dmedian([by_srd[(sid, rd)]["unified_path_value"]["proj_mean_d"] - by_srd[(sid, rd)]["unified_independent_value"]["proj_mean_d"] for rd in rounds])

        out_rows.append({
            "stream_id": sid,
            "source_event": m["source_event"],
            "structure_type": m["structure_type"],
            "same_retention": m["same_retention"],
            "projection_basis": pat_rs[0]["projection_basis"],
            "local_ind_med_wall_ms": m["ind_med_wall_ms"],
            "local_path_med_wall_ms": m["path_med_wall_ms"],
            "p3_p50_ind_med_ms": _dround(ind_p50_d, 2),
            "p3_p50_path_med_ms": _dround(pat_p50_d, 2),
            "p3_p50_diff_ms": _dround(diff_p50_d, 2),
            "p3_p50_pct": _dpct(diff_p50_d, ind_p50_d, 2),
            "p3_mean_ind_med_ms": _dround(ind_mean_d, 2),
            "p3_mean_path_med_ms": _dround(pat_mean_d, 2),
            "p3_mean_diff_ms": _dround(diff_mean_d, 2),
            "p3_mean_pct": _dpct(diff_mean_d, ind_mean_d, 2),
        })

    out_csv = short_dir / "table1_3_prod_projection.csv"
    with out_csv.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(out_rows[0].keys()))
        writer.writeheader()
        writer.writerows(out_rows)
    return out_rows


def main() -> None:
    parser = argparse.ArgumentParser(description="Compute P3 measured-component production latency projections.")
    parser.add_argument("--live-dir", type=Path, default=EXP_DIR / "runs" / "live_162_gemma26b_fp8")
    parser.add_argument("--short-dir", type=Path, default=EXP_DIR / "runs" / "short_24_gemma26b_fp8")
    parser.add_argument("--profiles", type=Path, default=DATASET_DIR / "costs" / "deployment_profiles.json")
    args = parser.parse_args()

    p3 = load_p3_components(args.profiles)
    print(f"Loaded P3 measured components: { {k: float(v) for k, v in p3.items()} }")

    live_rows, live_summary = project_live_runs(args.live_dir, p3)
    short_rows = project_short_streams(args.short_dir, p3)

    canon = {
        "p3_components": {k: float(v) for k, v in p3.items()},
        "live": live_summary,
        "short_streams": short_rows,
    }
    (args.live_dir / "canonical_exp3_summary.json").write_text(
        json.dumps(canon, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print("\n=== Live Exp 3 Canonical Summary ===")
    for k, sub in live_summary["subsets"].items():
        print(
            f"  {k:22s} (n_ev={sub['n_events']:2d}, rds={sub['rounds_per_arm']:2d}): "
            f"calls={sub['calls_total']} | vsFull={sub['call_change_vs_full_pct']}% | vsBase={sub['call_change_vs_base_pct']}% | "
            f"P3-p50(vsFull={sub['p3_p50_change_vs_full_pct']}%, vsBase={sub['p3_p50_change_vs_base_pct']}%) | "
            f"P3-mean(vsFull={sub['p3_mean_change_vs_full_pct']}%, vsBase={sub['p3_mean_change_vs_base_pct']}%)"
        )
    print("\n=== Short 4 Streams P3 Summary ===")
    for r in short_rows:
        print(
            f"  {r['stream_id']} ({r['source_event']}) [{r['projection_basis']}] | "
            f"Ind/Path={r['p3_p50_ind_med_ms']:.2f}/{r['p3_p50_path_med_ms']:.2f}ms (diff={r['p3_p50_diff_ms']:+.2f}ms, {r['p3_p50_pct']:+.2f}%)"
        )


if __name__ == "__main__":
    main()
