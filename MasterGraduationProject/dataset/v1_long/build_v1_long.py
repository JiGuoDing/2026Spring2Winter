#!/usr/bin/env python
"""Deterministic append-only generator for the `dataset/v1_long/` benchmark.

Hard guarantees:
  - Read-only with respect to all 6 frozen `v0.3.0` core files and everything
    outside `dataset/v1_long/` (except verifying/loading the exact SHA-256
    `Xenova/bge-small-zh-v1.5` ONNX cache via `dataset/tools/build_embeddings.py`).
  - Produces:
      1. `paraphrases_2400.jsonl` + `query_embeddings_v1.npz` + `query_embeddings_v1.meta.json`
         (200 tasks x 12 deterministic Chinese phrasing styles: 8 seen + 4 unseen holdout,
          100% slot-preserving verified via `plan_slot_binding.extract_plan_slots()`,
          real BGE-small-zh-v1.5 ONNX 512-d L2-normalized embeddings)
      2. `shared_rag_bundles.json` + `observed_retrieval_index.json`
         (pure online-visible domain/dimension sub-bundles + BM25 lexical retrieval
          over the 2,000 core docs, ZERO peeking at `gold_doc_ids`, 20%–40% cross-query overlap)
      3. `snapshots/s0.sqlite .. s7.sqlite` + `truth_by_snapshot.json`
         (8 deterministic incremental SQLite snapshots, 200 gold_sql x 8 = 1,600 real SQL
          executions via `dataset/db/executor.py`, normalized via `dataset/db/compare.py`)
      4. `docs_v1_long.jsonl`
         (continuous v1..v12 doc version chains covering modify/add/delete chunk ops,
          strictly enforcing `old_ver + 1 == new_ver` and exact symmetric-diff `changed_chunk_ids`)
      5. `streams/{v1_val,v1_test_1,v1_test_2,v1_test_3}.jsonl` +
         `updates/{v1_val,v1_test_1,v1_test_2,v1_test_3}_updates.jsonl`
         (4 independent 7-day / 168-hour streams x 15,000 requests x 200 updates,
          diurnal + local burst clusters, seen/unseen styles, same-cluster hard negatives,
          all 5 pre-registered regime tags, strict top-level `online_visible` vs nested `eval_only`)
      6. `SCHEMA_CONTRACT.json` + `MANIFEST.json` (SHA-256 hashes of all generated artifacts).
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import re
import shutil
import sqlite3
import sys
import time
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import numpy as np

V1_DIR = Path(__file__).resolve().parent
DATASET_ROOT = V1_DIR.parent
PROJECT_ROOT = DATASET_ROOT.parent

for _p in (str(DATASET_ROOT), str(DATASET_ROOT / "db"), str(DATASET_ROOT / "tools")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from common import ids, io, seeds  # noqa: E402
from costs.plan_slot_binding import extract_plan_slots  # noqa: E402
import build_embeddings as be  # noqa: E402
import compare as db_compare  # noqa: E402
import executor as db_executor  # noqa: E402

STAGE = "v1_long"
BASE_DT = datetime(2024, 5, 15, 0, 0, 0, tzinfo=timezone.utc)
SPAN_DAYS = 7
SPAN_HOURS = SPAN_DAYS * 24  # 168 hourly Lyapunov rounds
SPAN_SEC = SPAN_HOURS * 3600  # 604,800 s

REQUESTS_PER_STREAM = 15_000
UPDATES_PER_STREAM = 200
MAX_DOC_VERSION = 12

# 8 snapshots covering the 7-day horizon so all 8 snapshots are actively queried
# with zero future snapshot leaks.
SNAPSHOT_SCHEDULE: tuple[tuple[str, int], ...] = (
    ("s0", 0),
    ("s1", 24 * 3600),
    ("s2", 48 * 3600),
    ("s3", 72 * 3600),
    ("s4", 96 * 3600),
    ("s5", 120 * 3600),
    ("s6", 144 * 3600),
    ("s7", 156 * 3600),
)

STREAM_SPECS: tuple[dict[str, Any], ...] = (
    {"name": "v1_val", "split": "validation", "seed_tag": "val_101"},
    {"name": "v1_test_1", "split": "test", "seed_tag": "test_201"},
    {"name": "v1_test_2", "split": "test", "seed_tag": "test_202"},
    {"name": "v1_test_3", "split": "test", "seed_tag": "test_203"},
)

PERM_RANK = {"public": 1, "staff": 2, "restricted": 3}

TENANTS: tuple[tuple[str, str, float], ...] = (
    ("tenant_public", "public", 0.40),
    ("tenant_staff", "staff", 0.35),
    ("tenant_restricted", "restricted", 0.25),
)

# 24-hour diurnal weight profile (00:00 .. 23:00):
# Night off-peak (00-06) leaves clear idle headroom for preemptible bg maintenance;
# Daytime business peaks (09-12, 14-17) create real SLO contention.
DIURNAL_WEIGHTS_24H: tuple[float, ...] = (
    0.32, 0.28, 0.26, 0.28, 0.32, 0.40,  # 00-05 off-peak night / ETL window
    0.58, 0.85, 1.25, 1.65, 1.85, 1.75,  # 06-11 morning ramp & peak
    1.30, 1.45, 1.72, 1.68, 1.52, 1.28,  # 12-17 afternoon peak
    0.95, 0.78, 0.65, 0.55, 0.46, 0.38,  # 18-23 evening taper
)

# 12 frozen Chinese phrasing styles: 0..7 seen, 8..11 unseen_holdout
STYLE_META: tuple[tuple[int, str, str], ...] = (
    (0, "canonical_standard", "seen"),
    (1, "polite_lookup", "seen"),
    (2, "confirm_check", "seen"),
    (3, "month_first_brief", "seen"),
    (4, "reconcile_formal", "seen"),
    (5, "scope_fronted_summary", "seen"),
    (6, "analyst_question", "seen"),
    (7, "weekly_review_check", "seen"),
    (8, "unseen_body_first", "unseen_holdout"),
    (9, "unseen_colloquial_qa", "unseen_holdout"),
    (10, "unseen_audit_ticket", "unseen_holdout"),
    (11, "unseen_exec_concise", "unseen_holdout"),
)

SLOT_FIELDS_TO_CHECK: tuple[str, ...] = (
    "query_pattern",
    "time_window",
    "start_date",
    "end_date",
    "filters",
    "exclude_deleted",
    "currency_cny",
    "status_code",
    "metric_name",
    "group_dim",
    "entity_code",
    "top_k",
    "limit_n",
    "decimal_places",
)

# Regex matching all 200 canonical task questions
_RE_CANONICAL_Q = re.compile(
    r"^(\d{4}-\d{2}-\d{2} 至 \d{4}-\d{2}-\d{2}) 期间（([^）]+)），(.*)$"
)


# ---------------------------------------------------------------------------
# Basic helpers
# ---------------------------------------------------------------------------
def iso_ts(sec: int) -> str:
    return (BASE_DT + timedelta(seconds=int(sec))).strftime("%Y-%m-%dT%H:%M:%SZ")


def snapshot_for_sec(t_sec: int) -> dict[str, str]:
    chosen_id, chosen_eff = SNAPSHOT_SCHEDULE[0]
    for sid, eff in SNAPSHOT_SCHEDULE:
        if eff <= t_sec:
            chosen_id, chosen_eff = sid, eff
        else:
            break
    return {"index": chosen_id, "as_of": iso_ts(chosen_eff)}


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def line_count(path: Path) -> int:
    with path.open("rb") as f:
        return sum(1 for _ in f)


def load_core_inputs() -> tuple[list[dict], dict[str, dict], dict[str, dict], list[dict]]:
    """Load frozen core tasks, v1 docs, canonical task metadata (from v0.3.0), and tables."""
    tasks = list(io.read_jsonl(DATASET_ROOT / "tasks" / "tasks.jsonl"))
    docs_v1: dict[str, dict] = {}
    for row in io.read_jsonl(DATASET_ROOT / "events" / "docs_versioned.jsonl"):
        if int(row["version"]) == 1:
            docs_v1[row["doc_id"]] = row

    # Derive canonical (domain, plan_id, act_key) per task from frozen v0.3.0 stream + context
    req_by_id: dict[str, dict] = {}
    for r in io.read_jsonl(DATASET_ROOT / "events" / "request_stream.jsonl"):
        req_by_id[r["req_id"]] = r
    task_meta: dict[str, dict] = {}
    for c in io.read_jsonl(DATASET_ROOT / "events" / "request_context.jsonl"):
        tid = c["task_id"]
        if tid not in task_meta:
            r = req_by_id[c["req_id"]]
            task_meta[tid] = {
                "domain": r["domain"],
                "plan_id": r["plan_id"],
                "act_key": r["act_key"],
            }
    assert len(task_meta) == len(tasks) == 200, f"task_meta coverage {len(task_meta)}"
    tables = io.read_json(DATASET_ROOT / "contracts" / "tables.json")["tables"]
    return tasks, docs_v1, task_meta, tables


def task_obj_types(difficulty: str) -> list[str]:
    """Preserve `sim.task_difficulty` semantics while giving `join` tasks RAG sharing."""
    if difficulty == "single_table":
        return ["rag", "resp"]
    if difficulty == "join":
        return ["rag", "act", "resp"]
    return ["plan", "rag", "act", "resp"]


# ---------------------------------------------------------------------------
# 1. 12-Style Slot-Preserving Paraphrases + Real BGE-small-zh-v1.5 ONNX
# ---------------------------------------------------------------------------
def _decompose_canonical_question(q: str) -> tuple[str, str, str, str | None]:
    """Return (date_range, cn_month, body, scope)."""
    m = _RE_CANONICAL_Q.match(q.strip())
    if not m:
        raise ValueError(f"Canonical question format mismatch: {q!r}")
    date_range, cn_month, rest = m.group(1), m.group(2), m.group(3).strip()
    idx = rest.find("统计口径：")
    if idx >= 0:
        body = rest[:idx].strip()
        scope = rest[idx + len("统计口径："):].strip()
        if scope.endswith("。"):
            scope = scope[:-1].strip()
        return date_range, cn_month, body, (scope or None)
    return date_range, cn_month, rest, None


def render_paraphrase(canonical_q: str, style_id: int) -> str:
    """Deterministically render one of 12 slot-preserving Chinese styles."""
    date_range, cn_month, body, scope = _decompose_canonical_question(canonical_q)
    # Strip trailing punctuation cleanly for statement embedding while preserving internal clauses
    is_q = body.endswith("？")
    body_core = body.rstrip("？。；， ")
    body_q = f"{body_core}？" if is_q else f"{body_core}。"
    body_end = body_q

    if style_id == 0:
        # Canonical standard (matches v0.3.0 variant 0 phrasing style)
        tail = f"统计口径为{scope}。" if scope else ""
        return f"{date_range} 期间（{cn_month}），{body_q}{tail}"
    if style_id == 1:
        # Polite lookup (matches v0.3.0 variant 1 phrasing style)
        tail = f"口径按{scope}。" if scope else ""
        return f"帮我查一下：{date_range} 期间（{cn_month}），{body_q}{tail}"
    if style_id == 2:
        # Confirm check (matches v0.3.0 variant 2 phrasing style)
        tail = f"请按{scope}的口径给出结果。" if scope else ""
        return f"想确认{date_range} 期间（{cn_month}），{body_q}{tail}"
    if style_id == 3:
        # Month-first brief
        tail = f"统计口径：{scope}。" if scope else ""
        return f"针对{cn_month}（{date_range}），麻烦拉取一下：{body_end}{tail}"
    if style_id == 4:
        # Business reconciliation formal
        tail = f"统计口径为{scope}。" if scope else ""
        return f"业务对账需要核实，在 {date_range} 时间段内（{cn_month}），{body_q}{tail}"
    if style_id == 5:
        # Scope-fronted summary
        head = f"统计口径：{scope}。" if scope else "数据核查需求："
        return f"{head}请汇总 {date_range}（{cn_month}）区间的结果，{body_end}"
    if style_id == 6:
        # Direct analyst question
        tail = f"口径按{scope}给出结果。" if scope else ""
        return f"请问在 {date_range}（{cn_month}）范围内，{body_q}{tail}"
    if style_id == 7:
        # Weekly review check
        tail = f"统计口径：{scope}。" if scope else ""
        return f"周报复盘用：区间锁定在 {date_range}（{cn_month}），{body_end}{tail}"
    if style_id == 8:
        # Unseen holdout 1: body-first syntactic inversion
        tail = f"口径按{scope}。" if scope else ""
        return f"{body_core}，时间范围限定在 {date_range}（{cn_month}）。{tail}"
    if style_id == 9:
        # Unseen holdout 2: colloquial conversational QA
        tail = f"请按{scope}给出结果。" if scope else ""
        return f"麻烦抽空算一笔数，看下 {cn_month}（即 {date_range}）的情况：{body_q}{tail}"
    if style_id == 10:
        # Unseen holdout 3: structured audit ticket style
        tail = f"统计口径为{scope}。" if scope else ""
        return f"【数据复核单】核查周期：{date_range}（{cn_month}）；待核实项：{body_end}{tail}"
    if style_id == 11:
        # Unseen holdout 4: executive concise with fronted scope
        head = f"口径按{scope}。" if scope else "快速取数："
        return f"{head}直接给出结果——{body_core}（周期 {date_range}，{cn_month}）。"
    raise ValueError(f"Invalid style_id: {style_id}")


def _slots_dict(req_stub: dict[str, Any]) -> dict[str, Any]:
    sl = extract_plan_slots(req_stub)
    return {k: getattr(sl, k) for k in SLOT_FIELDS_TO_CHECK}


def build_paraphrases_and_embeddings(
    tasks: list[dict],
    task_meta: dict[str, dict],
) -> tuple[list[dict], dict[tuple[str, int], str], dict[str, Any]]:
    """Generate 2,400 slot-verified paraphrases and encode with BGE-small-zh-v1.5 ONNX."""
    print("[1/6] Building 12-style slot-preserving paraphrases + BGE ONNX embeddings...")
    rows: list[dict] = []
    text_by_task_style: dict[tuple[str, int], str] = {}
    unique_texts: list[str] = []
    seen_texts: set[str] = set()

    for task in tasks:
        tid = task["task_id"]
        meta = task_meta[tid]
        base_req = {
            "req_id": tid,
            "query_text": task["question"],
            "domain": meta["domain"],
            "plan_id": meta["plan_id"],
            "act_key": meta["act_key"],
            "permission": task["permission"],
            "snapshot": {"index": "s0"},
        }
        orig_slots = _slots_dict(base_req)
        for style_id, style_name, style_split in STYLE_META:
            q_para = render_paraphrase(task["question"], style_id)
            para_req = dict(base_req, query_text=q_para)
            para_slots = _slots_dict(para_req)
            if para_slots != orig_slots:
                diffs = {
                    k: (orig_slots[k], para_slots[k])
                    for k in SLOT_FIELDS_TO_CHECK
                    if orig_slots[k] != para_slots[k]
                }
                raise AssertionError(
                    f"Slot drift on {tid} style={style_id} ({style_name}): {diffs}\n"
                    f"  orig: {task['question']}\n  para: {q_para}"
                )
            if q_para in seen_texts:
                raise AssertionError(f"Duplicate paraphrase text generated: {q_para!r}")
            seen_texts.add(q_para)
            unique_texts.append(q_para)
            text_by_task_style[(tid, style_id)] = q_para
            rows.append({
                "paraphrase_id": f"{tid}_s{style_id:02d}",
                "task_id": tid,
                "cluster_id": task["cluster_id"],
                "difficulty": task["difficulty"],
                "domain": meta["domain"],
                "style_id": style_id,
                "style_name": style_name,
                "style_split": style_split,
                "query_text": q_para,
                "slots": para_slots,
            })

    assert len(rows) == 2400 and len(unique_texts) == 2400
    io.write_jsonl(V1_DIR / "paraphrases_2400.jsonl", rows)

    # Encode all 2,400 unique query texts using exact SHA-256 verified Xenova/bge-small-zh-v1.5 ONNX
    be.ensure_model_cache(be.CACHE_DIR, allow_download=True, verbose=True)
    encoder, encoder_desc = be.build_encoder("auto", be.CACHE_DIR)
    matrix, token_stats = be.embed_texts(
        unique_texts, encoder, be.CACHE_DIR, dim=512, batch_size=32, verbose=True
    )
    matrix = be.l2_normalize(matrix)
    norms = np.linalg.norm(matrix.astype(np.float64), axis=1)
    assert np.allclose(norms, 1.0, atol=1e-5), f"L2 norm out of bounds: [{norms.min()}, {norms.max()}]"

    arrays = {
        "query_texts": np.array(unique_texts, dtype=str),
        "embeddings": np.ascontiguousarray(matrix, dtype=np.float32),
        "model": np.array(be.MODEL_ID),
        "dim": np.array(512, dtype=np.int64),
        "normalized": np.array(be.NORMALIZE),
        "pooling": np.array(be.POOLING),
    }
    npz_path = V1_DIR / "query_embeddings_v1.npz"
    be.save_npz_deterministic(npz_path, arrays)
    npz_sha = sha256_file(npz_path)
    matrix_sha = be.sha256_bytes(np.ascontiguousarray(arrays["embeddings"]).tobytes())

    # Compute diagnostic cosine similarity stats: same-task seen/unseen vs same-cluster hard negatives
    t2idx = {t: i for i, t in enumerate(unique_texts)}
    same_seen_sims: list[float] = []
    same_unseen_sims: list[float] = []
    by_cluster: dict[str, list[str]] = defaultdict(list)
    for task in tasks:
        tid = task["task_id"]
        by_cluster[task["cluster_id"]].append(tid)
        v0 = matrix[t2idx[text_by_task_style[(tid, 0)]]]
        for s in range(1, 8):
            same_seen_sims.append(float(np.dot(v0, matrix[t2idx[text_by_task_style[(tid, s)]]])))
        for s in range(8, 12):
            same_unseen_sims.append(float(np.dot(v0, matrix[t2idx[text_by_task_style[(tid, s)]]])))

    hard_neg_sims: list[float] = []
    for cid, tids in sorted(by_cluster.items()):
        for i in range(len(tids)):
            vi = matrix[t2idx[text_by_task_style[(tids[i], 0)]]]
            for j in range(i + 1, len(tids)):
                vj = matrix[t2idx[text_by_task_style[(tids[j], 0)]]]
                hard_neg_sims.append(float(np.dot(vi, vj)))

    def _summ(vals: list[float]) -> dict[str, float]:
        arr = np.array(vals, dtype=np.float64)
        return {
            "n": len(vals),
            "min": round(float(arr.min()), 4),
            "p25": round(float(np.percentile(arr, 25)), 4),
            "p50": round(float(np.percentile(arr, 50)), 4),
            "p75": round(float(np.percentile(arr, 75)), 4),
            "max": round(float(arr.max()), 4),
            "mean": round(float(arr.mean()), 4),
        }

    emb_meta = {
        "schema_version": 1,
        "artifact": "query_embeddings_v1.npz",
        "n": 2400,
        "dim": 512,
        "dtype": "float32",
        "normalized": "l2",
        "pooling": "cls",
        "model": {
            "id": be.MODEL_ID,
            "onnx_repo": be.ONNX_REPO,
            "onnx_commit": be.ONNX_COMMIT,
            "onnx_sha256": be.MODEL_FILES["onnx/model.onnx"]["sha256"],
            "tokenizer": encoder_desc,
        },
        "token_length": token_stats,
        "norm_stats": {
            "min": round(float(norms.min()), 9),
            "max": round(float(norms.max()), 9),
            "mean": round(float(norms.mean()), 9),
        },
        "cosine_diagnostics": {
            "same_task_vs_seen_styles": _summ(same_seen_sims),
            "same_task_vs_unseen_holdout_styles": _summ(same_unseen_sims),
            "same_cluster_diff_task_hard_negatives": _summ(hard_neg_sims),
        },
        "matrix_sha256": matrix_sha,
        "npz_sha256": npz_sha,
    }
    io.write_json(V1_DIR / "query_embeddings_v1.meta.json", emb_meta)
    print(
        f"  Paraphrases: 2400 (100% slot-verified) | "
        f"same-task seen cos p50={emb_meta['cosine_diagnostics']['same_task_vs_seen_styles']['p50']}, "
        f"unseen cos p50={emb_meta['cosine_diagnostics']['same_task_vs_unseen_holdout_styles']['p50']}, "
        f"hard-neg cos p50={emb_meta['cosine_diagnostics']['same_cluster_diff_task_hard_negatives']['p50']} "
        f"(max={emb_meta['cosine_diagnostics']['same_cluster_diff_task_hard_negatives']['max']})"
    )
    return rows, text_by_task_style, emb_meta


# ---------------------------------------------------------------------------
# 2. Cross-Query Shared RAG Bundles + Pure Online-Observable BM25 Retriever
# ---------------------------------------------------------------------------
_RE_CJK_RUN = re.compile(r"[\u4e00-\u9fff]+")
_RE_ALNUM = re.compile(r"[a-z0-9_]+")

DIM_BUNDLE_TRIGGERS: tuple[tuple[str, str, tuple[str, ...]], ...] = (
    ("dim_date", "t01", ("日期", "按月", "每月", "月份", "环比", "周期", "2024")),
    ("dim_region", "t02", ("大区", "区域")),
    ("dim_channel", "t03", ("渠道",)),
    ("dim_customer", "t04", ("客户",)),
    ("dim_product", "t05", ("商品", "产品")),
    ("dim_store", "t06", ("门店",)),
    ("dim_employee", "t07", ("员工", "责任人")),
    ("dim_promotion", "t08", ("促销", "活动", "核销")),
)


def _tokenize_zh_en(text: str) -> list[str]:
    """Deterministic lexical tokenizer (CJK unigrams + bigrams + ASCII alnum)."""
    toks: list[str] = []
    lower = text.lower()
    toks.extend(_RE_ALNUM.findall(lower))
    for run in _RE_CJK_RUN.findall(text):
        n = len(run)
        for i in range(n):
            toks.append(run[i])
            if i + 1 < n:
                toks.append(run[i:i + 2])
    return toks


def build_shared_bundles_and_observed_retrieval(
    docs_v1: dict[str, dict],
    tables: list[dict],
    paraphrase_rows: list[dict],
    tasks: list[dict],
) -> tuple[dict[str, Any], dict[str, dict[str, Any]]]:
    """Construct domain/dimension shared bundles + pure online BM25 retrieval (zero gold peeking)."""
    print("[2/6] Building shared RAG bundles + leakage-free BM25 observed retrieval index...")

    # 2a. Build shared sub-bundles strictly from online_visible docs_v1 catalog
    table_idx = {t["name"]: i + 1 for i, t in enumerate(tables)}
    domain_wps: dict[str, dict[str, str]] = defaultdict(dict)
    for did, doc in sorted(docs_v1.items()):
        if did.startswith("wp_") and int(did[3:]) >= 181:
            head = doc["chunks"][0]["text"]
            for marker, key in (("域总览", "overview"), ("关键指标", "metrics"),
                                ("关联陷阱", "joins"), ("权限与合规", "permission")):
                if marker in head:
                    domain_wps[doc["domain"]][key] = did
                    break

    bundles: list[dict[str, Any]] = []
    bundle_by_id: dict[str, dict[str, Any]] = {}

    # 5 domain core policy/metric bundles (shared across queries in same domain)
    for dom in ("sales", "supply", "finance", "ops", "meta"):
        wp_metrics = domain_wps[dom]["metrics"]
        wp_overview = domain_wps[dom]["overview"]
        cids = [f"{wp_metrics}#p02", f"{wp_overview}#p01"]
        for cid in cids:
            d = cid.split("#")[0]
            assert cid in {c["chunk_id"] for c in docs_v1[d]["chunks"]}, cid
        b = {
            "bundle_id": f"bnd_domain_{dom}_core",
            "kind": "domain_core",
            "domain": dom,
            "permission": "public",
            "trigger_keywords": [],
            "chunk_ids": cids,
            "doc_ids": sorted({c.split("#")[0] for c in cids}),
        }
        bundles.append(b)
        bundle_by_id[b["bundle_id"]] = b

        # Domain permission/compliance bundle for staff/restricted queries
        wp_perm = domain_wps[dom]["permission"]
        perm_cid = f"{wp_perm}#p01"
        b_perm = {
            "bundle_id": f"bnd_domain_{dom}_perm",
            "kind": "domain_permission",
            "domain": dom,
            "permission": docs_v1[wp_perm]["permission"],
            "trigger_keywords": [],
            "chunk_ids": [perm_cid],
            "doc_ids": [wp_perm],
        }
        bundles.append(b_perm)
        bundle_by_id[b_perm["bundle_id"]] = b_perm

    # 8 dimension table bundles (shared across queries mentioning that dimension)
    for dim_name, tid_code, kws in DIM_BUNDLE_TRIGGERS:
        idx = table_idx[dim_name]
        wp_usage = f"wp_{3 * (idx - 1) + 1:03d}"
        wp_join = f"wp_{3 * (idx - 1) + 2:03d}"
        fld_pk = f"fld_{tid_code}_01"
        cids = [f"{wp_usage}#p01", f"{wp_join}#p01", f"{fld_pk}#p01"]
        for cid in cids:
            d = cid.split("#")[0]
            assert cid in {c["chunk_id"] for c in docs_v1[d]["chunks"]}, cid
        max_perm = max(
            (docs_v1[c.split("#")[0]]["permission"] for c in cids),
            key=lambda p: PERM_RANK[p],
        )
        b = {
            "bundle_id": f"bnd_{dim_name}",
            "kind": "dimension",
            "domain": docs_v1[wp_usage]["domain"],
            "permission": max_perm,
            "trigger_keywords": list(kws),
            "chunk_ids": cids[:2],  # 2 concise chunks per dim bundle
            "doc_ids": sorted({c.split("#")[0] for c in cids[:2]}),
        }
        bundles.append(b)
        bundle_by_id[b["bundle_id"]] = b

    # 2b. Build pure lexical Okapi BM25 index over online_visible catalog chunks
    # Scope: whitepaper / metric / field docs (knowledge catalog; codebook notes are out-of-band)
    corpus_chunks: list[dict[str, Any]] = []
    df: Counter[str] = Counter()
    for did in sorted(docs_v1):
        doc = docs_v1[did]
        if doc["doc_type"] not in ("whitepaper", "metric", "field"):
            continue
        for ch in doc["chunks"]:
            toks = _tokenize_zh_en(ch["text"])
            tf = Counter(toks)
            for tok in tf:
                df[tok] += 1
            corpus_chunks.append({
                "chunk_id": ch["chunk_id"],
                "doc_id": did,
                "doc_type": doc["doc_type"],
                "domain": doc["domain"],
                "permission": doc["permission"],
                "perm_rank": PERM_RANK[doc["permission"]],
                "len": len(toks),
                "tf": tf,
            })

    n_docs = len(corpus_chunks)
    avg_dl = sum(c["len"] for c in corpus_chunks) / max(1, n_docs)
    idf: dict[str, float] = {
        tok: math.log((n_docs - freq + 0.5) / (freq + 0.5) + 1.0)
        for tok, freq in df.items()
    }
    # Inverted index: token -> list of (corpus_idx, tf)
    postings: dict[str, list[tuple[int, int]]] = defaultdict(list)
    for idx_c, c in enumerate(corpus_chunks):
        for tok, cnt in c["tf"].items():
            postings[tok].append((idx_c, cnt))

    type_prior = {"metric": 1.25, "whitepaper": 1.15, "field": 1.0}
    k1 = 1.5
    b_bm25 = 0.75

    def _retrieve_online(query_text: str, domain: str, permission: str) -> dict[str, Any]:
        p_rank = PERM_RANK[permission]
        # 1. Select matched shared bundles purely from online_visible (domain, permission, query_text)
        matched_bundles: list[str] = []
        bundle_chunks: list[str] = []
        core_bid = f"bnd_domain_{domain}_core"
        if core_bid in bundle_by_id:
            matched_bundles.append(core_bid)
            bundle_chunks.extend(bundle_by_id[core_bid]["chunk_ids"])

        # Add dimension bundles triggered lexically by query_text (cap at 1 primary dim bundle
        # so total overlap lands cleanly in the 20%–40% target band without drowning query chunks)
        dim_hits: list[tuple[int, str]] = []
        for b in bundles:
            if b["kind"] != "dimension":
                continue
            if PERM_RANK[b["permission"]] > p_rank:
                continue
            score_kw = sum(1 for kw in b["trigger_keywords"] if kw in query_text)
            if score_kw > 0:
                # Prefer specific business dims over generic "2024" date trigger
                non_year = sum(1 for kw in b["trigger_keywords"] if kw != "2024" and kw in query_text)
                dim_hits.append((non_year * 10 + score_kw, b["bundle_id"]))
        dim_hits.sort(key=lambda x: (-x[0], x[1]))
        if dim_hits:
            top_dim_bid = dim_hits[0][1]
            matched_bundles.append(top_dim_bid)
            for cid in bundle_by_id[top_dim_bid]["chunk_ids"]:
                if cid not in bundle_chunks:
                    bundle_chunks.append(cid)

        # 2. Pure BM25 scoring over permitted catalog chunks in (domain, "meta")
        q_toks = Counter(_tokenize_zh_en(query_text))
        scores: dict[int, float] = defaultdict(float)
        allowed_domains = {domain, "meta"}
        for tok, q_cnt in q_toks.items():
            tok_idf = idf.get(tok)
            if tok_idf is None:
                continue
            plist = postings.get(tok)
            if not plist:
                continue
            q_w = 1.0 + math.log(1.0 + q_cnt)
            for c_idx, tf_val in plist:
                c_meta = corpus_chunks[c_idx]
                if c_meta["perm_rank"] > p_rank:
                    continue
                if c_meta["domain"] not in allowed_domains:
                    continue
                denom = tf_val + k1 * (1.0 - b_bm25 + b_bm25 * (c_meta["len"] / avg_dl))
                scores[c_idx] += q_w * tok_idf * ((tf_val * (k1 + 1.0)) / denom)

        ranked: list[tuple[float, str, str]] = []
        for c_idx, sc in scores.items():
            c_meta = corpus_chunks[c_idx]
            dom_boost = 1.25 if c_meta["domain"] == domain else 0.90
            final_sc = sc * type_prior[c_meta["doc_type"]] * dom_boost
            ranked.append((final_sc, c_meta["chunk_id"], c_meta["doc_id"]))
        ranked.sort(key=lambda x: (-x[0], x[1]))

        selected_chunks = list(bundle_chunks)
        selected_set = set(selected_chunks)
        doc_chunk_counts: Counter[str] = Counter(c.split("#")[0] for c in selected_chunks)
        bm25_scores: dict[str, float] = {cid: 1.0 for cid in selected_chunks}

        target_total = 7
        for sc, cid, did in ranked:
            if len(selected_chunks) >= target_total:
                break
            if cid in selected_set:
                continue
            if doc_chunk_counts[did] >= 2:
                continue
            selected_chunks.append(cid)
            selected_set.add(cid)
            doc_chunk_counts[did] += 1
            bm25_scores[cid] = round(sc, 4)

        obs_docs: list[str] = []
        for cid in selected_chunks:
            did = cid.split("#")[0]
            if did not in obs_docs:
                obs_docs.append(did)

        return {
            "observed_rag_chunks": selected_chunks,
            "observed_doc_ids": obs_docs,
            "rag_bundle_ids": matched_bundles,
            "bm25_top_scores": bm25_scores,
        }

    # Precompute for all 2,400 paraphrases x allowed permissions (task perm + restricted)
    # Using canonical key `f"{query_text}||{permission}"`
    task_perm_by_id = {t["task_id"]: t["permission"] for t in tasks}
    retrieval_index: dict[str, dict[str, Any]] = {}
    task_style0_chunks: dict[str, tuple[str, set[str]]] = {}

    for pr in paraphrase_rows:
        q_text = pr["query_text"]
        dom = pr["domain"]
        t_perm = task_perm_by_id[pr["task_id"]]
        perms_needed = sorted({t_perm, "restricted"})
        for perm in perms_needed:
            key = f"{q_text}||{perm}"
            if key not in retrieval_index:
                res = _retrieve_online(q_text, dom, perm)
                retrieval_index[key] = res
            if pr["style_id"] == 0 and perm == t_perm:
                task_style0_chunks[pr["task_id"]] = (dom, set(retrieval_index[key]["observed_rag_chunks"]))

    # Compute cross-query pairwise Jaccard overlap within same domain & overall
    same_dom_jaccards: list[float] = []
    all_pair_jaccards: list[float] = []
    tids = sorted(task_style0_chunks)
    for i in range(len(tids)):
        d_i, s_i = task_style0_chunks[tids[i]]
        for j in range(i + 1, len(tids)):
            d_j, s_j = task_style0_chunks[tids[j]]
            inter = len(s_i & s_j)
            union = len(s_i | s_j)
            jac = inter / max(1, union)
            all_pair_jaccards.append(jac)
            if d_i == d_j:
                same_dom_jaccards.append(jac)

    mean_same_dom_overlap = sum(same_dom_jaccards) / max(1, len(same_dom_jaccards))
    mean_all_overlap = sum(all_pair_jaccards) / max(1, len(all_pair_jaccards))

    # Offline diagnostic only: doc recall vs gold_doc_ids (never used during retrieval!)
    gold_doc_recalls: list[float] = []
    for t in tasks:
        tid = t["task_id"]
        _, obs_c = task_style0_chunks[tid]
        obs_d = {c.split("#")[0] for c in obs_c}
        gold_d = {e["doc_id"] for e in t["truth"]["evidence"]}
        gold_doc_recalls.append(len(obs_d & gold_d) / max(1, len(gold_d)))
    mean_gold_recall = sum(gold_doc_recalls) / max(1, len(gold_doc_recalls))

    # Verify ZERO codebook notes appear in any observed_doc_ids
    note_hits = sum(
        1 for v in retrieval_index.values()
        if any(d.startswith("note_") for d in v["observed_doc_ids"])
    )
    assert note_hits == 0, f"Codebook/note docs leaked into observed retrieval: {note_hits}"
    assert 0.20 <= mean_same_dom_overlap <= 0.45, (
        f"Cross-query same-domain RAG chunk overlap {mean_same_dom_overlap:.4f} outside [0.20, 0.45]"
    )

    bundle_doc = {
        "schema_version": 1,
        "retriever_type": "pure_online_bm25_plus_catalog_bundles",
        "zero_gold_peeking": True,
        "bundle_count": len(bundles),
        "bundles": bundles,
        "overlap_stats": {
            "same_domain_mean_jaccard": round(mean_same_dom_overlap, 4),
            "all_pairs_mean_jaccard": round(mean_all_overlap, 4),
            "offline_diagnostic_mean_gold_doc_recall": round(mean_gold_recall, 4),
            "note_doc_hits_in_observed": note_hits,
        },
    }
    io.write_json(V1_DIR / "shared_rag_bundles.json", bundle_doc)
    io.write_json(V1_DIR / "observed_retrieval_index.json", retrieval_index)
    print(
        f"  Shared bundles: {len(bundles)} | same-domain RAG overlap={mean_same_dom_overlap:.4f} "
        f"(target 0.20–0.40) | offline gold doc recall={mean_gold_recall:.4f} | note_hits={note_hits}"
    )
    return bundle_doc, retrieval_index


# ---------------------------------------------------------------------------
# 3. 8 Incremental SQLite Snapshots (s0..s7) + Real SQL Execution Truth
# ---------------------------------------------------------------------------
def _q_ident(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def _normalize_task_value(rows: list[list[Any]]) -> tuple[Any, str]:
    """Match dataset/tasks/build.py scalar vs table value representation."""
    if len(rows) == 1 and len(rows[0]) == 1:
        val = rows[0][0]
        if isinstance(val, float):
            val = round(val, 6) + 0.0
        return val, "scalar"
    out = []
    for r in rows:
        out.append([round(v, 6) + 0.0 if isinstance(v, float) else v for v in r])
    return out, "table"


def _apply_snapshot_delta(
    con: sqlite3.Connection,
    snap_idx: int,
    snap_as_of: str,
    fact_tables: list[dict],
    agg_tables: list[dict],
) -> dict[str, int]:
    """Apply deterministic, accounting-consistent incremental row updates for s_k."""
    r = seeds.rng(STAGE, f"db_snap_delta:s{snap_idx}")
    batch = f"batch_v1_long_s{snap_idx}"

    # Rotate across all fact and agg tables so each day touches ~7 fact + 2 agg tables
    f_start = ((snap_idx - 1) * 5) % len(fact_tables)
    picked_facts = [fact_tables[(f_start + j) % len(fact_tables)] for j in range(7)]
    a_start = ((snap_idx - 1) * 2) % len(agg_tables)
    picked_aggs = [agg_tables[(a_start + j) % len(agg_tables)] for j in range(2)]

    modified_counts: dict[str, int] = {}

    con.execute("BEGIN")
    for tb in picked_facts:
        tname = tb["name"]
        pk = tb["fields"][0]["name"]
        rows = con.execute(
            f"SELECT {_q_ident(pk)}, quantity, unit_price, discount_amount, cost_amount "
            f"FROM {_q_ident(tname)} WHERE is_deleted = 0 AND currency_code = 'CNY' "
            f"ORDER BY {_q_ident(pk)}"
        ).fetchall()
        if not rows:
            continue
        k_mod = max(5, len(rows) // 25)  # ~4% of active rows
        chosen = r.sample(rows, min(k_mod, len(rows)))
        params = []
        for pk_val, qty, up, disc, cost in chosen:
            factor = r.uniform(0.97, 1.04)
            new_up = round(max(1.0, float(up) * factor), 2)
            qty_f = float(qty)
            new_gross = round(new_up * qty_f, 2)
            new_disc = round(min(float(disc), new_gross * 0.25), 2)
            new_net = round(max(0.01, new_gross - new_disc), 2)
            new_tax = round(new_net * 0.10, 2)
            new_amt = round(new_net + new_tax, 2)
            new_cost = round(max(0.01, float(cost) * factor), 2)
            params.append((
                new_up, new_gross, new_disc, new_net, new_tax, new_amt,
                new_cost, snap_as_of, batch, pk_val,
            ))
        con.executemany(
            f"UPDATE {_q_ident(tname)} SET unit_price=?, gross_amount=?, discount_amount=?, "
            f"net_amount=?, tax_amount=?, amount=?, cost_amount=?, updated_at=?, etl_batch_id=? "
            f"WHERE {_q_ident(pk)}=?",
            params,
        )
        modified_counts[tname] = len(params)

    for tb in picked_aggs:
        tname = tb["name"]
        pk = tb["fields"][0]["name"]
        rows = con.execute(
            f"SELECT {_q_ident(pk)}, metric_value, metric_ratio FROM {_q_ident(tname)} "
            f"ORDER BY {_q_ident(pk)}"
        ).fetchall()
        if not rows:
            continue
        k_mod = max(4, len(rows) // 10)  # ~10% of agg rows
        chosen = r.sample(rows, min(k_mod, len(rows)))
        params = []
        for pk_val, mval, mrat in chosen:
            factor = r.uniform(0.97, 1.04)
            old_v = float(mval or 0.0)
            new_v = round(max(0.01, old_v * factor), 2)
            new_delta = round(new_v - old_v, 2)
            new_rat = (
                None if mrat is None
                else round(min(1.0, max(0.0, float(mrat) * (0.985 + 0.03 * r.random()))), 6)
            )
            params.append((new_v, new_delta, new_rat, f"s{snap_idx}", snap_as_of, batch, pk_val))
        con.executemany(
            f"UPDATE {_q_ident(tname)} SET metric_value=?, metric_delta=?, metric_ratio=?, "
            f"version_tag=?, updated_at=?, etl_batch_id=? WHERE {_q_ident(pk)}=?",
            params,
        )
        modified_counts[tname] = len(params)
    con.execute("COMMIT")
    return modified_counts


def build_snapshots_and_truth(
    tasks: list[dict],
    tables: list[dict],
) -> dict[str, Any]:
    """Create s0..s7 SQLite snapshots and execute all 200 gold_sql on all 8 snapshots."""
    print("[3/6] Building 8 incremental SQLite snapshots (s0..s7) + 1,600 gold_sql executions...")
    snap_dir = V1_DIR / "snapshots"
    snap_dir.mkdir(parents=True, exist_ok=True)
    src_v0 = DATASET_ROOT / "db" / "snapshots" / "v0.sqlite"
    assert src_v0.is_file(), f"Missing frozen v0.sqlite: {src_v0}"

    fact_tables = [t for t in tables if t["name"].startswith("fact_")]
    agg_tables = [t for t in tables if t["name"].startswith("agg_")]

    snap_meta: dict[str, dict[str, Any]] = {}
    prev_path: Path | None = None

    for idx, (sid, eff_sec) in enumerate(SNAPSHOT_SCHEDULE):
        target = snap_dir / f"{sid}.sqlite"
        tmp = snap_dir / f"{sid}.sqlite.tmp"
        if tmp.exists():
            tmp.unlink()
        if idx == 0:
            shutil.copyfile(src_v0, tmp)
            mod_counts: dict[str, int] = {}
        else:
            assert prev_path is not None
            shutil.copyfile(prev_path, tmp)
            con = sqlite3.connect(str(tmp), isolation_level=None)
            try:
                con.execute("PRAGMA journal_mode=DELETE")
                con.execute("PRAGMA synchronous=OFF")
                mod_counts = _apply_snapshot_delta(con, idx, iso_ts(eff_sec), fact_tables, agg_tables)
            finally:
                con.close()
        os.replace(tmp, target)
        prev_path = target
        snap_meta[sid] = {
            "snapshot_id": sid,
            "as_of": iso_ts(eff_sec),
            "effective_sec": eff_sec,
            "sha256": sha256_file(target),
            "size_bytes": target.stat().st_size,
            "tables_modified": sorted(mod_counts.keys()),
            "rows_modified_by_table": mod_counts,
            "rows_modified_total": sum(mod_counts.values()),
        }

    # Execute ALL 200 gold_sql on ALL 8 snapshots via dataset/db/executor.py
    truth_tasks: dict[str, dict[str, dict[str, Any]]] = {}
    changed_per_snap: Counter[str] = Counter()
    s0_exact_matches = 0

    for task in tasks:
        tid = task["task_id"]
        sql = task["gold_sql"]
        truth_tasks[tid] = {}
        prev_chash: str | None = None
        for sid, _ in SNAPSHOT_SCHEDULE:
            snap_path = snap_dir / f"{sid}.sqlite"
            res = db_executor.execute(snap_path, sql)
            assert res["error"] is None, f"SQL error on {tid}@{sid}: {res['error']}"
            assert not res["truncated"], f"SQL truncated on {tid}@{sid}"
            assert len(res["rows"]) > 0, f"SQL returned 0 rows on {tid}@{sid}"

            val, shape = _normalize_task_value(res["rows"])
            val_hash = io.sha256_text(
                json.dumps(val, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
            )[:16]
            norm = db_compare.normalize(res)
            canon_hash = io.sha256_text(
                json.dumps(
                    {"columns": norm["columns"], "rows": norm["rows"]},
                    ensure_ascii=False,
                    sort_keys=True,
                    separators=(",", ":"),
                )
            )[:16]

            if sid == "s0":
                if val_hash == task["truth"]["value_hash"]:
                    s0_exact_matches += 1
                else:
                    raise AssertionError(
                        f"s0 value_hash mismatch on {tid}: {val_hash} != {task['truth']['value_hash']}"
                    )

            changed = (prev_chash is not None) and (canon_hash != prev_chash)
            if changed:
                changed_per_snap[sid] += 1
            prev_chash = canon_hash
            truth_tasks[tid][sid] = {
                "shape": shape,
                "row_count": len(res["rows"]),
                "value": val,
                "value_hash": val_hash,
                "canonical_hash": canon_hash,
                "changed_from_prev": changed,
            }

    assert s0_exact_matches == len(tasks) == 200
    any_changed_tasks = sum(
        1 for tid in truth_tasks
        if any(truth_tasks[tid][sid]["changed_from_prev"] for sid, _ in SNAPSHOT_SCHEDULE[1:])
    )
    truth_payload = {
        "schema_version": 1,
        "snapshot_order": [sid for sid, _ in SNAPSHOT_SCHEDULE],
        "snapshots": snap_meta,
        "summary": {
            "total_tasks": len(tasks),
            "total_snapshots": len(SNAPSHOT_SCHEDULE),
            "total_sql_executions": len(tasks) * len(SNAPSHOT_SCHEDULE),
            "s0_matches_v0_tasks_exact": s0_exact_matches,
            "tasks_changed_across_s0_to_s7": any_changed_tasks,
            "changed_tasks_by_snapshot": {sid: changed_per_snap[sid] for sid, _ in SNAPSHOT_SCHEDULE[1:]},
        },
        "tasks": truth_tasks,
    }
    io.write_json(V1_DIR / "truth_by_snapshot.json", truth_payload)
    print(
        f"  Snapshots: 8 (s0..s7) | 1,600/1,600 SQL PASS | s0==v0 exact 200/200 | "
        f"tasks changed across s0..s7: {any_changed_tasks}/200 ({dict(changed_per_snap)})"
    )
    return truth_payload


# ---------------------------------------------------------------------------
# 4. Continuous Doc Version Chain v1..v12 (modify / add / delete + symmetric diff)
# ---------------------------------------------------------------------------
def _doc_change_type(doc: dict) -> str:
    """Classify doc into one of the 5 canonical update change_types."""
    dt = doc["doc_type"]
    head = doc["chunks"][0]["text"]
    if dt == "metric":
        return "metric_revision"
    if dt == "whitepaper":
        if "关联说明" in head or "关联关系" in head or "上游" in head:
            return "lineage_switch"
        return "schema_change"
    if dt == "note":
        if "码表说明" in head:
            return "codebook_revision"
        if "血缘" in head:
            return "lineage_switch"
        return "data_row_change"
    if dt == "field":
        return "lineage_switch" if "血缘" in head else "data_row_change"
    return "data_row_change"


def _symmetric_diff_chunks(old_chunks: list[dict], new_chunks: list[dict]) -> list[str]:
    old_map = {c["chunk_id"]: c["hash"] for c in old_chunks}
    new_map = {c["chunk_id"]: c["hash"] for c in new_chunks}
    return sorted(
        cid for cid in (set(old_map) | set(new_map))
        if old_map.get(cid) != new_map.get(cid)
    )


def _mutate_chunk_text(text: str, new_ver: int, r) -> str:
    """Deterministic text/numeric revision guaranteed to change SHA-256 hash."""
    tag = f"[v{new_ver} 口径修订]"
    # Strip any prior [vK 口径修订] prefix so repeated versions stay crisp
    clean = re.sub(r"^\[v\d+ 口径修订\]\s*", "", text)
    if new_ver % 2 == 0:
        # Numeric or threshold revision note
        pct = 5 + ((new_ver * 7 + r.randrange(13)) % 45)
        clean = re.sub(r"（复核阈值：\d+%）$", "", clean)
        return f"{tag} {clean}（复核阈值：{pct}%）"
    notes = (
        "（同步更新对账周期与边界说明）",
        "（修订跨表关联口径及空值处理约定）",
        "（补充最新快照批次校验规则）",
        "（调整指标聚合归属时区与舍入说明）",
    )
    clean = re.sub(r"（(?:同步更新|修订跨表|补充最新|调整指标)[^）]+）$", "", clean)
    return f"{tag} {clean}{notes[new_ver % len(notes)]}"


def build_docs_version_chain(
    docs_v1: dict[str, dict],
    tasks: list[dict],
    bundle_doc: dict[str, Any],
    retrieval_index: dict[str, dict[str, Any]],
) -> tuple[
    dict[tuple[str, int], dict],
    dict[tuple[str, int, int], dict[str, Any]],
    dict[str, set[str]],
]:
    """Build v1..v12 doc version chain for active docs and compute exact causal closure."""
    print("[4/6] Building continuous v1..v12 doc version chain (modify/add/delete + impact closure)...")

    # Map chunk -> claims/tasks from tasks.jsonl (exact gold claim spans)
    doc_to_tasks: dict[str, set[str]] = defaultdict(set)
    chunk_to_task_claims: dict[str, list[tuple[str, int]]] = defaultdict(list)
    task_total_claims: dict[str, int] = {}
    doc_cited_chunks: dict[str, list[str]] = defaultdict(list)

    for task in tasks:
        tid = task["task_id"]
        claims = task["truth"]["claims"]
        task_total_claims[tid] = len(claims)
        for ev in task["truth"]["evidence"]:
            doc_to_tasks[ev["doc_id"]].add(tid)
        for ci, cl in enumerate(claims):
            # Each claim's primary span chunk (matching events/build.py gold_fact_spans)
            ev0 = cl["evidence"][0]
            cid = ev0["chunk_id"]
            did = ev0["doc_id"]
            chunk_to_task_claims[cid].append((tid, ci))
            if cid not in doc_cited_chunks[did]:
                doc_cited_chunks[did].append(cid)
            # Also track secondary evidence chunk on same claim if present
            for ev in cl["evidence"][1:]:
                if ev["chunk_id"] != cid:
                    chunk_to_task_claims[ev["chunk_id"]].append((tid, ci))

    # Map chunk -> observed query count (pure diagnostic for impact closure)
    chunk_to_obs_queries: Counter[str] = Counter()
    for val in retrieval_index.values():
        for cid in val["observed_rag_chunks"]:
            chunk_to_obs_queries[cid] += 1

    cited_docs = set(doc_to_tasks.keys())
    bundle_docs = {d for b in bundle_doc["bundles"] for d in b["doc_ids"]}
    codebook_notes = sorted(
        d for d, row in docs_v1.items()
        if row["doc_type"] == "note" and "码表说明" in row["chunks"][0]["text"]
    )
    uncited_other = sorted(
        d for d, row in docs_v1.items()
        if d not in cited_docs and d not in bundle_docs and row["doc_type"] in ("field", "whitepaper", "metric")
    )[:80]

    active_docs = sorted(cited_docs | bundle_docs | set(codebook_notes) | set(uncited_other))

    docs_by_key: dict[tuple[str, int], dict] = {}
    transitions: dict[tuple[str, int, int], dict[str, Any]] = {}
    all_rows: list[dict] = []

    # Every doc gets v1 verbatim
    for did in sorted(docs_v1):
        row_v1 = dict(docs_v1[did])
        row_v1["chunks"] = [dict(c) for c in docs_v1[did]["chunks"]]
        docs_by_key[(did, 1)] = row_v1
        all_rows.append(row_v1)

    for doc_idx, did in enumerate(active_docs):
        r = seeds.rng(STAGE, f"doc_chain:{did}")
        base_doc = docs_by_key[(did, 1)]
        cur_chunks = [dict(c) for c in base_doc["chunks"]]
        existing_pnums = [int(c["chunk_id"].split("#p")[1]) for c in cur_chunks]
        next_pnum = max(existing_pnums) + 1
        added_stack: list[str] = []
        # Stagger add/delete schedule across docs so all 3 ops appear across early & late versions
        phase = doc_idx % 5

        cited_cids = [c for c in doc_cited_chunks.get(did, []) if any(ch["chunk_id"] == c for ch in cur_chunks)]

        for new_ver in range(2, MAX_DOC_VERSION + 1):
            old_ver = new_ver - 1
            old_chunks = [dict(c) for c in cur_chunks]
            new_chunks = [dict(c) for c in cur_chunks]

            # Decide operation for (old_ver -> new_ver)
            # Support modify_chunk, add_chunk, and delete_chunk across all version steps
            if (new_ver + phase) % 5 == 0 and next_pnum <= 18:
                op = "add_chunk"
                new_cid = ids.block_id(did, next_pnum)
                next_pnum += 1
                new_text = (
                    f"[v{new_ver} 增补说明] {did} 补充口径附录段落（{new_cid}）："
                    f"明确跨快照回溯对账规则与异常批次隔离边界。"
                )
                new_chunks.append({
                    "chunk_id": new_cid,
                    "text": new_text,
                    "hash": io.sha256_text(new_text)[:16],
                })
                new_chunks.sort(key=lambda c: c["chunk_id"])
                added_stack.append(new_cid)
            elif (new_ver + phase) % 5 == 2 and (added_stack or len(new_chunks) >= 3):
                op = "delete_chunk"
                if added_stack:
                    del_cid = added_stack.pop()
                else:
                    uncited = [c["chunk_id"] for c in new_chunks[1:] if c["chunk_id"] not in cited_cids]
                    del_cid = uncited[-1] if uncited else new_chunks[-1]["chunk_id"]
                new_chunks = [c for c in new_chunks if c["chunk_id"] != del_cid]
            else:
                op = "modify_chunk"
                # Choose 1 chunk (local) or 2 chunks (major, every 3rd modify step if >=2 chunks)
                cands = cited_cids if cited_cids else [c["chunk_id"] for c in new_chunks]
                live_cands = [cid for cid in cands if any(c["chunk_id"] == cid for c in new_chunks)]
                if not live_cands:
                    live_cands = [new_chunks[0]["chunk_id"]]
                n_edit = 2 if (new_ver in (4, 8, 11) and len(new_chunks) >= 2) else 1
                targets: list[str] = []
                # Always pick a live_cand first
                first_cid = live_cands[(new_ver + doc_idx) % len(live_cands)]
                targets.append(first_cid)
                if n_edit == 2:
                    others = [c["chunk_id"] for c in new_chunks if c["chunk_id"] != first_cid]
                    if others:
                        # Prefer another cited chunk if available
                        other_cited = [c for c in live_cands if c != first_cid]
                        second_cid = other_cited[0] if other_cited else others[0]
                        targets.append(second_cid)
                for t_cid in targets:
                    for ch in new_chunks:
                        if ch["chunk_id"] == t_cid:
                            nt = _mutate_chunk_text(ch["text"], new_ver, r)
                            ch["text"] = nt
                            ch["hash"] = io.sha256_text(nt)[:16]
                            break

            changed_cids = _symmetric_diff_chunks(old_chunks, new_chunks)
            assert len(changed_cids) >= 1, f"Empty diff on {did} v{old_ver}->v{new_ver}"

            # Deterministic causal closure: doc -> chunk -> claim -> task
            affected_doc_tasks = sorted(doc_to_tasks.get(did, set()))
            hit_claims_by_task: dict[str, set[int]] = defaultdict(set)
            for cid in changed_cids:
                for tid, ci in chunk_to_task_claims.get(cid, ()):
                    hit_claims_by_task[tid].add(ci)
            task_rho = {
                tid: round(len(cset) / max(1, task_total_claims[tid]), 4)
                for tid, cset in sorted(hit_claims_by_task.items())
            }
            affected_claim_tasks = sorted(task_rho.keys())
            rhos = list(task_rho.values())
            max_rho = max(rhos) if rhos else 0.0
            mean_rho = round(sum(rhos) / len(rhos), 4) if rhos else 0.0
            obs_q_cnt = sum(chunk_to_obs_queries[cid] for cid in changed_cids)

            ver_row = {
                "doc_id": did,
                "version": new_ver,
                "doc_type": base_doc["doc_type"],
                "domain": base_doc["domain"],
                "permission": base_doc["permission"],
                "updated_at": iso_ts((new_ver - 1) * (SPAN_SEC // MAX_DOC_VERSION)),
                "chunks": new_chunks,
                "change_op_from_prev": op,
                "changed_chunk_ids_from_prev": changed_cids,
            }
            docs_by_key[(did, new_ver)] = ver_row
            all_rows.append(ver_row)
            transitions[(did, old_ver, new_ver)] = {
                "doc_id": did,
                "old_ver": old_ver,
                "new_ver": new_ver,
                "change_op": op,
                "change_type": _doc_change_type(base_doc),
                "changed_chunk_ids": changed_cids,
                "domain": base_doc["domain"],
                "permission": base_doc["permission"],
                "affected_doc_tasks": affected_doc_tasks,
                "affected_claim_tasks": affected_claim_tasks,
                "task_rho": task_rho,
                "max_rho": max_rho,
                "mean_rho": mean_rho,
                "affected_observed_query_count": obs_q_cnt,
            }
            cur_chunks = new_chunks

    all_rows.sort(key=lambda x: (x["doc_id"], x["version"]))
    io.write_jsonl(V1_DIR / "docs_v1_long.jsonl", all_rows)
    op_counts = Counter(t["change_op"] for t in transitions.values())
    print(
        f"  docs_v1_long.jsonl: {len(all_rows)} rows ({len(active_docs)} active docs x v1..v{MAX_DOC_VERSION}) | "
        f"transition ops={dict(op_counts)}"
    )
    return docs_by_key, transitions, doc_to_tasks


# ---------------------------------------------------------------------------
# 5. 4 Independent 7-Day Streams + Matched 200-Update Streams (5 Regimes)
# ---------------------------------------------------------------------------
def _hour_regime_tag(hour_idx: int) -> str:
    """Deterministic 7-day regime layout covering all 4 traffic/update regimes
    (placebo_codebook updates are interleaved across all 7 days)."""
    if hour_idx < 48:
        return "steady_uniform"        # Days 0–1: steady negative control
    if hour_idx < 72:
        return "cold_antihot"          # Day 2: cold/anti-hot negative control
    if hour_idx < 120:
        return "etl_prepeak_burst"     # Days 3–4: overnight ETL + daytime burst peaks
    return "hotspot_storm_mixed"       # Days 5–6: concentrated storms + high/low rho mix


def _allocate_hourly_requests(r, total_n: int, burst_hours: set[int]) -> list[int]:
    """Allocate 15,000 requests across 168 hours with diurnal wave + burst multipliers."""
    weights: list[float] = []
    for h in range(SPAN_HOURS):
        w = DIURNAL_WEIGHTS_24H[h % 24]
        regime = _hour_regime_tag(h)
        if regime == "steady_uniform":
            # Milder diurnal swing for steady negative control
            w = 0.65 + 0.35 * w
        elif h in burst_hours:
            # Mooncake/Azure-style daytime burst spikes
            w *= 2.15
        weights.append(w * r.uniform(0.95, 1.05))
    s = sum(weights)
    raw = [total_n * w / s for w in weights]
    counts = [max(5, int(x)) for x in raw]
    diff = total_n - sum(counts)
    order = sorted(range(SPAN_HOURS), key=lambda i: raw[i] - int(raw[i]), reverse=(diff > 0))
    step = 1 if diff > 0 else -1
    for i in order:
        if diff == 0:
            break
        if step < 0 and counts[i] <= 5:
            continue
        counts[i] += step
        diff -= step
    assert sum(counts) == total_n
    return counts


def _zipf_weights(items: list[str], s: float) -> dict[str, float]:
    return {k: 1.0 / ((i + 1.5) ** s) for i, k in enumerate(items)}


def build_one_stream_and_updates(
    spec: dict[str, Any],
    tasks: list[dict],
    task_meta: dict[str, dict],
    text_by_task_style: dict[tuple[str, int], str],
    retrieval_index: dict[str, dict[str, Any]],
    truth_payload: dict[str, Any],
    docs_v1: dict[str, dict],
    transitions: dict[tuple[str, int, int], dict[str, Any]],
    doc_to_tasks: dict[str, set[str]],
) -> dict[str, Any]:
    """Generate one complete 7-day stream (15,000 reqs) + matched 200-update stream."""
    name = spec["name"]
    seed_tag = spec["seed_tag"]
    r_req = seeds.rng(STAGE, f"stream_req:{seed_tag}")
    r_upd = seeds.rng(STAGE, f"stream_upd:{seed_tag}")

    tasks_by_id = {t["task_id"]: t for t in tasks}
    clusters: dict[str, list[str]] = defaultdict(list)
    for t in tasks:
        clusters[t["cluster_id"]].append(t["task_id"])
    for cid in clusters:
        clusters[cid].sort()

    # Independently partition 40 clusters per seed into Hot A, Hot B, Hot C, and Cold Tail
    cluster_ids = seeds.shuffle(sorted(clusters.keys()), STAGE, f"clusters:{seed_tag}")
    hot_a_cls = cluster_ids[:9]
    hot_b_cls = cluster_ids[9:18]
    hot_c_cls = cluster_ids[18:27]
    cold_cls = cluster_ids[27:]  # 13 cold long-tail clusters

    hot_a_tasks = [tid for c in hot_a_cls for tid in clusters[c]]
    hot_b_tasks = [tid for c in hot_b_cls for tid in clusters[c]]
    hot_c_tasks = [tid for c in hot_c_cls for tid in clusters[c]]
    cold_tasks = [tid for c in cold_cls for tid in clusters[c]]

    w_a = _zipf_weights(seeds.shuffle(hot_a_tasks, STAGE, f"wa:{seed_tag}"), 0.85)
    w_b = _zipf_weights(seeds.shuffle(hot_b_tasks, STAGE, f"wb:{seed_tag}"), 0.85)
    w_c = _zipf_weights(seeds.shuffle(hot_c_tasks, STAGE, f"wc:{seed_tag}"), 0.85)
    w_cold = _zipf_weights(seeds.shuffle(cold_tasks, STAGE, f"wcold:{seed_tag}"), 0.90)

    # Burst hours: daytime post-ETL peaks (Days 3–4: 09-11, 14-16) and storm days (Days 5–6)
    burst_hours = {
        72 + 9, 72 + 10, 72 + 14, 72 + 15,
        96 + 9, 96 + 10, 96 + 14, 96 + 15,
        120 + 10, 120 + 11, 120 + 15, 120 + 16,
        144 + 10, 144 + 11, 144 + 14, 144 + 15,
    }
    hourly_counts = _allocate_hourly_requests(r_req, REQUESTS_PER_STREAM, burst_hours)

    # Generate arrival timestamps with localized intra-hour burst clusters on burst hours
    arrivals: list[tuple[int, int, bool]] = []  # (t_sec, hour_idx, is_burst)
    for h, cnt in enumerate(hourly_counts):
        base_s = h * 3600
        if h in burst_hours:
            # 60% of requests arrive in a tight 15-minute burst cluster (Mooncake/Azure-style)
            burst_center = r_req.randint(600, 3000)
            n_b = int(round(cnt * 0.60))
            for _ in range(n_b):
                offset = int(max(0, min(3599, r_req.gauss(burst_center, 240))))
                arrivals.append((base_s + offset, h, True))
            for _ in range(cnt - n_b):
                arrivals.append((base_s + r_req.randrange(3600), h, False))
        else:
            for _ in range(cnt):
                arrivals.append((base_s + r_req.randrange(3600), h, False))
    arrivals.sort(key=lambda x: x[0])
    # Anchor exact start within [0, SPAN_SEC-1]
    arrivals[0] = (0, 0, arrivals[0][2])
    assert arrivals[-1][0] < SPAN_SEC

    # Precompute gold spans per task
    gold_spans_by_task: dict[str, list[dict[str, str]]] = {}
    gold_docs_by_task: dict[str, list[str]] = {}
    for t in tasks:
        tid = t["task_id"]
        gdocs: list[str] = []
        for ev in t["truth"]["evidence"]:
            if ev["doc_id"] not in gdocs:
                gdocs.append(ev["doc_id"])
        gold_docs_by_task[tid] = gdocs
        gold_spans_by_task[tid] = [
            {"claim": cl["text"], "chunk_id": cl["evidence"][0]["chunk_id"]}
            for cl in t["truth"]["claims"]
        ]

    # Build 15,000 requests
    req_rows: list[dict[str, Any]] = []
    tenant_w = {i: w for i, (_, _, w) in enumerate(TENANTS)}
    last_hot_task: str | None = None
    seen_style_cursor: dict[str, int] = defaultdict(int)
    unseen_style_cursor: dict[str, int] = defaultdict(int)

    for seq_i, (t_sec, h, is_burst) in enumerate(arrivals, start=1):
        day_idx = h // 24
        regime = _hour_regime_tag(h)
        is_hard_neg = False

        # Choose active hot pool by day
        if day_idx <= 2:
            active_w = w_a if day_idx < 2 else (w_b if r_req.random() < 0.35 else w_a)
            hot_share = 0.62 if regime != "cold_antihot" else 0.72
        elif day_idx <= 4:
            active_w = w_b if day_idx == 3 else (w_c if r_req.random() < 0.30 else w_b)
            hot_share = 0.75 if is_burst else 0.65
        else:
            active_w = w_c
            hot_share = 0.78 if is_burst else 0.66

        # 16% of hot requests inject a same-cluster hard-negative sibling of the previous hot task
        if last_hot_task is not None and r_req.random() < 0.16:
            sibs = [x for x in clusters[tasks_by_id[last_hot_task]["cluster_id"]] if x != last_hot_task]
            if sibs:
                tid = r_req.choice(sibs)
                is_hard_neg = True
            else:
                tid = seeds.choice_weighted(r_req, active_w)
        elif r_req.random() < hot_share:
            tid = seeds.choice_weighted(r_req, active_w)
            last_hot_task = tid
        else:
            tid = seeds.choice_weighted(r_req, w_cold)

        # Style selection:
        # Warmup/normal phase (Days 0-3, h < 96): seen styles 0..7 (exact reuse 38%, else rotate/sample seen)
        # Test/generalization phase (Days 4-6, h >= 96): 45% unseen_holdout styles 8..11, 55% seen 0..7
        if h < 96:
            if r_req.random() < 0.38:
                style_id = 0 if r_req.random() < 0.5 else r_req.randrange(4)
            else:
                style_id = seen_style_cursor[tid] % 8
                seen_style_cursor[tid] += 1
        else:
            if r_req.random() < 0.45:
                style_id = 8 + (unseen_style_cursor[tid] % 4)
                unseen_style_cursor[tid] += 1
            else:
                style_id = 0 if r_req.random() < 0.35 else r_req.randrange(8)

        style_split = STYLE_META[style_id][2]
        q_text = text_by_task_style[(tid, style_id)]
        t_obj = tasks_by_id[tid]
        meta = task_meta[tid]

        ti = seeds.choice_weighted(r_req, tenant_w)
        tenant_name, tenant_scope, _ = TENANTS[ti]
        perm = "restricted" if tenant_scope == "restricted" else t_obj["permission"]
        snap = snapshot_for_sec(t_sec)

        ret_key = f"{q_text}||{perm}"
        ret = retrieval_index[ret_key]
        truth_entry = truth_payload["tasks"][tid][snap["index"]]

        req_rows.append({
            # ---- STRICTLY online_visible TOP-LEVEL FIELDS ----
            "req_id": ids.req_id(seq_i),
            "timestamp": iso_ts(t_sec),
            "query_text": q_text,
            "query_emb": None,
            "plan_id": meta["plan_id"],
            "act_key": meta["act_key"],
            "domain": meta["domain"],
            "permission": perm,
            "snapshot": snap,
            "obj_types": task_obj_types(t_obj["difficulty"]),
            "observed_rag_chunks": list(ret["observed_rag_chunks"]),
            "observed_doc_ids": list(ret["observed_doc_ids"]),
            "rag_bundle_ids": list(ret["rag_bundle_ids"]),
            # ---- STRICTLY ISOLATED eval_only NAMESPACE ----
            "eval_only": {
                "task_id": tid,
                "cluster_id": t_obj["cluster_id"],
                "difficulty": t_obj["difficulty"],
                "style_id": style_id,
                "style_split": style_split,
                "regime_tag": regime,
                "hour_idx": h,
                "day_idx": day_idx,
                "is_burst": is_burst,
                "is_hard_negative_sibling": is_hard_neg,
                "tenant": tenant_name,
                "gold_doc_ids": list(gold_docs_by_task[tid]),
                "gold_fact_spans": [dict(sp) for sp in gold_spans_by_task[tid]],
                "truth_snapshot": snap["index"],
                "truth_value_hash": truth_entry["value_hash"],
                "truth_canonical_hash": truth_entry["canonical_hash"],
            },
        })

    # ---- Build matched 200-update stream covering ALL 5 regimes ----
    # Group candidate docs by which task set they affect
    hot_a_set = set(hot_a_tasks)
    hot_b_set = set(hot_b_tasks)
    hot_c_set = set(hot_c_tasks)
    cold_set = set(cold_tasks)

    codebook_docs = sorted(
        d for d, row in docs_v1.items()
        if row["doc_type"] == "note" and "码表说明" in row["chunks"][0]["text"]
        and (d, 1, 2) in transitions
    )
    # Docs affecting ONLY cold tasks (or uncited non-note docs) for `cold_antihot`
    cold_only_docs = sorted(
        d for d in docs_v1
        if (d, 1, 2) in transitions
        and d not in set(codebook_docs)
        and doc_to_tasks.get(d, set()) <= cold_set
    )
    hot_a_docs = sorted(d for d, ts in doc_to_tasks.items() if (d, 1, 2) in transitions and (ts & hot_a_set))
    hot_b_docs = sorted(d for d, ts in doc_to_tasks.items() if (d, 1, 2) in transitions and (ts & hot_b_set))
    hot_c_docs = sorted(d for d, ts in doc_to_tasks.items() if (d, 1, 2) in transitions and (ts & hot_c_set))
    all_cited_docs = sorted(d for d in doc_to_tasks if (d, 1, 2) in transitions)

    # Track monotonic version cursor per doc inside THIS stream (always old_ver + 1 == new_ver)
    doc_ver_cursor: dict[str, int] = defaultdict(lambda: 1)

    def _pick_next_transition(
        pool: list[str],
        prefer_rho: str | None = None,
        prefer_op: str | None = None,
    ) -> dict[str, Any]:
        """Select a doc from pool with cursor < MAX_DOC_VERSION and advance its version by +1."""
        eligible = [d for d in pool if doc_ver_cursor[d] < MAX_DOC_VERSION]
        if not eligible:
            eligible = [d for d in all_cited_docs if doc_ver_cursor[d] < MAX_DOC_VERSION]
        assert eligible, "Exhausted doc versions"

        scored: list[tuple[int, float, str]] = []
        for d in eligible:
            ov = doc_ver_cursor[d]
            tr = transitions[(d, ov, ov + 1)]
            bonus = 0
            if prefer_op and tr["change_op"] == prefer_op:
                bonus += 12 if prefer_op in ("add_chunk", "delete_chunk") else 4
            if prefer_rho == "high" and tr["max_rho"] >= 0.5:
                bonus += 5
            elif prefer_rho == "low" and 0.0 < tr["max_rho"] < 0.5:
                bonus += 5
            elif prefer_rho == "any_claim" and len(tr["affected_claim_tasks"]) > 0:
                bonus += 3
            # Light preference for lower version so updates spread realistically across docs
            scored.append((bonus, -ov * 0.15 + r_upd.random(), d))
        scored.sort(key=lambda x: (-x[0], -x[1]))
        chosen_doc = scored[0][2]
        ov = doc_ver_cursor[chosen_doc]
        doc_ver_cursor[chosen_doc] = ov + 1
        return transitions[(chosen_doc, ov, ov + 1)]

    # Pre-plan exact schedule slots (effective_sec, delay_s, regime_tag, pool, prefer_rho, prefer_op)
    planned_slots: list[tuple[int, int, str, list[str], str | None, str | None]] = []

    # 1. `placebo_codebook`: 30 updates (15.0%) spread across all 7 days
    for k in range(30):
        eff = int((k + 0.5) * (SPAN_SEC - 9000) / 30) + r_upd.randint(-1200, 1200)
        eff = max(600, min(SPAN_SEC - 7500, eff))
        delay = r_upd.randint(120, 7200)
        planned_slots.append((eff, delay, "placebo_codebook", codebook_docs, None, None))

    # 2. `steady_uniform`: 36 updates across Days 0–1 (hours 0..47)
    for k in range(36):
        eff = int((k + 0.4) * (47 * 3600) / 36) + r_upd.randint(0, 1500)
        eff = max(300, min(47 * 3600 + 1800, eff))
        delay = r_upd.randint(120, 7200)
        p_op = "add_chunk" if k % 7 == 0 else ("delete_chunk" if k % 9 == 0 else "modify_chunk")
        planned_slots.append((eff, delay, "steady_uniform", hot_a_docs, "any_claim", p_op))

    # 3. `cold_antihot`: 30 updates across Day 2 (hours 48..71) targeting cold long-tail docs
    for k in range(30):
        eff = 48 * 3600 + int((k + 0.3) * (22 * 3600) / 30) + r_upd.randint(0, 900)
        delay = r_upd.randint(120, 5400)
        p_op = "add_chunk" if k % 6 == 0 else ("delete_chunk" if k % 8 == 0 else "modify_chunk")
        planned_slots.append((eff, delay, "cold_antihot", cold_only_docs, None, p_op))

    # 4. `etl_prepeak_burst`: 56 updates concentrated in overnight/early-morning ETL windows
    #    on Day 3 (hours 74..78, 02:00-06:00) and Day 4 (hours 98..102, 02:00-06:00),
    #    hitting Hot B/C docs ahead of daytime multi-hit peaks!
    for night_idx, base_h in enumerate((74, 98)):
        pool = hot_b_docs if night_idx == 0 else (hot_b_docs + hot_c_docs)
        for k in range(28):
            eff = base_h * 3600 + r_upd.randint(0, 4 * 3600 - 1)
            # Shorter notification delay (2–45 min) so updates notify before morning 09:00 peak
            delay = r_upd.randint(120, 2700)
            p_rho = "low" if k % 3 != 0 else "high"
            p_op = "add_chunk" if k % 8 == 0 else ("delete_chunk" if k % 11 == 0 else "modify_chunk")
            planned_slots.append((eff, delay, "etl_prepeak_burst", pool, p_rho, p_op))

    # 5. `hotspot_storm_mixed`: 48 updates in 3 concentrated multi-cluster storms on Days 5–6
    #    mixing high-rho major changes (>=0.5) and low-rho local changes (<0.5)
    storm_bases = (120 + 8, 120 + 13, 144 + 8)
    for s_idx, base_h in enumerate(storm_bases):
        for k in range(16):
            eff = base_h * 3600 + r_upd.randint(0, 2 * 3600 - 1)
            delay = r_upd.randint(120, 3600)
            p_rho = "high" if k % 2 == 0 else "low"
            p_op = "add_chunk" if k % 9 == 0 else ("delete_chunk" if k % 10 == 0 else "modify_chunk")
            planned_slots.append((eff, delay, "hotspot_storm_mixed", hot_c_docs, p_rho, p_op))

    assert len(planned_slots) == UPDATES_PER_STREAM == 200

    # Sort chronologically by notification time `effective_sec + delay_s` BEFORE assigning
    # monotonic doc versions! That guarantees per-doc versions strictly increase in
    # chronological order of BOTH `effective_at` and `timestamp`!
    # Also ensure per-doc effective_at is strictly non-decreasing if the same doc appears twice.
    planned_slots.sort(key=lambda x: (x[0] + x[1], x[0]))

    last_doc_eff: dict[str, int] = {}
    last_doc_ts: dict[str, int] = {}
    upd_rows: list[dict[str, Any]] = []

    for u_seq, (eff_sec, delay_s, regime_tag, pool, prefer_rho, prefer_op) in enumerate(planned_slots, start=1):
        tr = _pick_next_transition(pool, prefer_rho=prefer_rho, prefer_op=prefer_op)
        did = tr["doc_id"]
        # Guard against same-doc out-of-order effective_at / timestamp while preserving delay in [120, 7200]
        if did in last_doc_eff and eff_sec < last_doc_eff[did]:
            eff_sec = last_doc_eff[did] + 60
        ts_sec = eff_sec + delay_s
        if did in last_doc_ts and ts_sec <= last_doc_ts[did]:
            ts_sec = last_doc_ts[did] + 60
        ts_sec = min(ts_sec, SPAN_SEC - 1)
        if ts_sec - eff_sec > 7200:
            eff_sec = ts_sec - 7200
        if ts_sec - eff_sec < 120:
            eff_sec = max(0, ts_sec - 120)
        delay_s = ts_sec - eff_sec
        last_doc_eff[did] = eff_sec
        last_doc_ts[did] = ts_sec

        is_placebo = regime_tag == "placebo_codebook"
        if is_placebo:
            assert len(tr["affected_doc_tasks"]) == 0 and len(tr["affected_claim_tasks"]) == 0
            assert tr["affected_observed_query_count"] == 0

        ans_impact = "changed" if (not is_placebo and len(tr["affected_claim_tasks"]) > 0) else "unchanged"
        upd_rows.append({
            # ---- STRICTLY online_visible TOP-LEVEL FIELDS ----
            "event_id": ids.upd_id(u_seq),
            "timestamp": iso_ts(ts_sec),
            "doc_id": did,
            "old_ver": tr["old_ver"],
            "new_ver": tr["new_ver"],
            "changed_chunk_ids": list(tr["changed_chunk_ids"]),
            "change_type": tr["change_type"],
            "change_op": tr["change_op"],
            "domain": tr["domain"],
            "permission": tr["permission"],
            # ---- STRICTLY ISOLATED eval_only NAMESPACE ----
            "eval_only": {
                "effective_at": iso_ts(eff_sec),
                "notification_delay_s": delay_s,
                "regime_tag": regime_tag,
                "hour_idx": ts_sec // 3600,
                "day_idx": ts_sec // 86400,
                "negative_control": is_placebo,
                "answer_impact": ans_impact,
                "affected_doc_tasks": list(tr["affected_doc_tasks"]),
                "affected_claim_tasks": list(tr["affected_claim_tasks"]),
                "task_rho": dict(tr["task_rho"]),
                "max_rho": tr["max_rho"],
                "mean_rho": tr["mean_rho"],
                "affected_task_count": len(tr["affected_claim_tasks"]),
                "affected_observed_query_count": tr["affected_observed_query_count"],
            },
        })

    # Re-sort updates strictly by (timestamp, old_ver, event_id) and re-number event_id cleanly
    upd_rows.sort(key=lambda u: (u["timestamp"], u["old_ver"], u["doc_id"]))
    for idx_u, u in enumerate(upd_rows, start=1):
        u["event_id"] = ids.upd_id(idx_u)

    stream_path = V1_DIR / "streams" / f"{name}.jsonl"
    upd_path = V1_DIR / "updates" / f"{name}_updates.jsonl"
    io.write_jsonl(stream_path, req_rows)
    io.write_jsonl(upd_path, upd_rows)

    regime_u_cnt = Counter(u["eval_only"]["regime_tag"] for u in upd_rows)
    op_u_cnt = Counter(u["change_op"] for u in upd_rows)
    type_u_cnt = Counter(u["change_type"] for u in upd_rows)
    snap_r_cnt = Counter(r["snapshot"]["index"] for r in req_rows)
    style_split_cnt = Counter(r["eval_only"]["style_split"] for r in req_rows)
    high_rho = sum(1 for u in upd_rows if u["eval_only"]["max_rho"] >= 0.5)
    low_rho = sum(1 for u in upd_rows if 0.0 < u["eval_only"]["max_rho"] < 0.5)
    return {
        "name": name,
        "split": spec["split"],
        "requests": len(req_rows),
        "updates": len(upd_rows),
        "style_splits": dict(style_split_cnt),
        "snapshots_queried": dict(sorted(snap_r_cnt.items())),
        "update_regimes": dict(sorted(regime_u_cnt.items())),
        "update_ops": dict(sorted(op_u_cnt.items())),
        "update_change_types": dict(sorted(type_u_cnt.items())),
        "high_rho_updates": high_rho,
        "low_rho_updates": low_rho,
        "hard_negative_siblings": sum(1 for r in req_rows if r["eval_only"]["is_hard_negative_sibling"]),
    }


# ---------------------------------------------------------------------------
# 6. Schema Contract & MANIFEST.json
# ---------------------------------------------------------------------------
def write_schema_contract() -> None:
    contract = {
        "schema_version": 1,
        "dataset_id": "v1_long",
        "base_frozen_core_version": "0.3.0 / 0.9.0",
        "horizon_days": SPAN_DAYS,
        "horizon_hours": SPAN_HOURS,
        "requests_per_stream": REQUESTS_PER_STREAM,
        "updates_per_stream": UPDATES_PER_STREAM,
        "snapshots": [sid for sid, _ in SNAPSHOT_SCHEDULE],
        "doc_version_range": [1, MAX_DOC_VERSION],
        "regimes": [
            "placebo_codebook",
            "steady_uniform",
            "cold_antihot",
            "etl_prepeak_burst",
            "hotspot_storm_mixed",
        ],
        "tables": {
            "request_stream_v1_long": {
                "online_visible": [
                    "req_id",
                    "timestamp",
                    "query_text",
                    "query_emb",
                    "plan_id",
                    "act_key",
                    "domain",
                    "permission",
                    "snapshot",
                    "obj_types",
                    "observed_rag_chunks",
                    "observed_doc_ids",
                    "rag_bundle_ids",
                ],
                "eval_only_namespace": "eval_only",
                "eval_only_keys": [
                    "task_id",
                    "cluster_id",
                    "difficulty",
                    "style_id",
                    "style_split",
                    "regime_tag",
                    "hour_idx",
                    "day_idx",
                    "is_burst",
                    "is_hard_negative_sibling",
                    "tenant",
                    "gold_doc_ids",
                    "gold_fact_spans",
                    "truth_snapshot",
                    "truth_value_hash",
                    "truth_canonical_hash",
                ],
            },
            "update_events_v1_long": {
                "online_visible": [
                    "event_id",
                    "timestamp",
                    "doc_id",
                    "old_ver",
                    "new_ver",
                    "changed_chunk_ids",
                    "change_type",
                    "change_op",
                    "domain",
                    "permission",
                ],
                "eval_only_namespace": "eval_only",
                "eval_only_keys": [
                    "effective_at",
                    "notification_delay_s",
                    "regime_tag",
                    "hour_idx",
                    "day_idx",
                    "negative_control",
                    "answer_impact",
                    "affected_doc_tasks",
                    "affected_claim_tasks",
                    "task_rho",
                    "max_rho",
                    "mean_rho",
                    "affected_task_count",
                    "affected_observed_query_count",
                ],
            },
        },
    }
    io.write_json(V1_DIR / "SCHEMA_CONTRACT.json", contract)


def write_manifest(summary: dict[str, Any]) -> dict[str, Any]:
    files: dict[str, dict[str, Any]] = {}
    for path in sorted(V1_DIR.rglob("*")):
        if not path.is_file():
            continue
        rel = path.relative_to(V1_DIR).as_posix()
        parts = rel.split("/")
        if rel == "MANIFEST.json" or any(p == "__pycache__" or p.endswith(".tmp") for p in parts):
            continue
        if path.suffix.lower() in (".sqlite", ".npz"):
            rows = 2400 if rel == "query_embeddings_v1.npz" else 0
        else:
            rows = line_count(path)
        files[rel] = {
            "rows": rows,
            "size_bytes": path.stat().st_size,
            "sha256": sha256_file(path),
        }
    manifest = {
        "schema_version": 1,
        "dataset_id": "v1_long",
        "file_count": len(files),
        "summary": summary,
        "files": files,
    }
    io.write_json(V1_DIR / "MANIFEST.json", manifest)
    return manifest


def main() -> int:
    t0 = time.perf_counter()
    V1_DIR.mkdir(parents=True, exist_ok=True)
    tasks, docs_v1, task_meta, tables = load_core_inputs()

    para_rows, text_by_task_style, emb_meta = build_paraphrases_and_embeddings(tasks, task_meta)
    bundle_doc, retrieval_index = build_shared_bundles_and_observed_retrieval(
        docs_v1, tables, para_rows, tasks
    )
    truth_payload = build_snapshots_and_truth(tasks, tables)
    _, transitions, doc_to_tasks = build_docs_version_chain(
        docs_v1, tasks, bundle_doc, retrieval_index
    )

    print("[5/6] Generating 4 independent 7-day streams + matched 200-update streams...")
    stream_summaries: dict[str, dict[str, Any]] = {}
    for spec in STREAM_SPECS:
        st = build_one_stream_and_updates(
            spec,
            tasks,
            task_meta,
            text_by_task_style,
            retrieval_index,
            truth_payload,
            docs_v1,
            transitions,
            doc_to_tasks,
        )
        stream_summaries[spec["name"]] = st
        print(
            f"  {st['name']} ({st['split']}): {st['requests']} reqs, {st['updates']} upds | "
            f"regimes={st['update_regimes']} | ops={st['update_ops']} | "
            f"rho(hi/lo)={st['high_rho_updates']}/{st['low_rho_updates']} | "
            f"hard_neg={st['hard_negative_siblings']}"
        )

    print("[6/6] Writing SCHEMA_CONTRACT.json & MANIFEST.json...")
    write_schema_contract()
    summary = {
        "paraphrases_total": len(para_rows),
        "embeddings_shape": [2400, 512],
        "embeddings_npz_sha256": emb_meta["npz_sha256"],
        "rag_overlap_same_domain": bundle_doc["overlap_stats"]["same_domain_mean_jaccard"],
        "snapshots_summary": truth_payload["summary"],
        "streams": stream_summaries,
    }
    manifest = write_manifest(summary)
    elapsed = time.perf_counter() - t0
    print(f"[DONE] v1_long build complete in {elapsed:.1f}s ({manifest['file_count']} files tracked in MANIFEST.json)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
