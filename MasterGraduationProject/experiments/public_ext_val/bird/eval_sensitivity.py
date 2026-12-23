"""Read-only sensitivity supplement for frozen Stage 2 BIRD evaluation.

Reuses eval_bird.py's frozen online verifier without changing any decision rule,
recording:
  - Set-based (duplicate-insensitive) SQLite comparison sensitivity alongside multiset
  - Raw candidate counts (N_all) vs decidable counts (N_dec)
  - Distinct matched pairs admitted (incl. exact-duplicate question count)
"""
from __future__ import annotations

import json
import sqlite3
from pathlib import Path

import numpy as np

import eval_bird as eb


def classify_set_based(ra: dict, rb: dict) -> str:
    if ra["status"] != "ok" or rb["status"] != "ok":
        return "unexec"
    if ra["truncated"] or rb["truncated"]:
        return "truncated"
    if ra["nondet_limit"] or rb["nondet_limit"]:
        return "nondet_limit"
    s1 = (ra["ncols"], frozenset(ra["sig"][1]))
    s2 = (rb["ncols"], frozenset(rb["sig"][1]))
    if s1 != s2:
        return "conflict"
    if ra["is_empty"] and rb["is_empty"]:
        return "match_degenerate_empty"
    if ra["is_scalar_01n"] and rb["is_scalar_01n"]:
        return "match_degenerate_01n"
    return "match_nondegenerate"


def main() -> None:
    dev = json.loads((eb.DEV_ROOT / "dev.json").read_text(encoding="utf-8"))
    tables_json = json.loads((eb.DEV_ROOT / "dev_tables.json").read_text(encoding="utf-8"))
    embs = np.load(eb.EMB_PATH)["embeddings"].astype(np.float32)
    schema_idx = eb.build_schema_index(tables_json)
    feats = [eb.extract_features(r["question"], r["db_id"], schema_idx) for r in dev]

    conns: dict[str, sqlite3.Connection] = {}
    results = []
    by_db: dict[str, list[int]] = {}
    for idx, r in enumerate(dev):
        db_id = r["db_id"]
        by_db.setdefault(db_id, []).append(idx)
        if db_id not in conns:
            p = eb.DEV_ROOT / "dev_databases" / db_id / f"{db_id}.sqlite"
            conns[db_id] = sqlite3.connect(f"file:{p.as_posix()}?mode=ro", uri=True)
        results.append(eb.exec_sql_signature(conns[db_id], r["SQL"], timeout_s=10.0))
    for c in conns.values():
        c.close()

    report = json.loads((eb.OUT_DIR / "eval_report.json").read_text(encoding="utf-8"))
    out: dict = {"note": "Frozen eval_bird.py rules; read-only set-based sensitivity supplement.", "held_out_7dbs_seq_20seeds": {}}

    for thr in (0.85, 0.88):
        tk = f"{thr:.2f}"
        streams = eb.collect_seq_top1_candidates(embs, by_db, eb.EVAL_DBS, thr)
        thr_eq_dev = report["equal_rate_thresholds"][tk]["thr_eq_frozen_from_dev"]
        block: dict = {"raw_N_all_mean": round(float(np.mean([len(st) for st in streams])), 2), "strategies": {}}
        for label, strat, t in [
            ("sim_only", "sim_only", thr),
            ("sim_param", "sim_param", thr),
            ("sim_param_schema", "sim_param_schema", thr),
            ("sim_equal_rate_frozen_dev", "sim_only", thr_eq_dev),
        ]:
            per_seed = []
            uniq_matches = set()
            uniq_dups = set()
            for st in streams:
                recs = []
                for gi, gj, s in st:
                    adm, rsn = eb.decide_pair(strat, s, t, feats[gi], feats[gj])
                    gt = classify_set_based(results[gi], results[gj])
                    recs.append((adm, rsn, gt))
                    if adm and eb.is_match(gt):
                        k = (min(gi, gj), max(gi, gj))
                        uniq_matches.add(k)
                        if dev[gi]["question"].strip().lower() == dev[gj]["question"].strip().lower():
                            uniq_dups.add(k)
                per_seed.append(eb.summarize_decisions(recs))
            def mean_of(key: str):
                vals = [d[key] for d in per_seed if d[key] is not None]
                return round(float(np.mean(vals)), 6) if vals else None
            block["strategies"][label] = {
                "threshold": t,
                "N_dec_mean": mean_of("N_dec"),
                "A_over_N": mean_of("A_over_N"),
                "C_over_N": mean_of("C_over_N"),
                "W_over_N": mean_of("W_over_N"),
                "W_over_A": mean_of("W_over_A"),
                "conflict_interception_rate": mean_of("conflict_interception_rate"),
                "false_rejection_rate": mean_of("false_rejection_rate"),
                "unique_admitted_match_pairs": len(uniq_matches),
                "unique_exact_duplicate_q_pairs": len(uniq_dups),
            }
        out["held_out_7dbs_seq_20seeds"][tk] = block

    out_path = eb.OUT_DIR / "eval_sensitivity.json"
    out_path.write_text(json.dumps(out, indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
    print("SAVED ->", out_path)


if __name__ == "__main__":
    main()
