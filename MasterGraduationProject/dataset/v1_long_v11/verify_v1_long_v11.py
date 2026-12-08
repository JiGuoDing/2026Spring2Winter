#!/usr/bin/env python
"""Hard invariant verifier for `dataset/v1_long_v11/`.

Checks ALL 5 hard invariant groups:
  1. Frozen `v0.3.0` core SHA-256 intact (6/6) & `dataset/verify/verify.py --all` 62/62 PASS;
  2. Midnight-aligned 8 SQLite snapshots (`s0..s6` at 00:00 daily, `s7` at Day 6 18:00 = h162),
     `truth_by_snapshot.json` 1,600/1,600 real SQL executions verified, `docs_v1_long.jsonl`
     v1..v12 chain & exact symmetric diffs + 100% obs_docs v1..v12 coverage, and zero future
     snapshot leak + monotonic per-doc versions + dual timestamps (`effective_at < timestamp`,
     delay in [120, 7200]) + strict `online_visible` vs `eval_only` isolation across ALL 5 streams
     (`v1_val`, `v1_test_1..3`, `v1_timing_placebo`);
  3. 2,400 paraphrases 100% slot preservation, `(2400, 512)` real BGE ONNX L2-normalized
     embeddings, and `shared_rag_bundles.json` 20%-40% same-domain overlap with zero note leaks;
  4. Regime & anti-rigging invariants across `v1_val`, `v1_test_1..3` + `v1_timing_placebo`:
       - `placebo_codebook` = 30 with `obs_fanout==0, gold_fanout==0, affected_observed_query_count==0, negative_control==True`
       - `steady_uniform` = 36 (Days 0-1), non-gap updates have `1 <= obs_fanout <= 15` & zero high-fanout bursts
       - `cold_antihot` = 30 (Day 2), STRICTLY `obs_hot_cohort_task_fanout==0`, `1 <= obs_fanout <= 3`, zero bundle docs
       - `etl_prepeak_burst` = 56 (Days 3-4), pre-peak windows notifying before 09:00 / 14:00 peaks,
         `>= 16` high-fanout observed burst updates (`obs_chunk_task_fanout > 0`)
       - `hotspot_storm_mixed` = 48 (Days 5-6), `>= 12` high-fanout observed burst updates,
         balanced low-rho (`0 < max_rho < 0.5`) and high-rho (`max_rho >= 0.5`)
       - Honest Gap Stratum = exactly 20 (`11.8%` of 170 non-placebo) with `obs_fanout==0 & gold_fanout>0`
       - `v1_timing_placebo`: requests byte-identical to `v1_test_1.jsonl`, updates have EXACT same
         multiset of `(doc_id, old_ver, new_ver, tuple(changed_chunk_ids), change_op, change_type, regime_tag)`
         as `v1_test_1_updates.jsonl`, with ALL burst updates shifted to off-peak hours (22:00-04:59);
  5. `SCHEMA_CONTRACT.json`, `REGIME_SPEC.json`, `update_fanout_audit.json`, and `MANIFEST.json`
     100% file count & SHA-256 match.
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

V11_DIR = Path(__file__).resolve().parent
DATASET_ROOT = V11_DIR.parent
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

CORE_STREAMS = ("v1_val", "v1_test_1", "v1_test_2", "v1_test_3")
ALL_STREAMS = ("v1_val", "v1_test_1", "v1_test_2", "v1_test_3", "v1_timing_placebo")
EXPECTED_SNAPSHOT_HOURS: dict[str, int] = {
    "s0": 0,
    "s1": 24,
    "s2": 48,
    "s3": 72,
    "s4": 96,
    "s5": 120,
    "s6": 144,
    "s7": 162,
}
EXPECTED_SNAPSHOTS = tuple(EXPECTED_SNAPSHOT_HOURS.keys())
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
    "is_gap_stratum",
    "is_high_fanout_burst",
    "burst_window_id",
    "answer_impact",
    "regime_tag",
    "affected_doc_tasks",
    "affected_claim_tasks",
    "obs_doc_task_fanout",
    "obs_chunk_task_fanout",
    "obs_hot_cohort_task_fanout",
    "gold_doc_task_fanout",
    "timing_permuted_offpeak",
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
# Invariant 2: Midnight snapshots, 1,600 SQL truth, doc chain & 5 streams
# ---------------------------------------------------------------------------
def check_invariant_2() -> None:
    print("[Invariant 2] Midnight snapshots (s0..s7), 1,600 SQL truth, doc chain & all 5 streams")

    tasks = list(io.read_jsonl(DATASET_ROOT / "tasks" / "tasks.jsonl"))
    tasks_by_id = {t["task_id"]: t for t in tasks}
    truth = io.read_json(V11_DIR / "truth_by_snapshot.json")
    ridx = io.read_json(V11_DIR / "observed_retrieval_index.json")
    obs_docs = {d for v in ridx.values() for d in v["observed_doc_ids"]}

    docs_by_key: dict[tuple[str, int], dict] = {}
    for row in io.read_jsonl(V11_DIR / "docs_v1_long.jsonl"):
        k = (row["doc_id"], int(row["version"]))
        assert k not in docs_by_key, f"Duplicate doc version {k}"
        docs_by_key[k] = row

    def doc_chain_integrity():
        v1_docs = {d for d, v in docs_by_key if v == 1}
        assert len(v1_docs) == 2000, f"Expected 2000 v1 docs, got {len(v1_docs)}"
        max_ver = max(v for _, v in docs_by_key)
        assert max_ver == 12, f"Expected max doc version 12, got {max_ver}"
        active_v12 = {d for d, v in docs_by_key if v == 12}
        missing_obs = obs_docs - active_v12
        assert not missing_obs, f"obs_docs missing v1..v12 chain: {sorted(missing_obs)[:10]}"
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
        return f"{len(docs_by_key)} rows, {len(active_v12)} docs v1..v12 (100% of {len(obs_docs)} obs_docs covered), ops={dict(ops)}"

    def snapshots_sql_truth():
        snap_dir = V11_DIR / "snapshots"
        assert tuple(truth["snapshot_order"]) == EXPECTED_SNAPSHOTS
        assert sha256_file(snap_dir / "s0.sqlite") == sha256_file(DATASET_ROOT / "db" / "snapshots" / "v0.sqlite"), \
            "s0.sqlite differs from frozen v0.sqlite"
        for sid, exp_h in EXPECTED_SNAPSHOT_HOURS.items():
            sp = snap_dir / f"{sid}.sqlite"
            assert sp.is_file(), f"Missing snapshot {sp}"
            assert sha256_file(sp) == truth["snapshots"][sid]["sha256"], f"SHA mismatch on {sid}"
            got_eff = int(truth["snapshots"][sid]["effective_sec"])
            assert got_eff == exp_h * 3600, f"{sid} effective_sec={got_eff} != {exp_h*3600}"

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
        return f"8 midnight-aligned snapshots (s0..s6=00:00, s7=h162), {checked}/1600 SQL truth verified"

    def streams_and_updates_invariants():
        snap_eff = {sid: int(truth["snapshots"][sid]["effective_sec"]) for sid in EXPECTED_SNAPSHOTS}
        total_reqs = 0
        total_upds = 0
        for name in ALL_STREAMS:
            reqs = list(io.read_jsonl(V11_DIR / "streams" / f"{name}.jsonl"))
            upds = list(io.read_jsonl(V11_DIR / "updates" / f"{name}_updates.jsonl"))
            assert len(reqs) == 15_000, f"{name} reqs={len(reqs)}"
            assert len(upds) == 200, f"{name} upds={len(upds)}"
            total_reqs += len(reqs)
            total_upds += len(upds)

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
                assert sid in snap_eff and as_of_sec == snap_eff[sid]
                assert as_of_sec <= t_sec, f"Future snapshot leak on {name}/{r['req_id']}"
                latest_sid = max((s for s, e in snap_eff.items() if e <= t_sec), key=lambda s: snap_eff[s])
                assert sid == latest_sid, f"Stale snapshot binding {sid} != {latest_sid} at {t_sec}"
                snaps_seen.add(sid)

                ev = r["eval_only"]
                assert ev["truth_snapshot"] == sid
                assert ev["truth_value_hash"] == truth["tasks"][ev["task_id"]][sid]["value_hash"]
            assert snaps_seen == set(EXPECTED_SNAPSHOTS), f"{name} missing snapshots: {set(EXPECTED_SNAPSHOTS) - snaps_seen}"
            assert len(hours_seen) == 168, f"{name} hours covered={len(hours_seen)}"

            prev_u_t = -1
            doc_cur_ver: dict[str, int] = defaultdict(lambda: 1)
            doc_last_eff: dict[str, int] = {}
            ops_seen = set()
            for u in upds:
                assert not (set(u.keys()) & FORBIDDEN_TOP_LEVEL_UPD_KEYS), f"Eval key leaked to top-level update in {name}"
                ev = u["eval_only"]
                t_sec = parse_sec(u["timestamp"])
                eff_sec = parse_sec(ev["effective_at"])
                assert t_sec >= prev_u_t, f"Non-monotonic update timestamp in {name}"
                prev_u_t = t_sec
                assert eff_sec < t_sec, f"effective_at >= timestamp on {name}/{u['event_id']}"
                delay = t_sec - eff_sec
                assert delay == int(ev["notification_delay_s"]), f"Delay mismatch on {name}/{u['event_id']}"
                assert 120 <= delay <= 7200, f"Delay {delay}s outside [120, 7200] on {name}/{u['event_id']}"

                did = u["doc_id"]
                if did in doc_last_eff:
                    assert eff_sec >= doc_last_eff[did], f"Non-monotonic effective_at for {did} in {name}"
                doc_last_eff[did] = eff_sec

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

        return f"5 streams: {total_reqs} reqs, {total_upds} upds, 168h & 8 snapshots each, zero leaks"

    check("2a. docs_v1_long.jsonl v1..v12 chain, symmetric diff & 100% obs_docs coverage", doc_chain_integrity)
    check("2b. Midnight-aligned 8 snapshots (s0..s7) & 1,600 gold_sql truth hashes", snapshots_sql_truth)
    check("2c. All 5 streams monotonicity, effective_at<timestamp & online/eval isolation", streams_and_updates_invariants)


# ---------------------------------------------------------------------------
# Invariant 3: 2,400 paraphrases slot preservation, ONNX embeddings, RAG overlap
# ---------------------------------------------------------------------------
def check_invariant_3() -> None:
    print("[Invariant 3] 2,400 paraphrases slot preservation, (2400,512) ONNX embeddings & RAG overlap")

    tasks = list(io.read_jsonl(DATASET_ROOT / "tasks" / "tasks.jsonl"))
    tasks_by_id = {t["task_id"]: t for t in tasks}
    paras = list(io.read_jsonl(V11_DIR / "paraphrases_2400.jsonl"))

    def slot_preservation():
        assert len(paras) == 2400
        assert len({p["query_text"] for p in paras}) == 2400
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
                assert getattr(orig, f) == getattr(got, f), f"Slot drift on {p['paraphrase_id']} field {f}"
        assert len(by_task) == 200 and all(s == set(range(12)) for s in by_task.values())
        assert splits == Counter({"seen": 1600, "unseen_holdout": 800})
        return "2400/2400 unique & 100% slot-equivalent"

    def onnx_embeddings():
        cache_rows = be.check_model_cache(be.CACHE_DIR)
        assert all(c["ok"] for c in cache_rows), f"ONNX cache invalid: {cache_rows}"
        z = np.load(V11_DIR / "query_embeddings_v1.npz", allow_pickle=False)
        embs = z["embeddings"]
        qtexts = [str(x) for x in z["query_texts"]]
        assert embs.shape == (2400, 512) and embs.dtype == np.float32
        assert str(z["model"]) == "BAAI/bge-small-zh-v1.5"
        assert set(qtexts) == {p["query_text"] for p in paras}
        norms = np.linalg.norm(embs.astype(np.float64), axis=1)
        assert np.all(np.isfinite(embs)) and np.allclose(norms, 1.0, atol=1e-5)
        return f"shape={embs.shape} float32 L2 norm=[{norms.min():.6f},{norms.max():.6f}]"

    def shared_rag_bundles():
        bdoc = io.read_json(V11_DIR / "shared_rag_bundles.json")
        ridx = io.read_json(V11_DIR / "observed_retrieval_index.json")
        assert bdoc["zero_gold_peeking"] is True
        ov = float(bdoc["overlap_stats"]["same_domain_mean_jaccard"])
        assert 0.20 <= ov <= 0.40, f"Same-domain overlap {ov:.4f} outside [0.20, 0.40]"
        assert bdoc["overlap_stats"]["note_doc_hits_in_observed"] == 0
        for key, rec in ridx.items():
            assert len(rec["observed_rag_chunks"]) >= 4
            assert not any(d.startswith("note_") for d in rec["observed_doc_ids"])
        return f"bundles={bdoc['bundle_count']}, same-domain overlap={ov:.4f}, note_hits=0"

    check("3a. 2,400 paraphrases 100% slot preservation", slot_preservation)
    check("3b. query_embeddings_v1.npz (2400, 512) real ONNX L2-normalized", onnx_embeddings)
    check("3c. shared_rag_bundles.json & online BM25 overlap (20%-40%)", shared_rag_bundles)


# ---------------------------------------------------------------------------
# Invariant 4: Regime, anti-rigging, gap stratum & timing permutation placebo
# ---------------------------------------------------------------------------
def check_invariant_4() -> None:
    print("[Invariant 4] 5 regimes, anti-rigging, 11.8% gap stratum & timing permutation placebo")

    bdoc = io.read_json(V11_DIR / "shared_rag_bundles.json")
    bundle_docs = {d for b in bdoc["bundles"] for d in b["doc_ids"]}

    def regimes_and_anti_rigging():
        details = []
        for name in CORE_STREAMS:
            reqs = list(io.read_jsonl(V11_DIR / "streams" / f"{name}.jsonl"))
            upds = list(io.read_jsonl(V11_DIR / "updates" / f"{name}_updates.jsonl"))

            u_reg = Counter(u["eval_only"]["regime_tag"] for u in upds)
            assert u_reg == Counter({
                "placebo_codebook": 30,
                "steady_uniform": 36,
                "cold_antihot": 30,
                "etl_prepeak_burst": 56,
                "hotspot_storm_mixed": 48,
            }), f"{name} unexpected regime counts: {dict(u_reg)}"

            # 1. placebo_codebook = 30, obs=0, gold=0, neg_ctrl=True
            for pu in (u for u in upds if u["eval_only"]["regime_tag"] == "placebo_codebook"):
                ev = pu["eval_only"]
                assert ev["negative_control"] is True and ev["answer_impact"] == "unchanged"
                assert ev["obs_doc_task_fanout"] == 0 and ev["obs_chunk_task_fanout"] == 0
                assert ev["gold_doc_task_fanout"] == 0 and ev["affected_observed_query_count"] == 0
                assert ev["affected_doc_tasks"] == [] and ev["affected_claim_tasks"] == []

            # 2. steady_uniform = 36 (Days 0-1), low/mid obs_fanout, zero high bursts
            for su in (u for u in upds if u["eval_only"]["regime_tag"] == "steady_uniform"):
                ev = su["eval_only"]
                assert not ev["is_high_fanout_burst"], f"{name} steady_uniform has high burst"
                assert 0 <= ev["hour_idx"] < 48 or ev["day_idx"] <= 2
                if not ev["is_gap_stratum"]:
                    assert 1 <= ev["obs_doc_task_fanout"] <= 15, f"{name} steady obs_fanout={ev['obs_doc_task_fanout']}"
                    assert su["doc_id"] not in bundle_docs

            # 3. cold_antihot = 30 (Day 2), STRICTLY hot_cohort obs_fanout == 0, obs <= 3, no bundles
            for cu in (u for u in upds if u["eval_only"]["regime_tag"] == "cold_antihot"):
                ev = cu["eval_only"]
                assert ev["obs_hot_cohort_task_fanout"] == 0, f"{name} cold_antihot hot leak on {cu['doc_id']}"
                assert 1 <= ev["obs_doc_task_fanout"] <= 3, f"{name} cold_antihot obs={ev['obs_doc_task_fanout']}"
                assert cu["doc_id"] not in bundle_docs, f"{name} cold_antihot bundle doc {cu['doc_id']}"

            # 4. etl_prepeak_burst = 56 (Days 3-4), >=16 high-fanout observed bursts notifying pre-peak
            etls = [u for u in upds if u["eval_only"]["regime_tag"] == "etl_prepeak_burst"]
            etl_hi = [u for u in etls if u["eval_only"]["is_high_fanout_burst"]]
            assert len(etl_hi) >= 16, f"{name} etl_hi={len(etl_hi)}"
            for eu in etl_hi:
                ev = eu["eval_only"]
                assert ev["obs_doc_task_fanout"] >= 10 and ev["obs_chunk_task_fanout"] > 0, \
                    f"{name} etl_hi weak obs on {eu['doc_id']}: {ev['obs_doc_task_fanout']}/{ev['obs_chunk_task_fanout']}"
                ts_s = parse_sec(eu["timestamp"])
                sod = ts_s % 86400
                # Must notify BEFORE 09:00 (32400) or BEFORE 14:00 (50400)
                assert (8 * 3600 + 900 <= sod < 9 * 3600) or (13 * 3600 + 900 <= sod < 14 * 3600), \
                    f"{name} etl_hi notify outside pre-peak window: {eu['timestamp']}"

            # 5. hotspot_storm_mixed = 48 (Days 5-6), >=12 high-fanout bursts + balanced low/high rho
            storms = [u for u in upds if u["eval_only"]["regime_tag"] == "hotspot_storm_mixed"]
            storm_hi = [u for u in storms if u["eval_only"]["is_high_fanout_burst"]]
            assert len(storm_hi) >= 12, f"{name} storm_hi={len(storm_hi)}"
            for su in storm_hi:
                ev = su["eval_only"]
                assert ev["obs_doc_task_fanout"] >= 10 and ev["obs_chunk_task_fanout"] > 0
            st_hi_rho = sum(1 for u in storms if u["eval_only"]["max_rho"] >= 0.5)
            st_lo_rho = sum(1 for u in storms if 0.0 < u["eval_only"]["max_rho"] < 0.5)
            assert st_hi_rho >= 8 and st_lo_rho >= 8, f"{name} storm rho imbalance: hi={st_hi_rho}, lo={st_lo_rho}"

            # 6. Honest Gap Stratum = exactly 20 (20/170 = 11.8%) with obs_fanout==0 & gold_fanout>0
            gaps = [u for u in upds if u["eval_only"]["is_gap_stratum"]]
            assert len(gaps) == 20, f"{name} gap_stratum={len(gaps)} != 20"
            for gu in gaps:
                ev = gu["eval_only"]
                assert ev["obs_doc_task_fanout"] == 0 and ev["gold_doc_task_fanout"] > 0
                assert ev["negative_control"] is False

            # 7. Style split & hard negatives preserved
            style_splits = Counter(r["eval_only"]["style_split"] for r in reqs)
            assert style_splits["seen"] > 0 and style_splits["unseen_holdout"] > 0
            early_unseen = sum(
                1 for r in reqs
                if r["eval_only"]["hour_idx"] < 96 and r["eval_only"]["style_split"] == "unseen_holdout"
            )
            assert early_unseen == 0
            hard_negs = sum(1 for r in reqs if r["eval_only"]["is_hard_negative_sibling"])
            assert hard_negs >= 500
            details.append(f"{name}:gap=20,etl_hi={len(etl_hi)},storm_hi={len(storm_hi)},rho={st_hi_rho}/{st_lo_rho}")
        return "; ".join(details)

    def timing_permutation_placebo():
        # Requests byte-identical to v1_test_1.jsonl
        sha_t1 = sha256_file(V11_DIR / "streams" / "v1_test_1.jsonl")
        sha_tp = sha256_file(V11_DIR / "streams" / "v1_timing_placebo.jsonl")
        assert sha_t1 == sha_tp, "v1_timing_placebo.jsonl requests differ from v1_test_1.jsonl"

        u_t1 = list(io.read_jsonl(V11_DIR / "updates" / "v1_test_1_updates.jsonl"))
        u_tp = list(io.read_jsonl(V11_DIR / "updates" / "v1_timing_placebo_updates.jsonl"))
        assert len(u_t1) == len(u_tp) == 200

        def _sig(u: dict[str, Any]) -> tuple:
            ev = u["eval_only"]
            return (
                u["doc_id"],
                int(u["old_ver"]),
                int(u["new_ver"]),
                tuple(u["changed_chunk_ids"]),
                u["change_op"],
                u["change_type"],
                ev["regime_tag"],
                bool(ev["is_gap_stratum"]),
                bool(ev["is_high_fanout_burst"]),
                int(ev["obs_doc_task_fanout"]),
                int(ev["gold_doc_task_fanout"]),
            )

        assert Counter(_sig(u) for u in u_t1) == Counter(_sig(u) for u in u_tp), \
            "v1_timing_placebo update multiset differs from v1_test_1"

        offpeak_hods = {22, 23, 0, 1, 2, 3, 4}
        shifted = 0
        for u in u_tp:
            ev = u["eval_only"]
            if ev["regime_tag"] in ("etl_prepeak_burst", "hotspot_storm_mixed"):
                hod = int(ev["hour_idx"]) % 24
                assert hod in offpeak_hods, f"Timing placebo burst update not off-peak: hod={hod}"
                shifted += 1
        assert shifted == 104, f"Expected 104 shifted burst updates, got {shifted}"
        return f"req SHA exact match, 200/200 update multiset exact match, {shifted} burst updates in off-peak 22:00-04:59"

    check("4a. All 5 regimes, anti-rigging & 20-update (11.8%) honest gap stratum", regimes_and_anti_rigging)
    check("4b. Timing permutation placebo (`v1_timing_placebo`) exact multiset & off-peak shift", timing_permutation_placebo)


# ---------------------------------------------------------------------------
# Invariant 5: SCHEMA_CONTRACT, REGIME_SPEC, audit & MANIFEST.json SHA-256
# ---------------------------------------------------------------------------
def check_invariant_5() -> None:
    print("[Invariant 5] SCHEMA_CONTRACT.json, REGIME_SPEC.json, update_fanout_audit.json & MANIFEST.json")

    def contract_and_spec():
        sc = io.read_json(V11_DIR / "SCHEMA_CONTRACT.json")
        assert sc["dataset_id"] == "v1_long_v11"
        assert sc["pool_working_set_ref"] == {"resp": 800, "act": 80, "plan": 32, "rag": 300}
        assert "v1_timing_placebo" in sc["streams"]
        assert sc["snapshot_schedule_hours"] == EXPECTED_SNAPSHOT_HOURS

        rs = io.read_json(V11_DIR / "REGIME_SPEC.json")
        body = {k: v for k, v in rs.items() if k != "spec_sha256"}
        calc_sha = io.sha256_text(json.dumps(body, ensure_ascii=False, sort_keys=True, separators=(",", ":")))
        assert rs["spec_sha256"] == calc_sha, "REGIME_SPEC.json self-SHA mismatch"

        aud = io.read_json(V11_DIR / "update_fanout_audit.json")
        assert aud["offline_only"] is True
        assert set(aud["streams"].keys()) == set(ALL_STREAMS)
        return f"contract v{sc['schema_version']}, REGIME_SPEC SHA verified, 5 streams audited"

    def manifest_check():
        mpath = V11_DIR / "MANIFEST.json"
        assert mpath.is_file(), "Missing MANIFEST.json"
        manifest = io.read_json(mpath)
        files = manifest["files"]
        required_files = {
            "build_v1_long_v11.py",
            "verify_v1_long_v11.py",
            "paraphrases_2400.jsonl",
            "query_embeddings_v1.npz",
            "query_embeddings_v1.meta.json",
            "shared_rag_bundles.json",
            "observed_retrieval_index.json",
            "truth_by_snapshot.json",
            "docs_v1_long.jsonl",
            "SCHEMA_CONTRACT.json",
            "REGIME_SPEC.json",
            "update_fanout_audit.json",
            *(f"snapshots/{s}.sqlite" for s in EXPECTED_SNAPSHOTS),
            *(f"streams/{n}.jsonl" for n in ALL_STREAMS),
            *(f"updates/{n}_updates.jsonl" for n in ALL_STREAMS),
        }
        missing = required_files - set(files.keys())
        assert not missing, f"MANIFEST.json missing required artifacts: {sorted(missing)}"

        # Ensure EVERY non-manifest file on disk is accounted for in MANIFEST.json
        disk_files = {
            p.relative_to(V11_DIR).as_posix()
            for p in V11_DIR.rglob("*")
            if p.is_file()
            and p.relative_to(V11_DIR).as_posix() != "MANIFEST.json"
            and "__pycache__" not in p.parts
            and not p.name.endswith(".tmp")
        }
        assert disk_files == set(files.keys()), (
            f"Disk vs MANIFEST mismatch: extra={sorted(disk_files - set(files))}, missing={sorted(set(files) - disk_files)}"
        )
        assert int(manifest["file_count"]) == len(files)

        for rel, meta in sorted(files.items()):
            p = V11_DIR / rel
            assert p.is_file(), f"Manifest file missing on disk: {rel}"
            assert p.stat().st_size == meta["size_bytes"], f"Size mismatch on {rel}"
            got_sha = sha256_file(p)
            assert got_sha == meta["sha256"], f"SHA-256 mismatch on {rel}: {got_sha} != {meta['sha256']}"
        return f"{len(files)}/{len(files)} files 100% count, size & SHA-256 verified"

    check("5a. SCHEMA_CONTRACT.json, REGIME_SPEC.json & update_fanout_audit.json", contract_and_spec)
    check("5b. MANIFEST.json 100% completeness, file count & SHA-256 match", manifest_check)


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
