"""基于真实生产 Agent / LLM 负载 Trace 嫁接生成两条 3,000 请求流 sidecar（dataset-v0.9.0）。

真实负载来源：
  1. Mooncake FAST'25 `toolagent_trace.jsonl`（Kimi 生产工具代理流，23,608 请求，毫秒时间戳 + 512-token 块哈希）
  2. Azure LLM Inference Trace `trace2023_conv.csv`（OSDI'24 / DynamoLLM，19,366 条生产对话流，微秒时间戳）

嫁接协议（零破坏冻结的 seed42–46 与 v0.8.0 全部真值）：
  - 到达层：截取连续 3,000 条真实请求，将其相对到达时间戳线性缩放对齐至 18 小时主窗口
    （2024-05-15T00:00:00Z ~ 18:00:00Z），严格保留真实的到达间隔 CV、并发突发与低谷空闲期；
    按新到达时间戳重新绑定 snapshot（00:00 v0 / 06:00 v1 / 12:00 v2），确保零未来快照泄漏；
  - 热度与局部性层：
      * trace_mooncake_3000.jsonl：利用 Mooncake 每条请求真实 `hash_ids` 前缀块签名作为热点簇，
        按频次秩次（Rank-Preserving Mapping）映射到 200 道题 / 600 条问句，完整保留真实生产 Agent 的
        Zipf 偏斜、短间隔回访与热点迁移；
      * trace_azure_3000.jsonl：保留 Azure 真实微秒级突发到达节奏，叠加拟合生产偏斜度（Zipf alpha=1.0
        + 会话级短间隔局部性）的题目映射；
  - 诊断报告：输出 dataset/events/trace_grafting_diagnostics.json，定量对比 seed42 / trace_mooncake / trace_azure
    的到达突发度（CV、峰值/均值 QPS）、热度基尼系数（Gini）、Top-20% 题目覆盖占比与统一条目预算 LRU 命中率曲线。
"""
from __future__ import annotations

import csv
import json
import math
import statistics
import sys
from collections import Counter, OrderedDict, defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WORKSPACE = ROOT.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "labels"))
import build as labels_build  # noqa: E402
from common import io, seeds  # noqa: E402

STREAMS_DIR = ROOT / "events" / "streams"
MOONCAKE_PATH = ROOT / "events" / "external_traces" / "mooncake_toolagent_trace.jsonl"
AZURE_PATH = WORKSPACE / ".tmp" / "dynamollm" / "trace2023_conv.csv"

OUT_MOONCAKE = STREAMS_DIR / "trace_mooncake_3000.jsonl"
OUT_AZURE = STREAMS_DIR / "trace_azure_3000.jsonl"
OUT_DIAG = ROOT / "events" / "trace_grafting_diagnostics.json"

N_REQS = 3000
T0_UTC = datetime(2024, 5, 15, 0, 0, 0, tzinfo=timezone.utc)
SPAN_SECONDS = 18 * 3600.0


def fmt_ts(offset_s: float) -> str:
    dt = T0_UTC + timedelta(seconds=max(0.0, min(SPAN_SECONDS - 1.0, offset_s)))
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")


def snapshot_for_offset(offset_s: float) -> dict:
    if offset_s < 6 * 3600:
        return {"as_of": "2024-05-15T00:00:00Z", "index": "v0"}
    if offset_s < 12 * 3600:
        return {"as_of": "2024-05-15T06:00:00Z", "index": "v1"}
    return {"as_of": "2024-05-15T12:00:00Z", "index": "v2"}


def load_template_pool() -> tuple[list[str], dict[str, list[dict]]]:
    """从 seed42 + request_context 提取每道题的规范请求模板（含 3 种改写问法与全部真值字段）。"""
    ctx = {c["req_id"]: c["task_id"] for c in io.read_jsonl(ROOT / "events" / "request_context.jsonl")}
    by_task: dict[str, dict[str, dict]] = defaultdict(dict)
    for req in io.read_jsonl(STREAMS_DIR / "seed42.jsonl"):
        tid = ctx[req["req_id"]]
        q = req["query_text"]
        if q not in by_task[tid]:
            by_task[tid][q] = req
    task_ids = sorted(by_task.keys())
    templates = {tid: [by_task[tid][q] for q in sorted(by_task[tid])] for tid in task_ids}
    return task_ids, templates


def scale_timestamps(raw_ts: list[float]) -> list[float]:
    t_min, t_max = min(raw_ts), max(raw_ts)
    span = max(1e-9, t_max - t_min)
    return [(t - t_min) / span * (SPAN_SECONDS - 1.0) for t in raw_ts]


def build_mooncake_stream(task_ids: list[str], templates: dict[str, list[dict]]) -> list[dict]:
    assert MOONCAKE_PATH.is_file(), f"缺少 Mooncake trace: {MOONCAKE_PATH}"
    raw = [json.loads(l) for l in MOONCAKE_PATH.open(encoding="utf-8") if l.strip()]
    # 选取中段连续 3,000 条（避开启动冷态，保留真实突发）
    start = min(2000, max(0, len(raw) - N_REQS))
    sl = raw[start : start + N_REQS]
    offsets = scale_timestamps([float(r["timestamp"]) for r in sl])

    # 以 Mooncake 真实前 2 个 512-token 块哈希作为请求簇签名（刻画真实热点重复与时间局部性）
    sigs: list[tuple[int, ...]] = []
    for r in sl:
        h = r.get("hash_ids") or [0]
        sig = tuple(h[:2]) if len(h) >= 2 else (h[0],)
        sigs.append(sig)

    # 频次秩次映射到 200 道题（高频真实签名 → 高频题目，低频签名按模均匀归入长尾题目）
    freq = Counter(sigs)
    ranked_sigs = [s for s, _ in freq.most_common()]
    sig_to_task: dict[tuple[int, ...], str] = {}
    for rank, s in enumerate(ranked_sigs):
        sig_to_task[s] = task_ids[rank % len(task_ids)]

    rng = seeds.rng("real_trace", "mooncake_3000")
    out: list[dict] = []
    for i, (off, sig) in enumerate(zip(offsets, sigs), start=1):
        tid = sig_to_task[sig]
        cands = templates[tid]
        # 高频签名保持 70% 命中同一问法 + 30% 同题改写问法（贴合真实语义/字面混合复用）
        base = cands[0] if rng.random() < 0.70 else cands[rng.randrange(len(cands))]
        rec = dict(base)
        rec["req_id"] = f"r{i:06d}"
        rec["timestamp"] = fmt_ts(off)
        rec["snapshot"] = snapshot_for_offset(off)
        out.append(rec)
    out.sort(key=lambda r: (r["timestamp"], r["req_id"]))
    for i, r in enumerate(out, start=1):
        r["req_id"] = f"r{i:06d}"
    return out


def build_azure_stream(task_ids: list[str], templates: dict[str, list[dict]]) -> list[dict]:
    assert AZURE_PATH.is_file(), f"缺少 Azure trace: {AZURE_PATH}"
    ts_list: list[float] = []
    with AZURE_PATH.open(encoding="utf-8") as f:
        for row in csv.DictReader(f):
            dt = datetime.fromisoformat(row["TIMESTAMP"][:26])
            ts_list.append(dt.timestamp())
            if len(ts_list) >= N_REQS + 1000:
                break
    sl = ts_list[1000 : 1000 + N_REQS]
    offsets = scale_timestamps(sl)

    # 真实 Azure 到达时序 + Zipf(alpha=1.0) 热度偏斜 + 30% 短间隔会话回访局部性
    rng = seeds.rng("real_trace", "azure_3000")
    n_t = len(task_ids)
    weights = [1.0 / ((k + 1) ** 1.0) for k in range(n_t)]
    tot_w = sum(weights)
    cdf: list[float] = []
    acc = 0.0
    for w in weights:
        acc += w / tot_w
        cdf.append(acc)

    def sample_zipf() -> str:
        u = rng.random()
        lo, hi = 0, n_t - 1
        while lo < hi:
            mid = (lo + hi) // 2
            if cdf[mid] < u:
                lo = mid + 1
            else:
                hi = mid
        return task_ids[lo]

    recent: list[str] = []
    out: list[dict] = []
    for i, off in enumerate(offsets, start=1):
        if recent and rng.random() < 0.30:
            tid = recent[rng.randrange(len(recent))]
        else:
            tid = sample_zipf()
        recent.append(tid)
        if len(recent) > 12:
            recent.pop(0)

        cands = templates[tid]
        base = cands[0] if rng.random() < 0.65 else cands[rng.randrange(len(cands))]
        rec = dict(base)
        rec["req_id"] = f"r{i:06d}"
        rec["timestamp"] = fmt_ts(off)
        rec["snapshot"] = snapshot_for_offset(off)
        out.append(rec)
    out.sort(key=lambda r: (r["timestamp"], r["req_id"]))
    for i, r in enumerate(out, start=1):
        r["req_id"] = f"r{i:06d}"
    return out


def gini(counts: list[int]) -> float:
    s = sorted(counts)
    n = len(s)
    tot = sum(s)
    if n == 0 or tot == 0:
        return 0.0
    cum = sum((2 * (i + 1) - n - 1) * x for i, x in enumerate(s))
    return cum / (n * tot)


def diagnose_stream(name: str, reqs: list[dict], ds: labels_build.Dataset, q2t: dict[str, str]) -> dict:
    # 1. 到达突发指标
    ts_s = [datetime.fromisoformat(r["timestamp"].replace("Z", "+00:00")).timestamp() for r in reqs]
    iats = [max(0.0, ts_s[i] - ts_s[i - 1]) for i in range(1, len(ts_s))]
    iat_mean = statistics.fmean(iats)
    iat_cv = statistics.stdev(iats) / max(1e-9, iat_mean)

    # 每 5 分钟桶请求数峰值 / 均值
    buckets: Counter[int] = Counter()
    t0 = ts_s[0]
    for t in ts_s:
        buckets[int((t - t0) // 300)] += 1
    b_vals = list(buckets.values())
    burst_ratio = max(b_vals) / max(1e-9, statistics.fmean(b_vals))

    # 2. 热度偏斜
    t_counts = Counter(q2t[r["query_text"]] for r in reqs)
    top20_cnt = sum(c for _, c in t_counts.most_common(40))
    top20_share = 100.0 * top20_cnt / len(reqs)

    # 3. 统一绝对条目预算（C = 15 / 30 / 50）下精确 resp 安全命中率
    priv = labels_build.PRIV
    lru_curve = {}
    for cap in (15, 30, 50):
        cache: OrderedDict[str, dict] = OrderedDict()
        hits = 0
        for r in reqs:
            q = r["query_text"]
            prev = cache.get(q)
            if (
                prev is not None
                and prev["gold_doc_ids"] == r["gold_doc_ids"]
                and priv[r["permission"]] >= priv[prev["permission"]]
                and all(ds.truth_ver(d, prev["timestamp"]) == ds.truth_ver(d, r["timestamp"]) for d in prev["gold_doc_ids"])
            ):
                hits += 1
                cache.move_to_end(q)
            else:
                if q in cache:
                    cache.move_to_end(q)
                cache[q] = r
                if len(cache) > cap:
                    cache.popitem(last=False)
        lru_curve[f"C{cap}"] = round(100.0 * hits / len(reqs), 2)

    snap_dist = Counter(r["snapshot"]["index"] for r in reqs)
    return {
        "stream": name,
        "n_requests": len(reqs),
        "unique_tasks_hit": len(t_counts),
        "inter_arrival_mean_s": round(iat_mean, 2),
        "inter_arrival_cv": round(iat_cv, 3),
        "peak_to_mean_5min_burst": round(burst_ratio, 2),
        "task_gini": round(gini(list(t_counts.values())), 3),
        "top20pct_tasks_share_pct": round(top20_share, 2),
        "snapshot_counts": dict(sorted(snap_dist.items())),
        "resp_safe_lru_curve_pct": lru_curve,
    }


def main() -> int:
    task_ids, templates = load_template_pool()
    ds = labels_build.Dataset()
    ctx = {c["req_id"]: c["task_id"] for c in io.read_jsonl(ROOT / "events" / "request_context.jsonl")}
    q2t = {r["query_text"]: ctx[r["req_id"]] for r in io.read_jsonl(STREAMS_DIR / "seed42.jsonl")}

    mooncake_reqs = build_mooncake_stream(task_ids, templates)
    azure_reqs = build_azure_stream(task_ids, templates)

    io.write_jsonl(OUT_MOONCAKE, mooncake_reqs)
    io.write_jsonl(OUT_AZURE, azure_reqs)

    seed42_reqs = list(io.read_jsonl(STREAMS_DIR / "seed42.jsonl"))
    diag = {
        "dataset_version": "0.9.0",
        "sources": {
            "trace_mooncake_3000": "FAST'25 Mooncake toolagent_trace.jsonl (real arrival + block-hash popularity/locality)",
            "trace_azure_3000": "OSDI'24 Azure trace2023_conv.csv (real arrival bursts + Zipf alpha=1.0 + session locality)",
        },
        "comparison": [
            diagnose_stream("seed42 (synthetic baseline)", seed42_reqs, ds, q2t),
            diagnose_stream("trace_mooncake_3000", mooncake_reqs, ds, q2t),
            diagnose_stream("trace_azure_3000", azure_reqs, ds, q2t),
        ],
    }
    io.write_json(OUT_DIAG, diag)
    for row in diag["comparison"]:
        print(
            f"{row['stream']:28s} | CV={row['inter_arrival_cv']:.2f} | "
            f"burst={row['peak_to_mean_5min_burst']:.2f}× | Gini={row['task_gini']:.3f} | "
            f"Top20%={row['top20pct_tasks_share_pct']:.1f}% | LRU={row['resp_safe_lru_curve_pct']}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
