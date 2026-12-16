"""Runner for Fifth-Draft Exp 3: controlled audit, live autonomous smoke/full, and short streams."""
from __future__ import annotations

import argparse
import csv
import json
import os
import statistics
import sys
import time
from pathlib import Path
from typing import Any

EXP_DIR = Path(__file__).resolve().parent
DATASET_DIR = EXP_DIR.parents[1]
if str(EXP_DIR) not in sys.path:
    sys.path.insert(0, str(EXP_DIR))

import exp3_engine as eng  # noqa: E402


def _load_dataset() -> tuple[dict[str, Any], list[dict[str, Any]], dict[str, list[dict[str, Any]]], dict[str, dict[str, Any]]]:
    contract = json.loads((EXP_DIR / "SCHEMA_CONTRACT.json").read_text(encoding="utf-8"))
    docs_v0 = [
        json.loads(line)
        for line in (EXP_DIR / "docs" / "docs_v0.jsonl").read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    docs_by_eid: dict[str, list[dict[str, Any]]] = {}
    for line in (EXP_DIR / "docs" / "docs_events.jsonl").read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        row = json.loads(line)
        docs_by_eid.setdefault(row["event_id"], []).append(row)

    events: dict[str, dict[str, Any]] = {}
    for i in range(1, 19):
        eid = f"E{i:02d}"
        events[eid] = json.loads((EXP_DIR / "events" / f"{eid}.json").read_text(encoding="utf-8"))
    return contract, docs_v0, docs_by_eid, events


def _dataset_sha256() -> str:
    import hashlib
    h = hashlib.sha256()
    for p in sorted([EXP_DIR / "SCHEMA_CONTRACT.json", EXP_DIR / "short_streams.json", *sorted((EXP_DIR / "events").glob("E*.json"))]):
        h.update(p.name.encode("utf-8"))
        h.update(p.read_bytes())
    return h.hexdigest()[:16]


def _score_run(
    res: dict[str, Any],
    eval_only: dict[str, Any],
    *,
    use_base_truth: bool = False,
    base_rag_expected: dict[str, list[str]] | None = None,
    v0_doc_ids: set[str] | None = None,
) -> dict[str, Any]:
    """Evaluate SQL truth hashes (strict 1-to-1 matching), RAG coverage, and call breakdown strictly post-hoc."""
    sql_res = res["sql_results"]
    rag_res = res["rag_results"]

    truth_rows = eval_only["truth_v0"] if use_base_truth else eval_only["truth_target"]
    exp_truth = {t["step_id"]: t["result_hash"] for t in truth_rows}
    exp_rows_hash = {t["step_id"]: eng.sha256_json(t["rows"]) for t in truth_rows}
    sql_matched = 0
    sql_missing: list[str] = []
    sql_mismatched: list[str] = []

    actual_hashes_by_id = {
        sid: eng.sha256_json({"columns": out["columns"], "rows": out["rows"]})
        for sid, out in sql_res.items()
    }
    actual_rows_by_id = {
        sid: eng.sha256_json(out["rows"])
        for sid, out in sql_res.items()
    }

    consumed_actual: set[str] = set()
    unmatched_exp: list[str] = []
    # Pass 1: exact step_id match first (consumes matching actual step)
    for sid in exp_truth:
        thash = exp_truth[sid]
        rhash = exp_rows_hash[sid]
        if sid in sql_res and (actual_hashes_by_id[sid] == thash or actual_rows_by_id[sid] == rhash):
            sql_matched += 1
            consumed_actual.add(sid)
        else:
            unmatched_exp.append(sid)

    # Pass 2: strictly 1-to-1 fallback over unconsumed actual outputs (full hash first, then rows hash)
    for sid in unmatched_exp:
        thash = exp_truth[sid]
        rhash = exp_rows_hash[sid]
        cand_exact = next((a for a in sorted(sql_res) if a not in consumed_actual and actual_hashes_by_id[a] == thash), None)
        cand_rows = None if cand_exact is not None else next(
            (a for a in sorted(sql_res) if a not in consumed_actual and actual_rows_by_id[a] == rhash), None
        )
        chosen = cand_exact if cand_exact is not None else cand_rows
        if chosen is not None:
            sql_matched += 1
            consumed_actual.add(chosen)
        elif sid not in sql_res:
            sql_missing.append(sid)
        else:
            sql_mismatched.append(sid)

    exp_rag_hits = base_rag_expected if (use_base_truth and base_rag_expected is not None) else eval_only["expected_doc_hits_target"]
    rag_covered = 0
    consumed_rag: set[str] = set()
    unmatched_rag_exp: list[str] = []
    # Strict 1-to-1 RAG step matching: Pass 1 exact step_id, Pass 2 unconsumed fallback
    for sid, expected_docs in exp_rag_hits.items():
        if sid in rag_res and set(expected_docs).issubset(set(rag_res[sid].get("doc_ids", []))):
            rag_covered += 1
            consumed_rag.add(sid)
        else:
            unmatched_rag_exp.append(sid)
    for sid in unmatched_rag_exp:
        expected_docs = exp_rag_hits[sid]
        cand = next(
            (
                a
                for a in sorted(rag_res)
                if a not in consumed_rag and set(expected_docs).issubset(set(rag_res[a].get("doc_ids", [])))
            ),
            None,
        )
        if cand is not None:
            rag_covered += 1
            consumed_rag.add(cand)

    non_base_docs: list[str] = []
    if use_base_truth and v0_doc_ids is not None:
        non_base_docs = sorted({d for r in rag_res.values() for d in r.get("doc_ids", []) if d not in v0_doc_ids})

    rag_exec_cnt = len(res["log"]["rag_executed"])
    sql_exec_cnt = len(res["log"]["sql_executed"])
    total_calls = rag_exec_cnt + sql_exec_cnt
    quality_pass = (sql_matched == len(exp_truth)) and (rag_covered == len(exp_rag_hits)) and (not non_base_docs)
    sql_step_summaries = {
        sid: {"result_hash": actual_hashes_by_id[sid], "rows_hash": actual_rows_by_id[sid]}
        for sid in sorted(sql_res)
    }
    rag_step_doc_ids = {
        sid: sorted(set(r.get("doc_ids", [])))
        for sid, r in sorted(rag_res.items())
    }
    return {
        "quality_pass": quality_pass,
        "sql_matched": sql_matched,
        "sql_total": len(exp_truth),
        "sql_missing": sql_missing,
        "sql_mismatched": sql_mismatched,
        "rag_covered": rag_covered,
        "rag_total": len(exp_rag_hits),
        "non_base_docs": non_base_docs,
        "rag_calls": rag_exec_cnt,
        "sql_calls": sql_exec_cnt,
        "total_calls": total_calls,
        "reused_rag": len(res["log"]["rag_reused"]),
        "reused_sql": len(res["log"]["sql_reused"]),
        "fallbacks": res["log"]["fallbacks"],
        "sql_step_summaries": sql_step_summaries,
        "rag_step_doc_ids": rag_step_doc_ids,
    }


def _check_boundary_suite(executor_obj: eng.Exp3Executor, contract: dict[str, Any], events: dict[str, Any]) -> list[dict[str, Any]]:
    bc = json.loads((EXP_DIR / "boundary_checks.json").read_text(encoding="utf-8"))["checks"]
    results = []
    for item in bc:
        cid = item["check_id"]
        if cid == "BC01":
            ov = events["E04"]["online_visible"]
            r_darp = executor_obj.run_event(online_visible=ov, arm="DARP", mode="controlled")
            passed = len(r_darp["log"]["rag_executed"]) == 0
            results.append({"check_id": cid, "passed": passed, "detail": f"DARP rag_executed={len(r_darp['log']['rag_executed'])}"})
        elif cid == "BC02":
            ov = events["E01"]["online_visible"]
            r_darp = executor_obj.run_event(online_visible=ov, arm="DARP", mode="controlled")
            passed = len(r_darp["log"]["sql_executed"]) == 0
            results.append({"check_id": cid, "passed": passed, "detail": f"DARP sql_executed={len(r_darp['log']['sql_executed'])}"})
        elif cid == "BC03":
            ov = events["E03"]["online_visible"]
            r_darp = executor_obj.run_event(online_visible=ov, arm="DARP", mode="controlled")
            passed = len(r_darp["log"]["sql_executed"]) == 3
            results.append({"check_id": cid, "passed": passed, "detail": f"E03 all sql recomputed={len(r_darp['log']['sql_executed'])}"})
        elif cid == "BC04":
            passed = not executor_obj.retriever.matches_filter(
                {"permission": item["cached_permission"]}, {"permission": item["required_permission"]}
            )
            results.append({"check_id": cid, "passed": passed, "detail": "tightened permission reuse blocked"})
        elif cid == "BC05":
            ov16 = events["E16"]["online_visible"]
            ok_or, _ = eng.statically_provable_partition(
                item["sql_sample"], {"table": "fact_invoices", "partition_col": "date_month", "partition_val": "2024-04"},
                contract, ov16["base_version_catalog"], ov16["target_version_catalog"], ov16["notification"]
            )
            passed = not ok_or
            results.append({"check_id": cid, "passed": passed, "detail": "OR/multi-month query fell back to table-level invalidation"})
        elif cid == "BC06":
            _, err = eng.executor.analyze(item["forbidden_sql_sample"])
            passed = err is not None
            results.append({"check_id": cid, "passed": passed, "detail": f"write op blocked: {err}"})
    return results


def _remote_timings(record, gpu04=True):
    """Label real client times separately from local component measurements."""
    for key in list(record):
        if key.endswith(("local_rag_ms", "local_sql_ms")):
            record[key.replace("local_", "remote_")] = record.pop(key)
    record["tool_backend"] = "gpu04-scale" if gpu04 == "scale" else "gpu04"


def _make_executor(contract, docs_v0, docs_by_eid, use_onnx, gpu04, out_dir, client=None):
    if gpu04:
        from gpu04_client import RemoteExecutor, RemoteTools
        cls, retriever = RemoteExecutor, RemoteTools(out_dir, scale=gpu04 == "scale")
    else:
        cls, retriever = eng.Exp3Executor, eng.MetadataFilteredRetriever(use_onnx=use_onnx)
    return cls(contract=contract, docs_v0=docs_v0, docs_by_eid=docs_by_eid,
               retriever=retriever, llm_client=client)


def run_controlled(out_dir: Path, use_onnx: bool = True, gpu04: bool | str = False) -> None:
    contract, docs_v0, docs_by_eid, events = _load_dataset()
    exec_obj = _make_executor(contract, docs_v0, docs_by_eid, use_onnx, gpu04, out_dir)

    out_dir.mkdir(parents=True, exist_ok=True)
    rows = []
    raw_logs = []
    for eid in sorted(events.keys()):
        ev = events[eid]
        ov = ev["online_visible"]
        eo = ev["eval_only"]
        arm_scores: dict[str, dict[str, Any]] = {}
        for arm in eng.ARMS_ALL:
            res = exec_obj.run_event(online_visible=ov, arm=arm, mode="controlled")
            sc = _score_run(res, eo)
            if gpu04:
                _remote_timings(res["log"], gpu04)
            arm_scores[arm] = {**sc, "wall_ms": res["total_wall_ms"], "upd_ms": res["update_handling_ms"], "dep_bytes": res["dependency_bytes"]}
            raw_logs.append({"event_id": eid, "arm": arm, "score": sc, "res": {k: v for k, v in res.items() if k not in ("rag_results", "sql_results")}})
            assert sc["quality_pass"], f"Controlled audit quality failure on {eid} {arm}: {sc}"

        # Assert exact monotonicity among local methods: DARP <= DepGraph-Strong <= DepGraph-Base (note: static Base can exceed Full on structural branch churn!)
        c_full = arm_scores["Full-Reexec"]["total_calls"]
        c_base = arm_scores["DepGraph-Base"]["total_calls"]
        c_str = arm_scores["DepGraph-Strong"]["total_calls"]
        c_darp = arm_scores["DARP"]["total_calls"]
        assert c_darp <= c_str <= c_base and c_darp <= c_full, (
            f"Call monotonicity violated on {eid}: DARP={c_darp}, Strong={c_str}, Base={c_base}, Full={c_full}"
        )
        rows.append({
            "event_id": eid,
            "task_id": ov["task_id"],
            "structure": ov["structure_type"],
            "impact": eo["impact_type"],
            "attribution": "+".join(eo["mechanism_attribution"]),
            "full_calls": c_full,
            "base_calls": c_base,
            "strong_calls": c_str,
            "darp_calls": c_darp,
            "base_rag": arm_scores["DepGraph-Base"]["rag_calls"],
            "base_sql": arm_scores["DepGraph-Base"]["sql_calls"],
            "strong_rag": arm_scores["DepGraph-Strong"]["rag_calls"],
            "strong_sql": arm_scores["DepGraph-Strong"]["sql_calls"],
            "darp_rag": arm_scores["DARP"]["rag_calls"],
            "darp_sql": arm_scores["DARP"]["sql_calls"],
            "base_wall_ms": arm_scores["DepGraph-Base"]["wall_ms"],
            "strong_wall_ms": arm_scores["DepGraph-Strong"]["wall_ms"],
            "darp_wall_ms": arm_scores["DARP"]["wall_ms"],
            "darp_upd_ms": arm_scores["DARP"]["upd_ms"],
            "all_quality_pass": True,
        })
        print(
            f"[Controlled] {eid} ({ov['task_id']}, {eo['impact_type']:21s}) | "
            f"calls Full={c_full:2d} Base={c_base:2d} Strong={c_str:2d} DARP={c_darp:2d} | "
            f"attr={rows[-1]['attribution']}"
        )

    bc_report = _check_boundary_suite(exec_obj, contract, events)
    assert all(b["passed"] for b in bc_report), f"Boundary check failed: {bc_report}"

    with (out_dir / "table1_2_controlled.csv").open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)
    with (out_dir / "runs.jsonl").open("w", encoding="utf-8", newline="\n") as f:
        for item in raw_logs:
            f.write(json.dumps(item, ensure_ascii=False) + "\n")
    (out_dir / "boundary_checks_report.json").write_text(
        json.dumps(bc_report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(f"[PASS Controlled] 18/18 events + {len(bc_report)}/6 boundary checks passed -> {out_dir}")


def run_live_or_smoke(
    *,
    out_dir: Path,
    event_ids: list[str],
    arms: tuple[str, ...],
    rounds: int,
    env_file: Path,
    model_override: str | None = None,
    use_onnx: bool = True,
    gpu04: bool | str = False,
    resume: bool = False,
) -> None:
    contract, docs_v0, docs_by_eid, events = _load_dataset()
    env = eng.load_env_file(env_file)
    base_url = os.environ.get("LLM_BASE_URL") or env.get("LLM_BASE_URL", "")
    api_key = os.environ.get("LLM_API_KEY") or env.get("LLM_API_KEY", "")
    model = model_override or os.environ.get("LLM_MODEL_SMALL") or env.get("LLM_MODEL_SMALL", "gemma-4-26b-a4b")
    if not base_url or not api_key:
        raise RuntimeError(f"Missing LLM_BASE_URL or LLM_API_KEY in env / {env_file}")

    client = eng.OpenAICompatClient(base_url=base_url, api_key=api_key, model=model, timeout_s=120.0)
    exec_obj = _make_executor(contract, docs_v0, docs_by_eid, use_onnx, gpu04, out_dir, client)

    out_dir.mkdir(parents=True, exist_ok=True)
    ds_sha = _dataset_sha256()
    runs_path = out_dir / "runs.jsonl"
    existing_keys: set[tuple[str, int, str]] = set()
    existing_recs: list[dict[str, Any]] = []
    if resume and runs_path.is_file():
        for line in runs_path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            r = json.loads(line)
            if r.get("model") != model or (r.get("dataset_sha256") and r.get("dataset_sha256") != ds_sha):
                raise RuntimeError(
                    f"Resume metadata mismatch in {runs_path}: expected model={model}, sha={ds_sha}; "
                    f"got model={r.get('model')}, sha={r.get('dataset_sha256')}"
                )
            existing_keys.add((r["event_id"], int(r["round"]), r["arm"]))
            existing_recs.append(r)
        print(f"[Resume] Loaded {len(existing_recs)} verified runs from {runs_path}")
    elif not resume and runs_path.is_file():
        runs_path.unlink()

    # Single warmup request (not billed)
    _ = client.chat(messages=[{"role": "user", "content": "回复：就绪"}], temperature=0.0, max_tokens=16)

    with runs_path.open("a" if resume else "w", encoding="utf-8", newline="\n") as fout:
        for eid in event_ids:
            ev = events[eid]
            ov = ev["online_visible"]
            eo = ev["eval_only"]
            for r_idx in range(rounds):
                rot = list(arms[r_idx % len(arms):]) + list(arms[:r_idx % len(arms)])
                for arm in rot:
                    key = (eid, r_idx + 1, arm)
                    if key in existing_keys:
                        continue
                    res = exec_obj.run_event(online_visible=ov, arm=arm, mode="autonomous")
                    sc = _score_run(res, eo)
                    rec = {
                        "event_id": eid,
                        "round": r_idx + 1,
                        "arm": arm,
                        "model": model,
                        "dataset_sha256": ds_sha,
                        "scorer_version": "one_to_one_v2",
                        "wall_ms": res["total_wall_ms"],
                        "update_handling_ms": res["update_handling_ms"],
                        "index_build_ms": res["index_build_ms"],
                        "dependency_bytes": res["dependency_bytes"],
                        "llm_calls": res["log"]["llm_calls"],
                        "llm_ms": res["log"]["llm_ms"],
                        "local_rag_ms": res["log"].get("local_rag_ms", 0.0),
                        "local_sql_ms": res["log"].get("local_sql_ms", 0.0),
                        "cached_tokens": res["log"]["cached_tokens"],
                        **sc,
                        "answer_text": res["answer_text"],
                    }
                    if gpu04:
                        _remote_timings(rec, gpu04)
                    fout.write(json.dumps(rec, ensure_ascii=False) + "\n")
                    fout.flush()
                    existing_recs.append(rec)
                    print(
                        f"[Live] {eid} r{r_idx+1} {arm:15s} | wall={rec['wall_ms']:.1f}ms "
                        f"(llm={rec['llm_ms']:.1f}ms, cached_tok={rec['cached_tokens']}) "
                        f"calls=rag:{rec['rag_calls']}+sql:{rec['sql_calls']} "
                        f"pass={rec['quality_pass']} sql={rec['sql_matched']}/{rec['sql_total']} rag={rec['rag_covered']}/{rec['rag_total']}"
                    )

    # Build final summary & blind review from ALL complete runs in runs.jsonl
    tie_cfg = contract["tie_threshold"]
    summary_rows = []
    blind_items = []
    by_eid_arm: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for rec in existing_recs:
        by_eid_arm.setdefault((rec["event_id"], rec["arm"]), []).append(rec)
        blind_items.append({
            "blind_id": f"{rec['event_id']}_r{rec['round']}_{len(blind_items):03d}",
            "event_id": rec["event_id"],
            "question": events[rec["event_id"]]["online_visible"]["question"],
            "answer_text": rec["answer_text"],
            "sql_matched": f"{rec['sql_matched']}/{rec['sql_total']}",
            "rag_covered": f"{rec['rag_covered']}/{rec['rag_total']}",
        })

    for eid in event_ids:
        ev = events[eid]
        ov = ev["online_visible"]
        eo = ev["eval_only"]
        b_by_rd = {int(x["round"]): x for x in by_eid_arm.get((eid, "DepGraph-Base"), [])}
        d_by_rd = {int(x["round"]): x for x in by_eid_arm.get((eid, "DARP"), [])}
        f_by_rd = {int(x["round"]): x for x in by_eid_arm.get((eid, "Full-Reexec"), [])}
        common_rds = sorted(set(b_by_rd) & set(d_by_rd))
        if common_rds:
            b_runs = [b_by_rd[rd] for rd in common_rds]
            d_runs = [d_by_rd[rd] for rd in common_rds]
            f_runs = [f_by_rd[rd] for rd in sorted(f_by_rd)]
            pair_diffs = [d["wall_ms"] - b["wall_ms"] for d, b in zip(d_runs, b_runs)]
            med_diff = statistics.median(pair_diffs)
            b_med = statistics.median([b["wall_ms"] for b in b_runs])
            all_calls_zero_diff = all(d["total_calls"] == b["total_calls"] for d, b in zip(d_runs, b_runs))
            base_pass_cnt = sum(1 for b in b_runs if b["quality_pass"])
            darp_pass_cnt = sum(1 for d in d_runs if d["quality_pass"])
            tie_lim = max(float(tie_cfg["wall_ms_abs"]), float(tie_cfg["wall_ms_rel"]) * b_med)
            both_quality_pass = (base_pass_cnt == len(b_runs)) and (darp_pass_cnt == len(d_runs))
            is_tie = both_quality_pass and all_calls_zero_diff and (abs(med_diff) <= tie_lim)
            summary_rows.append({
                "event_id": eid,
                "task_id": ov["task_id"],
                "structure": ov["structure_type"],
                "impact": eo["impact_type"],
                "full_pass_cnt": sum(1 for x in f_runs if x["quality_pass"]),
                "base_pass_cnt": base_pass_cnt,
                "darp_pass_cnt": darp_pass_cnt,
                "full_med_calls": statistics.median([x["total_calls"] for x in f_runs]) if f_runs else "",
                "base_med_calls": statistics.median([b["total_calls"] for b in b_runs]),
                "darp_med_calls": statistics.median([d["total_calls"] for d in d_runs]),
                "full_med_wall_ms": round(statistics.median([x["wall_ms"] for x in f_runs]), 2) if f_runs else "",
                "base_med_wall_ms": round(b_med, 2),
                "darp_med_wall_ms": round(statistics.median([d["wall_ms"] for d in d_runs]), 2),
                "paired_med_diff_ms": round(med_diff, 2),
                "tie_classification": is_tie,
            })

    if summary_rows:
        with (out_dir / "table1_2_summary.csv").open("w", encoding="utf-8", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=list(summary_rows[0].keys()))
            writer.writeheader()
            writer.writerows(summary_rows)
    (out_dir / "review_blind.json").write_text(
        json.dumps(blind_items, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(f"Saved {len(existing_recs)} live/smoke outputs to {out_dir}")


def run_short_streams_mode(
    *,
    out_dir: Path,
    rounds: int,
    env_file: Path,
    model_override: str | None = None,
    use_onnx: bool = True,
    gpu04: bool | str = False,
    resume: bool = False,
) -> None:
    contract, docs_v0, docs_by_eid, events = _load_dataset()
    v0_doc_ids = {str(d["doc_id"]) for d in docs_v0}
    specs = json.loads((EXP_DIR / "short_streams.json").read_text(encoding="utf-8"))["streams"]
    comp_map = {"T1": "E01", "T2": "E04", "T5": "E13", "T6": "E16"}

    env = eng.load_env_file(env_file)
    base_url = os.environ.get("LLM_BASE_URL") or env.get("LLM_BASE_URL", "")
    api_key = os.environ.get("LLM_API_KEY") or env.get("LLM_API_KEY", "")
    model = model_override or os.environ.get("LLM_MODEL_SMALL") or env.get("LLM_MODEL_SMALL", "gemma-4-26b-a4b")
    if not base_url or not api_key:
        raise RuntimeError(f"Missing LLM_BASE_URL or LLM_API_KEY in env / {env_file}")

    client = eng.OpenAICompatClient(base_url=base_url, api_key=api_key, model=model, timeout_s=120.0)
    exec_obj = _make_executor(contract, docs_v0, docs_by_eid, use_onnx, gpu04, out_dir, client)
    if gpu04 == "scale":
        v0_doc_ids.update(exec_obj.retriever.request("references"))

    out_dir.mkdir(parents=True, exist_ok=True)
    ds_sha = _dataset_sha256()
    runs_path = out_dir / "short_streams_runs.jsonl"
    existing_keys: set[tuple[str, int, str]] = set()
    existing_recs: list[dict[str, Any]] = []
    if resume and runs_path.is_file():
        for line in runs_path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            r = json.loads(line)
            if r.get("model") != model or (r.get("dataset_sha256") and r.get("dataset_sha256") != ds_sha):
                raise RuntimeError(
                    f"Resume metadata mismatch in {runs_path}: expected model={model}, sha={ds_sha}; "
                    f"got model={r.get('model')}, sha={r.get('dataset_sha256')}"
                )
            existing_keys.add((r["stream_id"], int(r["round"]), r["retention_strategy"]))
            existing_recs.append(r)
        print(f"[Resume] Loaded {len(existing_recs)} verified short-stream runs from {runs_path}")
    elif not resume and runs_path.is_file():
        runs_path.unlink()

    _ = client.chat(messages=[{"role": "user", "content": "回复：就绪"}], temperature=0.0, max_tokens=16)

    with runs_path.open("a" if resume else "w", encoding="utf-8", newline="\n") as fout:
        for sp in specs:
            sid = sp["stream_id"]
            t_ev = events[sp["source_event"]]
            c_ev = events[comp_map[sp["competing_task"]]]
            strats = sp["strategies"]
            for r_idx in range(rounds):
                rot = list(strats[r_idx % len(strats):]) + list(strats[:r_idx % len(strats)])
                for strat in rot:
                    key = (sid, r_idx + 1, strat)
                    if key in existing_keys:
                        continue
                    out = exec_obj.run_short_stream(
                        stream_spec=sp,
                        target_ev=t_ev,
                        competing_ev=c_ev,
                        retention_strategy=strat,
                        mode="autonomous",
                    )
                    t_sc = _score_run(out["target_res"], t_ev["eval_only"])
                    c_sc = _score_run(
                        out["comp_res"],
                        c_ev["eval_only"],
                        use_base_truth=True,
                        base_rag_expected=out["comp_base_rag_expected"],
                        v0_doc_ids=v0_doc_ids,
                    )
                    rec = {
                        "stream_id": sid,
                        "source_event": sp["source_event"],
                        "structure_type": sp["structure_type"],
                        "target_task": sp["target_task"],
                        "competing_task": sp["competing_task"],
                        "round": r_idx + 1,
                        "retention_strategy": strat,
                        "model": model,
                        "dataset_sha256": ds_sha,
                        "scorer_version": "one_to_one_v3",
                        "competing_evidence_source": "pre_cache_v0_warmup" if out["competing_resp_hit"] else "base_v0_replay",
                        "budget_bytes": out["budget_bytes"],
                        "used_bytes": out["used_bytes"],
                        "retained_before_update": out["retained_before_update"],
                        "valid_after_update": out["valid_after_update"],
                        "cache_build_ms": out["cache_build_ms"],
                        "retention_select_ms": out["retention_select_ms"],
                        "update_handling_ms": out["update_handling_ms"],
                        "target_rag_calls": out["target_rag_calls"],
                        "target_sql_calls": out["target_sql_calls"],
                        "target_total_calls": out["target_total_calls"],
                        "target_wall_ms": out["target_wall_ms"],
                        "target_llm_ms": out["target_llm_ms"],
                        "target_local_rag_ms": out["target_local_rag_ms"],
                        "target_local_sql_ms": out["target_local_sql_ms"],
                        "target_quality_pass": t_sc["quality_pass"],
                        "target_sql_matched": f"{t_sc['sql_matched']}/{t_sc['sql_total']}",
                        "target_sql_step_summaries": t_sc["sql_step_summaries"],
                        "target_rag_step_doc_ids": t_sc["rag_step_doc_ids"],
                        "competing_rag_calls": out["competing_rag_calls"],
                        "competing_sql_calls": out["competing_sql_calls"],
                        "competing_total_calls": out["competing_total_calls"],
                        "competing_wall_ms": out["competing_wall_ms"],
                        "competing_llm_ms": out["competing_llm_ms"],
                        "competing_local_rag_ms": out["competing_local_rag_ms"],
                        "competing_local_sql_ms": out["competing_local_sql_ms"],
                        "competing_resp_hit": out["competing_resp_hit"],
                        "competing_quality_pass": c_sc["quality_pass"],
                        "competing_sql_matched": f"{c_sc['sql_matched']}/{c_sc['sql_total']}",
                        "competing_sql_step_summaries": c_sc["sql_step_summaries"],
                        "competing_rag_step_doc_ids": c_sc["rag_step_doc_ids"],
                        "stream_total_calls": out["stream_total_calls"],
                        "stream_total_wall_ms": out["stream_total_wall_ms"],
                    }
                    if gpu04:
                        _remote_timings(rec, gpu04)
                    fout.write(json.dumps(rec, ensure_ascii=False) + "\n")
                    fout.flush()
                    existing_recs.append(rec)
                    print(
                        f"[Short] {sid} r{r_idx+1} {strat:26s} | "
                        f"target={rec['target_total_calls']} comp={rec['competing_total_calls']} (resp_hit={rec['competing_resp_hit']}) "
                        f"total_calls={rec['stream_total_calls']} wall={rec['stream_total_wall_ms']:.1f}ms pass={rec['target_quality_pass']}"
                    )

    summary_rows = []
    by_sid_st: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for rec in existing_recs:
        by_sid_st.setdefault((rec["stream_id"], rec["retention_strategy"]), []).append(rec)
    for sp in specs:
        sid = sp["stream_id"]
        ind_r = by_sid_st.get((sid, "unified_independent_value"), [])
        pat_r = by_sid_st.get((sid, "unified_path_value"), [])
        if ind_r and pat_r:
            all_stream_recs = ind_r + pat_r
            budgets = {int(x["budget_bytes"]) for x in all_stream_recs}
            assert len(budgets) == 1, f"Budget drift in {sid}: {budgets}"
            assert all(set(x["retained_before_update"]) == set(ind_r[0]["retained_before_update"]) for x in ind_r)
            assert all(set(x["retained_before_update"]) == set(pat_r[0]["retained_before_update"]) for x in pat_r)
            assert all(set(x["valid_after_update"]) == set(ind_r[0]["valid_after_update"]) for x in ind_r)
            assert all(set(x["valid_after_update"]) == set(pat_r[0]["valid_after_update"]) for x in pat_r)
            ret_ind = set(ind_r[0]["retained_before_update"])
            ret_pat = set(pat_r[0]["retained_before_update"])
            summary_rows.append({
                "stream_id": sid,
                "source_event": sp["source_event"],
                "structure_type": sp["structure_type"],
                "target_task": sp["target_task"],
                "competing_task": sp["competing_task"],
                "budget_bytes": ind_r[0]["budget_bytes"],
                "same_retention": ret_ind == ret_pat,
                "ind_only_retained": ";".join(sorted(ret_ind - ret_pat)),
                "path_only_retained": ";".join(sorted(ret_pat - ret_ind)),
                "ind_valid_after_upd_cnt": len(ind_r[0]["valid_after_update"]),
                "path_valid_after_upd_cnt": len(pat_r[0]["valid_after_update"]),
                "ind_target_med_calls": statistics.median([x["target_total_calls"] for x in ind_r]),
                "path_target_med_calls": statistics.median([x["target_total_calls"] for x in pat_r]),
                "ind_comp_med_calls": statistics.median([x["competing_total_calls"] for x in ind_r]),
                "path_comp_med_calls": statistics.median([x["competing_total_calls"] for x in pat_r]),
                "ind_total_med_calls": statistics.median([x["stream_total_calls"] for x in ind_r]),
                "path_total_med_calls": statistics.median([x["stream_total_calls"] for x in pat_r]),
                "ind_med_wall_ms": round(statistics.median([x["stream_total_wall_ms"] for x in ind_r]), 2),
                "path_med_wall_ms": round(statistics.median([x["stream_total_wall_ms"] for x in pat_r]), 2),
                "ind_pass_cnt": sum(1 for x in ind_r if x["target_quality_pass"] and x.get("competing_quality_pass", True)),
                "path_pass_cnt": sum(1 for x in pat_r if x["target_quality_pass"] and x.get("competing_quality_pass", True)),
            })
    if summary_rows:
        with (out_dir / "table1_3_short_streams.csv").open("w", encoding="utf-8", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=list(summary_rows[0].keys()))
            writer.writeheader()
            writer.writerows(summary_rows)
    print(f"Saved {len(existing_recs)} short-stream runs to {out_dir}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Run Exp 3 controlled audit, smoke, live, or short streams.")
    parser.add_argument("--mode", choices=("controlled", "smoke", "live", "short_streams"), required=True)
    parser.add_argument("--events", default="all", help="Comma-separated event IDs (e.g. E15) or 'all'")
    parser.add_argument("--rounds", type=int, default=3)
    parser.add_argument("--env-file", type=Path, default=DATASET_DIR / ".env.gpu02")
    parser.add_argument("--model", default=None, help="Optional served model name override")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--no-onnx", action="store_true")
    remote = parser.add_mutually_exclusive_group()
    remote.add_argument("--gpu04", action="store_true", help="Use lightweight SQL and RAG via SSH")
    remote.add_argument("--gpu04-scale", dest="gpu04", action="store_const", const="scale",
                        help="Use scaled snapshots, hybrid retrieval and neural reranking via SSH")
    parser.add_argument("--include-strong", action="store_true")
    parser.add_argument("--resume", action="store_true")
    args = parser.parse_args()
    if args.gpu04 and args.no_onnx:
        parser.error("gpu04 requires the pinned ONNX retriever")
    trace = "gpu04_scale_calls.jsonl" if args.gpu04 == "scale" else "gpu04_calls.jsonl"
    if args.gpu04 and args.out.is_dir() and any(args.out.iterdir()):
        if not args.resume or not (args.out / trace).is_file():
            parser.error("Use a fresh output directory for gpu04")
    if not args.gpu04 and any(args.out.glob("gpu04*calls.jsonl")):
        parser.error("Remote and local runs require separate output directories")

    if args.mode == "controlled":
        run_controlled(args.out, use_onnx=not args.no_onnx, gpu04=args.gpu04)
        return

    if args.mode == "short_streams":
        run_short_streams_mode(
            out_dir=args.out,
            rounds=args.rounds,
            env_file=args.env_file,
            model_override=args.model,
            use_onnx=not args.no_onnx,
            gpu04=args.gpu04,
            resume=args.resume,
        )
        return

    eids = [f"E{i:02d}" for i in range(1, 19)] if args.events == "all" else [x.strip() for x in args.events.split(",") if x.strip()]
    arms = eng.ARMS_ALL if args.include_strong else eng.ARMS_CORE
    rounds = 1 if args.mode == "smoke" and args.rounds == 3 else args.rounds
    run_live_or_smoke(
        out_dir=args.out,
        event_ids=eids,
        arms=arms,
        rounds=rounds,
        env_file=args.env_file,
        model_override=args.model,
        use_onnx=not args.no_onnx,
        gpu04=args.gpu04,
        resume=args.resume,
    )


if __name__ == "__main__":
    main()
