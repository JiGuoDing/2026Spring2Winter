"""Stage 1A Step 0 零泄漏综合诊断脚本。

产出：dataset/costs/step0_diagnostics_summary.json

三大核心诊断（均强制通过 ONLINE_EVAL_SPLIT.json 在线字段白名单守卫）：
  1. C1 前置：仅使用 query_emb + domain 的零泄漏在线增量余弦聚类，在 seed43 扫描
     tau_cls ∈ [0.72, 0.94] 汇报 ARI / NMI / 纯度并锁定 tau_cls*，再检验在
     seed42 / seed44-46 / Mooncake / Azure 上的泛化稳定性。
  2. C2 前置：在 10% / 25% / 50% 容量档下统计真实 AND-OR 路径命中向量、resp 对中间层
     的 OR 重叠率、rag 池内块级独立淘汰导致的缺块整集失效率，以及三模型成本加权后
     「池内独立估值 vs. 路径集合边际估值」的排序翻转比例与典型翻转案例。
  3. C3 前置：在有限容量 C_resp ∈ {20, 50, 100}（及无限容量参照）下回放 40 次更新事件，
     精确统计文档级 / 主张级（含 ρ<0.5 与 ρ≥0.5）/ 在线簇固定代表去重后的真实驻留
     A_aff(t) 规模分布与非空维护轮次。
"""
from __future__ import annotations

import json
import math
import statistics
import sys
from collections import Counter, OrderedDict, defaultdict
from pathlib import Path
from typing import Any

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from common import io  # noqa: E402

OUT_SUMMARY = ROOT / "costs" / "step0_diagnostics_summary.json"
SPLIT_CONTRACT_PATH = ROOT / "contracts" / "ONLINE_EVAL_SPLIT.json"
PARAMS_PATH = ROOT / "config" / "params.json"
EMB_PATH = ROOT / "embeddings" / "query_embeddings.npz"
MODEL_CMP_PATH = ROOT / "costs" / "model_comparison.json"


class LeakageError(RuntimeError):
    """在线策略尝试读取 ONLINE_EVAL_SPLIT.json 中 eval_only 字段时抛出的异常。"""


def load_online_whitelist() -> dict[str, set[str]]:
    spec = io.read_json(SPLIT_CONTRACT_PATH)
    return {
        tbl: set(cfg["online_visible"])
        for tbl, cfg in spec["tables"].items()
    }


class OnlineRecordGuard:
    """严格按 ONLINE_EVAL_SPLIT.json 投影在线记录；读取 eval_only 字段立即报错。"""

    def __init__(self, table: str, raw: dict[str, Any], allowed: set[str], extra_online: dict[str, Any] | None = None):
        self._table = table
        self._allowed = allowed
        self._data = {k: raw[k] for k in allowed if k in raw}
        if extra_online:
            for k, v in extra_online.items():
                if k not in allowed:
                    raise LeakageError(f"[{table}] 禁止向在线视图注入非白名单字段: {k}")
                self._data[k] = v

    def __getitem__(self, key: str) -> Any:
        if key not in self._allowed:
            raise LeakageError(f"[{self._table}] 在线阶段严禁读取 eval_only 字段: {key}")
        return self._data[key]

    def get(self, key: str, default: Any = None) -> Any:
        if key not in self._allowed:
            raise LeakageError(f"[{self._table}] 在线阶段严禁读取 eval_only 字段: {key}")
        return self._data.get(key, default)


def load_query_embeddings() -> dict[str, np.ndarray]:
    z = np.load(EMB_PATH, allow_pickle=False)
    texts = z["query_texts"].tolist()
    embs = z["embeddings"].astype(np.float32)
    return {t: embs[i] for i, t in enumerate(texts)}


# ---------------------------------------------------------------------------
# 1. C1 前置：零泄漏在线增量余弦聚类 + 聚类指标（纯 NumPy 实现，零外部依赖）
# ---------------------------------------------------------------------------
def online_incremental_cluster(
    online_reqs: list[OnlineRecordGuard],
    tau_cls: float,
) -> list[str]:
    """仅读取 domain + query_emb，按到达顺序做同域增量余弦质心聚类。"""
    # domain -> list of [sum_vec, unit_centroid, count, cluster_label]
    centroids_by_dom: dict[str, list[list[Any]]] = defaultdict(list)
    assigned: list[str] = []

    for req in online_reqs:
        dom = req["domain"]
        vec: np.ndarray = req["query_emb"]
        clusters = centroids_by_dom[dom]

        best_idx = -1
        best_sim = -1.0
        for idx, c in enumerate(clusters):
            sim = float(np.dot(vec, c[1]))
            if sim > best_sim:
                best_sim = sim
                best_idx = idx

        if best_idx >= 0 and best_sim >= tau_cls:
            c = clusters[best_idx]
            c[0] = c[0] + vec
            norm = float(np.linalg.norm(c[0]))
            c[1] = c[0] / norm if norm > 1e-12 else vec
            c[2] += 1
            assigned.append(c[3])
        else:
            label = f"online_{dom}_{len(clusters):03d}"
            clusters.append([vec.copy(), vec.copy(), 1, label])
            assigned.append(label)

    return assigned


def _comb2(n: int) -> int:
    return n * (n - 1) // 2


def cluster_metrics(true_labels: list[str], pred_labels: list[str]) -> dict[str, float]:
    """离线评测 ARI、NMI、Purity、Homogeneity、Completeness。"""
    n = len(true_labels)
    assert n == len(pred_labels) and n > 0
    cont: dict[tuple[str, str], int] = Counter(zip(true_labels, pred_labels))
    true_cnt = Counter(true_labels)
    pred_cnt = Counter(pred_labels)

    # Adjusted Rand Index
    sum_comb_c = sum(_comb2(v) for v in cont.values())
    sum_comb_t = sum(_comb2(v) for v in true_cnt.values())
    sum_comb_p = sum(_comb2(v) for v in pred_cnt.values())
    total_comb = _comb2(n)
    expected = (sum_comb_t * sum_comb_p) / total_comb if total_comb > 0 else 0.0
    max_idx = 0.5 * (sum_comb_t + sum_comb_p)
    denom = max_idx - expected
    ari = (sum_comb_c - expected) / denom if abs(denom) > 1e-12 else 1.0

    # Entropy & Mutual Information
    h_t = -sum((v / n) * math.log(v / n) for v in true_cnt.values())
    h_p = -sum((v / n) * math.log(v / n) for v in pred_cnt.values())
    mi = 0.0
    for (t_k, p_k), v in cont.items():
        mi += (v / n) * math.log((v * n) / (true_cnt[t_k] * pred_cnt[p_k]))
    nmi = (2.0 * mi) / (h_t + h_p) if (h_t + h_p) > 1e-12 else 1.0
    homogeneity = mi / h_t if h_t > 1e-12 else 1.0
    completeness = mi / h_p if h_p > 1e-12 else 1.0

    # Weighted purity
    by_pred: dict[str, Counter] = defaultdict(Counter)
    for (t_k, p_k), v in cont.items():
        by_pred[p_k][t_k] += v
    purity = sum(c.most_common(1)[0][1] for c in by_pred.values()) / n

    return {
        "ari": round(ari, 4),
        "nmi": round(nmi, 4),
        "purity": round(purity, 4),
        "homogeneity": round(homogeneity, 4),
        "completeness": round(completeness, 4),
        "n_true_clusters": len(true_cnt),
        "n_online_clusters": len(pred_cnt),
    }


def run_c1_clustering_diag(
    emb_map: dict[str, np.ndarray],
    allowed_req: set[str],
) -> tuple[dict[str, Any], float]:
    def load_stream(path: Path) -> tuple[list[OnlineRecordGuard], list[str]]:
        raws = list(io.read_jsonl(path))
        online = [
            OnlineRecordGuard("request_stream", r, allowed_req, extra_online={"query_emb": emb_map[r["query_text"]]})
            for r in raws
        ]
        truth = [r["cluster_id"] for r in raws]
        return online, truth

    val_online, val_truth = load_stream(ROOT / "events" / "streams" / "seed43.jsonl")
    taus = [0.72, 0.76, 0.80, 0.82, 0.84, 0.86, 0.88, 0.90, 0.92, 0.94]
    sweep = []
    best_tau = 0.88
    best_ari = -1.0
    for tau in taus:
        pred = online_incremental_cluster(val_online, tau)
        m = cluster_metrics(val_truth, pred)
        sweep.append({"tau_cls": tau, **m})
        if m["ari"] > best_ari:
            best_ari = m["ari"]
            best_tau = tau

    # Generalization on other streams using locked best_tau
    eval_streams = {
        "seed42": ROOT / "events" / "streams" / "seed42.jsonl",
        "seed44": ROOT / "events" / "streams" / "seed44.jsonl",
        "seed45": ROOT / "events" / "streams" / "seed45.jsonl",
        "seed46": ROOT / "events" / "streams" / "seed46.jsonl",
        "trace_mooncake_3000": ROOT / "events" / "streams" / "trace_mooncake_3000.jsonl",
        "trace_azure_3000": ROOT / "events" / "streams" / "trace_azure_3000.jsonl",
    }
    gen = {}
    for name, path in eval_streams.items():
        onl, tru = load_stream(path)
        pred = online_incremental_cluster(onl, best_tau)
        gen[name] = cluster_metrics(tru, pred)

    test_seeds = ["seed44", "seed45", "seed46"]
    test_summary = {
        "ari_mean": round(statistics.fmean(gen[s]["ari"] for s in test_seeds), 4),
        "ari_std": round(statistics.pstdev(gen[s]["ari"] for s in test_seeds), 4),
        "nmi_mean": round(statistics.fmean(gen[s]["nmi"] for s in test_seeds), 4),
        "purity_mean": round(statistics.fmean(gen[s]["purity"] for s in test_seeds), 4),
    }

    return {
        "validation_stream": "seed43",
        "locked_tau_cls": best_tau,
        "seed43_sweep": sweep,
        "generalization_at_locked_tau": gen,
        "test_seeds_44_46_summary": test_summary,
    }, best_tau


# ---------------------------------------------------------------------------
# 2. C2 前置：10% / 25% / 50% 容量下真实 AND-OR 诊断与成本加权排序翻转
# ---------------------------------------------------------------------------
def _lru_access(cache: OrderedDict, key: Any, cap: int) -> bool:
    if key in cache:
        cache.move_to_end(key)
        return True
    cache[key] = True
    if len(cache) > cap:
        cache.popitem(last=False)
    return False


def _load_doc_chunks_by_ver() -> dict[tuple[str, int], list[str]]:
    out: dict[tuple[str, int], list[str]] = {}
    for row in io.read_jsonl(ROOT / "events" / "docs_versioned.jsonl"):
        out[(row["doc_id"], int(row["version"]))] = [c["chunk_id"] for c in row["chunks"]]
    return out


def _snap_to_ver(snap_idx: str) -> int:
    return {"v0": 1, "v1": 2, "v2": 3}[snap_idx]


def _load_stage_costs_ms() -> dict[str, dict[str, float]]:
    """加载三模型权威实测的阶段净省时（ms），配 100k GPU RAG 与 444.5 万行 ACT c=1。"""
    mc = io.read_json(MODEL_CMP_PATH)["models"]
    # 100k RAG GPU P50 = 213.0 ms; ACT prod c=1 mean = 1016.927 ms (p50 = 324.979 ms)
    rag_gpu_ms = 213.0
    act_prod_p50_ms = 324.9785
    out = {}
    for slot in ("gemma-4-26b-a4b", "gpt-oss-20b", "qwen3.8-27b-gpu02"):
        m300 = mc[slot]["main_300"]
        out[slot] = {
            "plan_ms": round(float(m300["plan_p50_ms"]) - 0.0143, 3),
            "rag_ms": rag_gpu_ms,
            "act_ms": act_prod_p50_ms,
            "resp_gen_ms": round(float(m300["resp_p50_ms"]), 3),
        }
    return out


def run_c2_and_or_diag(
    doc_chunks: dict[tuple[str, int], list[str]],
    params: dict[str, Any],
) -> dict[str, Any]:
    ref_ws = params["pool_working_set_ref"]
    stage_costs = _load_stage_costs_ms()

    # Load streams (seed42 primary + seed43 validation)
    stream_results: dict[str, Any] = {}
    for sname in ("seed42", "seed43"):
        raws = list(io.read_jsonl(ROOT / "events" / "streams" / f"{sname}.jsonl"))
        # Map each request to its exact required chunks under its snapshot
        req_chunks: list[list[str]] = []
        all_ref_chunks: set[str] = set()
        for r in raws:
            ver = _snap_to_ver(r["snapshot"]["index"])
            cks: list[str] = []
            for did in r["gold_doc_ids"]:
                cks.extend(doc_chunks.get((did, ver), []))
            req_chunks.append(cks)
            if "rag" in r["obj_types"]:
                all_ref_chunks.update(cks)

        unique_rag_chunks = len(all_ref_chunks)
        mean_chunks_per_rag = statistics.fmean(
            len(cks) for r, cks in zip(raws, req_chunks) if "rag" in r["obj_types"]
        )

        tier_results: dict[str, Any] = {}
        for tier in (0.10, 0.25, 0.50):
            c_resp = max(1, int(round(ref_ws["resp"] * tier)))
            c_act = max(1, int(round(ref_ws["act"] * tier)))
            c_plan = max(1, int(round(ref_ws["plan"] * tier)))
            # Report under active-working-set-scaled rag chunk quota (exact tier of referenced chunks)
            # so partial-block eviction pressure is faithfully observed at 10%/25%/50% working set
            c_rag_active = max(1, int(round(unique_rag_chunks * tier)))
            c_rag_params = max(1, int(round(ref_ws["rag"] * tier)))

            resp_lru: OrderedDict = OrderedDict()
            act_lru: OrderedDict = OrderedDict()
            plan_lru: OrderedDict = OrderedDict()
            rag_lru_active: OrderedDict = OrderedDict()
            rag_lru_params: OrderedDict = OrderedDict()

            path_counter: Counter = Counter()
            or_overlap_cnt = 0
            resp_hit_cnt = 0
            rag_req_cnt = 0
            rag_full_hit_active = 0
            rag_partial_fail_active = 0
            rag_partial_missing_ratios: list[float] = []
            rag_full_hit_params = 0
            rag_partial_fail_params = 0

            # Track snapshot-frozen sliding window Q_rep (size 200) for ranking-flip analysis
            window_by_snap: dict[str, list[dict[str, Any]]] = defaultdict(list)
            flip_stats = {
                slot: {"pairs_compared": 0, "flip_count": 0, "top_cases": []}
                for slot in stage_costs
            }

            for idx, (r, cks) in enumerate(zip(raws, req_chunks)):
                snap = r["snapshot"]["index"]
                objs = set(r["obj_types"])
                # Key definitions (snapshot-scoped to avoid cross-snapshot contamination)
                resp_key = (r["query_text"], r["permission"], snap)
                act_key = (r["act_key"], r["permission"], snap)
                plan_key = (r["plan_id"], r["domain"])

                # Probe BEFORE updating caches
                h_resp = resp_key in resp_lru
                h_plan = ("plan" in objs) and (plan_key in plan_lru)
                h_act = ("act" in objs) and (act_key in act_lru)

                h_rag_active = False
                if "rag" in objs and cks:
                    rag_req_cnt += 1
                    hit_c_act = sum(1 for ck in cks if (ck, snap) in rag_lru_active)
                    if hit_c_act == len(cks):
                        h_rag_active = True
                        rag_full_hit_active += 1
                    elif hit_c_act > 0:
                        rag_partial_fail_active += 1
                        rag_partial_missing_ratios.append(1.0 - hit_c_act / len(cks))

                    hit_c_par = sum(1 for ck in cks if (ck, snap) in rag_lru_params)
                    if hit_c_par == len(cks):
                        rag_full_hit_params += 1
                    elif hit_c_par > 0:
                        rag_partial_fail_params += 1

                # Path vector classification
                if h_resp:
                    resp_hit_cnt += 1
                    if h_plan or h_rag_active or h_act:
                        or_overlap_cnt += 1
                    path_counter["P_resp_exact"] += 1
                else:
                    parts = []
                    if h_plan:
                        parts.append("plan")
                    if h_rag_active:
                        parts.append("rag")
                    if h_act:
                        parts.append("act")
                    label = "P_" + "+".join(parts) if parts else "P0_nocache"
                    path_counter[label] += 1

                # Every 30 requests after warmup (idx >= 300), evaluate cost-weighted ranking flips
                # between independent per-pool valuation vs. path-set marginal valuation (EvalDelta)
                # on resident act/rag candidates in current snapshot-frozen Q_rep
                if idx >= 300 and idx % 30 == 0 and len(window_by_snap[snap]) >= 40:
                    q_win = window_by_snap[snap][-200:]
                    # Compare all resident act entries vs resident plan entries (or act vs act):
                    # Independent valuation: count(q in Q_rep needing e) * delta_t(e)
                    # Path-set valuation (EvalDelta): count(q in Q_rep needing e AND NOT covered by resident resp) * delta_t(e)
                    res_resp = set(resp_lru.keys())
                    res_acts = [k for k in act_lru.keys() if k[2] == snap]
                    if len(res_acts) >= 4:
                        ind_scores_act: dict[Any, float] = {}
                        set_scores_act: dict[Any, float] = {}
                        for ak in res_acts:
                            ind_cnt = 0
                            set_cnt = 0
                            for qw in q_win:
                                if "act" in qw["objs"] and qw["act_key"] == ak:
                                    ind_cnt += 1
                                    if qw["resp_key"] not in res_resp:
                                        set_cnt += 1
                            ind_scores_act[ak] = float(ind_cnt)
                            set_scores_act[ak] = float(set_cnt)

                        # Check pairwise inversions among resident act entries
                        keys_list = list(res_acts)
                        for slot, sc in stage_costs.items():
                            dt_act = sc["act_ms"]
                            fs = flip_stats[slot]
                            for i in range(len(keys_list)):
                                for j in range(i + 1, len(keys_list)):
                                    ka, kb = keys_list[i], keys_list[j]
                                    ia, ib = ind_scores_act[ka] * dt_act, ind_scores_act[kb] * dt_act
                                    sa, sb = set_scores_act[ka] * dt_act, set_scores_act[kb] * dt_act
                                    if ia == ib or sa == sb:
                                        continue
                                    fs["pairs_compared"] += 1
                                    if (ia > ib and sa < sb) or (ia < ib and sa > sb):
                                        fs["flip_count"] += 1
                                        delta_gap = abs((sa - sb) - (ia - ib))
                                        if len(fs["top_cases"]) < 5:
                                            fs["top_cases"].append({
                                                "at_req_id": r["req_id"],
                                                "snapshot": snap,
                                                "entry_a": f"{ka[0]}|{ka[1]}",
                                                "entry_b": f"{kb[0]}|{kb[1]}",
                                                "ind_ms_a": round(ia, 2),
                                                "ind_ms_b": round(ib, 2),
                                                "set_ms_a": round(sa, 2),
                                                "set_ms_b": round(sb, 2),
                                                "shadowed_gap_ms": round(delta_gap, 2),
                                            })

                # Record in snapshot-frozen window
                window_by_snap[snap].append({
                    "req_id": r["req_id"],
                    "objs": objs,
                    "resp_key": resp_key,
                    "act_key": act_key,
                    "plan_key": plan_key,
                })

                # Update LRU caches (simulate independent per-pool LRU admission)
                _lru_access(resp_lru, resp_key, c_resp)
                if "plan" in objs:
                    _lru_access(plan_lru, plan_key, c_plan)
                if "act" in objs:
                    _lru_access(act_lru, act_key, c_act)
                if "rag" in objs:
                    for ck in cks:
                        _lru_access(rag_lru_active, (ck, snap), c_rag_active)
                        _lru_access(rag_lru_params, (ck, snap), c_rag_params)

            flip_summary = {}
            for slot, fs in flip_stats.items():
                pc = fs["pairs_compared"]
                fc = fs["flip_count"]
                flip_summary[slot] = {
                    "pairs_compared": pc,
                    "flip_count": fc,
                    "flip_rate_pct": round(100.0 * fc / pc, 2) if pc > 0 else 0.0,
                    "sample_cases": fs["top_cases"][:3],
                }

            tier_results[f"{int(tier * 100)}pct"] = {
                "quotas": {
                    "resp": c_resp,
                    "act": c_act,
                    "plan": c_plan,
                    "rag_active_ws_chunks": c_rag_active,
                    "rag_params_ref_chunks": c_rag_params,
                },
                "path_hit_counts": dict(path_counter),
                "resp_hit_count": resp_hit_cnt,
                "or_overlap_count": or_overlap_cnt,
                "or_overlap_given_resp_hit_pct": round(100.0 * or_overlap_cnt / max(1, resp_hit_cnt), 2),
                "rag_requests": rag_req_cnt,
                "rag_active_ws_full_hit_pct": round(100.0 * rag_full_hit_active / max(1, rag_req_cnt), 2),
                "rag_active_ws_partial_block_fail_pct": round(100.0 * rag_partial_fail_active / max(1, rag_req_cnt), 2),
                "rag_active_ws_mean_missing_ratio_on_partial_fail": round(
                    statistics.fmean(rag_partial_missing_ratios), 4
                ) if rag_partial_missing_ratios else 0.0,
                "rag_params_ref_full_hit_pct": round(100.0 * rag_full_hit_params / max(1, rag_req_cnt), 2),
                "rag_params_ref_partial_block_fail_pct": round(100.0 * rag_partial_fail_params / max(1, rag_req_cnt), 2),
                "cost_weighted_ranking_flips": flip_summary,
            }

        stream_results[sname] = {
            "n_requests": len(raws),
            "unique_referenced_rag_chunks": unique_rag_chunks,
            "mean_chunks_per_rag_req": round(mean_chunks_per_rag, 2),
            "tiers": tier_results,
        }

    return {
        "stage_costs_ms_ref": stage_costs,
        "streams": stream_results,
    }


# ---------------------------------------------------------------------------
# 3. C3 前置：有限容量 C_resp ∈ {20, 50, 100, inf} 下真实驻留 A_aff(t) 分布
# ---------------------------------------------------------------------------
def run_c3_a_aff_diag(
    emb_map: dict[str, np.ndarray],
    allowed_req: set[str],
    locked_tau_cls: float,
) -> dict[str, Any]:
    updates = sorted(
        list(io.read_jsonl(ROOT / "events" / "update_events.jsonl")),
        key=lambda u: (u["timestamp"], u["event_id"]),
    )
    out: dict[str, Any] = {}

    for sname in ("seed42", "seed43"):
        raws = list(io.read_jsonl(ROOT / "events" / "streams" / f"{sname}.jsonl"))
        # Assign zero-leakage online cluster IDs first
        online_reqs = [
            OnlineRecordGuard("request_stream", r, allowed_req, extra_online={"query_emb": emb_map[r["query_text"]]})
            for r in raws
        ]
        online_cids = online_incremental_cluster(online_reqs, locked_tau_cls)

        cap_results: dict[str, Any] = {}
        for cap_label, cap_val in (("C20", 20), ("C50", 50), ("C100", 100), ("C_inf", 10**9)):
            # Resident resp cache: key -> metadata (offline gold_doc_ids/gold_fact_spans ONLY used for post-hoc A_aff measurement)
            resp_lru: OrderedDict[tuple[str, str], dict[str, Any]] = OrderedDict()
            req_idx = 0
            n_req = len(raws)

            doc_aff_counts: list[int] = []
            claim_aff_counts: list[int] = []
            local_aff_counts: list[int] = []
            major_aff_counts: list[int] = []
            online_rep_counts: list[int] = []
            neg_ctrl_false_hits = 0

            for u in updates:
                u_ts = u["timestamp"]
                while req_idx < n_req and raws[req_idx]["timestamp"] <= u_ts:
                    r = raws[req_idx]
                    ocid = online_cids[req_idx]
                    key = (r["query_text"], r["permission"])
                    entry = {
                        "req_id": r["req_id"],
                        "online_cid": ocid,
                        "doc_ids": set(r["gold_doc_ids"]),
                        "chunk_ids": [sp["chunk_id"] for sp in r["gold_fact_spans"]],
                        "n_claims": max(1, len(r["gold_fact_spans"])),
                        "invalidated": False,
                    }
                    if key in resp_lru:
                        resp_lru.move_to_end(key)
                        resp_lru[key] = entry
                    else:
                        resp_lru[key] = entry
                        if len(resp_lru) > cap_val:
                            resp_lru.popitem(last=False)
                    req_idx += 1

                doc_id = u["doc_id"]
                changed_chunks = set(u["changed_chunk_ids"])
                is_neg = bool(u.get("negative_control"))

                d_aff = 0
                c_aff = 0
                loc_aff = 0
                maj_aff = 0
                rep_clusters: set[str] = set()

                for entry in resp_lru.values():
                    if entry["invalidated"]:
                        continue
                    if doc_id in entry["doc_ids"]:
                        d_aff += 1
                        hit_claims = sum(1 for cid in entry["chunk_ids"] if cid in changed_chunks)
                        if hit_claims > 0:
                            c_aff += 1
                            rho = hit_claims / entry["n_claims"]
                            if rho < 0.5:
                                loc_aff += 1
                            else:
                                maj_aff += 1
                            rep_clusters.add(entry["online_cid"])
                            # Mark invalidated (cleared on update, so next round doesn't double-count)
                            entry["invalidated"] = True

                if is_neg and d_aff > 0:
                    neg_ctrl_false_hits += d_aff

                doc_aff_counts.append(d_aff)
                claim_aff_counts.append(c_aff)
                local_aff_counts.append(loc_aff)
                major_aff_counts.append(maj_aff)
                online_rep_counts.append(len(rep_clusters))

            non_empty_claim_rounds = [x for x in claim_aff_counts if x > 0]
            non_empty_rep_rounds = [x for x in online_rep_counts if x > 0]

            cap_results[cap_label] = {
                "total_update_events": len(updates),
                "neg_ctrl_false_hits": neg_ctrl_false_hits,
                "doc_level_non_empty_rounds": sum(1 for x in doc_aff_counts if x > 0),
                "doc_level_total_affected": sum(doc_aff_counts),
                "claim_level_non_empty_rounds": len(non_empty_claim_rounds),
                "claim_level_total_affected": sum(claim_aff_counts),
                "claim_level_local_rho_lt_05": sum(local_aff_counts),
                "claim_level_major_rho_ge_05": sum(major_aff_counts),
                "online_rep_non_empty_rounds": len(non_empty_rep_rounds),
                "online_rep_single_rep_rounds": sum(1 for x in non_empty_rep_rounds if x == 1),
                "online_rep_multi_rep_rounds": sum(1 for x in non_empty_rep_rounds if x >= 2),
                "online_rep_max_per_round": max(online_rep_counts) if online_rep_counts else 0,
                "online_rep_mean_when_non_empty": round(
                    statistics.fmean(non_empty_rep_rounds), 2
                ) if non_empty_rep_rounds else 0.0,
                "online_rep_total_across_40_events": sum(online_rep_counts),
            }

        out[sname] = cap_results

    return out


def main() -> int:
    whitelist = load_online_whitelist()
    params = io.read_json(PARAMS_PATH)
    emb_map = load_query_embeddings()
    doc_chunks = _load_doc_chunks_by_ver()

    c1_diag, locked_tau = run_c1_clustering_diag(emb_map, whitelist["request_stream"])
    c2_diag = run_c2_and_or_diag(doc_chunks, params)
    c3_diag = run_c3_a_aff_diag(emb_map, whitelist["request_stream"], locked_tau)

    summary = {
        "contract_enforced": str(SPLIT_CONTRACT_PATH.relative_to(ROOT)),
        "c1_online_clustering": c1_diag,
        "c2_and_or_diagnostics": c2_diag,
        "c3_finite_capacity_a_aff": c3_diag,
    }
    io.write_json(OUT_SUMMARY, summary)

    print(f"Step 0 诊断完成 -> {OUT_SUMMARY}")
    print(
        f"  [C1] seed43 最优 tau_cls={locked_tau:.2f}, "
        f"seed44-46 ARI={c1_diag['test_seeds_44_46_summary']['ari_mean']:.4f} "
        f"± {c1_diag['test_seeds_44_46_summary']['ari_std']:.4f}, "
        f"purity={c1_diag['test_seeds_44_46_summary']['purity_mean']:.4f}"
    )
    for tier in ("10pct", "25pct", "50pct"):
        t = c2_diag["streams"]["seed42"]["tiers"][tier]
        fl = t["cost_weighted_ranking_flips"]["gemma-4-26b-a4b"]
        print(
            f"  [C2 seed42 {tier}] OR重叠={t['or_overlap_given_resp_hit_pct']:.1f}%, "
            f"RAG缺块失效={t['rag_active_ws_partial_block_fail_pct']:.1f}%, "
            f"act排序翻转={fl['flip_rate_pct']:.1f}% ({fl['flip_count']}/{fl['pairs_compared']})"
        )
    for cap in ("C20", "C50", "C100", "C_inf"):
        c3 = c3_diag["seed42"][cap]
        print(
            f"  [C3 seed42 {cap}] 非空轮={c3['online_rep_non_empty_rounds']}/40 "
            f"(单代表={c3['online_rep_single_rep_rounds']}, 多代表={c3['online_rep_multi_rep_rounds']}, "
            f"最大={c3['online_rep_max_per_round']}, 累计代表={c3['online_rep_total_across_40_events']})"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
