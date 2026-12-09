#!/usr/bin/env python
"""Deterministic append-only generator for `dataset/v1_long_v12/` (48h / 1x real-time protocol).

Key upgrades over `v1_long_v11` (leaving `v0.3.0`, `v1_long`, and `v1_long_v11` 100% untouched):
  1. Reuses verified static assets from `dataset/v1_long_v11/` (2,400 slot-verified
     paraphrases, real `BAAI/bge-small-zh-v1.5` ONNX (2400, 512) embeddings,
     `shared_rag_bundles.json`, `observed_retrieval_index.json`, and `s0.sqlite`, `s1.sqlite`).
  2. Real-time 48-hour horizon (`SPAN_HOURS = 48`, `SPAN_SEC = 172_800`, 1x compression)
     with 15,000 requests/stream (~0.087 req/s overall; realistic daytime peak bursts) and
     200 updates/stream, preserving full 15-45 min pre-peak repair lead windows.
  3. 3 aligned snapshots (`s0` @ h=0, `s1` @ h=24, `s2` @ h=42) with 600/600 verified SQL truth.
  4. Brand-new unseen stream seeds (`v1_val_2`, `v1_test_4..6`, `v1_timing_placebo_v12`)
     for strict anti-HARKing confirmation.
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

V12_DIR = Path(__file__).resolve().parent
DATASET_ROOT = V12_DIR.parent
V11_DIR = DATASET_ROOT / "v1_long_v11"
V10_DIR = DATASET_ROOT / "v1_long"
PROJECT_ROOT = DATASET_ROOT.parent

for _p in (str(DATASET_ROOT), str(DATASET_ROOT / "db"), str(DATASET_ROOT / "tools")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from common import ids, io, seeds  # noqa: E402
import compare as db_compare  # noqa: E402
import executor as db_executor  # noqa: E402

STAGE = "v1_long_v12"
V10_STAGE = "v1_long"
BASE_DT = datetime(2024, 5, 15, 0, 0, 0, tzinfo=timezone.utc)
SPAN_DAYS = 2
SPAN_HOURS = SPAN_DAYS * 24  # 48 hours
SPAN_SEC = SPAN_HOURS * 3600  # 172,800 s

REQUESTS_PER_STREAM = 15_000
UPDATES_PER_STREAM = 200
MAX_DOC_VERSION = 12

SNAPSHOT_SCHEDULE: tuple[tuple[str, int], ...] = (
    ("s0", 0),
    ("s1", 24 * 3600),
    ("s2", 42 * 3600),
)

STREAM_SPECS: tuple[dict[str, Any], ...] = (
    {"name": "v1_val_2", "split": "validation", "seed_tag": "val_v12_301"},
    {"name": "v1_test_4", "split": "test", "seed_tag": "test_v12_404"},
    {"name": "v1_test_5", "split": "test", "seed_tag": "test_v12_405"},
    {"name": "v1_test_6", "split": "test", "seed_tag": "test_v12_406"},
)

TENANTS: tuple[tuple[str, str, float], ...] = (
    ("tenant_public", "public", 0.40),
    ("tenant_staff", "staff", 0.35),
    ("tenant_restricted", "restricted", 0.25),
)

DIURNAL_WEIGHTS_24H: tuple[float, ...] = (
    0.32, 0.28, 0.26, 0.28, 0.32, 0.40,
    0.62, 0.90, 1.28, 1.75, 1.92, 1.78,
    1.28, 1.42, 1.82, 1.76, 1.58, 1.24,
    0.92, 0.74, 0.62, 0.52, 0.44, 0.36,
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

POOL_WORKING_SET_REF_V12: dict[str, int] = {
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
    assert len(task_meta) == len(tasks) == 200
    tables = io.read_json(DATASET_ROOT / "contracts" / "tables.json")["tables"]
    return tasks, docs_v1, task_meta, tables


def copy_verified_static_assets() -> tuple[list[dict], dict[tuple[str, int], str], dict[str, Any], dict[str, dict[str, Any]]]:
    print("[1/6] Copying verified static assets from dataset/v1_long_v11/...")
    for rel in STATIC_COPY_FILES:
        src = V11_DIR / rel
        if not src.is_file():
            src = V10_DIR / rel
        dst = V12_DIR / rel
        assert src.is_file(), f"Missing static asset: {src}"
        if not dst.is_file() or sha256_file(src) != sha256_file(dst):
            shutil.copyfile(src, dst)

    para_rows = list(io.read_jsonl(V12_DIR / "paraphrases_2400.jsonl"))
    text_by_task_style = {(p["task_id"], int(p["style_id"])): p["query_text"] for p in para_rows}
    bundle_doc = io.read_json(V12_DIR / "shared_rag_bundles.json")
    retrieval_index = io.read_json(V12_DIR / "observed_retrieval_index.json")
    assert len(para_rows) == 2400 and len(text_by_task_style) == 2400
    return para_rows, text_by_task_style, bundle_doc, retrieval_index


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
    print("[2/6] Setting up 48h midnight-aligned 3 snapshots (s0 @ h0, s1 @ h24, s2 @ h42) & 600 SQL queries...")
    snap_dir = V12_DIR / "snapshots"
    snap_dir.mkdir(parents=True, exist_ok=True)
    v11_truth = io.read_json(V11_DIR / "truth_by_snapshot.json")

    fact_tables = [t for t in tables if t["name"].startswith("fact_")]
    agg_tables = [t for t in tables if t["name"].startswith("agg_")]

    snap_meta: dict[str, dict[str, Any]] = {}
    for idx, (sid, eff_sec) in enumerate(SNAPSHOT_SCHEDULE):
        target = snap_dir / f"{sid}.sqlite"
        if idx <= 1:
            src = V11_DIR / "snapshots" / f"{sid}.sqlite"
            assert src.is_file(), f"Missing v1.1 snapshot: {src}"
            if not target.is_file() or sha256_file(src) != sha256_file(target):
                shutil.copyfile(src, target)
            old_m = v11_truth["snapshots"][sid]
            assert int(old_m["effective_sec"]) == eff_sec
            snap_meta[sid] = dict(old_m)
            snap_meta[sid]["sha256"] = sha256_file(target)
            snap_meta[sid]["size_bytes"] = target.stat().st_size
        else:
            tmp = snap_dir / "s2.sqlite.tmp"
            if tmp.exists():
                tmp.unlink()
            shutil.copyfile(snap_dir / "s1.sqlite", tmp)
            con = sqlite3.connect(str(tmp), isolation_level=None)
            try:
                con.execute("PRAGMA journal_mode=DELETE")
                con.execute("PRAGMA synchronous=OFF")
                mod_counts = _apply_snapshot_delta(con, 2, iso_ts(eff_sec), fact_tables, agg_tables)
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
            assert res["error"] is None and not res["truncated"] and len(res["rows"]) > 0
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
                assert val_hash == task["truth"]["value_hash"]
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
        "dataset_id": "v1_long_v12",
        "snapshot_alignment": "midnight_00_00_daily_s2_h42",
        "snapshot_order": [sid for sid, _ in SNAPSHOT_SCHEDULE],
        "snapshots": snap_meta,
        "summary": {
            "total_tasks": len(tasks),
            "total_snapshots": len(SNAPSHOT_SCHEDULE),
            "total_sql_executions": len(tasks) * len(SNAPSHOT_SCHEDULE),
            "s0_matches_v0_tasks_exact": s0_exact_matches,
            "tasks_changed_across_s0_to_s2": any_changed_tasks,
            "changed_tasks_by_snapshot": {sid: changed_per_snap[sid] for sid, _ in SNAPSHOT_SCHEDULE[1:]},
        },
        "tasks": truth_tasks,
    }
    io.write_json(V12_DIR / "truth_by_snapshot.json", truth_payload)
    print(f"  Snapshots: 3 (s0..s2) | 600/600 SQL PASS | changed s0..s2={any_changed_tasks}/200 ({dict(changed_per_snap)})")
    return truth_payload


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
    return sorted(cid for cid in (set(old_map) | set(new_map)) if old_map.get(cid) != new_map.get(cid))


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


def build_docs_version_chain_v12(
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
    print("[3/6] Building v1.2 doc version chains v1..v12 (48h horizon, zero gold peeking)...")
    text_to_task = {p["query_text"]: p["task_id"] for p in para_rows}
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
        r = seeds.rng("v1_long_v11", f"doc_chain:{did}")
        base_doc = docs_by_key[(did, 1)]
        cur_chunks = [dict(c) for c in base_doc["chunks"]]
        base_cids = [c["chunk_id"] for c in cur_chunks]
        existing_pnums = [int(c["chunk_id"].split("#p")[1]) for c in cur_chunks]
        next_pnum = max(existing_pnums) + 1
        added_stack: list[str] = []
        phase = doc_idx % 5

        obs_c_counter = doc_obs_chunks_cnt.get(did)
        if obs_c_counter:
            obs_cids_ranked = [
                cid for cid, _ in sorted(obs_c_counter.items(), key=lambda x: (-x[1], x[0]))
                if cid in base_cids
            ]
        else:
            obs_cids_ranked = []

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
                    protected = set(obs_cids_ranked[:1])
                    deletable = [c["chunk_id"] for c in new_chunks[1:] if c["chunk_id"] not in protected]
                    del_cid = deletable[-1] if deletable else new_chunks[-1]["chunk_id"]
                new_chunks = [c for c in new_chunks if c["chunk_id"] != del_cid]
            else:
                op = "modify_chunk"
                live_ids = [c["chunk_id"] for c in new_chunks]
                live_obs = [cid for cid in obs_cids_ranked if cid in live_ids]
                n_edit = 2 if (new_ver % 2 == 0 and len(live_ids) >= 2) else 1
                targets: list[str] = []
                if live_obs:
                    if len(live_obs) == 1 or new_ver % 2 == 0:
                        first_cid = live_obs[0]
                    else:
                        first_cid = live_obs[(new_ver // 2 + doc_idx) % len(live_obs)]
                else:
                    v1_live = [cid for cid in base_cids if cid in live_ids] or live_ids
                    first_cid = v1_live[(new_ver + doc_idx) % len(v1_live)]
                targets.append(first_cid)

                if n_edit == 2:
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
            assert len(changed_cids) >= 1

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
    io.write_jsonl(V12_DIR / "docs_v1_long.jsonl", all_rows)
    return docs_by_key, transitions, doc_to_tasks, doc_obs_tasks, chunk_obs_tasks, {
        d: set(c.keys()) for d, c in doc_obs_chunks_cnt.items()
    }


def _hour_regime_tag(hour_idx: int) -> str:
    if hour_idx < 8:
        return "steady_uniform"
    if hour_idx < 14:
        return "etl_prepeak_burst"
    if hour_idx < 18:
        return "hotspot_storm_mixed"
    if hour_idx < 30:
        return "cold_antihot"
    if hour_idx < 36:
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
            w *= 2.40
        weights.append(w * r.uniform(0.95, 1.05))
    s = sum(weights)
    raw = [total_n * w / s for w in weights]
    counts = [max(10, int(x)) for x in raw]
    diff = total_n - sum(counts)
    order = sorted(range(SPAN_HOURS), key=lambda i: raw[i] - int(raw[i]), reverse=(diff > 0))
    step = 1 if diff > 0 else -1
    for i in order:
        if diff == 0:
            break
        if step < 0 and counts[i] <= 10:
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

    cluster_ids = seeds.shuffle(sorted(clusters.keys()), STAGE, f"clusters:{seed_tag}")
    hot_a_cls = cluster_ids[:9]
    hot_b_cls = cluster_ids[9:18]
    hot_c_cls = cluster_ids[18:27]
    cold_cls = cluster_ids[27:]

    hot_a_tasks = [tid for c in hot_a_cls for tid in clusters[c]]
    hot_b_tasks = [tid for c in hot_b_cls for tid in clusters[c]]
    hot_c_tasks = [tid for c in hot_c_cls for tid in clusters[c]]
    cold_tasks = [tid for c in cold_cls for tid in clusters[c]]

    hot_a_set = set(hot_a_tasks)
    hot_b_set = set(hot_b_tasks)
    hot_c_set = set(hot_c_tasks)
    hot_all_set = hot_a_set | hot_b_set | hot_c_set

    w_a = _zipf_weights(seeds.shuffle(hot_a_tasks, STAGE, f"wa:{seed_tag}"), 0.85)
    w_b = _zipf_weights(seeds.shuffle(hot_b_tasks, STAGE, f"wb:{seed_tag}"), 0.85)
    w_c = _zipf_weights(seeds.shuffle(hot_c_tasks, STAGE, f"wc:{seed_tag}"), 0.85)
    w_cold = _zipf_weights(seeds.shuffle(cold_tasks, STAGE, f"wcold:{seed_tag}"), 0.90)

    burst_hours = {
        9, 10, 11, 14, 15, 16,
        24 + 9, 24 + 10, 24 + 11, 24 + 14, 24 + 15, 24 + 16,
    }
    hourly_counts = _allocate_hourly_requests(r_req, REQUESTS_PER_STREAM, burst_hours)

    # Tight burst concentration inside 1x real-time peak hours so real queueing/stampedes occur naturally
    arrivals: list[tuple[int, int, bool]] = []
    for h, cnt in enumerate(hourly_counts):
        base_s = h * 3600
        if h in burst_hours:
            if (h % 24) in (9, 14):
                burst_center = r_req.randint(300, 1200)
            else:
                burst_center = r_req.randint(500, 2600)
            n_b = int(round(cnt * 0.72))
            for _ in range(n_b):
                offset = int(max(0, min(3599, r_req.gauss(burst_center, 180))))
                arrivals.append((base_s + offset, h, True))
            for _ in range(cnt - n_b):
                arrivals.append((base_s + r_req.randrange(3600), h, False))
        else:
            for _ in range(cnt):
                arrivals.append((base_s + r_req.randrange(3600), h, False))
    arrivals.sort(key=lambda x: x[0])
    arrivals[0] = (0, 0, arrivals[0][2])
    assert arrivals[-1][0] < SPAN_SEC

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

    req_rows: list[dict[str, Any]] = []
    tenant_w = {i: w for i, (_, _, w) in enumerate(TENANTS)}
    last_hot_task: str | None = None
    seen_style_cursor: dict[str, int] = defaultdict(int)
    unseen_style_cursor: dict[str, int] = defaultdict(int)

    for seq_i, (t_sec, h, is_burst) in enumerate(arrivals, start=1):
        day_idx = h // 24
        regime = _hour_regime_tag(h)
        is_hard_neg = False

        if h < 8:
            active_w = w_a
            hot_share = 0.62
        elif h < 18:
            active_w = w_b if r_req.random() < 0.75 else w_a
            hot_share = 0.80 if is_burst else 0.66
        elif h < 30:
            active_w = w_b if r_req.random() < 0.55 else w_a
            hot_share = 0.72
        else:
            active_w = w_c if r_req.random() < 0.80 else w_b
            hot_share = 0.82 if is_burst else 0.68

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

        if h < 24:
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

    bundle_doc_kinds: dict[str, str] = {}
    for b in bundle_doc["bundles"]:
        for d in b["doc_ids"]:
            bundle_doc_kinds[d] = b["kind"]
    bundle_docs = set(bundle_doc_kinds.keys())
    doc_roles = {d: _doc_catalog_role(row, bundle_doc_kinds) for d, row in docs_v1.items()}

    codebook_docs = sorted(
        d for d, role in doc_roles.items()
        if role == "codebook_note" and (d, 1, 2) in transitions
        and len(doc_obs_tasks.get(d, set())) == 0
        and len(doc_to_tasks.get(d, set())) == 0
    )
    cold_only_obs_docs = sorted(
        d for d, ts in doc_obs_tasks.items()
        if (d, 1, 2) in transitions
        and d not in bundle_docs
        and len(ts & hot_all_set) == 0
        and 1 <= len(ts) <= 3
    )
    assert len(cold_only_obs_docs) >= 15

    def _low_mid_obs_pool(cohort_tasks: set[str]) -> list[str]:
        return sorted(
            d for d, ts in doc_obs_tasks.items()
            if (d, 1, 2) in transitions
            and d not in bundle_docs
            and 1 <= len(ts) <= 15
            and len(ts & cohort_tasks) >= 1
        )

    low_mid_a = _low_mid_obs_pool(hot_a_set)
    low_mid_b = _low_mid_obs_pool(hot_b_set)
    low_mid_bc = _low_mid_obs_pool(hot_b_set | hot_c_set)
    low_mid_c = _low_mid_obs_pool(hot_c_set)

    def _high_fanout_pools(cohort_tasks: set[str]) -> tuple[list[str], list[str], list[str]]:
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

    doc_ver_cursor: dict[str, int] = defaultdict(lambda: 1)

    def _pick_next_transition(
        pool: list[str],
        *,
        prefer_op: str | None = None,
        prefer_n_chunks: int | None = None,
        prefer_obs_chunk_hit: bool = False,
        prefer_high_cohort: set[str] | None = None,
        exclude_docs: set[str] | None = None,
    ) -> dict[str, Any]:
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
            if prefer_high_cohort is not None:
                coh_cnt = len(doc_obs_tasks.get(d, set()) & prefer_high_cohort)
                score += min(30.0, float(coh_cnt)) * 0.25
            tie = -ov * 0.65 + r_upd.random() * 0.8
            scored.append((score, tie, d))
        scored.sort(key=lambda x: (-x[0], -x[1]))
        chosen_doc = scored[0][2]
        ov = doc_ver_cursor[chosen_doc]
        doc_ver_cursor[chosen_doc] = ov + 1
        return transitions[(chosen_doc, ov, ov + 1)]

    planned_slots: list[dict[str, Any]] = []

    # 1. placebo_codebook (30 across 48h)
    for k in range(30):
        eff = int((k + 0.5) * (SPAN_SEC - 7500) / 30) + r_upd.randint(-900, 900)
        eff = max(600, min(SPAN_SEC - 7500, eff))
        delay = r_upd.randint(120, 3600)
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

    # 2. steady_uniform (36 during Day 0 00:00..07:45 = hours 0..7)
    gap_steady_idxs = {4, 10, 16, 22, 28, 34}
    for k in range(36):
        eff = int((k + 0.3) * (7 * 3600 + 1800) / 36) + r_upd.randint(0, 600)
        eff = max(300, min(7 * 3600 + 2400, eff))
        delay = r_upd.randint(120, 1800)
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

    # 3. cold_antihot (30 during overnight Day 0 18:00 .. Day 1 06:00 = hours 18..29)
    for k in range(30):
        eff = 18 * 3600 + int((k + 0.3) * (11 * 3600) / 30) + r_upd.randint(0, 600)
        delay = r_upd.randint(120, 2400)
        p_op = "add_chunk" if k % 7 == 0 else ("delete_chunk" if k % 9 == 0 else "modify_chunk")
        planned_slots.append({
            "eff_sec": eff,
            "delay_s": delay,
            "regime_tag": "cold_antihot",
            "is_gap": False,
            "is_high_burst": False,
            "window_id": "cold_night",
            "pool": cold_only_obs_docs,
            "pick_kw": {"prefer_op": p_op, "prefer_obs_chunk_hit": (p_op == "modify_chunk")},
        })

    # 4. etl_prepeak_burst (56 = 4 pre-peak windows x 14 updates on Day 0 & Day 1)
    etl_windows = (
        ("etl_d0_am", 8 * 3600 + 900, hot_b_set, kpi_b, dim_b, met_b, low_mid_b, gap_b),
        ("etl_d0_pm", 13 * 3600 + 900, hot_b_set, kpi_b, dim_b, met_b, low_mid_b, gap_b),
        ("etl_d1_am", 24 * 3600 + 8 * 3600 + 900, hot_b_set | hot_c_set, kpi_bc, dim_bc, met_bc, low_mid_bc, gap_bc),
        ("etl_d1_pm", 24 * 3600 + 13 * 3600 + 900, hot_b_set | hot_c_set, kpi_bc, dim_bc, met_bc, low_mid_bc, gap_bc),
    )
    for wid, start_sec, coh_set, kp_pool, dm_pool, mt_pool, lm_pool, g_pool in etl_windows:
        hi_specs = ((kp_pool, 2), (dm_pool, 1), (mt_pool, 2), (mt_pool, 1))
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
        for _ in range(2):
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

    # 5. hotspot_storm_mixed (48 = 3 storm windows x 16 updates)
    storm_windows = (
        ("storm_d0_pm", 14 * 3600, hot_b_set, kpi_b, dim_b, met_b, low_mid_b, gap_b),
        ("storm_d1_am", 24 * 3600 + 9 * 3600, hot_c_set, kpi_c, dim_c, met_c, low_mid_c, gap_c),
        ("storm_d1_pm", 24 * 3600 + 14 * 3600, hot_c_set, kpi_c, dim_c, met_c, low_mid_c, gap_c),
    )
    for wid, start_sec, coh_set, kp_pool, dm_pool, mt_pool, lm_pool, g_pool in storm_windows:
        storm_hi_specs = ((kp_pool, 2), (dm_pool, 1), (kp_pool + mt_pool[:6], 2), (mt_pool, 1))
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
                    "prefer_high_cohort": coh_set,
                },
            })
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
                "pool": lm_pool,
                "pick_kw": {
                    "prefer_op": p_op,
                    "prefer_obs_chunk_hit": (p_op == "modify_chunk"),
                    "prefer_n_chunks": 2 if (j % 2 == 0) else 1,
                },
            })
        for _ in range(2):
            eff = start_sec + r_upd.randint(0, 5400)
            delay = r_upd.randint(120, 900)
            planned_slots.append({
                "eff_sec": eff,
                "delay_s": delay,
                "regime_tag": "hotspot_storm_mixed",
                "is_gap": True,
                "is_high_burst": False,
                "window_id": wid,
                "pool": g_pool,
                "pick_kw": {"prefer_op": "modify_chunk"},
            })

    assert len(planned_slots) == UPDATES_PER_STREAM == 200
    planned_slots.sort(key=lambda x: (x["eff_sec"] + x["delay_s"], x["eff_sec"]))

    last_doc_eff: dict[str, int] = {}
    last_doc_ts: dict[str, int] = {}
    used_in_window: dict[str, set[str]] = defaultdict(set)
    upd_rows: list[dict[str, Any]] = []

    for u_seq, slot in enumerate(planned_slots, start=1):
        wid = slot["window_id"]
        pick_kw = dict(slot["pick_kw"])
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
        if regime_tag == "cold_antihot":
            assert obs_hot_cnt == 0 and len(obs_doc_tasks_for_d) <= 3 and did not in bundle_docs
        if is_gap:
            assert len(obs_doc_tasks_for_d) == 0 and gold_doc_cnt > 0

        ans_impact = "changed" if (not is_placebo and len(tr["affected_claim_tasks"]) > 0) else "unchanged"
        upd_rows.append({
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

    io.write_jsonl(V12_DIR / "streams" / f"{name}.jsonl", req_rows)
    io.write_jsonl(V12_DIR / "updates" / f"{name}_updates.jsonl", upd_rows)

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
            "obs_pos_count": sum(1 for o in obs_f if o > 0),
            "gold_pos_count": sum(1 for g in gold_f if g > 0),
            "obs_gold_overlap_count": both,
            "high_rho_count": sum(1 for u in rows if float(u["eval_only"]["max_rho"]) >= 0.5),
            "low_rho_count": sum(1 for u in rows if 0.0 < float(u["eval_only"]["max_rho"]) < 0.5),
        }

    return {"overall": _stats(upd_rows), "by_regime": {reg: _stats(by_reg[reg]) for reg in sorted(by_reg)}}


def build_timing_permutation_placebo_v12(
    test4_upds: list[dict[str, Any]],
) -> tuple[dict[str, Any], dict[str, Any]]:
    print("[5/6] Building midnight timing-shift control (`v1_timing_placebo_v12`)...")
    src_req = V12_DIR / "streams" / "v1_test_4.jsonl"
    dst_req = V12_DIR / "streams" / "v1_timing_placebo_v12.jsonl"
    shutil.copyfile(src_req, dst_req)

    r_perm = seeds.rng(STAGE, "timing_placebo:v1_test_4")
    offpeak_window_map: dict[str, tuple[int, int]] = {
        "etl_d0_am": (900, 3 * 3600 + 1800),                      # Day 0 00:15-03:30
        "etl_d0_pm": (3 * 3600 + 2400, 4 * 3600 + 2400),          # Day 0 03:40-04:40
        "storm_d0_pm": (22 * 3600, 23 * 3600 + 2400),             # Day 0 22:00-23:40
        "etl_d1_am": (24 * 3600 + 900, 24 * 3600 + 2 * 3600 + 1800), # Day 1 00:15-02:30
        "etl_d1_pm": (24 * 3600 + 2 * 3600 + 2400, 24 * 3600 + 4 * 3600 + 1800), # Day 1 02:40-04:30
        "storm_d1_am": (24 * 3600 + 22 * 3600, 24 * 3600 + 22 * 3600 + 2400), # Day 1 22:00-22:40
        "storm_d1_pm": (24 * 3600 + 22 * 3600 + 3000, 24 * 3600 + 23 * 3600 + 2400), # Day 1 22:50-23:40
    }

    cloned: list[tuple[int, int, dict[str, Any]]] = []
    for u in test4_upds:
        u_copy = json.loads(json.dumps(u))
        ev = u_copy["eval_only"]
        reg = ev["regime_tag"]
        if reg in ("etl_prepeak_burst", "hotspot_storm_mixed"):
            lo_s, hi_s = offpeak_window_map[ev["burst_window_id"]]
            new_eff = r_perm.randint(lo_s, hi_s)
            new_delay = max(120, min(900, int(ev["notification_delay_s"])))
            if new_eff + new_delay >= SPAN_SEC:
                new_eff = SPAN_SEC - 1 - new_delay
            cloned.append((new_eff, new_delay, u_copy))
        else:
            cloned.append((parse_sec(ev["effective_at"]), int(ev["notification_delay_s"]), u_copy))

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

    offpeak_hours = {22, 23, 0, 1, 2, 3, 4}
    for u in placebo_upds:
        ev = u["eval_only"]
        if ev["regime_tag"] in ("etl_prepeak_burst", "hotspot_storm_mixed"):
            hod = int(ev["hour_idx"]) % 24
            assert hod in offpeak_hours, f"Timing placebo burst update not off-peak: hod={hod}"

    io.write_jsonl(V12_DIR / "updates" / "v1_timing_placebo_v12_updates.jsonl", placebo_upds)
    audit = _compute_stream_fanout_audit(placebo_upds)
    summary = {
        "name": "v1_timing_placebo_v12",
        "split": "placebo_timing_permutation",
        "source_stream": "v1_test_4",
        "requests": REQUESTS_PER_STREAM,
        "updates": len(placebo_upds),
        "shifted_burst_updates": sum(1 for u in placebo_upds if u["eval_only"]["timing_permuted_offpeak"]),
        "shifted_hours_of_day": sorted({
            int(u["eval_only"]["hour_idx"]) % 24
            for u in placebo_upds if u["eval_only"]["timing_permuted_offpeak"]
        }),
    }
    return summary, audit


def write_schema_contract() -> None:
    contract = {
        "schema_version": 2,
        "dataset_id": "v1_long_v12",
        "base_frozen_core_version": "0.3.0 / 0.9.0",
        "horizon_days": SPAN_DAYS,
        "horizon_hours": SPAN_HOURS,
        "requests_per_stream": REQUESTS_PER_STREAM,
        "updates_per_stream": UPDATES_PER_STREAM,
        "streams": ["v1_val_2", "v1_test_4", "v1_test_5", "v1_test_6", "v1_timing_placebo_v12"],
        "snapshots": [sid for sid, _ in SNAPSHOT_SCHEDULE],
        "snapshot_schedule_hours": {sid: eff // 3600 for sid, eff in SNAPSHOT_SCHEDULE},
        "pool_working_set_ref": POOL_WORKING_SET_REF_V12,
        "doc_version_range": [1, MAX_DOC_VERSION],
        "regimes": ["placebo_codebook", "steady_uniform", "cold_antihot", "etl_prepeak_burst", "hotspot_storm_mixed"],
    }
    io.write_json(V12_DIR / "SCHEMA_CONTRACT.json", contract)


def write_regime_spec() -> dict[str, Any]:
    spec_body = {
        "schema_version": 1,
        "dataset_id": "v1_long_v12",
        "horizon_hours": SPAN_HOURS,
        "operational_compression": 1.0,
        "snapshot_schedule_hours": {sid: eff // 3600 for sid, eff in SNAPSHOT_SCHEDULE},
        "pool_working_set_ref": POOL_WORKING_SET_REF_V12,
        "updates_per_stream": UPDATES_PER_STREAM,
        "honest_gap_stratum": {
            "count_per_stream": 20,
            "non_placebo_share": round(20 / 170, 4),
            "distribution": {"steady_uniform": 6, "etl_prepeak_burst": 8, "hotspot_storm_mixed": 6},
        },
        "regimes": {
            "placebo_codebook": {"count": 30, "negative_control": True},
            "steady_uniform": {"count": 36, "observed_count": 30, "gap_stratum_count": 6},
            "cold_antihot": {"count": 30},
            "etl_prepeak_burst": {"count": 56, "high_fanout_burst_count": 16, "low_mid_obs_count": 32, "gap_stratum_count": 8},
            "hotspot_storm_mixed": {"count": 48, "high_fanout_burst_count": 12, "low_mid_obs_count": 30, "gap_stratum_count": 6},
        },
    }
    spec_sha = io.sha256_text(json.dumps(spec_body, ensure_ascii=False, sort_keys=True, separators=(",", ":")))
    spec_doc = dict(spec_body, spec_sha256=spec_sha)
    io.write_json(V12_DIR / "REGIME_SPEC.json", spec_doc)
    return spec_doc


def write_manifest(summary: dict[str, Any]) -> dict[str, Any]:
    files: dict[str, dict[str, Any]] = {}
    for path in sorted(V12_DIR.rglob("*")):
        if not path.is_file():
            continue
        rel = path.relative_to(V12_DIR).as_posix()
        parts = rel.split("/")
        if rel == "MANIFEST.json" or any(p == "__pycache__" or p.endswith(".tmp") for p in parts):
            continue
        if path.suffix.lower() in (".sqlite", ".npz"):
            rows = 2400 if rel == "query_embeddings_v1.npz" else 0
        else:
            rows = line_count(path)
        files[rel] = {"rows": rows, "size_bytes": path.stat().st_size, "sha256": sha256_file(path)}
    manifest = {
        "schema_version": 2,
        "dataset_id": "v1_long_v12",
        "file_count": len(files),
        "summary": summary,
        "files": files,
    }
    io.write_json(V12_DIR / "MANIFEST.json", manifest)
    return manifest


def main() -> int:
    t0 = time.perf_counter()
    V12_DIR.mkdir(parents=True, exist_ok=True)
    tasks, docs_v1, task_meta, tables = load_core_inputs()
    para_rows, text_by_task_style, bundle_doc, retrieval_index = copy_verified_static_assets()
    truth_payload = build_snapshots_and_truth(tasks, tables)
    _, transitions, doc_to_tasks, doc_obs_tasks, _, _ = build_docs_version_chain_v12(
        docs_v1, tasks, para_rows, bundle_doc, retrieval_index
    )

    print("[4/6] Generating 4 independent 48h 1x streams + 200-update streams...")
    stream_summaries: dict[str, dict[str, Any]] = {}
    fanout_audits: dict[str, dict[str, Any]] = {}
    test4_upds: list[dict[str, Any]] = []

    for spec in STREAM_SPECS:
        _, upds, st, aud = build_one_stream_and_updates(
            spec, tasks, task_meta, text_by_task_style, retrieval_index,
            truth_payload, docs_v1, bundle_doc, transitions, doc_to_tasks, doc_obs_tasks,
        )
        stream_summaries[spec["name"]] = st
        fanout_audits[spec["name"]] = aud
        if spec["name"] == "v1_test_4":
            test4_upds = upds
        print(
            f"  {st['name']} ({st['split']}): {st['requests']} reqs, {st['updates']} upds | "
            f"gap={st['gap_stratum_updates']} | hi_burst={st['high_fanout_burst_updates']} | "
            f"rho(hi/lo)={st['high_rho_updates']}/{st['low_rho_updates']}"
        )

    tp_summary, tp_audit = build_timing_permutation_placebo_v12(test4_upds)
    stream_summaries["v1_timing_placebo_v12"] = tp_summary
    fanout_audits["v1_timing_placebo_v12"] = tp_audit

    print("[6/6] Writing SCHEMA_CONTRACT.json, REGIME_SPEC.json, update_fanout_audit.json & MANIFEST.json...")
    write_schema_contract()
    regime_spec = write_regime_spec()
    io.write_json(
        V12_DIR / "update_fanout_audit.json",
        {"schema_version": 1, "dataset_id": "v1_long_v12", "offline_only": True, "streams": fanout_audits},
    )
    emb_meta = io.read_json(V12_DIR / "query_embeddings_v1.meta.json")
    summary = {
        "paraphrases_total": len(para_rows),
        "embeddings_shape": [2400, 512],
        "embeddings_npz_sha256": emb_meta["npz_sha256"],
        "rag_overlap_same_domain": bundle_doc["overlap_stats"]["same_domain_mean_jaccard"],
        "pool_working_set_ref": POOL_WORKING_SET_REF_V12,
        "regime_spec_sha256": regime_spec["spec_sha256"],
        "snapshots_summary": truth_payload["summary"],
        "streams": stream_summaries,
    }
    manifest = write_manifest(summary)
    print(f"[DONE] v1_long_v12 build complete in {time.perf_counter() - t0:.1f}s ({manifest['file_count']} files)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
