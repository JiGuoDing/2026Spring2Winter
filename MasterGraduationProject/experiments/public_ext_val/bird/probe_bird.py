"""Probe 1A: BIRD dev (1,534 Qs) & mini_dev (500 Qs) feasibility probe.

Uses Xenova/bge-small-en-v1.5 ONNX (same runtime/family as bge-small-zh-v1.5 in dataset/).
All large DBs and model weights live outside the workspace in scratch/ext_val_cache/.
"""
from __future__ import annotations
import json
import math
import re
import sqlite3
import time
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np
import onnxruntime as ort
from tokenizers import Tokenizer

CACHE = Path(r"C:\Users\48520\.gemini\antigravity\brain\a2c6b52f-76f4-4486-9ca3-d26621cd11d7\scratch\ext_val_cache")
MODEL_DIR = CACHE / "models" / "bge-small-en-v1.5"
BIRD_DIR = CACHE / "bird"
DEV_ROOT = BIRD_DIR / "dev_raw" / "dev_20240627"
OUT_DIR = Path(__file__).resolve().parent
THRESHOLDS = (0.80, 0.85, 0.88, 0.90, 0.92)


def encode_bge_en(texts: list[str], batch_size: int = 64) -> np.ndarray:
    tok = Tokenizer.from_file(str(MODEL_DIR / "tokenizer.json"))
    tok.enable_truncation(max_length=512)
    tok.enable_padding(pad_id=0, pad_token="[PAD]")
    sess = ort.InferenceSession(str(MODEL_DIR / "onnx" / "model.onnx"), providers=["CPUExecutionProvider"])
    input_names = {i.name for i in sess.get_inputs()}

    vecs = []
    for i in range(0, len(texts), batch_size):
        batch = texts[i : i + batch_size]
        enc = tok.encode_batch(batch)
        ids = np.array([e.ids for e in enc], dtype=np.int64)
        mask = np.array([e.attention_mask for e in enc], dtype=np.int64)
        feed = {"input_ids": ids, "attention_mask": mask}
        if "token_type_ids" in input_names:
            feed["token_type_ids"] = np.zeros_like(ids)
        out = sess.run(None, feed)[0]
        # CLS pooling (standard BGE-v1.5)
        cls = out[:, 0, :].astype(np.float32)
        norms = np.linalg.norm(cls, axis=1, keepdims=True)
        norms[norms == 0] = 1.0
        vecs.append(cls / norms)
    return np.vstack(vecs)


def has_top_level_keyword(sql: str, kw: str) -> bool:
    """Roughly detect top-level ORDER BY / LIMIT outside parentheses & single quotes."""
    s = re.sub(r"'(?:''|[^'])*'", " ", sql)
    s = re.sub(r'"(?:""|[^"])*"', " ", s)
    depth = 0
    top_chars = []
    for ch in s:
        if ch == "(":
            depth += 1
            top_chars.append(" ")
        elif ch == ")":
            depth = max(0, depth - 1)
            top_chars.append(" ")
        elif depth == 0:
            top_chars.append(ch)
        else:
            top_chars.append(" ")
    top = "".join(top_chars)
    return re.search(rf"\b{kw}\b", top, flags=re.IGNORECASE) is not None


def norm_cell(v):
    if v is None:
        return ("NULL", None)
    if isinstance(v, bool):
        return ("BOOL", int(v))
    if isinstance(v, (int, float)):
        if isinstance(v, float) and (math.isnan(v) or math.isinf(v)):
            return ("FLOAT_SPECIAL", str(v))
        # Round to 1e-6 for stable equality across numeric formatting
        return ("NUM", round(float(v), 6))
    if isinstance(v, bytes):
        return ("BYTES", v.hex())
    return ("STR", str(v))


def exec_sql_signature(conn: sqlite3.Connection, sql: str, timeout_s: float = 5.0) -> dict:
    deadline = time.monotonic() + timeout_s

    def progress():
        return 1 if time.monotonic() > deadline else 0

    conn.set_progress_handler(progress, 10000)
    try:
        cur = conn.execute(sql)
        rows = cur.fetchmany(20001)
        truncated = len(rows) > 20000
        if truncated:
            rows = rows[:20000]
        ncols = len(cur.description) if cur.description else 0
    except sqlite3.OperationalError as exc:
        msg = str(exc).lower()
        return {"status": "timeout" if "interrupted" in msg else "error", "error": str(exc)[:180]}
    except Exception as exc:
        return {"status": "error", "error": str(exc)[:180]}
    finally:
        conn.set_progress_handler(None, 0)

    has_order = has_top_level_keyword(sql, r"ORDER\s+BY")
    has_limit = has_top_level_keyword(sql, r"LIMIT")
    nondet_limit = bool(has_limit and not has_order)

    norm_rows = [tuple(norm_cell(c) for c in r) for r in rows]
    ordered_sig = (ncols, tuple(norm_rows))
    multiset_sig = (ncols, tuple(sorted(norm_rows, key=str)))

    is_empty = len(rows) == 0
    is_scalar_zero_one_null = (
        len(rows) == 1
        and ncols == 1
        and (
            rows[0][0] is None
            or (isinstance(rows[0][0], (int, float)) and abs(float(rows[0][0])) <= 1.0 and float(rows[0][0]) in (0.0, 1.0))
        )
    )
    return {
        "status": "ok",
        "truncated": truncated,
        "nrows": len(rows),
        "ncols": ncols,
        "has_order": has_order,
        "nondet_limit": nondet_limit,
        "is_empty": is_empty,
        "is_scalar_01n": is_scalar_zero_one_null,
        "sig": ordered_sig if has_order else multiset_sig,
        "sig_kind": "ordered" if has_order else "multiset",
    }


def classify_pair(ra: dict, rb: dict) -> str:
    if ra["status"] != "ok" or rb["status"] != "ok":
        return "unexec"
    if ra["truncated"] or rb["truncated"]:
        return "truncated"
    if ra["nondet_limit"] or rb["nondet_limit"]:
        return "nondet_limit"
    # If one has ORDER BY and the other doesn't, compare as multiset if identical content
    equal = (ra["sig"] == rb["sig"]) if (ra["sig_kind"] == rb["sig_kind"]) else (
        ra["ncols"] == rb["ncols"] and sorted(ra["sig"][1], key=str) == sorted(rb["sig"][1], key=str)
    )
    if not equal:
        return "conflict"
    if ra["is_empty"] and rb["is_empty"]:
        return "match_degenerate_empty"
    if ra["is_scalar_01n"] and rb["is_scalar_01n"]:
        return "match_degenerate_01n"
    return "match_nondegenerate"


def main():
    dev = json.loads((DEV_ROOT / "dev.json").read_text(encoding="utf-8"))
    mini = [json.loads(ln) for ln in (BIRD_DIR / "data" / "mini_dev_sqlite.jsonl").open(encoding="utf-8")]
    print(f"Loaded BIRD dev={len(dev)}, mini_dev={len(mini)}")

    # 1. Overlap check: mini_dev vs full dev
    dev_q = {(r["db_id"], r["question"].strip().lower()) for r in dev}
    mini_q = {(r["db_id"], r["question"].strip().lower()) for r in mini}
    dev_sql = {(r["db_id"], re.sub(r"\s+", " ", r["SQL"].strip().lower())) for r in dev}
    mini_sql = {(r["db_id"], re.sub(r"\s+", " ", r["SQL"].strip().lower())) for r in mini}
    overlap = {
        "mini_dev_count": len(mini),
        "dev_count": len(dev),
        "mini_q_in_dev_q": len(mini_q & dev_q),
        "mini_q_only": len(mini_q - dev_q),
        "mini_sql_in_dev_sql": len(mini_sql & dev_sql),
    }

    # 2. Execute all dev gold SQLs read-only
    db_root = DEV_ROOT / "dev_databases"
    conns: dict[str, sqlite3.Connection] = {}
    exec_stats = Counter()
    results = []
    db_counts = Counter()
    t0 = time.monotonic()
    for r in dev:
        db_id = r["db_id"]
        db_counts[db_id] += 1
        if db_id not in conns:
            p = db_root / db_id / f"{db_id}.sqlite"
            conns[db_id] = sqlite3.connect(f"file:{p.as_posix()}?mode=ro", uri=True)
        res = exec_sql_signature(conns[db_id], r["SQL"], timeout_s=5.0)
        exec_stats[res["status"]] += 1
        if res["status"] == "ok":
            if res["is_empty"]:
                exec_stats["ok_empty"] += 1
            if res["is_scalar_01n"]:
                exec_stats["ok_scalar_01n"] += 1
            if res["nondet_limit"]:
                exec_stats["ok_nondet_limit"] += 1
            if res["truncated"]:
                exec_stats["ok_truncated"] += 1
        results.append(res)
    for c in conns.values():
        c.close()
    print(f"Executed {len(dev)} SQLs in {time.monotonic()-t0:.1f}s -> {dict(exec_stats)}")

    # 3. Encode questions with BGE-small-en-v1.5 ONNX
    t1 = time.monotonic()
    embs = encode_bge_en([r["question"] for r in dev], batch_size=64)
    print(f"Encoded {len(dev)} questions ({embs.shape}) in {time.monotonic()-t1:.1f}s")

    # Save embeddings in scratch cache for reuse in Stage 2 (zero recompute)
    np.savez_compressed(CACHE / "bird" / "dev_bge_en_embeddings.npz", embeddings=embs)

    # 4. Within-DB static pair & 20-seed sequential top-1 analysis
    by_db = defaultdict(list)
    for idx, r in enumerate(dev):
        by_db[r["db_id"]].append(idx)

    static_summary = {}
    seq_summary = {}
    for thr in THRESHOLDS:
        pair_cls = Counter()
        pair_dbs = set()
        pair_qs = set()
        sample_conflicts = []
        for db_id, idxs in sorted(by_db.items()):
            sub = embs[idxs]
            sim = sub @ sub.T
            n = len(idxs)
            for i in range(n):
                for j in range(i + 1, n):
                    s = float(sim[i, j])
                    if s >= thr:
                        gi, gj = idxs[i], idxs[j]
                        cls = classify_pair(results[gi], results[gj])
                        pair_cls[cls] += 1
                        pair_dbs.add(db_id)
                        pair_qs.update((gi, gj))
                        if cls == "conflict" and len(sample_conflicts) < 5:
                            sample_conflicts.append({
                                "db_id": db_id,
                                "sim": round(s, 4),
                                "q1": dev[gi]["question"],
                                "q2": dev[gj]["question"],
                                "nrows1": results[gi].get("nrows"),
                                "nrows2": results[gj].get("nrows"),
                            })
        decidable = pair_cls["match_nondegenerate"] + pair_cls["match_degenerate_empty"] + pair_cls["match_degenerate_01n"] + pair_cls["conflict"]
        total_pairs = sum(pair_cls.values())
        static_summary[f"{thr:.2f}"] = {
            "total_pairs": total_pairs,
            "pairs_per_100_q": round(100 * total_pairs / len(dev), 2),
            "unique_questions_covered": len(pair_qs),
            "unique_q_coverage_pct": round(100 * len(pair_qs) / len(dev), 2),
            "dbs_covered": len(pair_dbs),
            "decidable_pairs": decidable,
            "breakdown": dict(pair_cls),
            "conflict_pct_of_decidable": round(100 * pair_cls["conflict"] / decidable, 2) if decidable else None,
            "degenerate_match_pct_of_decidable": round(
                100 * (pair_cls["match_degenerate_empty"] + pair_cls["match_degenerate_01n"]) / decidable, 2
            ) if decidable else None,
            "sample_conflicts": sample_conflicts,
        }

        # 20-seed sequential top-1 (within db_id)
        rng = np.random.default_rng(20261223)
        seed_totals = defaultdict(list)
        for seed_idx in range(20):
            cnt = Counter()
            for db_id, idxs in sorted(by_db.items()):
                perm = rng.permutation(idxs)
                sub = embs[perm]
                sim = sub @ sub.T
                for pos in range(1, len(perm)):
                    best_prev = int(np.argmax(sim[pos, :pos]))
                    best_sim = float(sim[pos, best_prev])
                    if best_sim >= thr:
                        cls = classify_pair(results[perm[pos]], results[perm[best_prev]])
                        cnt[cls] += 1
            for k in ("match_nondegenerate", "match_degenerate_empty", "match_degenerate_01n", "conflict", "nondet_limit", "unexec", "truncated"):
                seed_totals[k].append(cnt[k])
            seed_totals["total"].append(sum(cnt.values()))
        seq_summary[f"{thr:.2f}"] = {
            k: round(float(np.mean(v)), 2) for k, v in seed_totals.items()
        }

    # 5. Per-DB summary at threshold 0.85 to propose clean DB-level dev/eval split
    per_db = {}
    for db_id, idxs in sorted(by_db.items()):
        sub = embs[idxs]
        sim = sub @ sub.T
        c85 = Counter()
        for i in range(len(idxs)):
            for j in range(i + 1, len(idxs)):
                if sim[i, j] >= 0.85:
                    c85[classify_pair(results[idxs[i]], results[idxs[j]])] += 1
        per_db[db_id] = {
            "questions": len(idxs),
            "exec_ok": sum(1 for gi in idxs if results[gi]["status"] == "ok"),
            "pairs_085_total": sum(c85.values()),
            "pairs_085_conflict": c85["conflict"],
            "pairs_085_match_nondeg": c85["match_nondegenerate"],
            "pairs_085_match_deg": c85["match_degenerate_empty"] + c85["match_degenerate_01n"],
        }

    # Propose balanced DB-level split: ~4 dev DBs (rule dev) / ~7 held-out DBs (formal eval)
    ranked_dbs = sorted(per_db.items(), key=lambda kv: -kv[1]["pairs_085_total"])
    dev_split_dbs = sorted(k for k, _ in ranked_dbs[1::3])[:4]
    eval_split_dbs = sorted(k for k in per_db if k not in dev_split_dbs)

    report = {
        "model": "Xenova/bge-small-en-v1.5 (ONNX, CLS pool, L2 normalized)",
        "dataset": "BIRD dev (dev_20240627, 11 SQLite DBs)",
        "overlap_mini_vs_dev": overlap,
        "exec_stats": dict(exec_stats),
        "static_pairs_by_threshold": static_summary,
        "sequential_top1_mean_over_20_seeds": seq_summary,
        "per_db_at_085": per_db,
        "proposed_db_split": {
            "rule_dev_dbs": dev_split_dbs,
            "rule_dev_questions": sum(per_db[d]["questions"] for d in dev_split_dbs),
            "rule_dev_pairs_085": sum(per_db[d]["pairs_085_total"] for d in dev_split_dbs),
            "formal_eval_dbs": eval_split_dbs,
            "formal_eval_questions": sum(per_db[d]["questions"] for d in eval_split_dbs),
            "formal_eval_pairs_085": sum(per_db[d]["pairs_085_total"] for d in eval_split_dbs),
        },
    }
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    out_path = OUT_DIR / "probe_report.json"
    out_path.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print("SAVED ->", out_path)
    print(json.dumps({
        "overlap": overlap,
        "exec_stats": dict(exec_stats),
        "static_080_085_088_090_092": {
            t: {k: v for k, v in static_summary[t].items() if k != "sample_conflicts"}
            for t in static_summary
        },
        "seq_top1_mean": seq_summary,
        "proposed_db_split": report["proposed_db_split"],
    }, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
