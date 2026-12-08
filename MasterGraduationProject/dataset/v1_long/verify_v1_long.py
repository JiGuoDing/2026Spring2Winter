#!/usr/bin/env python
"""Hard invariant verifier for `dataset/v1_long/`.

Checks ALL 5 hard invariants:
  1. Frozen `v0.3.0` core SHA-256 intact & `dataset/verify/verify.py --all` passes 100%;
  2. Version monotonicity (`old_ver + 1 == new_ver`), exact symmetric-diff `changed_chunk_ids`,
     dual timestamps (`timestamp >= effective_at`, delay 2 min - 2 h), all 8 SQLite snapshots
     (s0..s7) real SQL truth hashes (1,600/1,600), zero future snapshot leak, strict
     `online_visible` vs nested `eval_only` separation;
  3. All 2,400 paraphrases pass 100% slot preservation via `plan_slot_binding.extract_plan_slots()`,
     real `BAAI/bge-small-zh-v1.5` ONNX embeddings have shape `(2400, 512)` L2-normalized,
     and cross-query same-domain RAG chunk overlap is within 20%–40% with zero codebook leaks;
  4. All 5 pre-registered regimes present in every seed (`v1_val`, `v1_test_1..3`),
     placebo updates affect 0 tasks & 0 observed queries, mixed high/low rho in hotspot storms,
     both seen & unseen holdout styles present, same-cluster hard negatives present;
  5. `MANIFEST.json` SHA-256 hashes & sizes match every tracked artifact on disk.
"""
from __future__ import annotations

import hashlib
import json
import subprocess
import sys
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np

V1_DIR = Path(__file__).resolve().parent
DATASET_ROOT = V1_DIR.parent
PROJECT_ROOT = DATASET_ROOT.parent

for _p in (str(DATASET_ROOT), str(DATASET_ROOT / "db"), str(DATASET_ROOT / "tools")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from common import io  # noqa: E402
from costs.plan_slot_binding import extract_plan_slots  # noqa: E402
import build_embeddings as be  # noqa: E402
import compare as db_compare  # noqa: E402
import executor as db_executor  # noqa: E402

BASE_DT = datetime(2024, 5, 15, 0, 0, 0, tzinfo=timezone.utc)
SPAN_SEC = 7 * 24 * 3600

FROZEN_V030_SHA256 = {
    "knowledge/docs.jsonl": "0b2db62f0426e26a7604d1615bf0fc346eadb6fc8cf53e364f736d6b33012b2a",
    "tasks/tasks.jsonl": "591280a332f36c9f4f48245c202e5f1bfff9033102e7fa88dfc9ed5868bb0bf3",
    "events/request_stream.jsonl": "c746932ba60bf00b2b8f51a0da95bfad239b7508d03136620551b11f598efe3a",
    "events/update_events.jsonl": "2e1cbd1e7a0ea633dcdf80442a296fd10e8bce943ccde6fcbe549e43f698190a",
    "events/real_calibration_300.csv": "f42a1d57084a496ece34f0e1f138561f470dd3785139f066e46c962ebc3291a3",
    "embeddings/query_embeddings.npz": "5a30251c694079056b1077a0f3c7a18ec9ff5f03ecff5a2f1821e54d7f37bcd0",
}

EXPECTED_STREAMS = ("v1_val", "v1_test_1", "v1_test_2", "v1_test_3")
EXPECTED_SNAPSHOTS = ("s0", "s1", "s2", "s3", "s4", "s5", "s6", "s7")
EXPECTED_REGIMES = frozenset({
    "placebo_codebook",
    "steady_uniform",
    "cold_antihot",
    "etl_prepeak_burst",
    "hotspot_storm_mixed",
})
SLOT_FIELDS = (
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
FORBIDDEN_TOP_LEVEL_REQ_KEYS = frozenset({
    "task_id",
    "cluster_id",
    "gold_doc_ids",
    "gold_fact_spans",
    "style_id",
    "style_split",
    "regime_tag",
    "truth_value_hash",
})
FORBIDDEN_TOP_LEVEL_UPD_KEYS = frozenset({
    "effective_at",
    "notification_delay_s",
    "negative_control",
    "answer_impact",
    "regime_tag",
    "affected_doc_tasks",
    "affected_claim_tasks",
})

FAILURES: list[str] = []


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def parse_sec(ts: str) -> int:
    dt = datetime.strptime(ts, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    return int((dt - BASE_DT).total_seconds())


def check(name: str, fn) -> None:
    try:
        detail = fn()
        suffix = f" ({detail})" if detail else ""
        print(f"  PASS  {name}{suffix}")
    except Exception as exc:  # noqa: BLE001
        print(f"  FAIL  {name}: {type(exc).__name__}: {exc}")
        FAILURES.append(name)


def _symmetric_diff(old_chunks: list[dict], new_chunks: list[dict]) -> list[str]:
    om = {c["chunk_id"]: c["hash"] for c in old_chunks}
    nm = {c["chunk_id"]: c["hash"] for c in new_chunks}
    return sorted(cid for cid in (set(om) | set(nm)) if om.get(cid) != nm.get(cid))


def _normalize_task_value(rows: list[list[Any]]) -> Any:
    if len(rows) == 1 and len(rows[0]) == 1:
        v = rows[0][0]
        return round(v, 6) + 0.0 if isinstance(v, float) else v
    return [[round(v, 6) + 0.0 if isinstance(v, float) else v for v in r] for r in rows]


# ---------------------------------------------------------------------------
# Invariant 1: Frozen v0.3.0 core + verify.py --all
# ---------------------------------------------------------------------------
def check_invariant_1() -> None:
    print("[Invariant 1] Frozen v0.3.0 core SHA-256 & dataset/verify/verify.py --all")

    def frozen_sha():
        for rel, expected in FROZEN_V030_SHA256.items():
            got = sha256_file(DATASET_ROOT / rel)
            assert got == expected, f"{rel} hash drift: {got} != {expected}"
        return "6/6 frozen core SHA-256 exact"

    def run_core_verify():
        proc = subprocess.run(
            [sys.executable, str(DATASET_ROOT / "verify" / "verify.py"), "--all"],
            cwd=str(PROJECT_ROOT),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        assert proc.returncode == 0, f"verify.py exit {proc.returncode}:\n{proc.stdout}\n{proc.stderr}"
        pass_cnt = sum(1 for ln in proc.stdout.splitlines() if ln.strip().startswith("PASS  "))
        assert "结果：全部通过" in proc.stdout, "Missing pass banner"
        assert pass_cnt == 62, f"Expected 62 PASS lines, got {pass_cnt}"
        return f"{pass_cnt}/62 PASS"

    check("1a. 6 frozen v0.3.0 core SHA-256 intact", frozen_sha)
    check("1b. dataset/verify/verify.py --all", run_core_verify)


# ---------------------------------------------------------------------------
# Invariant 2: Version monotonicity, symmetric diff, dual timestamps, 8 snapshots
# ---------------------------------------------------------------------------
def check_invariant_2() -> None:
    print("[Invariant 2] Version chain, symmetric diff, dual timestamps, 8 snapshots & zero future leak")

    tasks = list(io.read_jsonl(DATASET_ROOT / "tasks" / "tasks.jsonl"))
    tasks_by_id = {t["task_id"]: t for t in tasks}
    truth = io.read_json(V1_DIR / "truth_by_snapshot.json")
    docs_by_key: dict[tuple[str, int], dict] = {}
    for row in io.read_jsonl(V1_DIR / "docs_v1_long.jsonl"):
        k = (row["doc_id"], int(row["version"]))
        assert k not in docs_by_key, f"Duplicate doc version {k}"
        docs_by_key[k] = row

    def doc_chain_integrity():
        v1_docs = {d for d, v in docs_by_key if v == 1}
        assert len(v1_docs) == 2000, f"Expected 2000 v1 docs, got {len(v1_docs)}"
        max_ver = max(v for _, v in docs_by_key)
        assert max_ver == 12, f"Expected max doc version 12, got {max_ver}"
        active_v12 = {d for d, v in docs_by_key if v == 12}
        assert len(active_v12) >= 400, f"Too few v1..v12 active docs: {len(active_v12)}"
        ops = Counter()
        for d in active_v12:
            for v in range(2, 13):
                assert (d, v - 1) in docs_by_key and (d, v) in docs_by_key, f"Gap on {d} v{v}"
                old_doc, new_doc = docs_by_key[(d, v - 1)], docs_by_key[(d, v)]
                for ch in new_doc["chunks"]:
                    assert ch["hash"] == io.sha256_text(ch["text"])[:16], f"Bad chunk hash {ch['chunk_id']}"
                sdiff = _symmetric_diff(old_doc["chunks"], new_doc["chunks"])
                assert len(sdiff) >= 1, f"Empty diff {d} v{v-1}->v{v}"
                assert sdiff == new_doc["changed_chunk_ids_from_prev"], f"Diff mismatch {d} v{v}"
                ops[new_doc["change_op_from_prev"]] += 1
        assert {"modify_chunk", "add_chunk", "delete_chunk"} <= set(ops), f"Missing ops: {ops}"
        return f"{len(docs_by_key)} rows, {len(active_v12)} docs v1..v12, ops={dict(ops)}"

    def snapshots_sql_truth():
        snap_dir = V1_DIR / "snapshots"
        assert tuple(truth["snapshot_order"]) == EXPECTED_SNAPSHOTS
        assert sha256_file(snap_dir / "s0.sqlite") == sha256_file(DATASET_ROOT / "db" / "snapshots" / "v0.sqlite"), \
            "s0.sqlite differs from frozen v0.sqlite"
        for sid in EXPECTED_SNAPSHOTS:
            sp = snap_dir / f"{sid}.sqlite"
            assert sp.is_file(), f"Missing snapshot {sp}"
            assert sha256_file(sp) == truth["snapshots"][sid]["sha256"], f"SHA mismatch on {sid}"

        # Re-execute ALL 200 gold_sql x 8 snapshots = 1,600 real SQL queries
        checked = 0
        for tid, task in sorted(tasks_by_id.items()):
            for sid in EXPECTED_SNAPSHOTS:
                res = db_executor.execute(snap_dir / f"{sid}.sqlite", task["gold_sql"])
                assert res["error"] is None and not res["truncated"] and len(res["rows"]) > 0, \
                    f"SQL failed on {tid}@{sid}: {res['error']}"
                val = _normalize_task_value(res["rows"])
                vhash = io.sha256_text(json.dumps(val, ensure_ascii=False, sort_keys=True, separators=(",", ":")))[:16]
                norm = db_compare.normalize(res)
                chash = io.sha256_text(
                    json.dumps({"columns": norm["columns"], "rows": norm["rows"]},
                               ensure_ascii=False, sort_keys=True, separators=(",", ":"))
                )[:16]
                rec = truth["tasks"][tid][sid]
                assert rec["value_hash"] == vhash, f"value_hash mismatch {tid}@{sid}"
                assert rec["canonical_hash"] == chash, f"canonical_hash mismatch {tid}@{sid}"
                if sid == "s0":
                    assert vhash == task["truth"]["value_hash"], f"s0 != v0 truth on {tid}"
                checked += 1
        assert truth["summary"]["tasks_changed_across_s0_to_s7"] > 0
        return f"8 snapshots, {checked}/1600 SQL truth hashes verified, changed={truth['summary']['tasks_changed_across_s0_to_s7']}/200"

    def streams_and_updates_invariants():
        snap_eff = {sid: int(truth["snapshots"][sid]["effective_sec"]) for sid in EXPECTED_SNAPSHOTS}
        total_reqs = 0
        total_upds = 0
        for name in EXPECTED_STREAMS:
            reqs = list(io.read_jsonl(V1_DIR / "streams" / f"{name}.jsonl"))
            upds = list(io.read_jsonl(V1_DIR / "updates" / f"{name}_updates.jsonl"))
            assert len(reqs) == 15_000, f"{name} reqs={len(reqs)}"
            assert len(upds) == 200, f"{name} upds={len(upds)}"
            total_reqs += len(reqs)
            total_upds += len(upds)

            # Request checks: timestamps, no future snapshot leak, eval_only isolation, truth hash match
            prev_t = -1
            snaps_seen = set()
            hours_seen = set()
            for r in reqs:
                assert not (set(r.keys()) & FORBIDDEN_TOP_LEVEL_REQ_KEYS), f"Eval key leaked to top-level in {name}"
                assert isinstance(r.get("eval_only"), dict), f"Missing eval_only in {name}"
                t_sec = parse_sec(r["timestamp"])
                assert 0 <= t_sec < SPAN_SEC, f"Timestamp out of 7-day range: {r['timestamp']}"
                assert t_sec >= prev_t, f"Non-monotonic request timestamp in {name}"
                prev_t = t_sec
                hours_seen.add(t_sec // 3600)

                sid = r["snapshot"]["index"]
                as_of_sec = parse_sec(r["snapshot"]["as_of"])
                assert sid in snap_eff, f"Unknown snapshot {sid}"
                assert as_of_sec == snap_eff[sid], f"Wrong as_of for {sid}"
                assert as_of_sec <= t_sec, f"Future snapshot leak on {name}/{r['req_id']}"
                # Verify it is the latest snapshot <= t_sec
                latest_sid = max((s for s, e in snap_eff.items() if e <= t_sec), key=lambda s: snap_eff[s])
                assert sid == latest_sid, f"Stale snapshot binding {sid} != {latest_sid} at {t_sec}"
                snaps_seen.add(sid)

                ev = r["eval_only"]
                assert ev["truth_snapshot"] == sid
                assert ev["truth_value_hash"] == truth["tasks"][ev["task_id"]][sid]["value_hash"]
            assert snaps_seen == set(EXPECTED_SNAPSHOTS), f"{name} missing snapshots: {set(EXPECTED_SNAPSHOTS) - snaps_seen}"
            assert len(hours_seen) == 168, f"{name} hours covered={len(hours_seen)}"

            # Update checks: monotonic per-doc old+1==new, symmetric diff, dual timestamps, ops
            prev_u_t = -1
            doc_cur_ver: dict[str, int] = defaultdict(lambda: 1)
            ops_seen = set()
            for u in upds:
                assert not (set(u.keys()) & FORBIDDEN_TOP_LEVEL_UPD_KEYS), f"Eval key leaked to top-level update in {name}"
                ev = u["eval_only"]
                t_sec = parse_sec(u["timestamp"])
                eff_sec = parse_sec(ev["effective_at"])
                assert t_sec >= prev_u_t, f"Non-monotonic update timestamp in {name}"
                prev_u_t = t_sec
                assert t_sec >= eff_sec, f"timestamp < effective_at on {name}/{u['event_id']}"
                delay = t_sec - eff_sec
                assert delay == int(ev["notification_delay_s"]), f"Delay mismatch on {name}/{u['event_id']}"
                assert 120 <= delay <= 7200, f"Delay {delay}s outside [120, 7200] on {name}/{u['event_id']}"

                did = u["doc_id"]
                ov, nv = int(u["old_ver"]), int(u["new_ver"])
                assert ov + 1 == nv, f"Non-contiguous version {ov}->{nv} on {name}/{u['event_id']}"
                assert ov == doc_cur_ver[did], f"Version jump on {name}/{did}: expected {doc_cur_ver[did]}, got {ov}"
                doc_cur_ver[did] = nv

                old_doc = docs_by_key[(did, ov)]
                new_doc = docs_by_key[(did, nv)]
                sdiff = _symmetric_diff(old_doc["chunks"], new_doc["chunks"])
                assert u["changed_chunk_ids"] == sdiff and len(sdiff) >= 1, \
                    f"Symmetric diff mismatch on {name}/{u['event_id']}"
                ops_seen.add(u["change_op"])
            assert {"modify_chunk", "add_chunk", "delete_chunk"} <= ops_seen, f"{name} missing ops: {ops_seen}"

        return f"4 streams: {total_reqs} reqs, {total_upds} upds, 168h & 8 snapshots each, zero leaks"

    check("2a. docs_v1_long.jsonl v1..v12 chain & symmetric diff", doc_chain_integrity)
    check("2b. 8 SQLite snapshots (s0..s7) & 1,600 gold_sql truth hashes", snapshots_sql_truth)
    check("2c. 4 streams & updates monotonicity, dual timestamps & online/eval split", streams_and_updates_invariants)


# ---------------------------------------------------------------------------
# Invariant 3: 2,400 paraphrases slot preservation, ONNX embeddings, RAG overlap
# ---------------------------------------------------------------------------
def check_invariant_3() -> None:
    print("[Invariant 3] 2,400 paraphrases slot preservation, (2400,512) ONNX embeddings & RAG overlap")

    tasks = list(io.read_jsonl(DATASET_ROOT / "tasks" / "tasks.jsonl"))
    tasks_by_id = {t["task_id"]: t for t in tasks}
    paras = list(io.read_jsonl(V1_DIR / "paraphrases_2400.jsonl"))

    def slot_preservation():
        assert len(paras) == 2400, f"Expected 2400 paraphrases, got {len(paras)}"
        texts = [p["query_text"] for p in paras]
        assert len(set(texts)) == 2400, f"Duplicate query_texts: {len(set(texts))}"
        by_task = defaultdict(set)
        splits = Counter()
        for p in paras:
            tid = p["task_id"]
            t = tasks_by_id[tid]
            by_task[tid].add(p["style_id"])
            splits[p["style_split"]] += 1
            orig = extract_plan_slots({
                "req_id": tid, "query_text": t["question"], "domain": p["domain"],
                "plan_id": "plan_01", "act_key": "act_x", "permission": t["permission"],
                "snapshot": {"index": "s0"},
            })
            got = extract_plan_slots({
                "req_id": p["paraphrase_id"], "query_text": p["query_text"], "domain": p["domain"],
                "plan_id": "plan_01", "act_key": "act_x", "permission": t["permission"],
                "snapshot": {"index": "s0"},
            })
            for f in SLOT_FIELDS:
                assert getattr(orig, f) == getattr(got, f), \
                    f"Slot drift on {p['paraphrase_id']} field {f}: {getattr(orig, f)!r} != {getattr(got, f)!r}"
        assert len(by_task) == 200 and all(s == set(range(12)) for s in by_task.values())
        assert splits == Counter({"seen": 1600, "unseen_holdout": 800}), f"Bad split counts: {splits}"
        return "2400/2400 unique & 100% slot-equivalent (1600 seen + 800 unseen_holdout)"

    def onnx_embeddings():
        cache_rows = be.check_model_cache(be.CACHE_DIR)
        assert all(c["ok"] for c in cache_rows), f"ONNX cache invalid: {cache_rows}"
        z = np.load(V1_DIR / "query_embeddings_v1.npz", allow_pickle=False)
        embs = z["embeddings"]
        qtexts = [str(x) for x in z["query_texts"]]
        assert embs.shape == (2400, 512), f"Shape {embs.shape} != (2400, 512)"
        assert embs.dtype == np.float32, f"dtype {embs.dtype} != float32"
        assert str(z["model"]) == "BAAI/bge-small-zh-v1.5"
        assert set(qtexts) == {p["query_text"] for p in paras}
        assert np.all(np.isfinite(embs)), "Non-finite embeddings"
        norms = np.linalg.norm(embs.astype(np.float64), axis=1)
        assert np.allclose(norms, 1.0, atol=1e-5), f"Norms out of range [{norms.min()}, {norms.max()}]"
        return f"shape={embs.shape} float32 L2 norm=[{norms.min():.6f},{norms.max():.6f}] model={z['model']}"

    def shared_rag_bundles():
        bdoc = io.read_json(V1_DIR / "shared_rag_bundles.json")
        ridx = io.read_json(V1_DIR / "observed_retrieval_index.json")
        assert bdoc["zero_gold_peeking"] is True
        ov = float(bdoc["overlap_stats"]["same_domain_mean_jaccard"])
        assert 0.20 <= ov <= 0.40, f"Same-domain RAG chunk overlap {ov:.4f} not in [0.20, 0.40]"
        assert bdoc["overlap_stats"]["note_doc_hits_in_observed"] == 0
        # Verify all observed chunks exist in core docs_versioned v1
        v1_chunks = {
            c["chunk_id"]
            for row in io.read_jsonl(DATASET_ROOT / "events" / "docs_versioned.jsonl")
            if int(row["version"]) == 1
            for c in row["chunks"]
        }
        for key, rec in ridx.items():
            assert len(rec["observed_rag_chunks"]) >= 4, f"Too few observed chunks on {key}"
            assert set(rec["observed_rag_chunks"]) <= v1_chunks, f"Unknown chunk in {key}"
            assert not any(d.startswith("note_") for d in rec["observed_doc_ids"]), f"Note doc in {key}"
        return f"bundles={bdoc['bundle_count']}, same-domain overlap={ov:.4f}, note_hits=0"

    check("3a. 2,400 paraphrases 100% slot preservation", slot_preservation)
    check("3b. query_embeddings_v1.npz (2400, 512) real ONNX L2-normalized", onnx_embeddings)
    check("3c. shared_rag_bundles.json & online BM25 overlap (20%-40%)", shared_rag_bundles)


# ---------------------------------------------------------------------------
# Invariant 4: All 5 regimes in every seed, placebo 0 tasks, seen/unseen styles
# ---------------------------------------------------------------------------
def check_invariant_4() -> None:
    print("[Invariant 4] 5 pre-registered regimes, 0-task placebo, seen/unseen styles & hard negatives")

    def regimes_and_placebo():
        details = []
        for name in EXPECTED_STREAMS:
            reqs = list(io.read_jsonl(V1_DIR / "streams" / f"{name}.jsonl"))
            upds = list(io.read_jsonl(V1_DIR / "updates" / f"{name}_updates.jsonl"))

            u_regimes = Counter(u["eval_only"]["regime_tag"] for u in upds)
            assert set(u_regimes.keys()) == EXPECTED_REGIMES, f"{name} missing regimes: {EXPECTED_REGIMES - set(u_regimes)}"

            placebos = [u for u in upds if u["eval_only"]["regime_tag"] == "placebo_codebook"]
            pct = len(placebos) / len(upds)
            assert 0.12 <= pct <= 0.18, f"{name} placebo share {pct:.3f} not ~15%"
            for pu in placebos:
                ev = pu["eval_only"]
                assert ev["negative_control"] is True
                assert ev["answer_impact"] == "unchanged"
                assert ev["affected_doc_tasks"] == [] and ev["affected_claim_tasks"] == []
                assert ev["affected_task_count"] == 0 and ev["affected_observed_query_count"] == 0

            storms = [u for u in upds if u["eval_only"]["regime_tag"] == "hotspot_storm_mixed"]
            hi = sum(1 for u in storms if u["eval_only"]["max_rho"] >= 0.5)
            lo = sum(1 for u in storms if 0.0 < u["eval_only"]["max_rho"] < 0.5)
            assert hi >= 5 and lo >= 5, f"{name} hotspot_storm_mixed lacks high/low rho mix: hi={hi}, lo={lo}"

            style_splits = Counter(r["eval_only"]["style_split"] for r in reqs)
            assert style_splits["seen"] > 0 and style_splits["unseen_holdout"] > 0
            # Verify unseen styles only introduced in test phase (hours >= 96)
            early_unseen = sum(
                1 for r in reqs
                if r["eval_only"]["hour_idx"] < 96 and r["eval_only"]["style_split"] == "unseen_holdout"
            )
            assert early_unseen == 0, f"{name} unseen styles leaked into warmup hours: {early_unseen}"
            hard_negs = sum(1 for r in reqs if r["eval_only"]["is_hard_negative_sibling"])
            assert hard_negs >= 500, f"{name} too few hard negatives: {hard_negs}"
            details.append(f"{name}:placebo={len(placebos)}/200,storm_rho={hi}hi/{lo}lo,hn={hard_negs}")
        return "; ".join(details)

    check("4a. All 5 regimes, 0-task placebo, seen/unseen split & hard negatives", regimes_and_placebo)


# ---------------------------------------------------------------------------
# Invariant 5: MANIFEST.json SHA-256 verification
# ---------------------------------------------------------------------------
def check_invariant_5() -> None:
    print("[Invariant 5] MANIFEST.json SHA-256 verification")

    def manifest_check():
        mpath = V1_DIR / "MANIFEST.json"
        assert mpath.is_file(), "Missing MANIFEST.json"
        manifest = io.read_json(mpath)
        files = manifest["files"]
        required_files = {
            "build_v1_long.py",
            "paraphrases_2400.jsonl",
            "query_embeddings_v1.npz",
            "query_embeddings_v1.meta.json",
            "shared_rag_bundles.json",
            "observed_retrieval_index.json",
            "truth_by_snapshot.json",
            "docs_v1_long.jsonl",
            "SCHEMA_CONTRACT.json",
            *(f"snapshots/{s}.sqlite" for s in EXPECTED_SNAPSHOTS),
            *(f"streams/{n}.jsonl" for n in EXPECTED_STREAMS),
            *(f"updates/{n}_updates.jsonl" for n in EXPECTED_STREAMS),
        }
        missing = required_files - set(files.keys())
        assert not missing, f"MANIFEST.json missing required artifacts: {sorted(missing)}"

        for rel, meta in sorted(files.items()):
            p = V1_DIR / rel
            assert p.is_file(), f"Manifest file missing on disk: {rel}"
            assert p.stat().st_size == meta["size_bytes"], f"Size mismatch on {rel}"
            got_sha = sha256_file(p)
            assert got_sha == meta["sha256"], f"SHA-256 mismatch on {rel}: {got_sha} != {meta['sha256']}"
        return f"{len(files)}/{len(files)} files SHA-256 & size verified"

    check("5a. MANIFEST.json completeness & SHA-256 match", manifest_check)


def main() -> int:
    check_invariant_1()
    check_invariant_2()
    check_invariant_3()
    check_invariant_4()
    check_invariant_5()
    if FAILURES:
        print(f"\nRESULT: {len(FAILURES)} FAILED -> {FAILURES}")
        return 1
    print("\nRESULT: ALL 5 HARD INVARIANTS PASSED")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
