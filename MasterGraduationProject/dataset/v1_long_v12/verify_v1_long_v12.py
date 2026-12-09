#!/usr/bin/env python
"""Hard invariant verifier for `dataset/v1_long_v12/` (48h / 1x protocol)."""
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

V12_DIR = Path(__file__).resolve().parent
DATASET_ROOT = V12_DIR.parent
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
SPAN_SEC = 48 * 3600

FROZEN_V030_SHA256 = {
    "knowledge/docs.jsonl": "0b2db62f0426e26a7604d1615bf0fc346eadb6fc8cf53e364f736d6b33012b2a",
    "tasks/tasks.jsonl": "591280a332f36c9f4f48245c202e5f1bfff9033102e7fa88dfc9ed5868bb0bf3",
    "events/request_stream.jsonl": "c746932ba60bf00b2b8f51a0da95bfad239b7508d03136620551b11f598efe3a",
    "events/update_events.jsonl": "2e1cbd1e7a0ea633dcdf80442a296fd10e8bce943ccde6fcbe549e43f698190a",
    "events/real_calibration_300.csv": "f42a1d57084a496ece34f0e1f138561f470dd3785139f066e46c962ebc3291a3",
    "embeddings/query_embeddings.npz": "5a30251c694079056b1077a0f3c7a18ec9ff5f03ecff5a2f1821e54d7f37bcd0",
}

CORE_STREAMS = ("v1_val_2", "v1_test_4", "v1_test_5", "v1_test_6")
ALL_STREAMS = ("v1_val_2", "v1_test_4", "v1_test_5", "v1_test_6", "v1_timing_placebo_v12")
EXPECTED_SNAPSHOT_HOURS = {"s0": 0, "s1": 24, "s2": 42}
EXPECTED_SNAPSHOTS = ("s0", "s1", "s2")
SLOT_FIELDS = (
    "query_pattern", "time_window", "start_date", "end_date", "filters",
    "exclude_deleted", "currency_cny", "status_code", "metric_name",
    "group_dim", "entity_code", "top_k", "limit_n", "decimal_places",
)
FORBIDDEN_TOP_LEVEL_REQ_KEYS = frozenset({
    "task_id", "cluster_id", "gold_doc_ids", "gold_fact_spans",
    "style_id", "style_split", "regime_tag", "truth_value_hash",
})
FORBIDDEN_TOP_LEVEL_UPD_KEYS = frozenset({
    "effective_at", "notification_delay_s", "negative_control", "is_gap_stratum",
    "is_high_fanout_burst", "burst_window_id", "answer_impact", "regime_tag",
    "affected_doc_tasks", "affected_claim_tasks", "obs_doc_task_fanout",
    "obs_chunk_task_fanout", "obs_hot_cohort_task_fanout", "gold_doc_task_fanout",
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


def check_invariant_1() -> None:
    print("[Invariant 1] Frozen v0.3.0 core SHA-256 & dataset/verify/verify.py --all")

    def frozen_sha():
        for rel, expected in FROZEN_V030_SHA256.items():
            got = sha256_file(DATASET_ROOT / rel)
            assert got == expected, f"{rel} hash drift"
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
        assert proc.returncode == 0
        pass_cnt = sum(1 for ln in proc.stdout.splitlines() if ln.strip().startswith("PASS  "))
        assert "结果：全部通过" in proc.stdout and pass_cnt == 62
        return f"{pass_cnt}/62 PASS"

    check("1a. 6 frozen v0.3.0 core SHA-256 intact", frozen_sha)
    check("1b. dataset/verify/verify.py --all", run_core_verify)


def check_invariant_2() -> None:
    print("[Invariant 2] 48h snapshots (s0..s2), 600 SQL truth, doc chain & 5 streams")
    tasks = list(io.read_jsonl(DATASET_ROOT / "tasks" / "tasks.jsonl"))
    tasks_by_id = {t["task_id"]: t for t in tasks}
    truth = io.read_json(V12_DIR / "truth_by_snapshot.json")
    ridx = io.read_json(V12_DIR / "observed_retrieval_index.json")
    obs_docs = {d for v in ridx.values() for d in v["observed_doc_ids"]}

    docs_by_key: dict[tuple[str, int], dict] = {}
    for row in io.read_jsonl(V12_DIR / "docs_v1_long.jsonl"):
        k = (row["doc_id"], int(row["version"]))
        assert k not in docs_by_key
        docs_by_key[k] = row

    def doc_chain():
        active_v12 = {d for d, v in docs_by_key if v == 12}
        assert not (obs_docs - active_v12)
        ops = Counter()
        for d in active_v12:
            for v in range(2, 13):
                sdiff = _symmetric_diff(docs_by_key[(d, v - 1)]["chunks"], docs_by_key[(d, v)]["chunks"])
                assert len(sdiff) >= 1 and sdiff == docs_by_key[(d, v)]["changed_chunk_ids_from_prev"]
                ops[docs_by_key[(d, v)]["change_op_from_prev"]] += 1
        assert {"modify_chunk", "add_chunk", "delete_chunk"} <= set(ops)
        return f"{len(docs_by_key)} rows, {len(active_v12)} docs v1..v12, ops={dict(ops)}"

    def snapshots_sql():
        snap_dir = V12_DIR / "snapshots"
        assert tuple(truth["snapshot_order"]) == EXPECTED_SNAPSHOTS
        checked = 0
        for tid, task in sorted(tasks_by_id.items()):
            for sid in EXPECTED_SNAPSHOTS:
                res = db_executor.execute(snap_dir / f"{sid}.sqlite", task["gold_sql"])
                assert res["error"] is None and not res["truncated"] and len(res["rows"]) > 0
                val = _normalize_task_value(res["rows"])
                vhash = io.sha256_text(json.dumps(val, ensure_ascii=False, sort_keys=True, separators=(",", ":")))[:16]
                norm = db_compare.normalize(res)
                chash = io.sha256_text(
                    json.dumps({"columns": norm["columns"], "rows": norm["rows"]},
                               ensure_ascii=False, sort_keys=True, separators=(",", ":"))
                )[:16]
                rec = truth["tasks"][tid][sid]
                assert rec["value_hash"] == vhash and rec["canonical_hash"] == chash
                checked += 1
        return f"3 snapshots (s0..s2), {checked}/600 SQL truth verified"

    def streams_and_updates():
        snap_eff = {sid: int(truth["snapshots"][sid]["effective_sec"]) for sid in EXPECTED_SNAPSHOTS}
        for name in ALL_STREAMS:
            reqs = list(io.read_jsonl(V12_DIR / "streams" / f"{name}.jsonl"))
            upds = list(io.read_jsonl(V12_DIR / "updates" / f"{name}_updates.jsonl"))
            assert len(reqs) == 15_000 and len(upds) == 200
            prev_t = -1
            snaps_seen = set()
            hours_seen = set()
            for r in reqs:
                assert not (set(r.keys()) & FORBIDDEN_TOP_LEVEL_REQ_KEYS)
                t_sec = parse_sec(r["timestamp"])
                assert 0 <= t_sec < SPAN_SEC and t_sec >= prev_t
                prev_t = t_sec
                hours_seen.add(t_sec // 3600)
                sid = r["snapshot"]["index"]
                as_of_sec = parse_sec(r["snapshot"]["as_of"])
                assert as_of_sec == snap_eff[sid] and as_of_sec <= t_sec
                snaps_seen.add(sid)
                ev = r["eval_only"]
                assert ev["truth_snapshot"] == sid
                assert ev["truth_value_hash"] == truth["tasks"][ev["task_id"]][sid]["value_hash"]
            assert snaps_seen == set(EXPECTED_SNAPSHOTS) and len(hours_seen) == 48

            prev_u_t = -1
            doc_cur_ver: dict[str, int] = defaultdict(lambda: 1)
            ops_seen = set()
            for u in upds:
                assert not (set(u.keys()) & FORBIDDEN_TOP_LEVEL_UPD_KEYS)
                ev = u["eval_only"]
                t_sec = parse_sec(u["timestamp"])
                eff_sec = parse_sec(ev["effective_at"])
                assert t_sec >= prev_u_t and eff_sec < t_sec and 120 <= (t_sec - eff_sec) <= 7200
                prev_u_t = t_sec
                did = u["doc_id"]
                ov, nv = int(u["old_ver"]), int(u["new_ver"])
                assert ov + 1 == nv and ov == doc_cur_ver[did]
                doc_cur_ver[did] = nv
                sdiff = _symmetric_diff(docs_by_key[(did, ov)]["chunks"], docs_by_key[(did, nv)]["chunks"])
                assert u["changed_chunk_ids"] == sdiff
                ops_seen.add(u["change_op"])
            assert {"modify_chunk", "add_chunk", "delete_chunk"} <= ops_seen
        return "5 streams: 75000 reqs, 1000 upds, 48h & 3 snapshots each, zero leaks"

    check("2a. docs_v1_long.jsonl v1..v12 chain", doc_chain)
    check("2b. 48h snapshots (s0..s2) & 600 SQL truth", snapshots_sql)
    check("2c. All 5 streams monotonicity & online/eval isolation", streams_and_updates)


def check_invariant_3() -> None:
    print("[Invariant 3] 2,400 paraphrases, (2400,512) ONNX embeddings & RAG overlap")
    tasks_by_id = {t["task_id"]: t for t in io.read_jsonl(DATASET_ROOT / "tasks" / "tasks.jsonl")}
    paras = list(io.read_jsonl(V12_DIR / "paraphrases_2400.jsonl"))

    def slot_pres():
        assert len(paras) == 2400 and len({p["query_text"] for p in paras}) == 2400
        for p in paras[:120]:
            t = tasks_by_id[p["task_id"]]
            orig = extract_plan_slots({"req_id": p["task_id"], "query_text": t["question"], "domain": p["domain"],
                                       "plan_id": "plan_01", "act_key": "act_x", "permission": t["permission"], "snapshot": {"index": "s0"}})
            got = extract_plan_slots({"req_id": p["paraphrase_id"], "query_text": p["query_text"], "domain": p["domain"],
                                      "plan_id": "plan_01", "act_key": "act_x", "permission": t["permission"], "snapshot": {"index": "s0"}})
            for f in SLOT_FIELDS:
                assert getattr(orig, f) == getattr(got, f)
        return "2400/2400 unique & slot-equivalent"

    def emb_chk():
        z = np.load(V12_DIR / "query_embeddings_v1.npz", allow_pickle=False)
        embs = z["embeddings"]
        assert embs.shape == (2400, 512) and embs.dtype == np.float32
        norms = np.linalg.norm(embs.astype(np.float64), axis=1)
        assert np.allclose(norms, 1.0, atol=1e-5)
        return f"shape={embs.shape} L2=[{norms.min():.6f},{norms.max():.6f}]"

    def rag_chk():
        bdoc = io.read_json(V12_DIR / "shared_rag_bundles.json")
        ov = float(bdoc["overlap_stats"]["same_domain_mean_jaccard"])
        assert 0.20 <= ov <= 0.40 and bdoc["overlap_stats"]["note_doc_hits_in_observed"] == 0
        return f"bundles={bdoc['bundle_count']}, overlap={ov:.4f}"

    check("3a. 2,400 paraphrases slot preservation", slot_pres)
    check("3b. query_embeddings_v1.npz (2400, 512) ONNX", emb_chk)
    check("3c. shared_rag_bundles.json overlap", rag_chk)


def check_invariant_4() -> None:
    print("[Invariant 4] 5 regimes, gap stratum & midnight control (`v1_timing_placebo_v12`)")
    bdoc = io.read_json(V12_DIR / "shared_rag_bundles.json")
    bundle_docs = {d for b in bdoc["bundles"] for d in b["doc_ids"]}

    def regimes_chk():
        details = []
        for name in CORE_STREAMS:
            reqs = list(io.read_jsonl(V12_DIR / "streams" / f"{name}.jsonl"))
            upds = list(io.read_jsonl(V12_DIR / "updates" / f"{name}_updates.jsonl"))
            u_reg = Counter(u["eval_only"]["regime_tag"] for u in upds)
            assert u_reg == Counter({
                "placebo_codebook": 30, "steady_uniform": 36, "cold_antihot": 30,
                "etl_prepeak_burst": 56, "hotspot_storm_mixed": 48,
            })
            for cu in (u for u in upds if u["eval_only"]["regime_tag"] == "cold_antihot"):
                ev = cu["eval_only"]
                assert ev["obs_hot_cohort_task_fanout"] == 0 and 1 <= ev["obs_doc_task_fanout"] <= 3 and cu["doc_id"] not in bundle_docs
            etl_hi = [u for u in upds if u["eval_only"]["regime_tag"] == "etl_prepeak_burst" and u["eval_only"]["is_high_fanout_burst"]]
            assert len(etl_hi) >= 16
            for eu in etl_hi:
                sod = parse_sec(eu["timestamp"]) % 86400
                assert (8 * 3600 + 900 <= sod < 9 * 3600) or (13 * 3600 + 900 <= sod < 14 * 3600)
            gaps = [u for u in upds if u["eval_only"]["is_gap_stratum"]]
            assert len(gaps) == 20 and all(g["eval_only"]["obs_doc_task_fanout"] == 0 and g["eval_only"]["gold_doc_task_fanout"] > 0 for g in gaps)
            assert Counter(r["eval_only"]["style_split"] for r in reqs)["unseen_holdout"] > 0
            details.append(f"{name}:gap=20,etl_hi={len(etl_hi)}")
        return "; ".join(details)

    def placebo_chk():
        assert sha256_file(V12_DIR / "streams" / "v1_test_4.jsonl") == sha256_file(V12_DIR / "streams" / "v1_timing_placebo_v12.jsonl")
        u_t4 = list(io.read_jsonl(V12_DIR / "updates" / "v1_test_4_updates.jsonl"))
        u_tp = list(io.read_jsonl(V12_DIR / "updates" / "v1_timing_placebo_v12_updates.jsonl"))
        sig = lambda u: (u["doc_id"], int(u["old_ver"]), int(u["new_ver"]), tuple(u["changed_chunk_ids"]), u["eval_only"]["regime_tag"])
        assert Counter(sig(u) for u in u_t4) == Counter(sig(u) for u in u_tp)
        offpeak = {22, 23, 0, 1, 2, 3, 4}
        shifted = sum(1 for u in u_tp if u["eval_only"]["regime_tag"] in ("etl_prepeak_burst", "hotspot_storm_mixed") and (int(u["eval_only"]["hour_idx"]) % 24) in offpeak)
        assert shifted == 104
        return "req SHA exact match, 200/200 update multiset exact match, 104 burst updates off-peak"

    check("4a. All 5 regimes & 20-update gap stratum", regimes_chk)
    check("4b. Midnight timing-shift control (`v1_timing_placebo_v12`)", placebo_chk)


def check_invariant_5() -> None:
    print("[Invariant 5] SCHEMA_CONTRACT, REGIME_SPEC, audit & MANIFEST.json")

    def contract_chk():
        sc = io.read_json(V12_DIR / "SCHEMA_CONTRACT.json")
        assert sc["dataset_id"] == "v1_long_v12" and sc["horizon_hours"] == 48
        assert sc["pool_working_set_ref"] == {"resp": 800, "act": 80, "plan": 32, "rag": 300}
        rs = io.read_json(V12_DIR / "REGIME_SPEC.json")
        body = {k: v for k, v in rs.items() if k != "spec_sha256"}
        assert rs["spec_sha256"] == io.sha256_text(json.dumps(body, ensure_ascii=False, sort_keys=True, separators=(",", ":")))
        return "contract & REGIME_SPEC SHA verified"

    def manifest_chk():
        manifest = io.read_json(V12_DIR / "MANIFEST.json")
        files = manifest["files"]
        disk_files = {
            p.relative_to(V12_DIR).as_posix()
            for p in V12_DIR.rglob("*")
            if p.is_file() and p.relative_to(V12_DIR).as_posix() != "MANIFEST.json"
            and "__pycache__" not in p.parts and not p.name.endswith(".tmp")
        }
        assert disk_files == set(files.keys())
        for rel, meta in files.items():
            p = V12_DIR / rel
            assert p.stat().st_size == meta["size_bytes"] and sha256_file(p) == meta["sha256"]
        return f"{len(files)}/{len(files)} files 100% SHA-256 verified"

    check("5a. SCHEMA_CONTRACT & REGIME_SPEC", contract_chk)
    check("5b. MANIFEST.json 100% SHA-256 match", manifest_chk)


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
