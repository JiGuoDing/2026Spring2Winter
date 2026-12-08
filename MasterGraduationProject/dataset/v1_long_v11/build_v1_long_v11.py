#!/usr/bin/env python
"""Deterministic append-only generator for the `dataset/v1_long_v11/` benchmark.

Upgrades over `dataset/v1_long/` (v1.0 remains 100% untouched):
  1. Reuses verified static v1.0 assets (2,400 slot-verified paraphrases, real
     `BAAI/bge-small-zh-v1.5` ONNX (2400, 512) embeddings, `shared_rag_bundles.json`,
     `observed_retrieval_index.json`, and `snapshots/s0..s6.sqlite`) with zero
     redundant ONNX encoding or SQLite reconstruction.
  2. Midnight-aligned 8 snapshots (`SNAPSHOT_SCHEDULE`):
       s0: h=0 (Day 0 00:00), s1: h=24 (Day 1 00:00), s2: h=48 (Day 2 00:00),
       s3: h=72 (Day 3 00:00), s4: h=96 (Day 4 00:00), s5: h=120 (Day 5 00:00),
       s6: h=144 (Day 6 00:00), s7: h=162 (Day 6 18:00).
     Rebuilds `s7.sqlite` from `s6.sqlite` at `as_of=2024-05-21T18:00:00Z` and
     verifies all 1,600 (200 gold_sql x 8 snapshots) real SQL truth hashes.
  3. Upgrades `docs_v1_long.jsonl` inside `dataset/v1_long_v11/` so ALL 271 online-
     observed docs (plus all gold, bundle, and codebook docs) have continuous
     v1..v12 chains with online-observed chunk mutations (ZERO gold-claim peeking
     during doc version construction) and balanced 1-chunk vs 2-chunk edits.
  4. Online-observed fan-out (`obs_fanout`) driven 5-regime update construction
     (ZERO `gold_doc_ids` selection bias on observed & placebo updates, plus an
     explicit 20-update = 11.8% Honest Gap Stratum with `obs_fanout==0 & gold_fanout>0`
     so `silent_stale_hit_rate` remains realistically non-zero):
       - `placebo_codebook` (30 updates): codebook notes, obs=0, gold=0, neg_ctrl=True
       - `steady_uniform` (36 updates, Days 0-1): uniform low/mid obs_fanout (1-15)
       - `cold_antihot` (30 updates, Day 2): STRICTLY hot_cohort obs_fanout==0,
         total obs_fanout<=3, zero shared bundle/whitepaper docs
       - `etl_prepeak_burst` (56 updates, Days 3-4): 4 pre-peak windows
         (08:15-08:40 & 13:15-13:40, delay 120-600s, notifying before 09:00/14:00 peaks),
         16 high-fanout shared KPI/whitepaper/metric updates + 40 low/mid updates
       - `hotspot_storm_mixed` (48 updates, Days 5-6): 3 storm windows
         (Day 5 09:00-11:00, Day 5 14:00-16:00, Day 6 09:00-11:00),
         12 high-fanout shared updates (balanced low-rho <0.5 and high-rho >=0.5)
         + 36 low/mid updates
  5. Timing Permutation Placebo (`streams/v1_timing_placebo.jsonl` +
     `updates/v1_timing_placebo_updates.jsonl`): exact copy of `v1_test_1.jsonl`
     requests and exact same 200 update docs/transitions/fanouts as `v1_test_1`,
     with `etl_prepeak_burst` & `hotspot_storm_mixed` timestamps deterministically
     shifted into off-peak overnight quiet hours (22:00-05:00) while preserving
     per-doc monotonic version order and `effective_at < timestamp`.
  6. Persists `REGIME_SPEC.json`, offline-only `update_fanout_audit.json`,
     updated `SCHEMA_CONTRACT.json`, and `MANIFEST.json` (100% SHA-256).
"""
from __future__ import annotations

import hashlib
import json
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

V11_DIR = Path(__file__).resolve().parent
DATASET_ROOT = V11_DIR.parent
V10_DIR = DATASET_ROOT / "v1_long"
PROJECT_ROOT = DATASET_ROOT.parent

for _p in (str(DATASET_ROOT), str(DATASET_ROOT / "db"), str(DATASET_ROOT / "tools")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from common import ids, io, seeds  # noqa: E402
import compare as db_compare  # noqa: E402
import executor as db_executor  # noqa: E402

STAGE = "v1_long_v11"
V10_STAGE = "v1_long"
BASE_DT = datetime(2024, 5, 15, 0, 0, 0, tzinfo=timezone.utc)
SPAN_DAYS = 7
SPAN_HOURS = SPAN_DAYS * 24  # 168 hours
SPAN_SEC = SPAN_HOURS * 3600  # 604,800 s

REQUESTS_PER_STREAM = 15_000
UPDATES_PER_STREAM = 200
MAX_DOC_VERSION = 12

# Fix 1: Midnight-aligned 8 snapshots (s0..s6 at 00:00 each day, s7 at Day 6 18:00)
SNAPSHOT_SCHEDULE: tuple[tuple[str, int], ...] = (
    ("s0", 0),
    ("s1", 24 * 3600),
    ("s2", 48 * 3600),
    ("s3", 72 * 3600),
    ("s4", 96 * 3600),
    ("s5", 120 * 3600),
    ("s6", 144 * 3600),
    ("s7", 162 * 3600),
)

STREAM_SPECS: tuple[dict[str, Any], ...] = (
    {"name": "v1_val", "split": "validation", "seed_tag": "val_101"},
    {"name": "v1_test_1", "split": "test", "seed_tag": "test_201"},
    {"name": "v1_test_2", "split": "test", "seed_tag": "test_202"},
    {"name": "v1_test_3", "split": "test", "seed_tag": "test_203"},
)

TENANTS: tuple[tuple[str, str, float], ...] = (
    ("tenant_public", "public", 0.40),
    ("tenant_staff", "staff", 0.35),
    ("tenant_restricted", "restricted", 0.25),
)

# 24-hour diurnal weight profile (00:00 .. 23:00):
# Night off-peak (00-05, 22-23) vs strong daytime business peaks (09-11, 14-16).
DIURNAL_WEIGHTS_24H: tuple[float, ...] = (
    0.32, 0.28, 0.26, 0.28, 0.32, 0.40,  # 00-05 off-peak night
    0.62, 0.90, 1.28, 1.75, 1.92, 1.78,  # 06-11 morning ramp & 09-11 peak
    1.28, 1.42, 1.82, 1.76, 1.58, 1.24,  # 12-17 afternoon 14-16 peak
    0.92, 0.74, 0.62, 0.52, 0.44, 0.36,  # 18-23 evening taper
)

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

POOL_WORKING_SET_REF_V11: dict[str, int] = {
    "resp": 800,
    "act": 80,
    "plan": 32,
    "rag": 300,
}

STATIC_COPY_FILES: tuple[str, ...] = (
    "paraphrases_2400.jsonl",
    "query_embeddings_v1.npz",
    "query_embeddings_v1.meta.json",
    "shared_rag_bundles.json",
    "observed_retrieval_index.json",
)


# ---------------------------------------------------------------------------
# Basic helpers
# ---------------------------------------------------------------------------
def iso_ts(sec: int) -> str:
    return (BASE_DT + timedelta(seconds=int(sec))).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_sec(ts: str) -> int:
    dt = datetime.strptime(ts, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    return int((dt - BASE_DT).total_seconds())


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


def task_obj_types(difficulty: str) -> list[str]:
    if difficulty == "single_table":
        return ["rag", "resp"]
    if difficulty == "join":
        return ["rag", "act", "resp"]
    return ["plan", "rag", "act", "resp"]


def load_core_inputs() -> tuple[list[dict], dict[str, dict], dict[str, dict], list[dict]]:
    """Read-only load of frozen core v0.3.0 tasks, v1 docs, canonical task meta, and tables."""
    tasks = list(io.read_jsonl(DATASET_ROOT / "tasks" / "tasks.jsonl"))
    docs_v1: dict[str, dict] = {}
    for row in io.read_jsonl(DATASET_ROOT / "events" / "docs_versioned.jsonl"):
        if int(row["version"]) == 1:
            docs_v1[row["doc_id"]] = row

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


# ---------------------------------------------------------------------------
# 1. Reuse Verified Static Assets from `dataset/v1_long/`
# ---------------------------------------------------------------------------
def copy_verified_static_assets() -> tuple[list[dict], dict[tuple[str, int], str], dict[str, Any], dict[str, dict[str, Any]]]:
    print("[1/6] Copying verified static assets from dataset/v1_long/ (zero ONNX re-encoding)...")
    for rel in STATIC_COPY_FILES:
        src = V10_DIR / rel
        dst = V11_DIR / rel
        assert src.is_file(), f"Missing v1.0 static asset: {src}"
        if not dst.is_file() or sha256_file(src) != sha256_file(dst):
            shutil.copyfile(src, dst)

    para_rows = list(io.read_jsonl(V11_DIR / "paraphrases_2400.jsonl"))
    text_by_task_style = {(p["task_id"], int(p["style_id"])): p["query_text"] for p in para_rows}
    bundle_doc = io.read_json(V11_DIR / "shared_rag_bundles.json")
    retrieval_index = io.read_json(V11_DIR / "observed_retrieval_index.json")
    assert len(para_rows) == 2400 and len(text_by_task_style) == 2400
    print(
        f"  Reused {len(STATIC_COPY_FILES)} static assets | "
        f"paraphrases={len(para_rows)} | retrieval_keys={len(retrieval_index)} | "
        f"same-domain overlap={bundle_doc['overlap_stats']['same_domain_mean_jaccard']}"
    )
    return para_rows, text_by_task_style, bundle_doc, retrieval_index


# ---------------------------------------------------------------------------
# 2. Midnight-Aligned 8 SQLite Snapshots (s0..s7, s7 at hour 162) + Truth
# ---------------------------------------------------------------------------
def _q_ident(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def _normalize_task_value(rows: list[list[Any]]) -> tuple[Any, str]:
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
    """Identical deterministic delta generator as v1.0 for s7 with updated midnight-aligned as_of."""
    r = seeds.rng(V10_STAGE, f"db_snap_delta:s{snap_idx}")
    batch = f"batch_v1_long_s{snap_idx}"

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
        k_mod = max(5, len(rows) // 25)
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
        k_mod = max(4, len(rows) // 10)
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


def build_snapshots_and_truth(tasks: list[dict], tables: list[dict]) -> dict[str, Any]:
    """Reuse s0..s6 from v1.0 verbatim, build s7 at hour 162 (Day 6 18:00), verify 1,600 SQL queries."""
    print("[2/6] Setting up midnight-aligned 8 snapshots (s0..s6 reused, s7 @ h=162) & verifying 1,600 SQL queries...")
    snap_dir = V11_DIR / "snapshots"
    snap_dir.mkdir(parents=True, exist_ok=True)
    v10_truth = io.read_json(V10_DIR / "truth_by_snapshot.json")

    fact_tables = [t for t in tables if t["name"].startswith("fact_")]
    agg_tables = [t for t in tables if t["name"].startswith("agg_")]

    snap_meta: dict[str, dict[str, Any]] = {}
    for idx, (sid, eff_sec) in enumerate(SNAPSHOT_SCHEDULE):
        target = snap_dir / f"{sid}.sqlite"
        if idx <= 6:
            src = V10_DIR / "snapshots" / f"{sid}.sqlite"
            assert src.is_file(), f"Missing v1.0 snapshot: {src}"
            if not target.is_file() or sha256_file(src) != sha256_file(target):
                shutil.copyfile(src, target)
            old_m = v10_truth["snapshots"][sid]
            assert int(old_m["effective_sec"]) == eff_sec, f"{sid} effective_sec mismatch"
            snap_meta[sid] = dict(old_m)
            snap_meta[sid]["sha256"] = sha256_file(target)
            snap_meta[sid]["size_bytes"] = target.stat().st_size
        else:
            # Build s7 from s6 with as_of = Day 6 18:00 (hour 162)
            tmp = snap_dir / "s7.sqlite.tmp"
            if tmp.exists():
                tmp.unlink()
            shutil.copyfile(snap_dir / "s6.sqlite", tmp)
            con = sqlite3.connect(str(tmp), isolation_level=None)
            try:
                con.execute("PRAGMA journal_mode=DELETE")
                con.execute("PRAGMA synchronous=OFF")
                mod_counts = _apply_snapshot_delta(con, 7, iso_ts(eff_sec), fact_tables, agg_tables)
            finally:
                con.close()
            os.replace(tmp, target)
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

    # Execute ALL 200 gold_sql x 8 snapshots = 1,600 real SQL queries
    truth_tasks: dict[str, dict[str, dict[str, Any]]] = {}
    changed_per_snap: Counter[str] = Counter()
    s0_exact_matches = 0

    for task in tasks:
        tid = task["task_id"]
        sql = task["gold_sql"]
        truth_tasks[tid] = {}
        prev_chash: str | None = None
        for sid, _ in SNAPSHOT_SCHEDULE:
            res = db_executor.execute(snap_dir / f"{sid}.sqlite", sql)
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
                assert val_hash == task["truth"]["value_hash"], (
                    f"s0 value_hash mismatch on {tid}: {val_hash} != {task['truth']['value_hash']}"
                )
                s0_exact_matches += 1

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
        "dataset_id": "v1_long_v11",
        "snapshot_alignment": "midnight_00_00_daily_s7_18_00",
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
    io.write_json(V11_DIR / "truth_by_snapshot.json", truth_payload)
    print(
        f"  Snapshots: 8 (s0..s6 midnight, s7 @ h=162) | 1,600/1,600 SQL PASS | "
        f"tasks changed s0..s7={any_changed_tasks}/200 ({dict(changed_per_snap)})"
    )
    return truth_payload


# ---------------------------------------------------------------------------
# 3. Upgraded Continuous Doc Version Chain v1..v12 (Online-Observed Chunks!)
# ---------------------------------------------------------------------------
def _doc_change_type(doc: dict) -> str:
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


def _doc_catalog_role(doc: dict, bundle_doc_kinds: dict[str, str]) -> str:
    """100% online_visible catalog role derived strictly from doc_type, chunk 0 title & bundles."""
    did = doc["doc_id"]
    dt = doc["doc_type"]
    head = doc["chunks"][0]["text"]
    if dt == "note" and "码表说明" in head:
        return "codebook_note"
    if dt == "whitepaper":
        if "关键指标" in head:
            return "domain_kpi_whitepaper"
        if "域总览" in head:
            return "domain_overview_whitepaper"
        if "关联说明" in head or "关联陷阱" in head:
            return "dim_lineage_whitepaper"
        if did in bundle_doc_kinds:
            return f"bundle_{bundle_doc_kinds[did]}"
        return "whitepaper_other"
    if dt == "metric":
        return "metric_def"
    if dt == "field":
        return "field_def"
    return "other"


def _symmetric_diff_chunks(old_chunks: list[dict], new_chunks: list[dict]) -> list[str]:
    old_map = {c["chunk_id"]: c["hash"] for c in old_chunks}
    new_map = {c["chunk_id"]: c["hash"] for c in new_chunks}
    return sorted(
        cid for cid in (set(old_map) | set(new_map))
        if old_map.get(cid) != new_map.get(cid)
    )


def _mutate_chunk_text(text: str, new_ver: int, r) -> str:
    tag = f"[v{new_ver} 口径修订]"
    clean = re.sub(r"^\[v\d+ 口径修订\]\s*", "", text)
    if new_ver % 2 == 0:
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


def build_docs_version_chain_v11(
    docs_v1: dict[str, dict],
    tasks: list[dict],
    para_rows: list[dict],
    bundle_doc: dict[str, Any],
    retrieval_index: dict[str, dict[str, Any]],
) -> tuple[
    dict[tuple[str, int], dict],
    dict[tuple[str, int, int], dict[str, Any]],
    dict[str, set[str]],
    dict[str, set[str]],
    dict[str, set[str]],
    dict[str, set[str]],
]:
    """Build v1..v12 chains covering 100% of obs_docs, gold_docs, bundle_docs & codebook notes.

    Chunk mutation targets for `obs_docs` are chosen strictly from online-observed
    retrieval frequencies (`observed_retrieval_index.json`), with ZERO peeking at
    `gold_fact_spans` or `gold_doc_ids`. Offline causal closure (`affected_doc_tasks`,
    `affected_claim_tasks`, `task_rho`, `max_rho`) is computed purely post-hoc.
    """
    print("[3/6] Building v1.1 doc version chains v1..v12 (online-observed chunk mutations, zero gold peeking)...")

    text_to_task = {p["query_text"]: p["task_id"] for p in para_rows}

    # Online-observable retrieval maps (strictly from observed_retrieval_index.json)
    doc_obs_tasks: dict[str, set[str]] = defaultdict(set)
    chunk_obs_tasks: dict[str, set[str]] = defaultdict(set)
    chunk_obs_key_cnt: Counter[str] = Counter()
    doc_obs_chunks_cnt: dict[str, Counter[str]] = defaultdict(Counter)

    for key, val in retrieval_index.items():
        q_text = key.split("||", 1)[0]
        tid = text_to_task[q_text]
        for d in val["observed_doc_ids"]:
            doc_obs_tasks[d].add(tid)
        for cid in val["observed_rag_chunks"]:
            chunk_obs_key_cnt[cid] += 1
            chunk_obs_tasks[cid].add(tid)
            doc_obs_chunks_cnt[cid.split("#", 1)[0]][cid] += 1

    # Offline-only ground-truth maps (used ONLY for post-hoc eval_only annotations, never for chunk mutation!)
    doc_to_tasks: dict[str, set[str]] = defaultdict(set)
    chunk_to_task_claims: dict[str, list[tuple[str, int]]] = defaultdict(list)
    task_total_claims: dict[str, int] = {}

    for task in tasks:
        tid = task["task_id"]
        claims = task["truth"]["claims"]
        task_total_claims[tid] = len(claims)
        for ev in task["truth"]["evidence"]:
            doc_to_tasks[ev["doc_id"]].add(tid)
        for ci, cl in enumerate(claims):
            ev0 = cl["evidence"][0]
            cid = ev0["chunk_id"]
            chunk_to_task_claims[cid].append((tid, ci))
            for ev in cl["evidence"][1:]:
                if ev["chunk_id"] != cid:
                    chunk_to_task_claims[ev["chunk_id"]].append((tid, ci))

    obs_docs = set(doc_obs_tasks.keys())
    cited_docs = set(doc_to_tasks.keys())
    bundle_docs = {d for b in bundle_doc["bundles"] for d in b["doc_ids"]}
    codebook_notes = sorted(
        d for d, row in docs_v1.items()
        if row["doc_type"] == "note" and "码表说明" in row["chunks"][0]["text"]
    )
    active_docs = sorted(obs_docs | cited_docs | bundle_docs | set(codebook_notes))

    docs_by_key: dict[tuple[str, int], dict] = {}
    transitions: dict[tuple[str, int, int], dict[str, Any]] = {}
    all_rows: list[dict] = []

    for did in sorted(docs_v1):
        row_v1 = dict(docs_v1[did])
        row_v1["chunks"] = [dict(c) for c in docs_v1[did]["chunks"]]
        docs_by_key[(did, 1)] = row_v1
        all_rows.append(row_v1)

    for doc_idx, did in enumerate(active_docs):
        r = seeds.rng(STAGE, f"doc_chain:{did}")
        base_doc = docs_by_key[(did, 1)]
        cur_chunks = [dict(c) for c in base_doc["chunks"]]
        base_cids = [c["chunk_id"] for c in cur_chunks]
        existing_pnums = [int(c["chunk_id"].split("#p")[1]) for c in cur_chunks]
        next_pnum = max(existing_pnums) + 1
        added_stack: list[str] = []
        phase = doc_idx % 5

        # Online-observed chunks of this doc ranked purely by online retrieval frequency
        obs_c_counter = doc_obs_chunks_cnt.get(did)
        if obs_c_counter:
            obs_cids_ranked = [
                cid for cid, _ in sorted(obs_c_counter.items(), key=lambda x: (-x[1], x[0]))
                if cid in base_cids
            ]
        else:
            obs_cids_ranked = []

        # Stagger add_chunk / delete_chunk versions across docs strictly by online-visible doc_type:
        # field/note docs expose add/delete from v2 onward (ensuring all 3 ops appear in every stream),
        # while whitepaper/metric docs keep even versions (v2, v4, v6, ...) as 2-chunk modify_chunk edits.
        if base_doc["doc_type"] in ("field", "note"):
            op_schedule = ((2, 7), (7, 2), (4, 9), (9, 4), (6, 11))
            add_ver, del_ver = op_schedule[phase]
        else:
            op_schedule = ((5, 9), (9, 5), (7, 11), (11, 7), (5, 11))
            add_ver, del_ver = op_schedule[phase]

        for new_ver in range(2, MAX_DOC_VERSION + 1):
            old_ver = new_ver - 1
            old_chunks = [dict(c) for c in cur_chunks]
            new_chunks = [dict(c) for c in cur_chunks]

            if new_ver == add_ver and next_pnum <= 18:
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
            elif new_ver == del_ver and (added_stack or len(new_chunks) >= 2):
                op = "delete_chunk"
                if added_stack:
                    del_cid = added_stack.pop()
                else:
                    # Never delete the primary online-observed chunk or the last remaining chunk
                    protected = set(obs_cids_ranked[:1])
                    deletable = [c["chunk_id"] for c in new_chunks[1:] if c["chunk_id"] not in protected]
                    del_cid = deletable[-1] if deletable else new_chunks[-1]["chunk_id"]
                new_chunks = [c for c in new_chunks if c["chunk_id"] != del_cid]
            else:
                op = "modify_chunk"
                live_ids = [c["chunk_id"] for c in new_chunks]
                live_obs = [cid for cid in obs_cids_ranked if cid in live_ids]
                # Balanced 50%/50% 2-chunk major edit (even versions) vs 1-chunk local edit (odd versions)
                n_edit = 2 if (new_ver % 2 == 0 and len(live_ids) >= 2) else 1
                targets: list[str] = []
                if live_obs:
                    # Always mutate an online-observed chunk first so obs_chunk_overlap > 0!
                    if len(live_obs) == 1 or new_ver % 2 == 0:
                        first_cid = live_obs[0]
                    else:
                        first_cid = live_obs[(new_ver // 2 + doc_idx) % len(live_obs)]
                else:
                    # Non-observed doc (gap stratum or codebook note): rotate over live v1 chunks
                    v1_live = [cid for cid in base_cids if cid in live_ids] or live_ids
                    first_cid = v1_live[(new_ver + doc_idx) % len(v1_live)]
                targets.append(first_cid)

                if n_edit == 2:
                    # Pick a second distinct v1 chunk deterministically (preferring remaining base chunks)
                    others_v1 = [cid for cid in base_cids if cid in live_ids and cid != first_cid]
                    others = others_v1 if others_v1 else [cid for cid in live_ids if cid != first_cid]
                    if others:
                        second_cid = others[(new_ver // 2 + doc_idx) % len(others)]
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

            # Post-hoc offline causal closure (eval_only)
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

            obs_q_cnt = sum(chunk_obs_key_cnt[cid] for cid in changed_cids)
            obs_ch_tasks = set()
            for cid in changed_cids:
                obs_ch_tasks.update(chunk_obs_tasks.get(cid, ()))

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
                "obs_chunk_task_fanout": len(obs_ch_tasks),
                "obs_doc_task_fanout": len(doc_obs_tasks.get(did, set())),
            }
            cur_chunks = new_chunks

    all_rows.sort(key=lambda x: (x["doc_id"], x["version"]))
    io.write_jsonl(V11_DIR / "docs_v1_long.jsonl", all_rows)
    op_counts = Counter(t["change_op"] for t in transitions.values())
    obs_mod_hit = sum(
        1 for (d, ov, nv), t in transitions.items()
        if d in obs_docs and t["change_op"] == "modify_chunk" and t["obs_chunk_task_fanout"] > 0
    )
    obs_mod_tot = sum(
        1 for (d, ov, nv), t in transitions.items()
        if d in obs_docs and t["change_op"] == "modify_chunk"
    )
    print(
        f"  docs_v1_long.jsonl: {len(all_rows)} rows ({len(active_docs)} active docs x v1..v{MAX_DOC_VERSION}) | "
        f"ops={dict(op_counts)} | obs modify_chunk overlap={obs_mod_hit}/{obs_mod_tot} "
        f"({100.0 * obs_mod_hit / max(1, obs_mod_tot):.1f}%)"
    )
    return docs_by_key, transitions, doc_to_tasks, doc_obs_tasks, chunk_obs_tasks, {
        d: set(c.keys()) for d, c in doc_obs_chunks_cnt.items()
    }


# ---------------------------------------------------------------------------
# 4. 4 Independent 7-Day Streams + Online-Fanout-Driven 5-Regime Updates
# ---------------------------------------------------------------------------
def _hour_regime_tag(hour_idx: int) -> str:
    if hour_idx < 48:
        return "steady_uniform"
    if hour_idx < 72:
        return "cold_antihot"
    if hour_idx < 120:
        return "etl_prepeak_burst"
    return "hotspot_storm_mixed"


def _allocate_hourly_requests(r, total_n: int, burst_hours: set[int]) -> list[int]:
    weights: list[float] = []
    for h in range(SPAN_HOURS):
        w = DIURNAL_WEIGHTS_24H[h % 24]
        regime = _hour_regime_tag(h)
        if regime == "steady_uniform":
            w = 0.65 + 0.35 * w
        elif h in burst_hours:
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
    bundle_doc: dict[str, Any],
    transitions: dict[tuple[str, int, int], dict[str, Any]],
    doc_to_tasks: dict[str, set[str]],
    doc_obs_tasks: dict[str, set[str]],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], dict[str, Any], dict[str, Any]]:
    """Generate one 7-day stream (15,000 reqs) + 200 online-fanout-driven updates."""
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

    # Keep exact same per-seed cluster cohort split convention (independent per seed)
    cluster_ids = seeds.shuffle(sorted(clusters.keys()), V10_STAGE, f"clusters:{seed_tag}")
    hot_a_cls = cluster_ids[:9]
    hot_b_cls = cluster_ids[9:18]
    hot_c_cls = cluster_ids[18:27]
    cold_cls = cluster_ids[27:]  # 13 cold long-tail clusters

    hot_a_tasks = [tid for c in hot_a_cls for tid in clusters[c]]
    hot_b_tasks = [tid for c in hot_b_cls for tid in clusters[c]]
    hot_c_tasks = [tid for c in hot_c_cls for tid in clusters[c]]
    cold_tasks = [tid for c in cold_cls for tid in clusters[c]]

    hot_a_set = set(hot_a_tasks)
    hot_b_set = set(hot_b_tasks)
    hot_c_set = set(hot_c_tasks)
    hot_all_set = hot_a_set | hot_b_set | hot_c_set

    w_a = _zipf_weights(seeds.shuffle(hot_a_tasks, V10_STAGE, f"wa:{seed_tag}"), 0.85)
    w_b = _zipf_weights(seeds.shuffle(hot_b_tasks, V10_STAGE, f"wb:{seed_tag}"), 0.85)
    w_c = _zipf_weights(seeds.shuffle(hot_c_tasks, V10_STAGE, f"wc:{seed_tag}"), 0.85)
    w_cold = _zipf_weights(seeds.shuffle(cold_tasks, V10_STAGE, f"wcold:{seed_tag}"), 0.90)

    # Burst hours aligned to post-ETL daytime peaks (Days 3-4: 09-11 & 14-16)
    # and storm windows (Day 5: 09-11 & 14-16; Day 6: 09-11)
    burst_hours = {
        72 + 9, 72 + 10, 72 + 11, 72 + 14, 72 + 15, 72 + 16,
        96 + 9, 96 + 10, 96 + 11, 96 + 14, 96 + 15, 96 + 16,
        120 + 9, 120 + 10, 120 + 11, 120 + 14, 120 + 15, 120 + 16,
        144 + 9, 144 + 10, 144 + 11,
    }
    hourly_counts = _allocate_hourly_requests(r_req, REQUESTS_PER_STREAM, burst_hours)

    # Generate arrival timestamps with tight intra-hour burst clusters on burst hours
    arrivals: list[tuple[int, int, bool]] = []
    for h, cnt in enumerate(hourly_counts):
        base_s = h * 3600
        if h in burst_hours:
            # First hour of 09:00 / 14:00 peak clusters early (09:05-09:20 / 14:05-14:20)
            # right after pre-peak ETL updates (08:15-08:40 / 13:15-13:40)
            if (h % 24) in (9, 14):
                burst_center = r_req.randint(360, 1320)
            else:
                burst_center = r_req.randint(600, 2800)
            n_b = int(round(cnt * 0.62))
            for _ in range(n_b):
                offset = int(max(0, min(3599, r_req.gauss(burst_center, 240))))
                arrivals.append((base_s + offset, h, True))
            for _ in range(cnt - n_b):
                arrivals.append((base_s + r_req.randrange(3600), h, False))
        else:
            for _ in range(cnt):
                arrivals.append((base_s + r_req.randrange(3600), h, False))
    arrivals.sort(key=lambda x: x[0])
    arrivals[0] = (0, 0, arrivals[0][2])
    assert arrivals[-1][0] < SPAN_SEC

    # Precompute eval_only gold spans per task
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

        if day_idx <= 2:
            active_w = w_a if day_idx < 2 else (w_b if r_req.random() < 0.35 else w_a)
            hot_share = 0.62 if regime != "cold_antihot" else 0.72
        elif day_idx <= 4:
            active_w = w_b if day_idx == 3 else (w_c if r_req.random() < 0.30 else w_b)
            hot_share = 0.78 if is_burst else 0.66
        else:
            active_w = w_c
            hot_share = 0.80 if is_burst else 0.68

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

    # ------------------------------------------------------------------
    # Build 200 updates driven strictly by ONLINE `obs_fanout` & catalog roles
    # (ZERO `gold_doc_ids` selection bias on the 150 observed + 30 placebo updates;
    #  explicit 20-update Honest Gap Stratum with obs_fanout==0 & gold_fanout>0)
    # ------------------------------------------------------------------
    bundle_doc_kinds: dict[str, str] = {}
    for b in bundle_doc["bundles"]:
        for d in b["doc_ids"]:
            bundle_doc_kinds[d] = b["kind"]
    bundle_docs = set(bundle_doc_kinds.keys())

    doc_roles = {d: _doc_catalog_role(row, bundle_doc_kinds) for d, row in docs_v1.items()}

    # 1. Placebo codebook pool: note codebook docs (obs_fanout == 0, gold_fanout == 0)
    codebook_docs = sorted(
        d for d, role in doc_roles.items()
        if role == "codebook_note" and (d, 1, 2) in transitions
        and len(doc_obs_tasks.get(d, set())) == 0
        and len(doc_to_tasks.get(d, set())) == 0
    )

    # 2. Cold anti-hot pool: STRICTLY hot_cohort obs_fanout == 0, 1 <= total obs_fanout <= 3, non-bundle
    cold_only_obs_docs = sorted(
        d for d, ts in doc_obs_tasks.items()
        if (d, 1, 2) in transitions
        and d not in bundle_docs
        and len(ts & hot_all_set) == 0
        and 1 <= len(ts) <= 3
    )
    assert len(cold_only_obs_docs) >= 15, f"{name}: too few cold_only_obs_docs ({len(cold_only_obs_docs)})"

    # 3. Low/mid obs_fanout pools (1..15 obs tasks, non-bundle) per active cohort (strictly online!)
    def _low_mid_obs_pool(cohort_tasks: set[str]) -> list[str]:
        pool = sorted(
            d for d, ts in doc_obs_tasks.items()
            if (d, 1, 2) in transitions
            and d not in bundle_docs
            and 1 <= len(ts) <= 15
            and len(ts & cohort_tasks) >= 1
        )
        return pool

    low_mid_a = _low_mid_obs_pool(hot_a_set)
    low_mid_b = _low_mid_obs_pool(hot_b_set)
    low_mid_bc = _low_mid_obs_pool(hot_b_set | hot_c_set)
    low_mid_c = _low_mid_obs_pool(hot_c_set)

    # 4. High-fanout shared pools (strictly online obs_fanout + online catalog role, ZERO gold peeking!)
    def _high_fanout_pools(cohort_tasks: set[str]) -> tuple[list[str], list[str], list[str]]:
        # Domain KPI whitepapers (wp_182, wp_186, wp_190, wp_194): online-visible catalog role
        kpi_wp_pool = sorted(
            [
                d for d, ts in doc_obs_tasks.items()
                if (d, 1, 2) in transitions
                and doc_roles[d] == "domain_kpi_whitepaper"
                and len(ts) >= 15
                and len(ts & cohort_tasks) >= 3
            ],
            key=lambda d: (-len(doc_obs_tasks[d] & cohort_tasks), -len(doc_obs_tasks[d]), d),
        )
        # Dimension lineage whitepapers (wp_011, wp_008, wp_005, wp_017, wp_014, wp_002)
        dim_wp_pool = sorted(
            [
                d for d, ts in doc_obs_tasks.items()
                if (d, 1, 2) in transitions
                and doc_roles[d] == "dim_lineage_whitepaper"
                and len(ts) >= 6
                and len(ts & cohort_tasks) >= 2
                and d != "wp_002"
            ],
            key=lambda d: (-len(doc_obs_tasks[d] & cohort_tasks), -len(doc_obs_tasks[d]), d),
        )
        if not dim_wp_pool:
            dim_wp_pool = ["wp_002"]
        # High-fanout metric definitions (online-visible doc_type=="metric", obs_tasks >= 10)
        hi_metric_pool = sorted(
            [
                d for d, ts in doc_obs_tasks.items()
                if (d, 1, 2) in transitions
                and doc_roles[d] == "metric_def"
                and len(ts) >= 10
                and len(ts & cohort_tasks) >= 3
            ],
            key=lambda d: (-len(doc_obs_tasks[d] & cohort_tasks), -len(doc_obs_tasks[d]), d),
        )
        return kpi_wp_pool, dim_wp_pool, hi_metric_pool

    kpi_b, dim_b, met_b = _high_fanout_pools(hot_b_set)
    kpi_bc, dim_bc, met_bc = _high_fanout_pools(hot_b_set | hot_c_set)
    kpi_c, dim_c, met_c = _high_fanout_pools(hot_c_set)

    # 5. Honest Gap Stratum pools (strictly obs_fanout == 0 & gold_fanout > 0, non-bundle, non-note)
    def _gap_pool(cohort_tasks: set[str]) -> list[str]:
        return sorted(
            d for d, gts in doc_to_tasks.items()
            if (d, 1, 2) in transitions
            and len(doc_obs_tasks.get(d, set())) == 0
            and len(gts) > 0
            and d not in bundle_docs
            and docs_v1[d]["doc_type"] != "note"
            and len(gts & cohort_tasks) >= 1
        )

    gap_a = _gap_pool(hot_a_set)
    gap_b = _gap_pool(hot_b_set)
    gap_bc = _gap_pool(hot_b_set | hot_c_set)
    gap_c = _gap_pool(hot_c_set)

    # Track monotonic per-doc version cursor within this stream
    doc_ver_cursor: dict[str, int] = defaultdict(lambda: 1)

    def _pick_next_transition(
        pool: list[str],
        *,
        prefer_op: str | None = None,
        prefer_n_chunks: int | None = None,
        prefer_obs_chunk_hit: bool = False,
        prefer_high_cohort: set[str] | None = None,
        exclude_docs: set[str] | None = None,
        prefer_role: str | None = None,
    ) -> dict[str, Any]:
        """Select next transition strictly using online-visible features (ZERO gold peeking!)."""
        excl = exclude_docs or set()
        eligible = [d for d in pool if doc_ver_cursor[d] < MAX_DOC_VERSION and d not in excl]
        if not eligible:
            eligible = [d for d in pool if doc_ver_cursor[d] < MAX_DOC_VERSION]
        assert eligible, f"Exhausted doc versions in pool (size={len(pool)})"

        scored: list[tuple[float, float, str]] = []
        for d in eligible:
            ov = doc_ver_cursor[d]
            tr = transitions[(d, ov, ov + 1)]
            score = 0.0
            if prefer_op and tr["change_op"] == prefer_op:
                score += 12.0 if prefer_op in ("add_chunk", "delete_chunk") else 5.0
            if prefer_obs_chunk_hit and tr["obs_chunk_task_fanout"] > 0:
                score += 10.0
            if prefer_n_chunks is not None:
                n_ch = len(tr["changed_chunk_ids"])
                if prefer_n_chunks == 2 and (n_ch >= 2 or doc_roles[d] == "domain_kpi_whitepaper"):
                    score += 7.0
                elif prefer_n_chunks == 1 and n_ch == 1 and doc_roles[d] != "domain_kpi_whitepaper":
                    score += 7.0
            if prefer_role and doc_roles[d] == prefer_role:
                score += 4.0
            if prefer_high_cohort is not None:
                coh_cnt = len(doc_obs_tasks.get(d, set()) & prefer_high_cohort)
                # Reward strong active-cohort fanout while capping extreme single-doc dominance
                score += min(30.0, float(coh_cnt)) * 0.25
            # Spread across docs cleanly so versions don't pile up on 1 doc
            tie = -ov * 0.65 + r_upd.random() * 0.8
            scored.append((score, tie, d))
        scored.sort(key=lambda x: (-x[0], -x[1]))
        chosen_doc = scored[0][2]
        ov = doc_ver_cursor[chosen_doc]
        doc_ver_cursor[chosen_doc] = ov + 1
        return transitions[(chosen_doc, ov, ov + 1)]

    # Pre-plan all 200 update slots:
    # Tuple fields: (eff_sec, delay_s, regime_tag, slot_kind, window_id, pool, kwargs)
    planned_slots: list[dict[str, Any]] = []

    # 1. `placebo_codebook` (30 updates spread across all 7 days)
    for k in range(30):
        eff = int((k + 0.5) * (SPAN_SEC - 9000) / 30) + r_upd.randint(-1200, 1200)
        eff = max(600, min(SPAN_SEC - 7500, eff))
        delay = r_upd.randint(120, 7200)
        planned_slots.append({
            "eff_sec": eff,
            "delay_s": delay,
            "regime_tag": "placebo_codebook",
            "is_gap": False,
            "is_high_burst": False,
            "window_id": f"placebo_{k}",
            "pool": codebook_docs,
            "pick_kw": {},
        })

    # 2. `steady_uniform` (36 updates across Days 0-1, hours 0..47: 30 low/mid obs + 6 gap)
    gap_steady_idxs = {4, 10, 16, 22, 28, 34}
    for k in range(36):
        eff = int((k + 0.4) * (47 * 3600) / 36) + r_upd.randint(0, 1200)
        eff = max(300, min(47 * 3600 + 1800, eff))
        delay = r_upd.randint(120, 5400)
        if k in gap_steady_idxs:
            planned_slots.append({
                "eff_sec": eff,
                "delay_s": delay,
                "regime_tag": "steady_uniform",
                "is_gap": True,
                "is_high_burst": False,
                "window_id": "steady_gap",
                "pool": gap_a,
                "pick_kw": {"prefer_op": "modify_chunk"},
            })
        else:
            p_op = "add_chunk" if k % 9 == 0 else ("delete_chunk" if k % 11 == 0 else "modify_chunk")
            planned_slots.append({
                "eff_sec": eff,
                "delay_s": delay,
                "regime_tag": "steady_uniform",
                "is_gap": False,
                "is_high_burst": False,
                "window_id": "steady_obs",
                "pool": low_mid_a,
                "pick_kw": {"prefer_op": p_op, "prefer_obs_chunk_hit": (p_op == "modify_chunk")},
            })

    # 3. `cold_antihot` (30 updates across Day 2, hours 48..71: strictly cold-only obs docs)
    for k in range(30):
        eff = 48 * 3600 + int((k + 0.3) * (22 * 3600) / 30) + r_upd.randint(0, 900)
        delay = r_upd.randint(120, 4800)
        p_op = "add_chunk" if k % 7 == 0 else ("delete_chunk" if k % 9 == 0 else "modify_chunk")
        planned_slots.append({
            "eff_sec": eff,
            "delay_s": delay,
            "regime_tag": "cold_antihot",
            "is_gap": False,
            "is_high_burst": False,
            "window_id": "cold_day2",
            "pool": cold_only_obs_docs,
            "pick_kw": {"prefer_op": p_op, "prefer_obs_chunk_hit": (p_op == "modify_chunk")},
        })

    # 4. `etl_prepeak_burst` (56 updates = 4 pre-peak windows x 14 updates on Days 3-4)
    #    Each window is 08:15-08:40 or 13:15-13:40 with short delay 120-600s -> notifies 08:17-08:50 / 13:17-13:50
    etl_windows = (
        ("etl_d3_am", 72 * 3600 + 8 * 3600 + 900, hot_b_set, kpi_b, dim_b, met_b, low_mid_b, gap_b),
        ("etl_d3_pm", 72 * 3600 + 13 * 3600 + 900, hot_b_set, kpi_b, dim_b, met_b, low_mid_b, gap_b),
        ("etl_d4_am", 96 * 3600 + 8 * 3600 + 900, hot_b_set | hot_c_set, kpi_bc, dim_bc, met_bc, low_mid_bc, gap_bc),
        ("etl_d4_pm", 96 * 3600 + 13 * 3600 + 900, hot_b_set | hot_c_set, kpi_bc, dim_bc, met_bc, low_mid_bc, gap_bc),
    )
    for wid, start_sec, coh_set, kp_pool, dm_pool, mt_pool, lm_pool, g_pool in etl_windows:
        # 4 high-fanout shared KPI/whitepaper/metric updates per window (16 total):
        #   j=0: domain KPI whitepaper (major/high-fanout)
        #   j=1: dimension lineage whitepaper (local 1-chunk)
        #   j=2: high-fanout metric revision (2-chunk major)
        #   j=3: high-fanout metric revision (1-chunk local)
        hi_specs = (
            (kp_pool, 2),
            (dm_pool, 1),
            (mt_pool, 2),
            (mt_pool, 1),
        )
        for j, (h_pool, pref_nch) in enumerate(hi_specs):
            eff = start_sec + int((j + 0.2) * 1500 / 4) + r_upd.randint(0, 180)
            delay = r_upd.randint(120, 600)
            planned_slots.append({
                "eff_sec": eff,
                "delay_s": delay,
                "regime_tag": "etl_prepeak_burst",
                "is_gap": False,
                "is_high_burst": True,
                "window_id": wid,
                "pool": h_pool,
                "pick_kw": {
                    "prefer_op": "modify_chunk",
                    "prefer_obs_chunk_hit": True,
                    "prefer_n_chunks": pref_nch,
                    "prefer_high_cohort": coh_set,
                },
            })
        # 8 low/mid-fanout observed updates per window (32 total)
        for j in range(8):
            eff = start_sec + r_upd.randint(0, 1500)
            delay = r_upd.randint(120, 600)
            p_op = "add_chunk" if j == 6 else ("delete_chunk" if j == 7 else "modify_chunk")
            planned_slots.append({
                "eff_sec": eff,
                "delay_s": delay,
                "regime_tag": "etl_prepeak_burst",
                "is_gap": False,
                "is_high_burst": False,
                "window_id": wid,
                "pool": lm_pool,
                "pick_kw": {"prefer_op": p_op, "prefer_obs_chunk_hit": (p_op == "modify_chunk")},
            })
        # 2 honest gap-stratum updates per window (8 total)
        for j in range(2):
            eff = start_sec + r_upd.randint(0, 1500)
            delay = r_upd.randint(120, 600)
            planned_slots.append({
                "eff_sec": eff,
                "delay_s": delay,
                "regime_tag": "etl_prepeak_burst",
                "is_gap": True,
                "is_high_burst": False,
                "window_id": wid,
                "pool": g_pool,
                "pick_kw": {"prefer_op": "modify_chunk"},
            })

    # 5. `hotspot_storm_mixed` (48 updates = 3 storm windows x 16 updates on Days 5-6)
    #    Storm 1: Day 5 09:00-11:00, Storm 2: Day 5 14:00-16:00, Storm 3: Day 6 09:00-11:00
    storm_windows = (
        ("storm_d5_am", 120 * 3600 + 9 * 3600),
        ("storm_d5_pm", 120 * 3600 + 14 * 3600),
        ("storm_d6_am", 144 * 3600 + 9 * 3600),
    )
    for wid, start_sec in storm_windows:
        # 4 high-fanout shared updates per storm (12 total):
        #   j=0: domain KPI whitepaper (high-rho major)
        #   j=1: dimension lineage whitepaper (low-rho local)
        #   j=2: domain KPI whitepaper or 2-chunk high-fanout metric (major)
        #   j=3: 1-chunk high-fanout metric (local)
        storm_hi_specs = (
            (kpi_c, 2),
            (dim_c, 1),
            (kpi_c + met_c[:6], 2),
            (met_c, 1),
        )
        for j, (h_pool, pref_nch) in enumerate(storm_hi_specs):
            eff = start_sec + int((j + 0.15) * 5400 / 4) + r_upd.randint(0, 480)
            delay = r_upd.randint(120, 900)
            planned_slots.append({
                "eff_sec": eff,
                "delay_s": delay,
                "regime_tag": "hotspot_storm_mixed",
                "is_gap": False,
                "is_high_burst": True,
                "window_id": wid,
                "pool": h_pool,
                "pick_kw": {
                    "prefer_op": "modify_chunk",
                    "prefer_obs_chunk_hit": True,
                    "prefer_n_chunks": pref_nch,
                    "prefer_high_cohort": hot_c_set,
                },
            })
        # 10 low/mid-fanout observed updates per storm (30 total), balanced 1-chunk vs 2-chunk
        for j in range(10):
            eff = start_sec + r_upd.randint(0, 5400)
            delay = r_upd.randint(120, 900)
            p_op = "add_chunk" if j == 8 else ("delete_chunk" if j == 9 else "modify_chunk")
            planned_slots.append({
                "eff_sec": eff,
                "delay_s": delay,
                "regime_tag": "hotspot_storm_mixed",
                "is_gap": False,
                "is_high_burst": False,
                "window_id": wid,
                "pool": low_mid_c,
                "pick_kw": {
                    "prefer_op": p_op,
                    "prefer_obs_chunk_hit": (p_op == "modify_chunk"),
                    "prefer_n_chunks": 2 if (j % 2 == 0) else 1,
                },
            })
        # 2 honest gap-stratum updates per storm (6 total)
        for j in range(2):
            eff = start_sec + r_upd.randint(0, 5400)
            delay = r_upd.randint(120, 900)
            planned_slots.append({
                "eff_sec": eff,
                "delay_s": delay,
                "regime_tag": "hotspot_storm_mixed",
                "is_gap": True,
                "is_high_burst": False,
                "window_id": wid,
                "pool": gap_c,
                "pick_kw": {"prefer_op": "modify_chunk"},
            })

    assert len(planned_slots) == UPDATES_PER_STREAM == 200

    # Sort chronologically by notification time BEFORE assigning monotonic doc versions
    planned_slots.sort(key=lambda x: (x["eff_sec"] + x["delay_s"], x["eff_sec"]))

    last_doc_eff: dict[str, int] = {}
    last_doc_ts: dict[str, int] = {}
    used_in_window: dict[str, set[str]] = defaultdict(set)
    upd_rows: list[dict[str, Any]] = []

    for u_seq, slot in enumerate(planned_slots, start=1):
        wid = slot["window_id"]
        pick_kw = dict(slot["pick_kw"])
        # Ensure distinct high-fanout docs within the same burst window
        if slot["is_high_burst"]:
            pick_kw["exclude_docs"] = used_in_window[wid]

        tr = _pick_next_transition(slot["pool"], **pick_kw)
        did = tr["doc_id"]
        used_in_window[wid].add(did)

        eff_sec = int(slot["eff_sec"])
        delay_s = int(slot["delay_s"])
        if did in last_doc_eff and eff_sec <= last_doc_eff[did]:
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

        regime_tag = slot["regime_tag"]
        is_placebo = regime_tag == "placebo_codebook"
        is_gap = bool(slot["is_gap"])
        is_high_burst = bool(slot["is_high_burst"])

        obs_doc_tasks_for_d = doc_obs_tasks.get(did, set())
        obs_hot_cnt = len(obs_doc_tasks_for_d & hot_all_set)
        gold_doc_cnt = len(tr["affected_doc_tasks"])

        if is_placebo:
            assert len(obs_doc_tasks_for_d) == 0 and gold_doc_cnt == 0
            assert tr["affected_observed_query_count"] == 0
        if regime_tag == "cold_antihot":
            assert obs_hot_cnt == 0 and len(obs_doc_tasks_for_d) <= 3 and did not in bundle_docs
        if is_gap:
            assert len(obs_doc_tasks_for_d) == 0 and gold_doc_cnt > 0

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
                "is_gap_stratum": is_gap,
                "is_high_fanout_burst": is_high_burst,
                "burst_window_id": wid,
                "answer_impact": ans_impact,
                "affected_doc_tasks": list(tr["affected_doc_tasks"]),
                "affected_claim_tasks": list(tr["affected_claim_tasks"]),
                "task_rho": dict(tr["task_rho"]),
                "max_rho": tr["max_rho"],
                "mean_rho": tr["mean_rho"],
                "affected_task_count": len(tr["affected_claim_tasks"]),
                "affected_observed_query_count": tr["affected_observed_query_count"],
                "obs_doc_task_fanout": len(obs_doc_tasks_for_d),
                "obs_chunk_task_fanout": tr["obs_chunk_task_fanout"],
                "obs_hot_cohort_task_fanout": obs_hot_cnt,
                "gold_doc_task_fanout": gold_doc_cnt,
            },
        })

    upd_rows.sort(key=lambda u: (u["timestamp"], u["old_ver"], u["doc_id"]))
    for idx_u, u in enumerate(upd_rows, start=1):
        u["event_id"] = ids.upd_id(idx_u)

    stream_path = V11_DIR / "streams" / f"{name}.jsonl"
    upd_path = V11_DIR / "updates" / f"{name}_updates.jsonl"
    io.write_jsonl(stream_path, req_rows)
    io.write_jsonl(upd_path, upd_rows)

    # Offline-only fanout audit per regime
    audit = _compute_stream_fanout_audit(upd_rows)

    regime_u_cnt = Counter(u["eval_only"]["regime_tag"] for u in upd_rows)
    op_u_cnt = Counter(u["change_op"] for u in upd_rows)
    snap_r_cnt = Counter(r["snapshot"]["index"] for r in req_rows)
    style_split_cnt = Counter(r["eval_only"]["style_split"] for r in req_rows)
    summary = {
        "name": name,
        "split": spec["split"],
        "requests": len(req_rows),
        "updates": len(upd_rows),
        "style_splits": dict(style_split_cnt),
        "snapshots_queried": dict(sorted(snap_r_cnt.items())),
        "update_regimes": dict(sorted(regime_u_cnt.items())),
        "update_ops": dict(sorted(op_u_cnt.items())),
        "high_rho_updates": sum(1 for u in upd_rows if u["eval_only"]["max_rho"] >= 0.5),
        "low_rho_updates": sum(1 for u in upd_rows if 0.0 < u["eval_only"]["max_rho"] < 0.5),
        "gap_stratum_updates": sum(1 for u in upd_rows if u["eval_only"]["is_gap_stratum"]),
        "high_fanout_burst_updates": sum(1 for u in upd_rows if u["eval_only"]["is_high_fanout_burst"]),
        "hard_negative_siblings": sum(1 for r in req_rows if r["eval_only"]["is_hard_negative_sibling"]),
    }
    return req_rows, upd_rows, summary, audit


def _compute_stream_fanout_audit(upd_rows: list[dict[str, Any]]) -> dict[str, Any]:
    by_reg: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for u in upd_rows:
        by_reg[u["eval_only"]["regime_tag"]].append(u)

    def _stats(rows: list[dict[str, Any]]) -> dict[str, Any]:
        n = len(rows)
        obs_f = [int(u["eval_only"]["obs_doc_task_fanout"]) for u in rows]
        obs_cf = [int(u["eval_only"]["obs_chunk_task_fanout"]) for u in rows]
        hot_f = [int(u["eval_only"]["obs_hot_cohort_task_fanout"]) for u in rows]
        gold_f = [int(u["eval_only"]["gold_doc_task_fanout"]) for u in rows]
        both = sum(1 for o, g in zip(obs_f, gold_f) if o > 0 and g > 0)
        obs_pos = sum(1 for o in obs_f if o > 0)
        gold_pos = sum(1 for g in gold_f if g > 0)
        hi_rho = sum(1 for u in rows if float(u["eval_only"]["max_rho"]) >= 0.5)
        lo_rho = sum(1 for u in rows if 0.0 < float(u["eval_only"]["max_rho"]) < 0.5)
        return {
            "count": n,
            "high_fanout_burst_count": sum(1 for u in rows if u["eval_only"]["is_high_fanout_burst"]),
            "gap_stratum_count": sum(1 for u in rows if u["eval_only"]["is_gap_stratum"]),
            "obs_fanout_mean": round(sum(obs_f) / max(1, n), 3),
            "obs_fanout_max": max(obs_f) if obs_f else 0,
            "obs_chunk_fanout_mean": round(sum(obs_cf) / max(1, n), 3),
            "obs_hot_cohort_fanout_max": max(hot_f) if hot_f else 0,
            "gold_fanout_mean": round(sum(gold_f) / max(1, n), 3),
            "gold_fanout_max": max(gold_f) if gold_f else 0,
            "obs_pos_count": obs_pos,
            "gold_pos_count": gold_pos,
            "obs_gold_overlap_count": both,
            "high_rho_count": hi_rho,
            "low_rho_count": lo_rho,
        }

    out = {"overall": _stats(upd_rows), "by_regime": {}}
    for reg in sorted(by_reg):
        out["by_regime"][reg] = _stats(by_reg[reg])
    return out


# ---------------------------------------------------------------------------
# 5. Timing Permutation Placebo (`v1_timing_placebo`)
# ---------------------------------------------------------------------------
def build_timing_permutation_placebo(
    test1_upds: list[dict[str, Any]],
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Copy `v1_test_1.jsonl` requests verbatim and shift burst updates to off-peak hours (22:00-05:00).

    Preserves:
      - EXACT same multiset of 200 (doc_id, old_ver, new_ver, changed_chunk_ids, change_op, change_type)
      - Monotonic per-doc version ordering in BOTH `effective_at` and `timestamp`
      - `120 <= timestamp - effective_at <= 7200` (`effective_at < timestamp`)
    """
    print("[5/6] Building timing permutation placebo (`v1_timing_placebo`)...")
    src_req = V11_DIR / "streams" / "v1_test_1.jsonl"
    dst_req = V11_DIR / "streams" / "v1_timing_placebo.jsonl"
    shutil.copyfile(src_req, dst_req)

    r_perm = seeds.rng(STAGE, "timing_placebo:v1_test_1")

    # Map each burst window into an off-peak quiet band (00:15-04:30 or 22:00-23:45)
    # preserving strict chronological order across days & AM->PM windows so per-doc
    # monotonic version order is guaranteed!
    offpeak_window_map: dict[str, tuple[int, int]] = {
        "etl_d3_am": (72 * 3600 + 900, 72 * 3600 + 4 * 3600 + 1800),       # Day 3 00:15-04:30
        "etl_d3_pm": (72 * 3600 + 22 * 3600, 72 * 3600 + 23 * 3600 + 2400), # Day 3 22:00-23:40
        "etl_d4_am": (96 * 3600 + 900, 96 * 3600 + 4 * 3600 + 1800),       # Day 4 00:15-04:30
        "etl_d4_pm": (96 * 3600 + 22 * 3600, 96 * 3600 + 23 * 3600 + 2400), # Day 4 22:00-23:40
        "storm_d5_am": (120 * 3600 + 900, 120 * 3600 + 4 * 3600 + 1800),   # Day 5 00:15-04:30
        "storm_d5_pm": (120 * 3600 + 22 * 3600, 120 * 3600 + 23 * 3600 + 2400), # Day 5 22:00-23:40
        "storm_d6_am": (144 * 3600 + 900, 144 * 3600 + 4 * 3600 + 1800),   # Day 6 00:15-04:30
    }

    # Assign deterministic off-peak (eff_sec, delay_s) for burst regimes while keeping non-burst verbatim
    cloned: list[tuple[int, int, dict[str, Any]]] = []
    for u in test1_upds:
        u_copy = json.loads(json.dumps(u))
        ev = u_copy["eval_only"]
        reg = ev["regime_tag"]
        if reg in ("etl_prepeak_burst", "hotspot_storm_mixed"):
            wid = ev["burst_window_id"]
            lo_s, hi_s = offpeak_window_map[wid]
            new_eff = r_perm.randint(lo_s, hi_s)
            new_delay = int(ev["notification_delay_s"])
            # Keep notification strictly inside off-peak hours (<= 04:55 or <= 23:55)
            new_delay = max(120, min(900, new_delay))
            if new_eff + new_delay >= SPAN_SEC:
                new_eff = SPAN_SEC - 1 - new_delay
            cloned.append((new_eff, new_delay, u_copy))
        else:
            old_eff = parse_sec(ev["effective_at"])
            old_delay = int(ev["notification_delay_s"])
            cloned.append((old_eff, old_delay, u_copy))

    # Enforce strict per-doc version monotonicity in BOTH effective_at and timestamp
    by_doc: dict[str, list[int]] = defaultdict(list)
    for idx_c, (_, _, u_copy) in enumerate(cloned):
        by_doc[u_copy["doc_id"]].append(idx_c)

    for did, idxs in by_doc.items():
        if len(idxs) <= 1:
            continue
        idxs.sort(key=lambda i: int(cloned[i][2]["old_ver"]))
        prev_eff = -1
        prev_ts = -1
        for i in idxs:
            eff_s, d_s, u_c = cloned[i]
            if eff_s <= prev_eff:
                eff_s = prev_eff + 60
            ts_s = eff_s + d_s
            if ts_s <= prev_ts:
                ts_s = prev_ts + 60
            ts_s = min(ts_s, SPAN_SEC - 1)
            d_s = max(120, min(7200, ts_s - eff_s))
            eff_s = ts_s - d_s
            cloned[i] = (eff_s, d_s, u_c)
            prev_eff = eff_s
            prev_ts = ts_s

    placebo_upds: list[dict[str, Any]] = []
    for eff_s, d_s, u_c in cloned:
        ts_s = eff_s + d_s
        u_c["timestamp"] = iso_ts(ts_s)
        ev = u_c["eval_only"]
        ev["effective_at"] = iso_ts(eff_s)
        ev["notification_delay_s"] = d_s
        ev["hour_idx"] = ts_s // 3600
        ev["day_idx"] = ts_s // 86400
        ev["timing_permuted_offpeak"] = ev["regime_tag"] in ("etl_prepeak_burst", "hotspot_storm_mixed")
        placebo_upds.append(u_c)

    placebo_upds.sort(key=lambda u: (u["timestamp"], u["old_ver"], u["doc_id"]))
    for idx_u, u in enumerate(placebo_upds, start=1):
        u["event_id"] = ids.upd_id(idx_u)

    # Verify all shifted burst updates landed strictly in off-peak hours (22:00-04:59)
    offpeak_hours = {22, 23, 0, 1, 2, 3, 4}
    for u in placebo_upds:
        ev = u["eval_only"]
        if ev["regime_tag"] in ("etl_prepeak_burst", "hotspot_storm_mixed"):
            hod = int(ev["hour_idx"]) % 24
            assert hod in offpeak_hours, f"Timing placebo burst update not off-peak: hod={hod}, {u['event_id']}"

    io.write_jsonl(V11_DIR / "updates" / "v1_timing_placebo_updates.jsonl", placebo_upds)
    audit = _compute_stream_fanout_audit(placebo_upds)
    summary = {
        "name": "v1_timing_placebo",
        "split": "placebo_timing_permutation",
        "source_stream": "v1_test_1",
        "requests": REQUESTS_PER_STREAM,
        "updates": len(placebo_upds),
        "shifted_burst_updates": sum(1 for u in placebo_upds if u["eval_only"]["timing_permuted_offpeak"]),
        "shifted_hours_of_day": sorted({
            int(u["eval_only"]["hour_idx"]) % 24
            for u in placebo_upds if u["eval_only"]["timing_permuted_offpeak"]
        }),
    }
    print(
        f"  v1_timing_placebo: {summary['requests']} reqs (exact copy of v1_test_1), "
        f"{summary['updates']} upds ({summary['shifted_burst_updates']} burst updates shifted to off-peak hours {summary['shifted_hours_of_day']})"
    )
    return summary, audit


# ---------------------------------------------------------------------------
# 6. SCHEMA_CONTRACT.json, REGIME_SPEC.json, update_fanout_audit.json, MANIFEST.json
# ---------------------------------------------------------------------------
def write_schema_contract() -> None:
    contract = {
        "schema_version": 2,
        "dataset_id": "v1_long_v11",
        "base_frozen_core_version": "0.3.0 / 0.9.0",
        "horizon_days": SPAN_DAYS,
        "horizon_hours": SPAN_HOURS,
        "requests_per_stream": REQUESTS_PER_STREAM,
        "updates_per_stream": UPDATES_PER_STREAM,
        "streams": [
            "v1_val",
            "v1_test_1",
            "v1_test_2",
            "v1_test_3",
            "v1_timing_placebo",
        ],
        "snapshots": [sid for sid, _ in SNAPSHOT_SCHEDULE],
        "snapshot_schedule_hours": {sid: eff // 3600 for sid, eff in SNAPSHOT_SCHEDULE},
        "pool_working_set_ref": POOL_WORKING_SET_REF_V11,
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
                    "is_gap_stratum",
                    "is_high_fanout_burst",
                    "burst_window_id",
                    "answer_impact",
                    "affected_doc_tasks",
                    "affected_claim_tasks",
                    "task_rho",
                    "max_rho",
                    "mean_rho",
                    "affected_task_count",
                    "affected_observed_query_count",
                    "obs_doc_task_fanout",
                    "obs_chunk_task_fanout",
                    "obs_hot_cohort_task_fanout",
                    "gold_doc_task_fanout",
                ],
            },
        },
    }
    io.write_json(V11_DIR / "SCHEMA_CONTRACT.json", contract)


def write_regime_spec() -> dict[str, Any]:
    spec_body = {
        "schema_version": 1,
        "dataset_id": "v1_long_v11",
        "zero_gold_selection_bias_for_observed_updates": True,
        "snapshot_schedule_hours": {sid: eff // 3600 for sid, eff in SNAPSHOT_SCHEDULE},
        "pool_working_set_ref": POOL_WORKING_SET_REF_V11,
        "updates_per_stream": UPDATES_PER_STREAM,
        "honest_gap_stratum": {
            "count_per_stream": 20,
            "non_placebo_share": round(20 / 170, 4),
            "criteria": "obs_doc_task_fanout == 0 AND gold_doc_task_fanout > 0 AND non-bundle AND non-note",
            "distribution": {"steady_uniform": 6, "etl_prepeak_burst": 8, "hotspot_storm_mixed": 6},
        },
        "regimes": {
            "placebo_codebook": {
                "count": 30,
                "days": "0-6 (interleaved)",
                "obs_fanout_rule": "== 0",
                "gold_fanout_rule": "== 0",
                "negative_control": True,
            },
            "steady_uniform": {
                "count": 36,
                "days": "0-1 (hours 0..47)",
                "observed_count": 30,
                "gap_stratum_count": 6,
                "obs_fanout_rule": "1..15 (non-bundle, no high-fanout waves)",
            },
            "cold_antihot": {
                "count": 30,
                "days": "2 (hours 48..71)",
                "obs_hot_cohort_fanout_rule": "== 0 (strictly excluded hot_a/hot_b/hot_c)",
                "obs_total_fanout_rule": "1..3 (cold tail only, non-bundle)",
            },
            "etl_prepeak_burst": {
                "count": 56,
                "days": "3-4",
                "windows": ["Day3 08:15-08:40", "Day3 13:15-13:40", "Day4 08:15-08:40", "Day4 13:15-13:40"],
                "notification_delay_s": [120, 600],
                "high_fanout_burst_count": 16,
                "low_mid_obs_count": 32,
                "gap_stratum_count": 8,
            },
            "hotspot_storm_mixed": {
                "count": 48,
                "days": "5-6",
                "windows": ["Day5 09:00-11:00", "Day5 14:00-16:00", "Day6 09:00-11:00"],
                "notification_delay_s": [120, 900],
                "high_fanout_burst_count": 12,
                "low_mid_obs_count": 30,
                "gap_stratum_count": 6,
                "rho_balance": "50% major/multi-chunk + 50% local/single-chunk",
            },
        },
        "timing_permutation_placebo": {
            "stream_name": "v1_timing_placebo",
            "source_stream": "v1_test_1",
            "requests": "verbatim copy of v1_test_1.jsonl",
            "updates": "exact same 200 (doc_id, old_ver, new_ver, changed_chunk_ids) multiset; burst regimes shifted to off-peak hours 22:00-04:59",
        },
    }
    spec_sha = io.sha256_text(json.dumps(spec_body, ensure_ascii=False, sort_keys=True, separators=(",", ":")))
    spec_doc = dict(spec_body, spec_sha256=spec_sha)
    io.write_json(V11_DIR / "REGIME_SPEC.json", spec_doc)
    return spec_doc


def write_manifest(summary: dict[str, Any]) -> dict[str, Any]:
    files: dict[str, dict[str, Any]] = {}
    for path in sorted(V11_DIR.rglob("*")):
        if not path.is_file():
            continue
        rel = path.relative_to(V11_DIR).as_posix()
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
        "schema_version": 2,
        "dataset_id": "v1_long_v11",
        "file_count": len(files),
        "summary": summary,
        "files": files,
    }
    io.write_json(V11_DIR / "MANIFEST.json", manifest)
    return manifest


def main() -> int:
    t0 = time.perf_counter()
    V11_DIR.mkdir(parents=True, exist_ok=True)
    tasks, docs_v1, task_meta, tables = load_core_inputs()

    para_rows, text_by_task_style, bundle_doc, retrieval_index = copy_verified_static_assets()
    truth_payload = build_snapshots_and_truth(tasks, tables)
    _, transitions, doc_to_tasks, doc_obs_tasks, _, _ = build_docs_version_chain_v11(
        docs_v1, tasks, para_rows, bundle_doc, retrieval_index
    )

    print("[4/6] Generating 4 independent 7-day streams + online-fanout-driven 200-update streams...")
    stream_summaries: dict[str, dict[str, Any]] = {}
    fanout_audits: dict[str, dict[str, Any]] = {}
    test1_upds: list[dict[str, Any]] = []

    for spec in STREAM_SPECS:
        _, upds, st, aud = build_one_stream_and_updates(
            spec,
            tasks,
            task_meta,
            text_by_task_style,
            retrieval_index,
            truth_payload,
            docs_v1,
            bundle_doc,
            transitions,
            doc_to_tasks,
            doc_obs_tasks,
        )
        stream_summaries[spec["name"]] = st
        fanout_audits[spec["name"]] = aud
        if spec["name"] == "v1_test_1":
            test1_upds = upds
        print(
            f"  {st['name']} ({st['split']}): {st['requests']} reqs, {st['updates']} upds | "
            f"regimes={st['update_regimes']} | gap={st['gap_stratum_updates']} | "
            f"hi_burst={st['high_fanout_burst_updates']} | rho(hi/lo)={st['high_rho_updates']}/{st['low_rho_updates']}"
        )

    tp_summary, tp_audit = build_timing_permutation_placebo(test1_upds)
    stream_summaries["v1_timing_placebo"] = tp_summary
    fanout_audits["v1_timing_placebo"] = tp_audit

    print("[6/6] Writing SCHEMA_CONTRACT.json, REGIME_SPEC.json, update_fanout_audit.json & MANIFEST.json...")
    write_schema_contract()
    regime_spec = write_regime_spec()
    io.write_json(
        V11_DIR / "update_fanout_audit.json",
        {
            "schema_version": 1,
            "dataset_id": "v1_long_v11",
            "offline_only": True,
            "streams": fanout_audits,
        },
    )

    emb_meta = io.read_json(V11_DIR / "query_embeddings_v1.meta.json")
    summary = {
        "paraphrases_total": len(para_rows),
        "embeddings_shape": [2400, 512],
        "embeddings_npz_sha256": emb_meta["npz_sha256"],
        "rag_overlap_same_domain": bundle_doc["overlap_stats"]["same_domain_mean_jaccard"],
        "pool_working_set_ref": POOL_WORKING_SET_REF_V11,
        "regime_spec_sha256": regime_spec["spec_sha256"],
        "snapshots_summary": truth_payload["summary"],
        "streams": stream_summaries,
    }
    manifest = write_manifest(summary)
    elapsed = time.perf_counter() - t0
    print(f"[DONE] v1_long_v11 build complete in {elapsed:.1f}s ({manifest['file_count']} files tracked in MANIFEST.json)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
