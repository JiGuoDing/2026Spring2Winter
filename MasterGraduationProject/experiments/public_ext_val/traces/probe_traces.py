"""Probe 1B: Mooncake / Azure production trace compatibility & snapshot-consistency probe.

Read-only inspection of existing dataset/ assets. Outputs JSON report to this directory.
"""
from __future__ import annotations
import json
import math
from collections import Counter
from datetime import datetime
from pathlib import Path
import numpy as np

ROOT = Path(__file__).resolve().parents[3]
V12 = ROOT / "dataset" / "v1_long_v12"
STREAMS = ROOT / "dataset" / "events" / "streams"
OUT = Path(__file__).resolve().parent / "probe_report.json"


def parse_ts(s: str) -> float:
    return datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp()


def arrival_stats(ts_list: list[float], label: str) -> dict:
    ts = np.sort(np.array(ts_list, dtype=np.float64))
    ts = ts - ts[0]
    dur = float(ts[-1])
    iat = np.diff(ts)
    mean_iat = float(np.mean(iat))
    std_iat = float(np.std(iat))
    cv_iat = std_iat / mean_iat if mean_iat > 0 else 0.0
    p50_iat, p95_iat, p99_iat, max_iat = [float(x) for x in np.percentile(iat, [50, 95, 99, 100])]

    fano = {}
    par = {}
    for w_s in (60, 300, 900):
        n_bins = max(1, int(math.ceil(dur / w_s)))
        counts, _ = np.histogram(ts, bins=np.linspace(0, n_bins * w_s, n_bins + 1))
        m = float(np.mean(counts))
        v = float(np.var(counts))
        fano[f"{w_s}s"] = round(v / m, 3) if m > 0 else 0.0
        par[f"{w_s}s"] = round(float(np.max(counts)) / m, 3) if m > 0 else 0.0

    # Zero-second concurrent arrivals fraction
    zero_iat_frac = float(np.mean(iat == 0))
    return {
        "label": label,
        "requests": int(len(ts)),
        "duration_hours": round(dur / 3600.0, 3),
        "mean_rps": round(len(ts) / dur, 4) if dur > 0 else 0.0,
        "mean_rph": round(len(ts) / (dur / 3600.0), 2) if dur > 0 else 0.0,
        "iat_mean_s": round(mean_iat, 3),
        "iat_p50_s": round(p50_iat, 3),
        "iat_p95_s": round(p95_iat, 3),
        "iat_p99_s": round(p99_iat, 3),
        "iat_max_s": round(max_iat, 3),
        "iat_cv": round(cv_iat, 3),
        "zero_iat_frac": round(zero_iat_frac, 4),
        "fano_factor": fano,
        "peak_to_mean_ratio": par,
    }


def main():
    v4_rows = [json.loads(ln) for ln in (V12 / "streams" / "v1_test_4.jsonl").open(encoding="utf-8")]
    u4_rows = [json.loads(ln) for ln in (V12 / "updates" / "v1_test_4_updates.jsonl").open(encoding="utf-8")]
    mc_rows = [json.loads(ln) for ln in (STREAMS / "trace_mooncake_3000.jsonl").open(encoding="utf-8")]
    az_rows = [json.loads(ln) for ln in (STREAMS / "trace_azure_3000.jsonl").open(encoding="utf-8")]

    v4_ts = [parse_ts(r["timestamp"]) for r in v4_rows]
    mc_ts = [parse_ts(r["timestamp"]) for r in mc_rows]
    az_ts = [parse_ts(r["timestamp"]) for r in az_rows]

    stats = {
        "v1_test_4": arrival_stats(v4_ts, "v1_test_4 (standard 48h)"),
        "trace_mooncake_3000": arrival_stats(mc_ts, "trace_mooncake_3000 (18h)"),
        "trace_azure_3000": arrival_stats(az_ts, "trace_azure_3000 (18h)"),
    }

    # Check direct schema compatibility of Mooncake/Azure with sim/rekey/runtime.py
    v4_keys = set(v4_rows[0].keys())
    mc_keys = set(mc_rows[0].keys())
    missing_for_v12 = sorted(v4_keys - mc_keys)
    mc_emb_nonnull = sum(1 for r in mc_rows if r.get("query_emb") is not None)
    az_emb_nonnull = sum(1 for r in az_rows if r.get("query_emb") is not None)

    # Check snapshot distribution & coupling with update timestamps in v1_test_4
    t0 = v4_ts[0]
    snap_ranges = {}
    for r, t in zip(v4_rows, v4_ts):
        sn = r["snapshot"]["index"]
        rel = t - t0
        lo, hi, cnt = snap_ranges.get(sn, (rel, rel, 0))
        snap_ranges[sn] = (min(lo, rel), max(hi, rel), cnt + 1)
    snap_summary = {
        sn: {"min_h": round(lo / 3600, 3), "max_h": round(hi / 3600, 3), "count": cnt}
        for sn, (lo, hi, cnt) in sorted(snap_ranges.items())
    }

    # Check how eval_only & observed fields depend on updates
    sample_u = u4_rows[0]
    eval_keys = list(v4_rows[0].get("eval_only", {}).keys())
    snap_count_match = {}
    # Check if every snapshot change aligns cleanly with update timestamps or periodic epochs
    snap_transitions = []
    prev_sn = v4_rows[0]["snapshot"]["index"]
    for i, (r, t) in enumerate(zip(v4_rows, v4_ts)):
        sn = r["snapshot"]["index"]
        if sn != prev_sn:
            snap_transitions.append({"req_idx": i, "rel_h": round((t - t0) / 3600, 4), "from": prev_sn, "to": sn})
            prev_sn = sn

    # Check whether query_text in Mooncake/Azure maps cleanly to v12 paraphrases/Catalog
    v12_paras = {json.loads(ln)["query_text"] for ln in (V12 / "paraphrases_2400.jsonl").open(encoding="utf-8")}
    mc_texts = {r["query_text"] for r in mc_rows}
    az_texts = {r["query_text"] for r in az_rows}

    # Check update event timestamps & delay stats
    u_eff = [parse_ts(u["eval_only"]["effective_at"]) - t0 for u in u4_rows]
    u_not = [parse_ts(u["timestamp"]) - t0 for u in u4_rows]
    u_delay = [n - e for e, n in zip(u_eff, u_not)]

    # Check whether request truth_snapshot aligns with request snapshot.index
    obs_diff_by_snap = Counter()
    for r in v4_rows:
        ev = r["eval_only"]
        obs_diff_by_snap[bool(ev.get("truth_snapshot") != r["snapshot"]["index"])] += 1

    # Check build_v1_long_v12.py truth regeneration feasibility
    truth_keys = set(json.loads((V12 / "truth_by_snapshot.json").read_text(encoding="utf-8")).keys())
    has_docs = (V12 / "docs_v1_long.jsonl").exists()
    has_obs_idx = (V12 / "observed_retrieval_index.json").exists()

    # Check ratio of Mooncake/Azure requests vs v1_test_4
    compat = {
        "v1_test_4_keys": sorted(v4_keys),
        "trace_keys": sorted(mc_keys),
        "missing_keys_in_trace": missing_for_v12,
        "mooncake_nonnull_query_emb": mc_emb_nonnull,
        "azure_nonnull_query_emb": az_emb_nonnull,
        "mooncake_text_in_v12_paraphrases": f"{len(mc_texts & v12_paras)}/{len(mc_texts)}",
        "azure_text_in_v12_paraphrases": f"{len(az_texts & v12_paras)}/{len(az_texts)}",
        "v1_test_4_eval_only_keys": eval_keys,
        "v1_test_4_update_keys": sorted(sample_u.keys()),
        "v1_test_4_update_count": len(u4_rows),
        "v1_test_4_update_delay_s_range": [round(min(u_delay), 1), round(max(u_delay), 1)],
        "v1_test_4_snapshot_ranges": snap_summary,
        "v1_test_4_snapshot_transitions": snap_transitions[:12],
        "v1_test_4_num_transitions": len(snap_transitions),
        "v1_test_4_doc_version_lag_requests": dict(obs_diff_by_snap),
        "v12_has_truth_by_snapshot": bool(truth_keys),
        "v12_truth_top_keys_sample": sorted(truth_keys)[:5],
        "v12_has_docs_v1_long": has_docs,
        "v12_has_observed_retrieval_index": has_obs_idx,
    }

    report = {
        "arrival_stats": stats,
        "compatibility_matrix": compat,
        "grafting_assessment": {
            "direct_old_3000_replay_viable": False,
            "direct_old_3000_reason": (
                "Legacy 3,000-req streams lack eval_only, observed_doc_ids, observed_rag_chunks, "
                "rag_bundle_ids, and non-null query_emb, and cover 18h vs 48h (166.7 vs 312.5 rph). "
                "Cannot run through sim/rekey/runtime.py directly without fabricating missing fields."
            ),
            "timestamp_grafting_requires_rebuilding": [
                "snapshot.index assigned by new request timestamp vs update epoch schedule",
                "observed_doc_ids & observed_rag_chunks (retrieval view at new notified_at)",
                "eval_only ground truth (effective_doc_versions / stale flags at new effective_at)",
                "query_text/order kept identical so Catalog result_key stays valid",
                "original-timestamp replay equivalence test against frozen sim/results/result_key_v2_20261221/",
            ],
            "frozen_core_modification_needed": False,
            "verdict_note": "See stage-1 assessment for Go/No-Go after checking docs_v1_long and observed_retrieval_index rebuild logic.",
        },
    }
    OUT.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
