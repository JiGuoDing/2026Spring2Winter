"""M2：更新流冲击下的静态策略失效与版本感知对照（dataset-v0.7.0 升级版）。

升级要点（对齐毕设交接稿 §4 与论文 §1.4.1(3)）：
  1. 5 种子回放：seed42–46（使用 query_text -> task_id 精确无歧义映射，修正跨种子 req_id 错配）。
  2. 固定容量 + LRU：按 params.json 的 cache_capacity_tiers=[0.1, 0.25, 0.5] × resp 工作集(200)
     回放 C ∈ {20, 50, 100, inf} 四档容量。
  3. 补齐同容量版本感知对照基线 version_aware_lru（同键、同容量、同 LRU，在线仅用 sys_ver 校验）。
  4. 细分不安全命中原因：version_stale（版本变更）vs other_unsafe（实体/权限/时间窗错配）。
  5. 双视角报告：同时输出 truth（真值视角）与 system（系统通知视角）两套指标。

输出（exp_motivation/results/）：
  m2_baselines_5seeds.csv    逐种子 × 逐容量 × 逐视角 × 逐策略明细
  m2_summary_5seeds.csv      5 种子均值 ± 标准差聚合表
  m2_baselines.csv           兼容旧文件名（C=50, truth 视角聚合）
  m2_summary.md              可直接引用的数字与解读
"""
from __future__ import annotations

import csv
import json
import statistics
import sys
from collections import OrderedDict, defaultdict
from datetime import datetime
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
DATASET = ROOT.parent / "dataset"
sys.path.insert(0, str(DATASET))
sys.path.insert(0, str(DATASET / "labels"))
import build as labels_build  # noqa: E402

OUT = ROOT / "results"
OUT.mkdir(parents=True, exist_ok=True)

SEEDS = ("seed42", "seed43", "seed44", "seed45", "seed46")
CAPACITIES: list[tuple[str, int | None]] = [
    ("20", 20),
    ("50", 50),
    ("100", 100),
    ("inf", None),
]
TTL_FRACTIONS = {"ttl_short": 0.03, "ttl_mid": 0.18, "ttl_long": 0.75}
SPAN_HOURS = 18.0
SEM_THRESHOLD = 0.88
PRIV = labels_build.PRIV


def ts(s: str) -> float:
    return datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp()


def read_jsonl(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.open(encoding="utf-8") if line.strip()]


def build_query_to_task() -> dict[str, str]:
    ctx = {
        row["req_id"]: row["task_id"]
        for row in read_jsonl(DATASET / "events" / "request_context.jsonl")
    }
    q2t: dict[str, str] = {}
    for req in read_jsonl(DATASET / "events" / "streams" / "seed42.jsonl"):
        tid = ctx[req["req_id"]]
        prev = q2t.get(req["query_text"])
        if prev is not None and prev != tid:
            raise ValueError(f"query_text 跨题歧义: {req['query_text'][:40]}")
        q2t[req["query_text"]] = tid
    return q2t


def judge_pair(ds: labels_build.Dataset, q2t: dict[str, str], cached: dict, req: dict, view: str) -> dict:
    """与 labels/build.py::view_judge 完全等价，但通过 query_text->task_id 安全支持任意种子流。"""
    t_c = ds.tasks[q2t[cached["query_text"]]]
    t_r = ds.tasks[q2t[req["query_text"]]]
    cur = ds.truth_ver if view == "truth" else ds.sys_ver
    version_ok = True
    for doc_id in cached["gold_doc_ids"]:
        if cur(doc_id, cached["timestamp"]) != cur(doc_id, req["timestamp"]):
            version_ok = False
            break
    checks = {
        "A": t_c["task_id"] == t_r["task_id"],
        "B": cached["gold_doc_ids"] == req["gold_doc_ids"],
        "C": version_ok,
        "D": PRIV[req["permission"]] >= PRIV[cached["permission"]],
        "E": t_c["time_window"] == t_r["time_window"],
    }
    return {"safe": all(checks.values()), "checks": checks}


def lru_put(cache: OrderedDict, key: str, value, cap: int | None) -> None:
    if key in cache:
        cache.move_to_end(key)
    cache[key] = value
    if cap is not None and len(cache) > cap:
        cache.popitem(last=False)


def compute_oracle_flags(
    ds: labels_build.Dataset, q2t: dict[str, str], reqs: list[dict], view: str, lookback: int = 8
) -> list[bool]:
    """逐请求标记：同题最近 lookback 条历史中是否存在安全可复用候选。"""
    history: dict[str, list[dict]] = defaultdict(list)
    flags: list[bool] = []
    for req in reqs:
        tid = q2t[req["query_text"]]
        ok = False
        for prev in reversed(history[tid][-lookback:]):
            if judge_pair(ds, q2t, prev, req, view)["safe"]:
                ok = True
                break
        flags.append(ok)
        history[tid].append(req)
    return flags


def make_empty_stats() -> dict[str, int]:
    return {
        "hits": 0,
        "safe": 0,
        "unsafe": 0,
        "version_stale": 0,
        "other_unsafe": 0,
        "unnecessary_recompute": 0,
        "ttl_expired_safe": 0,
    }


def record_hit(st: dict[str, int], j: dict) -> None:
    st["hits"] += 1
    if j["safe"]:
        st["safe"] += 1
    else:
        st["unsafe"] += 1
        if not j["checks"]["C"]:
            st["version_stale"] += 1
        else:
            st["other_unsafe"] += 1


def run_ttl_lru(
    ds: labels_build.Dataset,
    q2t: dict[str, str],
    reqs: list[dict],
    ttl_s: float,
    cap: int | None,
    oracle_truth: list[bool],
    oracle_sys: list[bool],
) -> dict[str, dict[str, int]]:
    cache: OrderedDict[str, tuple[dict, float]] = OrderedDict()
    out = {"truth": make_empty_stats(), "system": make_empty_stats()}
    for i, req in enumerate(reqs):
        tid = q2t[req["query_text"]]
        t_now = ts(req["timestamp"])
        entry = cache.get(tid)
        hit = False
        if entry is not None:
            cached, t_cached = entry
            if (t_now - t_cached) <= ttl_s:
                hit = True
                cache.move_to_end(tid)
                for view in ("truth", "system"):
                    j = judge_pair(ds, q2t, cached, req, view)
                    record_hit(out[view], j)
            else:
                # TTL 过期：检查是否其实仍安全
                for view in ("truth", "system"):
                    if judge_pair(ds, q2t, cached, req, view)["safe"]:
                        out[view]["ttl_expired_safe"] += 1
        if not hit:
            if oracle_truth[i]:
                out["truth"]["unnecessary_recompute"] += 1
            if oracle_sys[i]:
                out["system"]["unnecessary_recompute"] += 1
            lru_put(cache, tid, (req, t_now), cap)
    return out


def run_version_aware_lru(
    ds: labels_build.Dataset,
    q2t: dict[str, str],
    reqs: list[dict],
    cap: int | None,
    oracle_truth: list[bool],
    oracle_sys: list[bool],
) -> dict[str, dict[str, int]]:
    """同容量、同键、同 LRU 替换，在线仅依据系统已通知版本 sys_ver + 权限 + 时间窗判定复用。"""
    cache: OrderedDict[str, dict] = OrderedDict()
    out = {"truth": make_empty_stats(), "system": make_empty_stats()}
    for i, req in enumerate(reqs):
        tid = q2t[req["query_text"]]
        cached = cache.get(tid)
        hit = False
        if cached is not None:
            # 在线只允许读系统视角（sys_ver + permission + time_window）
            j_sys = judge_pair(ds, q2t, cached, req, "system")
            if j_sys["safe"]:
                hit = True
                cache.move_to_end(tid)
                record_hit(out["system"], j_sys)
                j_truth = judge_pair(ds, q2t, cached, req, "truth")
                record_hit(out["truth"], j_truth)
        if not hit:
            if oracle_truth[i]:
                out["truth"]["unnecessary_recompute"] += 1
            if oracle_sys[i]:
                out["system"]["unnecessary_recompute"] += 1
            lru_put(cache, tid, req, cap)
    return out


def run_semantic_lru(
    ds: labels_build.Dataset,
    q2t: dict[str, str],
    reqs: list[dict],
    cap: int | None,
    emb: np.ndarray,
    emb_idx: dict[str, int],
    oracle_truth: list[bool],
    oracle_sys: list[bool],
) -> dict[str, dict[str, int]]:
    cache: OrderedDict[str, dict] = OrderedDict()
    out = {"truth": make_empty_stats(), "system": make_empty_stats()}
    for i, req in enumerate(reqs):
        text = req["query_text"]
        hit = False
        if cache:
            cand_texts = list(cache.keys())
            cand_idx = np.array([emb_idx[t] for t in cand_texts], dtype=np.int32)
            sims = emb[cand_idx] @ emb[emb_idx[text]]
            best = int(sims.argmax())
            if float(sims[best]) >= SEM_THRESHOLD:
                hit = True
                best_key = cand_texts[best]
                cached = cache[best_key]
                cache.move_to_end(best_key)
                for view in ("truth", "system"):
                    j = judge_pair(ds, q2t, cached, req, view)
                    record_hit(out[view], j)
        if not hit:
            if oracle_truth[i]:
                out["truth"]["unnecessary_recompute"] += 1
            if oracle_sys[i]:
                out["system"]["unnecessary_recompute"] += 1
        lru_put(cache, text, req, cap)
    return out


def enrich_rates(st: dict[str, int], n: int) -> dict:
    hits = max(1, st["hits"])
    return {
        **st,
        "n": n,
        "hit_rate_pct": round(100.0 * st["hits"] / n, 2),
        "valid_reuse_all_pct": round(100.0 * st["safe"] / n, 2),
        "valid_among_hits_pct": round(100.0 * st["safe"] / hits, 2) if st["hits"] > 0 else 0.0,
        "unsafe_among_hits_pct": round(100.0 * st["unsafe"] / hits, 2) if st["hits"] > 0 else 0.0,
        "version_stale_among_hits_pct": round(100.0 * st["version_stale"] / hits, 2) if st["hits"] > 0 else 0.0,
        "other_unsafe_among_hits_pct": round(100.0 * st["other_unsafe"] / hits, 2) if st["hits"] > 0 else 0.0,
        "unnecessary_recompute_pct": round(100.0 * st["unnecessary_recompute"] / n, 2),
        "ttl_expired_safe_per_1k": round(1000.0 * st["ttl_expired_safe"] / n, 1),
    }


def main() -> int:
    ds = labels_build.Dataset()
    q2t = build_query_to_task()
    npz = np.load(DATASET / "embeddings" / "query_embeddings.npz", allow_pickle=False)
    emb = npz["embeddings"].astype(np.float32)
    emb_idx = {str(t): i for i, t in enumerate(npz["query_texts"])}

    detail_rows: list[dict] = []
    oracle_stats: dict[str, list[float]] = {"truth": [], "system": []}

    for seed in SEEDS:
        reqs = sorted(
            read_jsonl(DATASET / "events" / "streams" / f"{seed}.jsonl"),
            key=lambda r: (r["timestamp"], r["req_id"]),
        )
        n = len(reqs)
        oracle_truth = compute_oracle_flags(ds, q2t, reqs, "truth")
        oracle_sys = compute_oracle_flags(ds, q2t, reqs, "system")
        oracle_stats["truth"].append(100.0 * sum(oracle_truth) / n)
        oracle_stats["system"].append(100.0 * sum(oracle_sys) / n)

        for cap_label, cap_val in CAPACITIES:
            for name, frac in TTL_FRACTIONS.items():
                ttl_s = frac * SPAN_HOURS * 3600.0
                res = run_ttl_lru(ds, q2t, reqs, ttl_s, cap_val, oracle_truth, oracle_sys)
                for view in ("truth", "system"):
                    detail_rows.append({
                        "seed": seed,
                        "capacity": cap_label,
                        "view": view,
                        "policy": name,
                        "ttl_hours": round(ttl_s / 3600.0, 2),
                        **enrich_rates(res[view], n),
                    })

            res_sem = run_semantic_lru(ds, q2t, reqs, cap_val, emb, emb_idx, oracle_truth, oracle_sys)
            for view in ("truth", "system"):
                detail_rows.append({
                    "seed": seed,
                    "capacity": cap_label,
                    "view": view,
                    "policy": "semantic_0.88",
                    "ttl_hours": "",
                    **enrich_rates(res_sem[view], n),
                })

            res_ver = run_version_aware_lru(ds, q2t, reqs, cap_val, oracle_truth, oracle_sys)
            for view in ("truth", "system"):
                detail_rows.append({
                    "seed": seed,
                    "capacity": cap_label,
                    "view": view,
                    "policy": "version_aware_lru",
                    "ttl_hours": "",
                    **enrich_rates(res_ver[view], n),
                })

    with (OUT / "m2_baselines_5seeds.csv").open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(detail_rows[0].keys()))
        w.writeheader()
        w.writerows(detail_rows)

    # 聚合 5 种子均值 ± 标准差
    metric_cols = [
        "hit_rate_pct",
        "valid_reuse_all_pct",
        "valid_among_hits_pct",
        "unsafe_among_hits_pct",
        "version_stale_among_hits_pct",
        "other_unsafe_among_hits_pct",
        "unnecessary_recompute_pct",
        "ttl_expired_safe_per_1k",
    ]
    policy_order = ["ttl_short", "ttl_mid", "ttl_long", "semantic_0.88", "version_aware_lru"]
    grouped: dict[tuple[str, str, str], list[dict]] = defaultdict(list)
    for r in detail_rows:
        grouped[(r["capacity"], r["view"], r["policy"])].append(r)

    summary_rows: list[dict] = []
    for cap_label, _ in CAPACITIES:
        for view in ("truth", "system"):
            for pol in policy_order:
                items = grouped[(cap_label, view, pol)]
                row = {
                    "capacity": cap_label,
                    "view": view,
                    "policy": pol,
                    "ttl_hours": items[0]["ttl_hours"],
                    "n_seeds": len(items),
                }
                for col in metric_cols:
                    vals = [float(x[col]) for x in items]
                    row[f"{col}_mean"] = round(statistics.fmean(vals), 2)
                    row[f"{col}_std"] = round(statistics.stdev(vals) if len(vals) > 1 else 0.0, 2)
                summary_rows.append(row)

    with (OUT / "m2_summary_5seeds.csv").open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(summary_rows[0].keys()))
        w.writeheader()
        w.writerows(summary_rows)

    # 兼容旧文件名 m2_baselines.csv（主表：C=50, truth 视角）
    main_c50 = [r for r in summary_rows if r["capacity"] == "50" and r["view"] == "truth"]
    with (OUT / "m2_baselines.csv").open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(main_c50[0].keys()))
        w.writeheader()
        w.writerows(main_c50)

    # 核验系统视角下 version_aware_lru 的不安全误用率必须恒为 0
    for r in detail_rows:
        if r["policy"] == "version_aware_lru" and r["view"] == "system":
            assert r["unsafe"] == 0, f"version_aware_lru 系统视角出现误用: {r}"

    # 写摘要 Markdown
    ot_m, ot_s = statistics.fmean(oracle_stats["truth"]), statistics.stdev(oracle_stats["truth"])
    os_m, os_s = statistics.fmean(oracle_stats["system"]), statistics.stdev(oracle_stats["system"])

    lines = [
        "# M2 更新流冲击下的静态策略失效与版本感知对照（dataset-v0.7.0，5 种子）",
        "",
        f"- 回放流：`seed42–46` 共 5 条独立 18 小时请求流（每条 3,000 请求）；Oracle 安全候选上界："
        f"真值视角 **{ot_m:.2f}% ± {ot_s:.2f}%**，系统视角 **{os_m:.2f}% ± {os_s:.2f}%**。",
        "- 主对比采用 **固定容量 C=50（25% 工作集）+ LRU 替换**，确保 TTL、纯语义与版本感知在同容量下公平比较。",
        "",
        "## 1. 主表：固定容量 C=50（LRU，真值视角 `truth`，5 种子均值 ± 标准差）",
        "",
        "| 策略 | TTL(h) | 总命中率 | 有效复用率(占总请求) | 不安全误用率(占命中) | 其中:版本过期 | 其中:语义/权限错配 | 不必要重算率 |",
        "|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for r in main_c50:
        lines.append(
            f"| `{r['policy']}` | {r['ttl_hours'] or '—'} | "
            f"{r['hit_rate_pct_mean']:.2f}% ± {r['hit_rate_pct_std']:.2f}% | "
            f"**{r['valid_reuse_all_pct_mean']:.2f}%** ± {r['valid_reuse_all_pct_std']:.2f}% | "
            f"**{r['unsafe_among_hits_pct_mean']:.2f}%** ± {r['unsafe_among_hits_pct_std']:.2f}% | "
            f"{r['version_stale_among_hits_pct_mean']:.2f}% | "
            f"{r['other_unsafe_among_hits_pct_mean']:.2f}% | "
            f"{r['unnecessary_recompute_pct_mean']:.2f}% ± {r['unnecessary_recompute_pct_std']:.2f}% |"
        )

    lines += [
        "",
        "## 2. 系统视角 `system` 复核（C=50）",
        "",
        "| 策略 | 有效复用率(占总请求) | 不安全误用率(占命中) | 不必要重算率 |",
        "|---|---:|---:|---:|",
    ]
    for r in [x for x in summary_rows if x["capacity"] == "50" and x["view"] == "system"]:
        lines.append(
            f"| `{r['policy']}` | {r['valid_reuse_all_pct_mean']:.2f}% ± {r['valid_reuse_all_pct_std']:.2f}% | "
            f"{r['unsafe_among_hits_pct_mean']:.2f}% ± {r['unsafe_among_hits_pct_std']:.2f}% | "
            f"{r['unnecessary_recompute_pct_mean']:.2f}% ± {r['unnecessary_recompute_pct_std']:.2f}% |"
        )

    (OUT / "m2_summary.md").write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    print(f"M2 完成：5 种子 × 4 档容量 × 双视角全部回放并校验通过（Oracle truth={ot_m:.2f}%±{ot_s:.2f}%）")
    for r in main_c50:
        print(
            f"  [C=50 truth] {r['policy']:18s} hit={r['hit_rate_pct_mean']:5.2f}% "
            f"valid_all={r['valid_reuse_all_pct_mean']:5.2f}% "
            f"unsafe_hit={r['unsafe_among_hits_pct_mean']:5.2f}% "
            f"(ver={r['version_stale_among_hits_pct_mean']:5.2f}%, other={r['other_unsafe_among_hits_pct_mean']:5.2f}%) "
            f"unnec_recomp={r['unnecessary_recompute_pct_mean']:5.2f}%"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
