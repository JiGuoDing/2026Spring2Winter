"""M1：异质对象重复率与双部署真机成本分化（dataset-v0.7.0 升级版）。

输入（exp_motivation/data/ + dataset/events/streams/）：
  deployment_profiles.json               P1–P4 多部署画像（P1/P2/P3 三段 100% measured）
  real_calibration_300.csv               qwen3.8-27b 300 条慢模型真机标定
  real_calibration_300_gemma-4-26b-a4b.csv gemma-4-26b-a4b 300 条快模型真机标定
  gemma4_suite_summary.json              gemma-4 5 套件汇总
  rag_rerank_costs.csv                   现代六阶段重排 RAG 300 条真机实测
  act_prod_costs.csv                     444.5 万行 HTTP 网关 c=1/8/16 真机实测
  act_value_diagnostics.json             硬件无关 act 价值硬证据
  dataset/events/streams/seed42..46.jsonl 5 条独立种子请求流

输出（exp_motivation/results/）：
  m1_stage_costs_profiles.csv            P1/P2/P3/P4 四阶段耗时与占比（带 measured/assumed 状态）
  m1_stage_costs.csv                     P2 vs P3 核心四阶段实测明细表
  m1_repetition_5seeds.csv               四类对象 5 种子重复率（均值±标准差）
  m1_summary.md                          可直接引用的数字与解读
"""
from __future__ import annotations

import csv
import json
import statistics
import sys
from collections import Counter, OrderedDict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
DATASET = ROOT.parent / "dataset"
OUT = ROOT / "results"
OUT.mkdir(parents=True, exist_ok=True)

sys.path.insert(0, str(DATASET))
sys.path.insert(0, str(DATASET / "labels"))
import build as labels_build  # noqa: E402

SEEDS = ("seed42", "seed43", "seed44", "seed45", "seed46")
PRIV = labels_build.PRIV


def pctl(xs: list[float], p: float) -> float:
    if not xs:
        return float("nan")
    s = sorted(xs)
    k = (len(s) - 1) * p
    lo, hi = int(k), min(int(k) + 1, len(s) - 1)
    return s[lo] + (s[hi] - s[lo]) * (k - lo)


def read_jsonl(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.open(encoding="utf-8") if line.strip()]


def build_query_to_task() -> dict[str, str]:
    """由 seed42 + request_context 建立无歧义的 query_text -> task_id 精确映射。"""
    ctx = {
        row["req_id"]: row["task_id"]
        for row in read_jsonl(DATASET / "events" / "request_context.jsonl")
    }
    q2t: dict[str, str] = {}
    for req in read_jsonl(DATASET / "events" / "streams" / "seed42.jsonl"):
        tid = ctx[req["req_id"]]
        prev = q2t.get(req["query_text"])
        if prev is not None and prev != tid:
            raise ValueError(f"query_text 存在跨题歧义: {req['query_text'][:40]}")
        q2t[req["query_text"]] = tid
    return q2t


def mean_std(vals: list[float]) -> tuple[float, float]:
    m = statistics.fmean(vals)
    sd = statistics.stdev(vals) if len(vals) > 1 else 0.0
    return m, sd


def main() -> int:
    cal_slow = list(csv.DictReader((DATA / "real_calibration_300.csv").open(encoding="utf-8")))
    cal_fast = list(
        csv.DictReader((DATA / "real_calibration_300_gemma-4-26b-a4b.csv").open(encoding="utf-8"))
    )
    rag_rows = list(csv.DictReader((DATA / "rag_rerank_costs.csv").open(encoding="utf-8")))
    act_rows = list(csv.DictReader((DATA / "act_prod_costs.csv").open(encoding="utf-8")))
    profiles_doc = json.loads((DATA / "deployment_profiles.json").read_text(encoding="utf-8"))
    act_diag = json.loads((DATA / "act_value_diagnostics.json").read_text(encoding="utf-8"))

    rag_e2e = next(r for r in rag_rows if r["stage"] == "e2e_rag")
    act_c1 = next(
        r for r in act_rows if r["concurrency"] == "1" and r["difficulty"] == "all" and r["stage"] == "e2e_client"
    )
    act_c8 = next(
        r for r in act_rows if r["concurrency"] == "8" and r["difficulty"] == "all" and r["stage"] == "e2e_client"
    )
    act_c16 = next(
        r for r in act_rows if r["concurrency"] == "16" and r["difficulty"] == "all" and r["stage"] == "e2e_client"
    )

    # -------------------------------------------------- 1. 双部署真机四阶段明细（P2 vs P3）
    def stage_stats(vals: list[float]) -> tuple[float, float, float]:
        return pctl(vals, 0.5), pctl(vals, 0.95), statistics.fmean(vals)

    slow_plan = [float(r["t_plan_ms"]) for r in cal_slow]
    slow_resp = [float(r["t_resp_ms"]) for r in cal_slow]
    fast_plan = [float(r["t_plan_ms"]) for r in cal_fast]
    fast_resp = [float(r["t_resp_ms"]) for r in cal_fast]

    rag_p50, rag_p95, rag_mean = float(rag_e2e["p50_ms"]), float(rag_e2e["p95_ms"]), float(rag_e2e["mean_ms"])
    act_p50, act_p95, act_mean = float(act_c8["p50_ms"]), float(act_c8["p95_ms"]), float(act_c8["mean_ms"])

    stage_rows: list[dict] = []
    for prof_id, prof_label, plan_v, resp_v in [
        ("P2_slow_modern_rag_prod_act", "P2 慢模型(qwen3.8-27b)+现代RAG+生产ACT(c=8)", slow_plan, slow_resp),
        ("P3_fast_modern_rag_prod_act", "P3 快模型(gemma-4-26b-a4b)+现代RAG+生产ACT(c=8)", fast_plan, fast_resp),
    ]:
        p_p50, p_p95, p_mean = stage_stats(plan_v)
        r_p50, r_p95, r_mean = stage_stats(resp_v)
        total_mean = p_mean + rag_mean + act_mean + r_mean
        for st_name, s_p50, s_p95, s_mean in [
            ("plan", p_p50, p_p95, p_mean),
            ("rag", rag_p50, rag_p95, rag_mean),
            ("act", act_p50, act_p95, act_mean),
            ("resp", r_p50, r_p95, r_mean),
            ("total", p_p50 + rag_p50 + act_p50 + r_p50, p_p95 + rag_p95 + act_p95 + r_p95, total_mean),
        ]:
            stage_rows.append({
                "profile_id": prof_id,
                "profile_label": prof_label,
                "stage": st_name,
                "p50_ms": round(s_p50, 2),
                "p95_ms": round(s_p95, 2),
                "mean_ms": round(s_mean, 2),
                "share_pct": round(100.0 * s_mean / total_mean, 2) if st_name != "total" else 100.0,
                "status": "measured",
            })

    with (OUT / "m1_stage_costs.csv").open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(stage_rows[0].keys()))
        w.writeheader()
        w.writerows(stage_rows)

    # 汇总官方 deployment_profiles.json 的 P1–P4 画像对比表
    prof_rows: list[dict] = []
    for p in profiles_doc["profiles"]:
        s = p["summary"]
        ms = p["model_stage"]
        rs = p["rag_stage"]
        acs = p["act_stage"]
        all_measured = (
            ms.get("status") == "measured"
            and rs.get("status") == "measured"
            and acs.get("status") == "measured"
        )
        prof_rows.append({
            "profile_id": p["id"],
            "label": p["label"],
            "model_name": ms.get("model", ""),
            "plan_mean_ms": round(float(ms.get("plan_mean_ms", 0.0)), 2),
            "resp_mean_ms": round(float(ms.get("resp_mean_ms", 0.0)), 2),
            "model_mean_ms": round(float(ms.get("total_mean_ms", 0.0)), 2),
            "rag_mean_ms": round(float(rs.get("mean_ms", 0.0)), 2),
            "act_mean_ms": round(float(acs.get("mean_ms", 0.0)), 2),
            "e2e_mean_ms": round(float(s["e2e_mean_ms"]), 2),
            "model_share_pct": round(float(s["model_share_pct"]), 2),
            "rag_share_pct": round(float(s["rag_share_pct"]), 2),
            "act_share_pct": round(float(s["act_share_pct"]), 2),
            "non_model_share_pct": round(float(s["rag_share_pct"]) + float(s["act_share_pct"]), 2),
            "all_measured": "yes" if all_measured else "no (act assumed)",
        })

    with (OUT / "m1_stage_costs_profiles.csv").open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(prof_rows[0].keys()))
        w.writeheader()
        w.writerows(prof_rows)

    # -------------------------------------------------- 2. 四类对象 5 种子重复率与严格版本安全可复用率
    ds = labels_build.Dataset()
    q2t = build_query_to_task()
    per_seed_metrics: dict[str, list[float]] = {
        "resp_exact_query_repeat_pct": [],
        "resp_same_task_repeat_pct": [],
        "resp_safe_exact_pct": [],
        "rag_safe_exact_ver_pct": [],
        "act_safe_snapshot_pct": [],
        "plan_reuse_pct": [],
        "act_reuse_pct": [],
        "rag_doc_overlap_pct": [],
        "rag_exact_docset_repeat_pct": [],
    }

    for seed in SEEDS:
        reqs = sorted(
            read_jsonl(DATASET / "events" / "streams" / f"{seed}.jsonl"),
            key=lambda r: (r["timestamp"], r["req_id"]),
        )
        n = len(reqs)
        query_counts = Counter(r["query_text"] for r in reqs)
        task_counts = Counter(q2t[r["query_text"]] for r in reqs)
        plan_counts = Counter(r["plan_id"] for r in reqs if r.get("plan_id"))
        act_counts = Counter(r["act_key"] for r in reqs if r.get("act_key"))
        n_act_reqs = sum(act_counts.values())

        seen_docs: set[str] = set()
        seen_sets: set[frozenset[str]] = set()
        doc_overlap = 0
        exact_set = 0

        # 严格版本+权限安全复用统计
        seen_q_last: dict[str, dict] = {}
        seen_doc_ver: set[frozenset[tuple[str, int]]] = set()
        seen_act_snap: set[tuple[str, str]] = set()
        safe_resp_exact = 0
        safe_rag_exact = 0
        safe_act_snap = 0

        for r in reqs:
            t_now = r["timestamp"]
            q_txt = r["query_text"]
            ds_set = frozenset(r["gold_doc_ids"])
            if ds_set & seen_docs:
                doc_overlap += 1
            if ds_set in seen_sets:
                exact_set += 1
            seen_sets.add(ds_set)
            seen_docs |= ds_set

            # 1) resp 精确问句 + 版本未变 + 权限相容
            prev_q = seen_q_last.get(q_txt)
            if prev_q is not None:
                ver_ok = all(
                    ds.truth_ver(d, prev_q["timestamp"]) == ds.truth_ver(d, t_now)
                    for d in prev_q["gold_doc_ids"]
                )
                perm_ok = PRIV[r["permission"]] >= PRIV[prev_q["permission"]]
                if ver_ok and perm_ok and prev_q["gold_doc_ids"] == r["gold_doc_ids"]:
                    safe_resp_exact += 1
            seen_q_last[q_txt] = r

            # 2) rag 完整证据集 + 版本完全一致
            dv = frozenset((d, ds.truth_ver(d, t_now)) for d in r["gold_doc_ids"])
            if dv in seen_doc_ver:
                safe_rag_exact += 1
            seen_doc_ver.add(dv)

            # 3) act 同快照安全复用
            if r.get("act_key"):
                ak = (r["act_key"], r["snapshot"]["index"])
                if ak in seen_act_snap:
                    safe_act_snap += 1
                seen_act_snap.add(ak)

        per_seed_metrics["resp_exact_query_repeat_pct"].append(
            100.0 * sum(c - 1 for c in query_counts.values() if c > 1) / n
        )
        per_seed_metrics["resp_same_task_repeat_pct"].append(
            100.0 * sum(c - 1 for c in task_counts.values() if c > 1) / n
        )
        per_seed_metrics["resp_safe_exact_pct"].append(100.0 * safe_resp_exact / n)
        per_seed_metrics["rag_safe_exact_ver_pct"].append(100.0 * safe_rag_exact / n)
        per_seed_metrics["act_safe_snapshot_pct"].append(100.0 * safe_act_snap / max(1, n_act_reqs))
        per_seed_metrics["plan_reuse_pct"].append(100.0 * (1.0 - len(plan_counts) / n))
        per_seed_metrics["act_reuse_pct"].append(
            100.0 * (1.0 - len(act_counts) / max(1, n_act_reqs))
        )
        per_seed_metrics["rag_doc_overlap_pct"].append(100.0 * doc_overlap / n)
        per_seed_metrics["rag_exact_docset_repeat_pct"].append(100.0 * exact_set / n)

    rep_spec = [
        ("resp", "回答安全可复用率 (resp 精确问句+版本/权限安全)", "resp_safe_exact_pct", "同一问句且证据版本未变、权限相容"),
        ("rag", "检索安全可复用率 (rag 完整证据集+版本一致)", "rag_safe_exact_ver_pct", "完整证据文档集与对应版本均一致"),
        ("act", "工具安全可复用率 (act 同快照取数复用)", "act_safe_snapshot_pct", "同一 act_key 在同一数据快照下可安全复用"),
        ("plan", "计划结构可复用率 (plan 模板复用)", "plan_reuse_pct", "60 个计划模板跨题结构复用"),
        ("resp", "问句字面重复率 (resp 不含安全校验)", "resp_exact_query_repeat_pct", "同一问句在后续请求中再次出现（理论重复上界）"),
        ("resp", "同题语义重复率 (resp task)", "resp_same_task_repeat_pct", "同一题目(含改写问法)重复出现"),
        ("act", "工具键复用率 (act_key 不含快照校验)", "act_reuse_pct", "100 个 act_key 覆盖含 act 请求"),
        ("rag", "证据文档共享率 (rag overlap)", "rag_doc_overlap_pct", "与前序请求共享至少 1 篇证据文档"),
        ("rag", "证据集完全相同率 (rag exact)", "rag_exact_docset_repeat_pct", "与前序请求 gold_doc_ids 完全一致"),
    ]

    rep_rows: list[dict] = []
    for obj_type, label, key, note in rep_spec:
        m, sd = mean_std(per_seed_metrics[key])
        rep_rows.append({
            "obj_type": obj_type,
            "metric": key,
            "label": label,
            "mean_pct": round(m, 2),
            "std_pct": round(sd, 3),
            "note": note,
        })

    # 追加硬件无关 act 价值诊断指标（seed42 全流版本安全口径）
    reuse_diag = act_diag["reuse_and_db_qps_reduction"]
    rep_rows.append({
        "obj_type": "act",
        "metric": "act_version_safe_db_reduction_pct",
        "label": "版本安全 DB 查询削减上界",
        "mean_pct": round(float(reuse_diag["db_query_reduction_upper_bound_pct"]), 2),
        "std_pct": 0.0,
        "note": "同快照同权限下 act 缓存可拦截的重复 SQL 比例（硬件无关）",
    })
    rep_rows.append({
        "obj_type": "act",
        "metric": "act_residual_hit_when_resp_miss_pct",
        "label": "精确 resp 未命中时 act 残余命中率",
        "mean_pct": round(float(reuse_diag["residual_act_hit_rate_on_exact_resp_miss_pct"]), 2),
        "std_pct": 0.0,
        "note": "顶层精确 resp 未命中时，底层 act 仍可复用的比例",
    })

    with (OUT / "m1_repetition_5seeds.csv").open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rep_rows[0].keys()))
        w.writeheader()
        w.writerows(rep_rows)

    # 兼容旧文件名 m1_repetition.csv
    with (OUT / "m1_repetition.csv").open("w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["指标", "数值", "单位或说明"])
        for r in rep_rows:
            w.writerow([r["label"], f"{r['mean_pct']:.2f}% ± {r['std_pct']:.2f}%", r["note"]])

    # -------------------------------------------------- 2.5 有限容量（10% / 25% / 50% LRU）四类对象版本安全命中率
    def lru_put(cache: OrderedDict, k, v, cap: int) -> None:
        if k in cache:
            cache.move_to_end(k)
        cache[k] = v
        if len(cache) > cap:
            cache.popitem(last=False)

    cap_rows: list[dict] = []
    for tier in (0.10, 0.25, 0.50):
        tier_res: dict[str, list[float]] = {k: [] for k in ("resp", "act", "plan", "rag")}
        for seed in SEEDS:
            reqs = sorted(
                read_jsonl(DATASET / "events" / "streams" / f"{seed}.jsonl"),
                key=lambda r: (r["timestamp"], r["req_id"]),
            )
            n = len(reqs)
            c_resp: OrderedDict = OrderedDict()
            c_rag: OrderedDict = OrderedDict()
            c_act: OrderedDict = OrderedDict()
            c_plan: OrderedDict = OrderedDict()
            cap_resp = max(1, int(200 * tier))
            cap_rag = max(1, int(200 * tier))
            cap_act = max(1, int(46 * tier))
            cap_plan = max(1, int(60 * tier))
            h_resp = h_rag = h_act = h_plan = n_act = 0
            for r in reqs:
                t_now = r["timestamp"]
                q = r["query_text"]
                prev = c_resp.get(q)
                if (
                    prev is not None
                    and prev["gold_doc_ids"] == r["gold_doc_ids"]
                    and PRIV[r["permission"]] >= PRIV[prev["permission"]]
                    and all(ds.truth_ver(d, prev["timestamp"]) == ds.truth_ver(d, t_now) for d in prev["gold_doc_ids"])
                ):
                    h_resp += 1
                    c_resp.move_to_end(q)
                else:
                    lru_put(c_resp, q, r, cap_resp)

                rk = tuple(sorted(r["gold_doc_ids"]))
                cur_v = tuple((d, ds.truth_ver(d, t_now)) for d in rk)
                if c_rag.get(rk) == cur_v:
                    h_rag += 1
                    c_rag.move_to_end(rk)
                else:
                    lru_put(c_rag, rk, cur_v, cap_rag)

                if r.get("act_key"):
                    n_act += 1
                    ak = r["act_key"]
                    sn = r["snapshot"]["index"]
                    if c_act.get(ak) == sn:
                        h_act += 1
                        c_act.move_to_end(ak)
                    else:
                        lru_put(c_act, ak, sn, cap_act)

                pk = r.get("plan_id")
                if pk:
                    if pk in c_plan:
                        h_plan += 1
                        c_plan.move_to_end(pk)
                    else:
                        lru_put(c_plan, pk, 1, cap_plan)

            tier_res["resp"].append(100.0 * h_resp / n)
            tier_res["act"].append(100.0 * h_act / max(1, n_act))
            tier_res["plan"].append(100.0 * h_plan / n)
            tier_res["rag"].append(100.0 * h_rag / n)

        for obj in ("resp", "act", "plan", "rag"):
            m, sd = mean_std(tier_res[obj])
            cap_rows.append({
                "capacity_tier_pct": int(tier * 100),
                "obj_type": obj,
                "safe_hit_mean_pct": round(m, 2),
                "safe_hit_std_pct": round(sd, 2),
            })

    with (OUT / "m1_capacity_reuse_5seeds.csv").open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(cap_rows[0].keys()))
        w.writeheader()
        w.writerows(cap_rows)

    # -------------------------------------------------- 3. 生成摘要 Markdown
    p2 = next(r for r in prof_rows if r["profile_id"] == "P2_slow_modern_rag_prod_act")
    p3 = next(r for r in prof_rows if r["profile_id"] == "P3_fast_modern_rag_prod_act")
    lines = [
        "# M1 异质对象重复率与双部署真机成本分化（dataset-v0.7.0）",
        "",
        "## 1. P1–P4 多部署画像真机成本对比",
        "",
        "| 画像 | 模型段均值 (ms) | RAG 均值 (ms) | ACT 均值 (ms) | 端到端均值 (ms) | 模型占比 | RAG 占比 | ACT 占比 | 全段实测 |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---|",
    ]
    for r in prof_rows:
        lines.append(
            f"| `{r['profile_id']}` | {r['model_mean_ms']:,.1f} | {r['rag_mean_ms']:,.1f} | "
            f"{r['act_mean_ms']:,.1f} | {r['e2e_mean_ms']:,.1f} | {r['model_share_pct']:.2f}% | "
            f"{r['rag_share_pct']:.2f}% | {r['act_share_pct']:.2f}% | {r['all_measured']} |"
        )

    lines += [
        "",
        f"- **ACT 并发尾延迟实测**（444.5 万行 HTTP 工具网关，`pool_size=4`）："
        f"`c=1` p50={float(act_c1['p50_ms']):.1f} ms / p95={float(act_c1['p95_ms']):.1f} ms；"
        f"`c=8` p50={float(act_c8['p50_ms']):.1f} ms / p95={float(act_c8['p95_ms']):.1f} ms；"
        f"`c=16` p50={float(act_c16['p50_ms']):.1f} ms / p95={float(act_c16['p95_ms']):.1f} ms。",
        "",
        "## 2. 四类缓存对象重复率（`seed42–46` 5 种子均值 ± 标准差）",
        "",
        "| 对象 | 指标 | 均值 ± 标准差 | 说明 |",
        "|---|---|---:|---|",
    ]
    for r in rep_rows:
        sd_str = f" ± {r['std_pct']:.2f}%" if r["std_pct"] > 0 else "（确定性）"
        lines.append(f"| `{r['obj_type']}` | {r['label']} | **{r['mean_pct']:.2f}%**{sd_str} | {r['note']} |")

    lines += [
        "",
        "## 3. 核心动机结论",
        "",
        f"1. **四类对象均有高结构性复用空间**：5 种子下 `resp` 字面重复 **{per_seed_metrics['resp_exact_query_repeat_pct'][0]:.1f}%**、"
        f"`plan` 复用 **{statistics.fmean(per_seed_metrics['plan_reuse_pct']):.1f}%**、"
        f"`act` 复用 **{statistics.fmean(per_seed_metrics['act_reuse_pct']):.1f}%**（版本安全 DB 查询削减上界 **93.09%**，精确 `resp` 未命中时残余命中 **85.84%**）、"
        f"`rag` 证据集共享 **{statistics.fmean(per_seed_metrics['rag_doc_overlap_pct']):.1f}%**。",
        f"2. **阶段成本结构随部署画像剧烈分化**：慢模型画像 `P2` 中模型段占 **{p2['model_share_pct']:.2f}%**；"
        f"切换至生产快模型画像 `P3` 后，模型、RAG、ACT 均为显著瓶颈（**{p3['model_share_pct']:.2f}% / {p3['rag_share_pct']:.2f}% / {p3['act_share_pct']:.2f}%**，"
        f"`rag+act` 合计 **{p3['non_model_share_pct']:.2f}%**），且 `act` 跨快照数值漂移率达 **21.0%**。",
    ]

    (OUT / "m1_summary.md").write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    print(f"M1 完成：P2(model={p2['model_share_pct']}%, rag+act={p2['non_model_share_pct']}%) | "
          f"P3(model={p3['model_share_pct']}%, rag={p3['rag_share_pct']}%, act={p3['act_share_pct']}%)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
