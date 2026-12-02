"""Plan 结构化参数模板与本地槽位绑定配对标定与非破坏性写回脚本（思路 1）。

用法：
  python dataset/costs/measure_plan_slot_binding.py
  python dataset/costs/measure_plan_slot_binding.py --writeback

产出：
  1. dataset/costs/plan_slot_binding_30.jsonl       : 与原 plan_adapt_30 完全同源的 30 条逐样本配对明细；
  2. dataset/costs/plan_slot_binding_summary.json   : 3 档索引粒度消融、错配拦截负对照、离线 SQL 对齐准确率、
                                                      双模型期望净节省与 5 种子泛化汇总；
  3. (--writeback) 非破坏性追加写入：
     - dataset/costs/path_costs.csv      : 追加 plan,slot_bind 行（保留旧 plan,adapt 行不动）；
     - dataset/costs/fallback_costs.csv  : 追加 plan,plan_slot_bind_fallback 行（保留旧回退行不动）。
"""
from __future__ import annotations

import argparse
import csv
import json
import statistics
import sys
import time
from collections import Counter
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from common import io, seeds  # noqa: E402
from costs.plan_slot_binding import (  # noqa: E402
    PlanSlots,
    PlanTemplateCache,
    abstract_plan_template,
    bind_and_validate,
    extract_plan_slots,
    project_online_request,
)

MODELS_DIR = ROOT / "embeddings" / "calibration" / "models"
COSTS_CSV = ROOT / "costs" / "path_costs.csv"
FALLBACK_CSV = ROOT / "costs" / "fallback_costs.csv"
OUT_30_JSONL = ROOT / "costs" / "plan_slot_binding_30.jsonl"
OUT_SUMMARY_JSON = ROOT / "costs" / "plan_slot_binding_summary.json"


def _pct(vals: list[float], p: float) -> float:
    if not vals:
        return 0.0
    s = sorted(vals)
    k = (len(s) - 1) * (p / 100.0)
    lo = int(k)
    hi = min(lo + 1, len(s) - 1)
    return s[lo] + (s[hi] - s[lo]) * (k - lo)


def _offline_sql_pattern_matches(slots: PlanSlots, task: dict[str, Any]) -> dict[str, bool]:
    """仅在离线评测阶段使用 tasks.jsonl 真值校验在线提取槽位是否与 gold_sql 一致。"""
    sql = str(task["gold_sql"]).upper()
    tw = task["time_window"]
    expect_start = str(tw["start"])[:10]
    expect_end = str(tw["end"])[:10]
    tw_ok = (slots.start_date == expect_start) and (slots.end_date == expect_end)

    pat = slots.query_pattern
    if pat == "window_topk":
        pat_ok = ("OVER (" in sql or "OVER(" in sql) and ("RANK()" in sql or "ROW_NUMBER()" in sql) and ("SUBSTR(" not in sql)
    elif pat == "window_monthly_top1":
        pat_ok = ("OVER (" in sql or "OVER(" in sql) and ("SUBSTR(" in sql) and ("RANK()" in sql or "ROW_NUMBER()" in sql)
    elif pat == "window_monthly_mom":
        pat_ok = ("LAG(" in sql) and ("OVER (" in sql or "OVER(" in sql)
    elif pat == "above_entity_avg_rows":
        pat_ok = ("AVG(" in sql) and ("LIMIT" in sql) and ("WITH GROUP_TOTALS" not in sql)
    elif pat == "above_group_avg":
        pat_ok = ("WITH GROUP_TOTALS" in sql) and ("AVG(" in sql) and (">" in sql)
    elif pat == "exists_semijoin":
        pat_ok = "EXISTS" in sql
    elif pat == "group_ratio":
        pat_ok = ("WITH GROUP_TOTALS" in sql) and ("4)" in sql)
    elif pat == "two_stage_entity_agg":
        pat_ok = ("COUNT(" in sql) and ("AVG(" in sql) and ("MAX(" in sql)
    else:
        pat_ok = False

    del_ok = slots.exclude_deleted == ("IS_DELETED = 0" in sql)
    cny_ok = slots.currency_cny == ("CURRENCY_CODE = 'CNY'" in sql)
    if slots.status_code:
        status_ok = f"STATUS = '{slots.status_code.upper()}'" in sql or f"STATUS_CODE = '{slots.status_code.upper()}'" in sql or f"'{slots.status_code.upper()}'" in sql
    else:
        status_ok = "STATUS" not in sql

    return {
        "time_window_ok": tw_ok,
        "pattern_ok": pat_ok,
        "exclude_deleted_ok": del_ok,
        "currency_cny_ok": cny_ok,
        "status_code_ok": status_ok,
        "all_ok": tw_ok and pat_ok and del_ok and cny_ok and status_ok,
    }


def _load_model_records(slot: str) -> tuple[dict[str, dict], dict[str, dict]]:
    mdir = MODELS_DIR / slot
    main_by_req = {r["req_id"]: r for r in io.read_jsonl(mdir / "main_300.jsonl")}
    pa_by_req = {r["req_id"]: r for r in io.read_jsonl(mdir / "plan_adapt_30.jsonl")}
    return main_by_req, pa_by_req


def _run_chronological_replay(
    stream_reqs: list[dict[str, Any]],
    ctx_by_req: dict[str, dict[str, Any]],
    acts_by_key: dict[str, dict[str, Any]],
    llm_plan_by_req: dict[str, str],
    key_mode: str,
    target_req_ids: set[str] | None = None,
) -> tuple[dict[str, dict[str, Any]], dict[str, Any]]:
    """严格按时间顺序模拟在线冷启动生成入池与命中本地槽位绑定。"""
    cache = PlanTemplateCache(acts_by_key, key_mode=key_mode)
    seen_task_by_key: dict[tuple[str, ...], set[str]] = {}
    records: dict[str, dict[str, Any]] = {}
    counts = Counter()

    for raw_req in stream_reqs:
        if "plan" not in raw_req["obj_types"]:
            continue
        req_id = raw_req["req_id"]
        tid = ctx_by_req[req_id]["task_id"]
        online_req = project_online_request(raw_req)
        slots = extract_plan_slots(online_req)
        cache_key = cache._make_key(slots)

        res = cache.lookup_and_bind(online_req)
        if res is None:
            outcome = "cold_miss"
            # 冷启动未命中：模拟调用规划大模型生成计划并抽离槽位入池
            raw_plan_txt = llm_plan_by_req.get(req_id) or (
                f"1. 检索 {slots.domain} 域口径与主表（{slots.plan_id}）。\n"
                f"2. 调用 {slots.act_key} 查询 {slots.time_window}（{slots.filters}）。\n"
                f"3. 执行 {slots.query_pattern} 逻辑计算。\n"
                f"4. 校验并作答。"
            )
            cache.admit_from_llm_plan(online_req, raw_plan_txt)
            bind_ms = 0.0
            checks = slots.checks_traversed
            src_req_id = ""
            tpl_id = ""
            reason = "cold_start_miss"
            bound_steps: tuple[str, ...] = ()
        elif res.ok:
            prev_tasks = seen_task_by_key.get(cache_key, set())
            outcome = "hit_cross_task" if (prev_tasks - {tid}) else "hit_same_task"
            bind_ms = res.elapsed_ms
            checks = res.checks_traversed
            src_req_id = res.source_req_id
            tpl_id = res.template_id
            reason = res.reason
            bound_steps = res.bound_steps
        else:
            outcome = "precond_fallback"
            bind_ms = res.elapsed_ms
            checks = res.checks_traversed
            src_req_id = res.source_req_id
            tpl_id = res.template_id
            reason = res.reason
            bound_steps = ()

        seen_task_by_key.setdefault(cache_key, set()).add(tid)
        counts[outcome] += 1

        if target_req_ids is None or req_id in target_req_ids:
            records[req_id] = {
                "req_id": req_id,
                "task_id": tid,
                "domain": slots.domain,
                "plan_id": slots.plan_id,
                "query_pattern": slots.query_pattern,
                "key_mode": key_mode,
                "outcome": outcome,
                "reused": outcome in ("hit_cross_task", "hit_same_task"),
                "reason": reason,
                "source_req_id": src_req_id,
                "template_id": tpl_id,
                "bind_ms": round(bind_ms, 6),
                "checks_traversed": checks,
                "bound_steps": list(bound_steps),
                "slots": slots.as_binding_dict(),
            }

    total = sum(counts.values())
    reused = counts["hit_cross_task"] + counts["hit_same_task"]
    summary = {
        "key_mode": key_mode,
        "total_plan_reqs": total,
        "cache_templates_stored": len(cache),
        "hit_cross_task": counts["hit_cross_task"],
        "hit_same_task": counts["hit_same_task"],
        "cold_miss": counts["cold_miss"],
        "precond_fallback": counts["precond_fallback"],
        "reuse_rate_pct": round(100.0 * reused / total, 2) if total else 0.0,
        "cross_task_reuse_rate_pct": round(100.0 * counts["hit_cross_task"] / total, 2) if total else 0.0,
        "miss_or_fallback_rate_pct": round(100.0 * (total - reused) / total, 2) if total else 0.0,
    }
    return records, summary


def _measure_timing(
    stream_reqs: list[dict[str, Any]],
    acts_by_key: dict[str, dict[str, Any]],
    llm_plan_by_req: dict[str, str],
    target_30_ids: list[str],
    reps_30: int = 30,
    reps_full: int = 3,
    warmup: int = 5,
) -> dict[str, Any]:
    """遵循 dataset/costs/README.md 规范：预热 5 次 + 多次重复 perf_counter 实测。"""
    plan_reqs = [project_online_request(r) for r in stream_reqs if "plan" in r["obj_types"]]
    reqs_by_id = {r["req_id"]: r for r in plan_reqs}

    # 预先沉淀全部历史模板（仅用于测单次绑定/门控失败纯计算开销，不改变时间序回放命中率统计）
    tpl_by_key: dict[tuple[str, str], Any] = {}
    tpl_by_pat: dict[str, Any] = {}
    for r in plan_reqs:
        sl = extract_plan_slots(r)
        k = (sl.domain, sl.query_pattern)
        if k not in tpl_by_key:
            tpl = abstract_plan_template(r, llm_plan_by_req.get(r["req_id"], ""), slots=sl)
            if tpl is not None:
                tpl_by_key[k] = tpl
                tpl_by_pat.setdefault(sl.query_pattern, tpl)

    # 1) 30 条样本成功绑定计时（reps=30 -> n=900）
    t30_reqs = [reqs_by_id[rid] for rid in target_30_ids]
    for _ in range(warmup):
        for r in t30_reqs:
            sl = extract_plan_slots(r)
            bind_and_validate(tpl_by_key[(sl.domain, sl.query_pattern)], r, acts_by_key)

    bind_30_ms: list[float] = []
    checks_30: list[int] = []
    for _ in range(reps_30):
        for r in t30_reqs:
            sl = extract_plan_slots(r)
            res = bind_and_validate(tpl_by_key[(sl.domain, sl.query_pattern)], r, acts_by_key)
            assert res.ok, f"30 条样本绑定计时失败: {r['req_id']} {res.reason}"
            bind_30_ms.append(res.elapsed_ms)
            checks_30.append(res.checks_traversed)

    # 2) 全量 954 条成功绑定计时（reps=3 -> n=2862 >= 1000）
    for _ in range(warmup):
        for r in plan_reqs[:20]:
            sl = extract_plan_slots(r)
            bind_and_validate(tpl_by_key[(sl.domain, sl.query_pattern)], r, acts_by_key)

    bind_full_ms: list[float] = []
    checks_full: list[int] = []
    for _ in range(reps_full):
        for r in plan_reqs:
            sl = extract_plan_slots(r)
            res = bind_and_validate(tpl_by_key[(sl.domain, sl.query_pattern)], r, acts_by_key)
            assert res.ok, f"全量绑定计时失败: {r['req_id']} {res.reason}"
            bind_full_ms.append(res.elapsed_ms)
            checks_full.append(res.checks_traversed)

    # 3) 全量 954 条不兼容/门控失败回退探测计时（reps=3 -> n=2862 >= 1000，供 fallback_costs.csv 使用）
    all_pats = sorted(tpl_by_pat.keys())
    fallback_ms: list[float] = []
    fallback_checks: list[int] = []
    for _ in range(warmup):
        for r in plan_reqs[:20]:
            sl = extract_plan_slots(r)
            wrong_pat = all_pats[(all_pats.index(sl.query_pattern) + 1) % len(all_pats)]
            bind_and_validate(tpl_by_pat[wrong_pat], r, acts_by_key, require_same_domain=False)

    for _ in range(reps_full):
        for r in plan_reqs:
            sl = extract_plan_slots(r)
            wrong_pat = all_pats[(all_pats.index(sl.query_pattern) + 1) % len(all_pats)]
            res = bind_and_validate(tpl_by_pat[wrong_pat], r, acts_by_key, require_same_domain=False)
            assert not res.ok, f"错配负例未拦截: {r['req_id']}"
            fallback_ms.append(res.elapsed_ms)
            fallback_checks.append(res.checks_traversed)

    def _stats(arr: list[float], chk: list[int]) -> dict[str, Any]:
        return {
            "n": len(arr),
            "p50_ms": round(_pct(arr, 50), 6),
            "p95_ms": round(_pct(arr, 95), 6),
            "mean_ms": round(statistics.fmean(arr), 6),
            "mean_checks_traversed": round(statistics.fmean(chk), 2),
        }

    return {
        "bind_30_x30": _stats(bind_30_ms, checks_30),
        "bind_full_954_x3": _stats(bind_full_ms, checks_full),
        "fallback_precond_fail_954_x3": _stats(fallback_ms, fallback_checks),
    }


def _upsert_csv_row(
    csv_path: Path,
    key_cols: tuple[str, ...],
    new_row: dict[str, str],
) -> int:
    with csv_path.open("r", encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f))
        cols = list(rows[0].keys())
    target_key = tuple(str(new_row[k]) for k in key_cols)
    replaced = False
    for i, r in enumerate(rows):
        if tuple(str(r[k]) for k in key_cols) == target_key:
            rows[i] = {c: new_row[c] for c in cols}
            replaced = True
            break
    if not replaced:
        rows.append({c: new_row[c] for c in cols})
    with csv_path.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols)
        w.writeheader()
        w.writerows(rows)
    return len(rows)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--writeback", action="store_true", help="非破坏性追加新成本行到 path_costs.csv 和 fallback_costs.csv")
    args = ap.parse_args()

    # 1) 加载数据集与两套真机模型标定基线
    stream_reqs = list(io.read_jsonl(ROOT / "events" / "request_stream.jsonl"))
    reqs_by_id = {r["req_id"]: r for r in stream_reqs}
    ctx_by_req = {c["req_id"]: c for c in io.read_jsonl(ROOT / "events" / "request_context.jsonl")}
    tasks_by_id = {t["task_id"]: t for t in io.read_jsonl(ROOT / "tasks" / "tasks.jsonl")}
    pool = io.read_json(ROOT / "events" / "act_plan_pool.json")
    acts_by_key = {a["act_key"]: a for a in pool["acts"]}

    samples_300 = list(io.read_jsonl(ROOT / "events" / "calibration_sample.jsonl"))
    plan_reqs_300 = [s for s in samples_300 if "plan" in reqs_by_id[s["req_id"]]["obj_types"]]
    chosen_30 = seeds.shuffle(plan_reqs_300, "calibration", "plan_adapt_30")[:30]
    chosen_30_ids = [s["req_id"] for s in chosen_30]
    chosen_30_set = set(chosen_30_ids)

    gemma_main, gemma_pa = _load_model_records("gemma-4-26b-a4b")
    qwen_main, qwen_pa = _load_model_records("qwen3.8-27b-gpu02")
    assert set(gemma_pa.keys()) == chosen_30_set, "抽样 30 条与 gemma plan_adapt_30.jsonl 不一致"
    assert set(qwen_pa.keys()) == chosen_30_set, "抽样 30 条与 qwen plan_adapt_30.jsonl 不一致"
    llm_plan_by_req = {rid: r.get("plan_text", "") for rid, r in gemma_main.items() if r.get("plan_text")}

    # 2) 三档粒度按时间顺序在线回放（全量 954 条 + 聚焦同源 30 条）
    replay_by_mode: dict[str, dict[str, Any]] = {}
    records_30_default: dict[str, dict[str, Any]] = {}
    for mode in ("domain_pattern", "plan_id_pattern", "pattern_only"):
        recs_30, full_sum = _run_chronological_replay(
            stream_reqs, ctx_by_req, acts_by_key, llm_plan_by_req, key_mode=mode, target_req_ids=chosen_30_set
        )
        c30 = Counter(r["outcome"] for r in recs_30.values())
        reused_30 = c30["hit_cross_task"] + c30["hit_same_task"]
        replay_by_mode[mode] = {
            "full_954": full_sum,
            "paired_30": {
                "n": len(recs_30),
                "hit_cross_task": c30["hit_cross_task"],
                "hit_same_task": c30["hit_same_task"],
                "cold_miss": c30["cold_miss"],
                "precond_fallback": c30["precond_fallback"],
                "reuse_rate_pct": round(100.0 * reused_30 / len(recs_30), 2),
                "cross_task_reuse_rate_pct": round(100.0 * c30["hit_cross_task"] / len(recs_30), 2),
                "miss_or_fallback_rate_pct": round(100.0 * (len(recs_30) - reused_30) / len(recs_30), 2),
            },
        }
        if mode == "domain_pattern":
            records_30_default = recs_30

    # 3) 错配拦截负对照：使用原 plan_adapt_30.jsonl 的 (template_src_req_id, req_id) 配对验证拦截率
    mismatch_total = mismatch_intercepted = compatible_total = compatible_passed = 0
    for rid in chosen_30_ids:
        src_rid = gemma_pa[rid]["template_src_req_id"]
        src_req = project_online_request(reqs_by_id[src_rid])
        tgt_req = project_online_request(reqs_by_id[rid])
        src_tpl = abstract_plan_template(src_req, llm_plan_by_req.get(src_rid, ""))
        assert src_tpl is not None
        res = bind_and_validate(src_tpl, tgt_req, acts_by_key, require_same_domain=True)
        same_pat = (extract_plan_slots(src_req).query_pattern == extract_plan_slots(tgt_req).query_pattern)
        if same_pat:
            compatible_total += 1
            if res.ok:
                compatible_passed += 1
        else:
            mismatch_total += 1
            if not res.ok:
                mismatch_intercepted += 1

    mismatch_audit = {
        "original_pa30_pairs_tested": len(chosen_30_ids),
        "structurally_mismatched_pairs": mismatch_total,
        "mismatched_intercepted": mismatch_intercepted,
        "mismatch_interception_rate_pct": round(100.0 * mismatch_intercepted / mismatch_total, 2) if mismatch_total else 100.0,
        "structurally_compatible_pairs": compatible_total,
        "compatible_passed": compatible_passed,
        "compatible_pass_rate_pct": round(100.0 * compatible_passed / compatible_total, 2) if compatible_total else 100.0,
    }

    # 4) 离线真值 SQL 对齐校验（仅评测层）
    sql_eval_954 = Counter()
    sql_eval_30 = Counter()
    for raw_req in stream_reqs:
        if "plan" not in raw_req["obj_types"]:
            continue
        rid = raw_req["req_id"]
        tid = ctx_by_req[rid]["task_id"]
        slots = extract_plan_slots(project_online_request(raw_req))
        chk = _offline_sql_pattern_matches(slots, tasks_by_id[tid])
        sql_eval_954["total"] += 1
        for k, ok in chk.items():
            if ok:
                sql_eval_954[k] += 1
        if rid in chosen_30_set:
            sql_eval_30["total"] += 1
            for k, ok in chk.items():
                if ok:
                    sql_eval_30[k] += 1

    def _ratio_dict(cnt: Counter) -> dict[str, Any]:
        tot = cnt["total"]
        return {
            "n": tot,
            "time_window_acc_pct": round(100.0 * cnt["time_window_ok"] / tot, 2),
            "pattern_sql_acc_pct": round(100.0 * cnt["pattern_ok"] / tot, 2),
            "exclude_deleted_acc_pct": round(100.0 * cnt["exclude_deleted_ok"] / tot, 2),
            "currency_cny_acc_pct": round(100.0 * cnt["currency_cny_ok"] / tot, 2),
            "status_code_acc_pct": round(100.0 * cnt["status_code_ok"] / tot, 2),
            "all_slots_exact_acc_pct": round(100.0 * cnt["all_ok"] / tot, 2),
        }

    # 5) perf_counter 合规计时
    timing = _measure_timing(stream_reqs, acts_by_key, llm_plan_by_req, chosen_30_ids)

    # 6) 5 种子跨流泛化核验（seed42..46，主口径 domain_pattern）
    seed_reuse_rates: list[float] = []
    seed_cross_rates: list[float] = []
    seed_details: dict[str, Any] = {}
    for s_num in (42, 43, 44, 45, 46):
        s_reqs = list(io.read_jsonl(ROOT / "events" / "streams" / f"seed{s_num}.jsonl"))
        # 为各子流建立 task_id 映射（按 query_text 精确反查）
        q_to_tid = {reqs_by_id[rid]["query_text"]: ctx["task_id"] for rid, ctx in ctx_by_req.items()}
        s_ctx = {r["req_id"]: {"task_id": q_to_tid[r["query_text"]]} for r in s_reqs}
        _, s_sum = _run_chronological_replay(
            s_reqs, s_ctx, acts_by_key, llm_plan_by_req, key_mode="domain_pattern", target_req_ids=set()
        )
        seed_reuse_rates.append(s_sum["reuse_rate_pct"])
        seed_cross_rates.append(s_sum["cross_task_reuse_rate_pct"])
        seed_details[f"seed{s_num}"] = s_sum

    # 7) 与双模型原有全量规划 & llm_rewrite 逐样本配对对比（主口径 domain_pattern）
    paired_30_rows: list[dict[str, Any]] = []
    for rid in chosen_30_ids:
        rec = records_30_default[rid]
        gp = gemma_pa[rid]
        qp = qwen_pa[rid]
        # 端到端规划耗时：复用成功仅花 bind_ms；未命中/回退需执行 full_plan（回退另加 bind_ms）
        g_slot_e2e = rec["bind_ms"] if rec["reused"] else (gp["full_plan_ms"] + rec["bind_ms"])
        q_slot_e2e = rec["bind_ms"] if rec["reused"] else (qp["full_plan_ms"] + rec["bind_ms"])
        g_llm_e2e = gp["adapt_plan_ms"] + (gp["full_plan_ms"] if gp["adapt_failed_rework"] else 0.0)
        q_llm_e2e = qp["adapt_plan_ms"] + (qp["full_plan_ms"] if qp["adapt_failed_rework"] else 0.0)
        paired_30_rows.append(
            {
                **rec,
                "gemma_full_plan_ms": round(gp["full_plan_ms"], 3),
                "gemma_llm_rewrite_e2e_ms": round(g_llm_e2e, 3),
                "gemma_llm_rewrite_rework": bool(gp["adapt_failed_rework"]),
                "gemma_slot_bind_e2e_ms": round(g_slot_e2e, 4),
                "gemma_net_saving_ms": round(gp["full_plan_ms"] - g_slot_e2e, 4),
                "qwen_full_plan_ms": round(qp["full_plan_ms"], 3),
                "qwen_llm_rewrite_e2e_ms": round(q_llm_e2e, 3),
                "qwen_llm_rewrite_rework": bool(qp["adapt_failed_rework"]),
                "qwen_slot_bind_e2e_ms": round(q_slot_e2e, 4),
                "qwen_net_saving_ms": round(qp["full_plan_ms"] - q_slot_e2e, 4),
            }
        )

    def _model_compare(prefix: str, pa_map: dict[str, dict]) -> dict[str, Any]:
        full_vals = [r[f"{prefix}_full_plan_ms"] for r in paired_30_rows]
        llm_vals = [r[f"{prefix}_llm_rewrite_e2e_ms"] for r in paired_30_rows]
        slot_vals = [r[f"{prefix}_slot_bind_e2e_ms"] for r in paired_30_rows]
        llm_rework = sum(1 for r in paired_30_rows if r[f"{prefix}_llm_rewrite_rework"]) / len(paired_30_rows)
        slot_hit = sum(1 for r in paired_30_rows if r["reused"]) / len(paired_30_rows)
        full_mean = statistics.fmean(full_vals)
        llm_mean = statistics.fmean(llm_vals)
        slot_mean = statistics.fmean(slot_vals)
        # 稳态命中期望（使用全量 954 流命中率）
        full954_reuse = replay_by_mode["domain_pattern"]["full_954"]["reuse_rate_pct"] / 100.0
        t_bind_mean = timing["bind_full_954_x3"]["mean_ms"]
        steady_e2e_mean = full954_reuse * t_bind_mean + (1.0 - full954_reuse) * (full_mean + t_bind_mean)
        return {
            "n": len(paired_30_rows),
            "full_plan_p50_ms": round(_pct(full_vals, 50), 3),
            "full_plan_mean_ms": round(full_mean, 3),
            "llm_rewrite_e2e_p50_ms": round(_pct(llm_vals, 50), 3),
            "llm_rewrite_e2e_mean_ms": round(llm_mean, 3),
            "llm_rewrite_rework_rate_pct": round(100.0 * llm_rework, 2),
            "llm_rewrite_net_saving_mean_ms": round(full_mean - llm_mean, 3),
            "slot_bind_30_reuse_rate_pct": round(100.0 * slot_hit, 2),
            "slot_bind_30_e2e_p50_ms": round(_pct(slot_vals, 50), 4),
            "slot_bind_30_e2e_mean_ms": round(slot_mean, 3),
            "slot_bind_30_net_saving_mean_ms": round(full_mean - slot_mean, 3),
            "slot_bind_30_speedup_pct": round(100.0 * (full_mean - slot_mean) / full_mean, 2),
            "slot_bind_full954_expected_e2e_mean_ms": round(steady_e2e_mean, 3),
            "slot_bind_full954_expected_saving_pct": round(100.0 * (full_mean - steady_e2e_mean) / full_mean, 2),
            "slot_bind_token_saving_pct_on_hit": 100.0,
            "llm_rewrite_mean_tokens": round(statistics.fmean(pa_map[rid]["adapt_plan_tokens"] for rid in chosen_30_ids), 1),
            "full_plan_mean_tokens": round(statistics.fmean(pa_map[rid]["full_plan_tokens"] for rid in chosen_30_ids), 1),
        }

    summary = {
        "method": "structured_plan_template_slot_binding",
        "default_key_mode": "domain_pattern",
        "online_visible_only": True,
        "patterns_supported": 8,
        "timing_perf_counter": timing,
        "replay_ablation_by_key_mode": replay_by_mode,
        "mismatch_negative_control": mismatch_audit,
        "offline_sql_alignment_accuracy": {
            "paired_30": _ratio_dict(sql_eval_30),
            "full_954": _ratio_dict(sql_eval_954),
        },
        "five_seed_generalization_domain_pattern": {
            "reuse_rate_mean_pct": round(statistics.fmean(seed_reuse_rates), 2),
            "reuse_rate_std_pct": round(statistics.pstdev(seed_reuse_rates), 2),
            "cross_task_reuse_mean_pct": round(statistics.fmean(seed_cross_rates), 2),
            "cross_task_reuse_std_pct": round(statistics.pstdev(seed_cross_rates), 2),
            "by_seed": seed_details,
        },
        "paired_30_model_comparison": {
            "gemma-4-26b-a4b": _model_compare("gemma", gemma_pa),
            "qwen3.8-27b-gpu02": _model_compare("qwen", qwen_pa),
        },
    }

    io.write_jsonl(OUT_30_JSONL, paired_30_rows)
    io.write_json(OUT_SUMMARY_JSON, summary)
    print(f"已写 {OUT_30_JSONL}（{len(paired_30_rows)} 行）")
    print(f"已写 {OUT_SUMMARY_JSON}")

    # 8) 非破坏性写回成本表
    if args.writeback:
        tb = timing["bind_full_954_x3"]
        tf = timing["fallback_precond_fail_954_x3"]
        reuse954 = replay_by_mode["domain_pattern"]["full_954"]["reuse_rate_pct"]
        g_cmp = summary["paired_30_model_comparison"]["gemma-4-26b-a4b"]
        q_cmp = summary["paired_30_model_comparison"]["qwen3.8-27b-gpu02"]

        n_pc = _upsert_csv_row(
            COSTS_CSV,
            ("path", "stage", "model", "concurrency", "metric"),
            {
                "path": "plan",
                "stage": "slot_bind",
                "model": "local-deterministic",
                "concurrency": "1",
                "n": str(tb["n"]),
                "metric": "p50",
                "value_ms": f"{tb['p50_ms']:.6f}",
                "measured": "1",
                "mock": "",
                "note": (
                    f"思路1结构化参数模板本地槽位绑定实测（domain+pattern，零LLM调用）；"
                    f"p50={tb['p50_ms']:.4f}ms; p95={tb['p95_ms']:.4f}ms; mean={tb['mean_ms']:.4f}ms; "
                    f"checks={tb['mean_checks_traversed']}; full954_reuse={reuse954}%; "
                    f"pa30_saving: gemma={g_cmp['slot_bind_30_speedup_pct']}% qwen={q_cmp['slot_bind_30_speedup_pct']}%"
                ),
            },
        )
        n_fb = _upsert_csv_row(
            FALLBACK_CSV,
            ("obj_type", "fallback_path"),
            {
                "obj_type": "plan",
                "fallback_path": "plan_slot_bind_fallback",
                "stage": "slot_extract_and_precond_fail",
                "n": str(tf["n"]),
                "p50_ms": f"{tf['p50_ms']:.6f}",
                "p95_ms": f"{tf['p95_ms']:.6f}",
                "mean_ms": f"{tf['mean_ms']:.6f}",
                "measured": "1",
                "mock": "",
                "note": (
                    f"思路1计划槽位绑定前置门控拦截失败回退的纯本地探测开销（不含后续从头规划）；"
                    f"checks={tf['mean_checks_traversed']}；错配拦截率={mismatch_audit['mismatch_interception_rate_pct']}%"
                ),
            },
        )
        print(f"已非破坏性写回 {COSTS_CSV}（共 {n_pc} 行）与 {FALLBACK_CSV}（共 {n_fb} 行）")

    # 控制台核心摘要
    print("\n=== 核心实测摘要 ===")
    print(json.dumps(
        {
            "timing_bind_full_ms": timing["bind_full_954_x3"],
            "timing_fallback_ms": timing["fallback_precond_fail_954_x3"],
            "mismatch_negative_control": mismatch_audit,
            "offline_sql_acc_full954": summary["offline_sql_alignment_accuracy"]["full_954"],
            "paired_30_gemma": summary["paired_30_model_comparison"]["gemma-4-26b-a4b"],
            "paired_30_qwen": summary["paired_30_model_comparison"]["qwen3.8-27b-gpu02"],
        },
        ensure_ascii=False,
        indent=2,
    ))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
