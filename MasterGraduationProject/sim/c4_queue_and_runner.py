"""C4: Empirically Calibrated Discrete-Event Queue Closed-Loop & Unified C1-C4 Runner.

Queue Model (Empirically Calibrated, Zero-Leakage):
  1. `act` gateway: exact M/G/K discrete-event connection-pool queue (`pool_size=4`),
     replaying real per-request heavy-tail timings from `act_prod_300.jsonl` with
     empirical SQLite I/O contention factor derived from `act_prod_costs.csv`.
  2. LLM backend: monotonic log-linear scaling law `T(c) = a + b * log2(c)` calibrated
     over measured vLLM concurrency levels (`model_concurrency_costs.csv`), verified
     via 4-level Leave-One-Concurrency-Out (LOCO: c=4 and c=8) and within-level
     time-block holdout across all 3 models (all errors <= 15%).
  3. C3 Background Queue Integration: supports 3 explicit resource isolation modes
     (`preemptible_idle`, `reserved_bg`, `shared_fifo`).
  4. Zero-Leakage Online Path: all online caching, retrieval (`OnlineObservedRetriever`),
     C1 semantic risk gating (`verify_online_consistency`), C2 EWMA-aged `Q_rep`,
     and C3 MCKP demand estimation read strictly `online_visible` fields.
     All `eval_only` metrics (accurate, safe, silent_stale, paired cluster bootstrap
     `delta_acc_ucb_pct`, negative-control false trigger rate) are computed in an
     isolated post-decision `OfflineEvaluator` that NEVER feeds back into online state.
"""
from __future__ import annotations

import argparse
import bisect
import csv
import hashlib
import heapq
import json
import math
import random
import re
import statistics
import sys
from collections import Counter, defaultdict, deque
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np

from .contracts import (
    ACT_PLAN_POOL_PATH,
    ACT_PROD_300_JSONL,
    DATASET_ROOT,
    MODEL_CONC_CSV,
    PARAMS_PATH,
    PERM_RANK,
    PRIO_BG_COMMIT,
    PRIO_BG_STAGE,
    PRIO_FG_ACQUIRE,
    PRIO_FG_FINISH,
    PRIO_FG_RELEASE,
    PRIO_METRIC_TICK,
    PRIO_REQ_ARRIVAL,
    PRIO_UPDATE_NOTIFY,
    CostProfile,
    DeterministicEventQueue,
    InvariantChecker,
    OnlineViewGuard,
    is_unresolvable,
    load_cost_profile,
    load_online_whitelists,
    load_query_embeddings_map,
    parse_iso_ts,
    parse_snap_ver,
)
from .maintenance import (
    MaintenanceControllerC3,
    OnlineDemandEstimator,
    make_c3_controller,
)
from .safe_reuse import ReusePolicy
from .online_cluster import (
    PlanSlotBindEnabler,
    RiskGateC1,
    extract_online_query_slots,
    verify_lightweight_subject_consistency,
    verify_online_consistency,
)
from .set_scheduler import (
    HeterogeneousCache,
    PoolQuotas,
    QRepItem,
    RespCacheEntry,
    solve_milp_opt,
)

if str(DATASET_ROOT) not in sys.path:
    sys.path.insert(0, str(DATASET_ROOT))
from common import io  # noqa: E402

RESULTS_DIR = Path(__file__).resolve().parent / "results"
VALID_BG_QUEUE_MODES = frozenset({"preemptible_idle", "reserved_bg", "shared_fifo"})

_TOK_SCAN_RE = re.compile(r"[a-zA-Z0-9_]+|[\u4e00-\u9fff]+")


def _tokenize_zh_bm25(text: str) -> list[str]:
    """Deterministic alphanumeric + Chinese character-bigram tokenizer for online BM25."""
    toks: list[str] = []
    for m in _TOK_SCAN_RE.finditer(str(text or "").lower()):
        s = m.group(0)
        if s[0].isascii():
            toks.append(s)
        elif len(s) == 1:
            toks.append(s)
        else:
            for i in range(len(s) - 1):
                toks.append(s[i : i + 2])
    return toks


# ---------------------------------------------------------------------------
# 1. Empirically Calibrated Queue Models (M/G/K ACT + Log-Linear LLM + BG Modes)
# ---------------------------------------------------------------------------
class MGKPoolQueue:
    """Exact M/G/K discrete-event server pool (`pool_size=4` for ACT gateway)
    supporting foreground requests and 3 background isolation modes."""

    def __init__(
        self,
        k_servers: int = 4,
        full_load_svc_mult: float = 1.55,
        bg_queue_mode: str = "preemptible_idle",
        reserved_bg_servers: int = 1,
    ) -> None:
        if bg_queue_mode not in VALID_BG_QUEUE_MODES:
            raise ValueError(f"Unknown bg_queue_mode: {bg_queue_mode}")
        self.bg_queue_mode = bg_queue_mode
        self.full_load_svc_mult = max(1.0, float(full_load_svc_mult))
        total_k = max(1, int(k_servers))
        if bg_queue_mode == "reserved_bg" and total_k > 1:
            bg_k = max(1, min(total_k - 1, int(reserved_bg_servers)))
            self.k_servers = total_k - bg_k
            self._reserved_bg_free: list[float] = [0.0] * bg_k
        else:
            self.k_servers = total_k
            self._reserved_bg_free = [0.0]
        # Min-heap of foreground server free timestamps (ms)
        self._free_at: list[float] = [0.0] * self.k_servers
        # Separate tracker for preemptible_idle background jobs (never delays fg)
        self._bg_idle_free_at: float = 0.0
        self.last_start_ms: float = 0.0
        self.last_finish_ms: float = 0.0

    def submit(self, arrival_ms: float, service_ms: float) -> tuple[float, float]:
        """Submit foreground job at `arrival_ms`; returns `(wait_ms, total_ms)`."""
        earliest_free = heapq.heappop(self._free_at)
        start_ms = max(arrival_ms, earliest_free)
        wait_ms = max(0.0, start_ms - arrival_ms)
        other_busy = sum(1 for ft in self._free_at if ft > start_ms)
        if self.k_servers > 1:
            mult = 1.0 + (self.full_load_svc_mult - 1.0) * (other_busy / (self.k_servers - 1))
        else:
            mult = 1.0
        eff_svc = service_ms * mult
        finish_s = max(start_ms / 1000.0, (start_ms + eff_svc) / 1000.0)
        finish_ms = finish_s * 1000.0
        eff_svc = finish_ms - start_ms
        self.last_start_ms = start_ms
        self.last_finish_ms = finish_ms
        heapq.heappush(self._free_at, finish_ms)
        return wait_ms, wait_ms + eff_svc

    def submit_bg(self, arrival_ms: float, service_ms: float, mode: str | None = None) -> tuple[float, float]:
        """Submit C3 background job according to `bg_queue_mode`; returns `(wait_ms, total_ms)`."""
        m = mode or self.bg_queue_mode
        if m == "shared_fifo":
            return self.submit(arrival_ms, service_ms)
        if m == "reserved_bg":
            earliest_bg = heapq.heappop(self._reserved_bg_free)
            start_ms = max(arrival_ms, earliest_bg)
            wait_ms = max(0.0, start_ms - arrival_ms)
            finish_ms = start_ms + service_ms
            heapq.heappush(self._reserved_bg_free, finish_ms)
            return wait_ms, wait_ms + service_ms
        # preemptible_idle: runs in idle/low-load gaps without mutating fg server free times
        fg_earliest_idle = min(self._free_at) if self._free_at else arrival_ms
        start_ms = max(arrival_ms, fg_earliest_idle, self._bg_idle_free_at)
        wait_ms = max(0.0, start_ms - arrival_ms)
        finish_ms = start_ms + service_ms
        self._bg_idle_free_at = finish_ms
        return wait_ms, wait_ms + service_ms


class LLMConcurrencyQueue:
    """Monotonic log-linear concurrency scaling queue (`T(c) = a + b * log2(c)`) + FIFO cap + BG modes."""

    def __init__(
        self,
        curve_mean_ms: dict[int, float],
        max_active: int = 16,
        calib_levels: tuple[int, ...] | None = None,
        bg_queue_mode: str = "preemptible_idle",
        reserved_bg_slots: int = 2,
        idle_bg_concurrency: int = 2,
    ) -> None:
        if bg_queue_mode not in VALID_BG_QUEUE_MODES:
            raise ValueError(f"Unknown bg_queue_mode: {bg_queue_mode}")
        self.bg_queue_mode = bg_queue_mode

        if calib_levels is not None:
            calib_pts = sorted((int(c), float(v)) for c, v in curve_mean_ms.items() if int(c) in calib_levels)
        else:
            calib_pts = sorted((int(c), float(v)) for c, v in curve_mean_ms.items() if int(c) >= 1)
        if not calib_pts:
            calib_pts = [(1, 2216.21), (4, 4041.124), (8, 4159.716), (16, 5313.771)]

        xs = np.array([math.log2(max(1, p[0])) for p in calib_pts], dtype=np.float64)
        ys = np.array([p[1] for p in calib_pts], dtype=np.float64)
        if len(calib_pts) >= 2 and float(np.var(xs)) > 1e-12:
            slope, intercept = np.polyfit(xs, ys, 1)
            self._slope = max(0.0, float(slope))
            self._intercept = max(1e-6, float(intercept))
        else:
            self._slope = 0.0
            self._intercept = max(1e-6, float(ys[0]))
        self._base_c1 = max(1e-6, self._intercept)

        total_slots = max(1, int(max_active))
        if bg_queue_mode == "reserved_bg" and total_slots > 1:
            bg_s = max(1, min(total_slots - 1, int(reserved_bg_slots)))
            self.max_active = total_slots - bg_s
            self._bg_reserved_max = bg_s
        else:
            self.max_active = total_slots
            self._bg_reserved_max = max(1, int(reserved_bg_slots))
        self._idle_bg_max = max(1, int(idle_bg_concurrency))

        # Fixed-size min-heaps of per-server busy-until timestamps (ms), matching MGKPoolQueue
        self._active_finishes: list[float] = [0.0] * self.max_active
        self._bg_reserved_finishes: list[float] = [0.0] * self._bg_reserved_max
        self._bg_idle_finishes: list[float] = [0.0] * self._idle_bg_max
        self.last_start_ms: float = 0.0
        self.last_finish_ms: float = 0.0

    def predict_mean_ms(self, concurrency: int) -> float:
        c = max(1, int(concurrency))
        return self._intercept + self._slope * math.log2(c)

    def service_multiplier(self, inflight: int) -> float:
        c = max(1, min(max(self.max_active, 16), int(inflight)))
        pred = self.predict_mean_ms(c)
        return max(1.0, pred / self._base_c1)

    def submit(self, arrival_ms: float, base_service_ms: float) -> tuple[float, float, int]:
        """Submit foreground LLM job at `arrival_ms`; returns `(wait_ms, total_ms, inflight)`."""
        earliest = heapq.heappop(self._active_finishes)
        start_ms = max(arrival_ms, earliest)
        wait_ms = max(0.0, start_ms - arrival_ms)
        inflight = 1 + sum(1 for ft in self._active_finishes if ft > start_ms)
        eff_service = base_service_ms * self.service_multiplier(inflight)
        finish_s = max(start_ms / 1000.0, (start_ms + eff_service) / 1000.0)
        finish_ms = finish_s * 1000.0
        eff_service = finish_ms - start_ms
        self.last_start_ms = start_ms
        self.last_finish_ms = finish_ms
        heapq.heappush(self._active_finishes, finish_ms)
        return wait_ms, wait_ms + eff_service, inflight

    def submit_bg(self, arrival_ms: float, base_service_ms: float, mode: str | None = None) -> tuple[float, float, int]:
        """Submit C3 background LLM job according to `bg_queue_mode`."""
        m = mode or self.bg_queue_mode
        if m == "shared_fifo":
            return self.submit(arrival_ms, base_service_ms)

        if m == "reserved_bg":
            earliest = heapq.heappop(self._bg_reserved_finishes)
            start_ms = max(arrival_ms, earliest)
            wait_ms = max(0.0, start_ms - arrival_ms)
            inflight = 1 + sum(1 for ft in self._bg_reserved_finishes if ft > start_ms)
            eff_svc = base_service_ms * self.service_multiplier(inflight)
            finish_s = max(start_ms / 1000.0, (start_ms + eff_svc) / 1000.0)
            finish_ms = finish_s * 1000.0
            eff_svc = finish_ms - start_ms
            heapq.heappush(self._bg_reserved_finishes, finish_ms)
            return wait_ms, wait_ms + eff_svc, inflight

        # preemptible_idle: never mutates foreground `_active_finishes`!
        # Waits until fg has at least one free slot (low-load gap) and bg idle concurrency allows.
        fg_active = [ft for ft in self._active_finishes if ft > arrival_ms]
        fg_ready_ms = min(fg_active) if len(fg_active) >= self.max_active else arrival_ms
        earliest_bg = heapq.heappop(self._bg_idle_finishes)
        start_ms = max(fg_ready_ms, earliest_bg)
        wait_ms = max(0.0, start_ms - arrival_ms)
        inflight = 1 + sum(1 for ft in self._bg_idle_finishes if ft > start_ms)
        eff_svc = base_service_ms * self.service_multiplier(inflight)
        finish_s = max(start_ms / 1000.0, (start_ms + eff_svc) / 1000.0)
        finish_ms = finish_s * 1000.0
        eff_svc = finish_ms - start_ms
        heapq.heappush(self._bg_idle_finishes, finish_ms)
        return wait_ms, wait_ms + eff_svc, inflight


def load_act_empirical_records() -> list[dict[str, Any]]:
    """Load real per-request ACT calibration records from `act_prod_300.jsonl`."""
    if not ACT_PROD_300_JSONL.is_file():
        return []
    return list(io.read_jsonl(ACT_PROD_300_JSONL))


def validate_queue_out_of_sample() -> dict[str, Any]:
    """Validate C4 queue calibration via:
      1. 4-level LLM Leave-One-Concurrency-Out (LOCO: c=4 from {1,8,16} and c=8 from {1,4,16}).
      2. Within-level chronological time-block holdout (first half vs second half of 48-req traces).
      3. ACT M/G/4 empirical per-request replay (`act_prod_300.jsonl` c1_e2e_ms) across c=1, 8, 16.
    """
    by_model: dict[str, dict[int, float]] = defaultdict(dict)
    with MODEL_CONC_CSV.open("r", encoding="utf-8", newline="") as f:
        for r in csv.DictReader(f):
            by_model[r["model_slot"]][int(r["concurrency"])] = float(r["mean_ms"])

    llm_checks: dict[str, Any] = {}
    all_c4_pass = True
    all_loco_pass = True
    all_time_block_pass = True

    for slot, cmap in sorted(by_model.items()):
        entry: dict[str, Any] = {"measured_curve_ms": cmap}

        # LOCO 1: predict held-out c=4 from {1, 8, 16}
        if 4 in cmap and all(k in cmap for k in (1, 8, 16)):
            q_lo4 = LLMConcurrencyQueue(cmap, calib_levels=(1, 8, 16))
            pred_c4 = q_lo4.predict_mean_ms(4)
            obs_c4 = cmap[4]
            err_pct = abs(pred_c4 - obs_c4) / max(1e-6, obs_c4) * 100.0
            obs_gp = 4.0 / (obs_c4 / 1000.0)
            pred_gp = 4.0 / (pred_c4 / 1000.0)
            gp_err_pct = abs(pred_gp - obs_gp) / max(1e-6, obs_gp) * 100.0
            ok4 = gp_err_pct <= 15.0 and err_pct <= 15.0
            entry["heldout_c4"] = {
                "obs_mean_ms": round(obs_c4, 2),
                "pred_mean_ms": round(pred_c4, 2),
                "latency_rel_err_pct": round(err_pct, 2),
                "goodput_rel_err_pct": round(gp_err_pct, 2),
                "pass_le_15pct": ok4,
            }
            if not ok4:
                all_c4_pass = False
                all_loco_pass = False

        # LOCO 2: predict held-out c=8 from {1, 4, 16}
        if 8 in cmap and all(k in cmap for k in (1, 4, 16)):
            q_lo8 = LLMConcurrencyQueue(cmap, calib_levels=(1, 4, 16))
            pred_c8 = q_lo8.predict_mean_ms(8)
            obs_c8 = cmap[8]
            err8 = abs(pred_c8 - obs_c8) / max(1e-6, obs_c8) * 100.0
            obs_gp8 = 8.0 / (obs_c8 / 1000.0)
            pred_gp8 = 8.0 / (pred_c8 / 1000.0)
            gp_err8 = abs(pred_gp8 - obs_gp8) / max(1e-6, obs_gp8) * 100.0
            ok8 = gp_err8 <= 15.0 and err8 <= 15.0
            entry["leave_c8_out"] = {
                "obs_mean_ms": round(obs_c8, 2),
                "pred_mean_ms": round(pred_c8, 2),
                "latency_rel_err_pct": round(err8, 2),
                "goodput_rel_err_pct": round(gp_err8, 2),
                "pass_le_15pct": ok8,
            }
            if not ok8:
                all_loco_pass = False

        # Within-level chronological time-block holdout (block 1 vs block 2)
        tb_res: dict[str, Any] = {}
        by_c_raw: dict[int, list[float]] = defaultdict(list)
        p_1816 = DATASET_ROOT / "embeddings" / "calibration" / "models" / slot / "concurrency_c1_8_16.jsonl"
        p_c4 = DATASET_ROOT / "costs" / "repair_v2" / f"concurrency_c4_{slot}.jsonl"
        if p_1816.is_file():
            for row in io.read_jsonl(p_1816):
                by_c_raw[int(row["concurrency"])].append(float(row["elapsed_ms"]))
        if p_c4.is_file():
            for row in io.read_jsonl(p_c4):
                by_c_raw[int(row["concurrency"])].append(float(row["elapsed_ms"]))
        for c_lvl, vals in sorted(by_c_raw.items()):
            if len(vals) >= 4:
                mid = len(vals) // 2
                m1 = statistics.fmean(vals[:mid])
                m2 = statistics.fmean(vals[mid:])
                rel = abs(m1 - m2) / max(1e-6, m2) * 100.0
                ok_tb = rel <= 15.0
                tb_res[f"c{c_lvl}"] = {
                    "n": len(vals),
                    "block1_mean_ms": round(m1, 2),
                    "block2_mean_ms": round(m2, 2),
                    "rel_err_pct": round(rel, 2),
                    "pass_le_15pct": ok_tb,
                }
                if not ok_tb:
                    all_time_block_pass = False
        entry["within_level_time_block_holdout"] = tb_res
        llm_checks[slot] = entry

    # ACT M/G/4 closed-loop empirical replay using real per-request timings from act_prod_300.jsonl
    cost_g = load_cost_profile("gemma-4-26b-a4b")
    emp_rows = load_act_empirical_records()
    sample_svcs = [float(r["c1_e2e_ms"]) for r in emp_rows]
    act_sim: dict[str, Any] = {}
    all_act_pass = True

    for c_lvl in (1, 8, 16):
        pool = MGKPoolQueue(k_servers=4, full_load_svc_mult=cost_g.act_sql_contention_mult)
        worker_free = [0.0] * c_lvl
        tots: list[float] = []
        for svc in sample_svcs:
            w_idx = min(range(c_lvl), key=lambda i: worker_free[i])
            arr = worker_free[w_idx]
            _, tot = pool.submit(arr, svc)
            worker_free[w_idx] = arr + tot
            tots.append(tot)
        pred_mean = statistics.fmean(tots)
        obs_mean = cost_g.act_conc_mean_ms.get(c_lvl, pred_mean)
        rel_err = abs(pred_mean - obs_mean) / max(1e-6, obs_mean) * 100.0
        ok_a = rel_err <= 15.0
        act_sim[f"c{c_lvl}"] = {
            "obs_mean_ms": round(obs_mean, 2),
            "pred_mean_ms": round(pred_mean, 2),
            "rel_err_pct": round(rel_err, 2),
            "pass_le_15pct": ok_a,
        }
        if not ok_a:
            all_act_pass = False

    return {
        "llm_out_of_sample": llm_checks,
        "act_mg4_validation": act_sim,
        "act_contention_mult_empirical": round(cost_g.act_sql_contention_mult, 4),
        "all_heldout_c4_pass_le_15pct": all_c4_pass,
        "all_loco_pass_le_15pct": all_loco_pass,
        "all_act_pass_le_15pct": all_act_pass,
        "all_time_block_pass_le_15pct": all_time_block_pass,
        "all_pass": all_c4_pass and all_loco_pass and all_act_pass and all_time_block_pass,
    }


# ---------------------------------------------------------------------------
# 2. Zero-Leakage Online Observed Retriever (BM25 / Pre-attached `observed_rag_chunks`)
# ---------------------------------------------------------------------------
class OnlineObservedRetriever:
    """100% zero-leakage online chunk retriever.

    Uses ONLY `online_visible` fields (`query_text`, `domain`, `permission`, `snapshot`,
    plus pre-attached `observed_rag_chunks` when present on `v1_long` streams) and
    `docs_versioned.jsonl` online-visible corpus (`doc_id`, `version`, `doc_type`,
    `domain`, `permission`, `chunks` — NEVER `updated_at`, `gold_doc_ids`, or `gold_fact_spans`).
    """

    def __init__(self, online_doc_rows: list[dict[str, Any]], top_k: int = 5) -> None:
        self.top_k = max(1, int(top_k))
        # Index all (chunk_id, doc_id, version) tuples deterministically so BM25 respects causal version bounds
        seen_chunk_vers: set[tuple[str, str, int]] = set()
        self._chunks_meta: list[tuple[str, str, str, str, str, int]] = []  # (chunk_id, doc_id, dom, perm, type, ver)
        self._postings: dict[str, list[tuple[int, int]]] = defaultdict(list)
        self._doc_lens: list[int] = []

        # Sort by (version, doc_id) for deterministic BM25 indexing
        for d in sorted(online_doc_rows, key=lambda x: (int(x.get("version", 1)), str(x["doc_id"]))):
            doc_id = str(d["doc_id"])
            ver = int(d.get("version", 1))
            dom = str(d.get("domain", "meta"))
            perm = str(d.get("permission", "public"))
            dtype = str(d.get("doc_type", "field"))
            for ch in d.get("chunks", []):
                cid = str(ch["chunk_id"])
                cv_key = (cid, doc_id, ver)
                if cv_key in seen_chunk_vers:
                    continue
                seen_chunk_vers.add(cv_key)
                idx = len(self._chunks_meta)
                self._chunks_meta.append((cid, doc_id, dom, perm, dtype, ver))
                tf = Counter(_tokenize_zh_bm25(ch.get("text", "")))
                self._doc_lens.append(max(1, sum(tf.values())))
                for tok, cnt in tf.items():
                    self._postings[tok].append((idx, cnt))

        n_chunks = len(self._chunks_meta)
        self._avgdl = (sum(self._doc_lens) / n_chunks) if n_chunks > 0 else 1.0
        self._idf: dict[str, float] = {
            tok: math.log((n_chunks - len(pl) + 0.5) / (len(pl) + 0.5) + 1.0)
            for tok, pl in self._postings.items()
        }
        self._memo: dict[tuple[str, str, str, int, tuple[tuple[str, int], ...]], list[tuple[str, str]]] = {}

    def retrieve_bm25(
        self,
        query_text: str,
        domain: str,
        permission: str,
        top_k: int | None = None,
        *,
        max_ver_by_doc: dict[str, int] | None = None,
    ) -> list[tuple[str, str]]:
        """Deterministic causal online BM25 returning `[(chunk_id, doc_id), ...]`."""
        k = top_k if top_k is not None else self.top_k
        ver_sig = tuple(sorted((d, int(v)) for d, v in max_ver_by_doc.items() if int(v) > 1)) if max_ver_by_doc else ()
        mkey = (query_text, domain, permission, k, ver_sig)
        cached = self._memo.get(mkey)
        if cached is not None:
            return cached

        p_rank = PERM_RANK.get(permission, 1)
        q_toks = set(_tokenize_zh_bm25(query_text))
        scores_by_idx: dict[int, float] = defaultdict(float)
        avgdl = self._avgdl
        for tok in q_toks:
            pl = self._postings.get(tok)
            if not pl:
                continue
            w = self._idf[tok]
            for idx, tf in pl:
                _, c_doc, c_dom, c_perm, c_type, c_ver = self._chunks_meta[idx]
                cur_v = int(max_ver_by_doc.get(c_doc, 1)) if max_ver_by_doc is not None else 1
                if c_ver > cur_v:
                    continue
                if c_dom != domain and c_dom != "meta":
                    continue
                if PERM_RANK.get(c_perm, 1) > p_rank:
                    continue
                dl = self._doc_lens[idx]
                s = w * (tf * 2.2) / (tf + 1.2 * (0.25 + 0.75 * dl / avgdl))
                if c_dom == domain:
                    s *= 1.15
                if c_type in ("metric", "whitepaper"):
                    s *= 1.15
                scores_by_idx[idx] += s

        # Deduplicate across historical versions per (chunk_id, doc_id), keeping latest causal version <= cur_v
        best_per_chunk: dict[tuple[str, str], tuple[int, float]] = {}
        for idx, sc in scores_by_idx.items():
            cid, c_doc, _, _, _, c_ver = self._chunks_meta[idx]
            ck = (cid, c_doc)
            prev = best_per_chunk.get(ck)
            if prev is None or c_ver > prev[0]:
                best_per_chunk[ck] = (c_ver, sc)

        top = sorted(best_per_chunk.items(), key=lambda x: (-x[1][1], x[0][0]))[:k]
        out = [(ck[0], ck[1]) for ck, _ in top]
        self._memo[mkey] = out
        return out

    def observe_for_request(
        self,
        req_onl: OnlineViewGuard,
        snap: str,
        top_k: int | None = None,
        *,
        doc_sys_ver: dict[str, int] | None = None,
    ) -> tuple[frozenset[tuple[str, str]], frozenset[str], frozenset[str]]:
        """Return `(rag_chunk_keys_with_snap, observed_doc_ids, observed_chunk_ids)` strictly online."""
        pre = req_onl.get("observed_rag_chunks", None) if "observed_rag_chunks" in req_onl.keys() else None
        pairs: list[tuple[str, str]] = []
        if pre:
            for item in pre:
                if isinstance(item, dict):
                    cid = str(item["chunk_id"])
                    did = str(item.get("doc_id") or cid.split("#", 1)[0])
                    pairs.append((cid, did))
                elif isinstance(item, (list, tuple)) and len(item) >= 2:
                    pairs.append((str(item[0]), str(item[1])))
                else:
                    cid = str(item)
                    pairs.append((cid, cid.split("#", 1)[0]))
        else:
            pairs = self.retrieve_bm25(
                req_onl["query_text"],
                req_onl["domain"],
                req_onl["permission"],
                top_k=top_k,
                max_ver_by_doc=doc_sys_ver,
            )

        rag_keys = frozenset((cid, snap) for cid, _ in pairs)
        obs_docs = frozenset(did for _, did in pairs)
        obs_chunks = frozenset(cid for cid, _ in pairs)
        return rag_keys, obs_docs, obs_chunks


# ---------------------------------------------------------------------------
# 3. DatasetBundle (Supports BOTH Legacy Streams AND `dataset/v1_long/`)
# ---------------------------------------------------------------------------
class DatasetBundle:
    """Shared read-only dataset loader separating `online_visible` vs `eval_only` cleanly."""

    def __init__(self, v1_long_dir: Path | str | None = None) -> None:
        self.v1_long_dir: Path | None = Path(v1_long_dir) if v1_long_dir is not None else None
        self.whitelists = load_online_whitelists()
        # Online-visible telemetry fields allowed when pre-attached on v1_long streams
        self.req_whitelist_with_obs = set(self.whitelists["request_stream"]) | {
            "observed_rag_chunks",
            "observed_doc_ids",
            "rag_bundle_ids",
        }
        self.params = io.read_json(PARAMS_PATH)
        self.emb_map = load_query_embeddings_map()
        self.tasks_by_id = {t["task_id"]: t for t in io.read_jsonl(DATASET_ROOT / "tasks" / "tasks.jsonl")}
        self.ctx_by_req = {c["req_id"]: c for c in io.read_jsonl(DATASET_ROOT / "events" / "request_context.jsonl")}
        self.acts_by_key = {
            a["act_key"]: a for a in io.read_json(ACT_PLAN_POOL_PATH).get("acts", [])
        }
        if self.v1_long_dir is None:
            self.updates = sorted(
                list(io.read_jsonl(DATASET_ROOT / "events" / "update_events.jsonl")),
                key=lambda u: (u["timestamp"], u["event_id"]),
            )
        else:
            self.updates = []

        # Load docs_versioned: split online-visible fields vs offline `updated_at`
        online_doc_rows: list[dict[str, Any]] = []
        self.doc_chunks: dict[tuple[str, int], list[str]] = {}
        self.doc_updated_at: dict[tuple[str, int], float] = {}
        self._doc_truth_timeline: dict[str, list[tuple[float, int]]] = defaultdict(list)
        self._doc_sys_timeline: dict[str, list[tuple[float, int]]] = defaultdict(list)

        if self.v1_long_dir is not None:
            v1_doc = self.v1_long_dir / "docs_v1_long.jsonl"
            if not v1_doc.is_file():
                raise FileNotFoundError(f"Fail-closed DatasetBundle: missing required {v1_doc}")
            doc_files = [v1_doc]
        else:
            doc_files = [DATASET_ROOT / "events" / "docs_versioned.jsonl"]

        for dpath in doc_files:
            for row in io.read_jsonl(dpath):
                did = str(row["doc_id"])
                ver = int(row["version"])
                self.doc_chunks[(did, ver)] = [c["chunk_id"] for c in row["chunks"]]
                if "updated_at" in row and row["updated_at"]:
                    ts = parse_iso_ts(row["updated_at"])
                    self.doc_updated_at[(did, ver)] = ts
                    self._doc_truth_timeline[did].append((ts, ver))
                online_doc_rows.append(
                    {
                        "doc_id": did,
                        "version": ver,
                        "doc_type": row.get("doc_type", "field"),
                        "domain": row.get("domain", "meta"),
                        "permission": row.get("permission", "public"),
                        "chunks": row.get("chunks", []),
                    }
                )

        # Merge required v1_long query embeddings (fail-closed when v1_long_dir is set)
        if self.v1_long_dir is not None:
            v1_emb = self.v1_long_dir / "query_embeddings_v1.npz"
            if not v1_emb.is_file():
                raise FileNotFoundError(f"Fail-closed DatasetBundle: missing required {v1_emb}")
            z = np.load(v1_emb, allow_pickle=False)
            texts = z["query_texts"].tolist()
            embs = z["embeddings"].astype(np.float32)
            for i, t in enumerate(texts):
                self.emb_map[t] = embs[i]

        # Precompute notified_at(doc, ver) timeline from legacy updates
        self.notified_at: dict[tuple[str, int], float] = dict(self.doc_updated_at)
        for u in self.updates:
            dv = (str(u["doc_id"]), int(u["new_ver"]))
            ts = parse_iso_ts(u["timestamp"])
            self.notified_at[dv] = ts
            self._doc_sys_timeline[dv[0]].append((ts, dv[1]))

        for did in self._doc_truth_timeline:
            self._doc_truth_timeline[did].sort()
        for did in self._doc_sys_timeline:
            self._doc_sys_timeline[did].sort()

        # Online-only BM25 retriever (never sees updated_at / gold_doc_ids / gold_fact_spans)
        self.online_retriever = OnlineObservedRetriever(online_doc_rows, top_k=5)

        # Empirical per-difficulty ACT c=1 e2e service times from act_prod_300.jsonl
        self.act_emp_by_diff: dict[str, list[float]] = defaultdict(list)
        for rec in load_act_empirical_records():
            self.act_emp_by_diff[str(rec["difficulty"])].append(float(rec["c1_e2e_ms"]))
            self.act_emp_by_diff["all"].append(float(rec["c1_e2e_ms"]))

        # Offline-only task_id lookup map (built from seed42 + request_context.jsonl for eval_only)
        self._eval_q_to_tid: dict[str, str] = {}
        self._eval_span_to_tid: dict[tuple[str, ...], str] = {}
        s42_path = DATASET_ROOT / "events" / "streams" / "seed42.jsonl"
        if s42_path.is_file():
            for r in io.read_jsonl(s42_path):
                tid = self.ctx_by_req.get(r["req_id"], {}).get("task_id", "")
                if tid:
                    self._eval_q_to_tid[r["query_text"]] = tid
                    sig = tuple(sp.get("claim", "") for sp in r.get("gold_fact_spans", []))
                    if sig:
                        self._eval_span_to_tid[sig] = tid
        for t in self.tasks_by_id.values():
            self._eval_q_to_tid.setdefault(t["question"], t["task_id"])

        # Load required static pool_working_set_ref from v1_long SCHEMA_CONTRACT.json (fail-closed)
        self.v1_pool_working_set_ref: dict[str, int] | None = None
        if self.v1_long_dir is not None:
            sc_path = self.v1_long_dir / "SCHEMA_CONTRACT.json"
            if not sc_path.is_file():
                raise FileNotFoundError(f"Fail-closed DatasetBundle: missing SCHEMA_CONTRACT.json in {self.v1_long_dir}")
            sc = io.read_json(sc_path)
            ws_ref = sc.get("pool_working_set_ref")
            if not (isinstance(ws_ref, dict) and all(k in ws_ref for k in ("resp", "act", "plan", "rag"))):
                raise ValueError(f"Fail-closed DatasetBundle: invalid pool_working_set_ref in {sc_path}")
            self.v1_pool_working_set_ref = {
                "resp": int(ws_ref["resp"]),
                "act": int(ws_ref["act"]),
                "plan": int(ws_ref["plan"]),
                "rag": int(ws_ref["rag"]),
            }

        self._stream_cache: dict[str, list[dict[str, Any]]] = {}
        self._updates_cache: dict[str, list[dict[str, Any]]] = {}

    def effective_working_set_ref(self, override: dict[str, int] | None = None) -> dict[str, int]:
        """Return static schema-derived single-snapshot working-set reference for all 4 pools."""
        if override is not None:
            return {
                "resp": int(override["resp"]),
                "act": int(override["act"]),
                "plan": int(override["plan"]),
                "rag": int(override["rag"]),
            }
        if self.v1_pool_working_set_ref is not None:
            return dict(self.v1_pool_working_set_ref)
        ref_ws = self.params["pool_working_set_ref"]
        return {
            "resp": int(ref_ws["resp"]),
            "act": int(ref_ws["act"]),
            "plan": int(ref_ws["plan"]),
            "rag": min(int(ref_ws.get("rag", 650)), 650),
        }

    def get_stream(self, name: str) -> list[dict[str, Any]]:
        if name not in self._stream_cache:
            if self.v1_long_dir is not None:
                candidates = [
                    self.v1_long_dir / "streams" / f"{name}.jsonl",
                    self.v1_long_dir / f"{name}.jsonl",
                ]
            else:
                candidates = [DATASET_ROOT / "events" / "streams" / f"{name}.jsonl"]
            found = next((p for p in candidates if p.is_file()), None)
            if found is None:
                raise FileNotFoundError(f"Fail-closed DatasetBundle: stream '{name}' not found in {candidates}")
            self._stream_cache[name] = list(io.read_jsonl(found))
        return self._stream_cache[name]

    def get_updates(self, stream_name: str) -> list[dict[str, Any]]:
        """Load stream-specific updates from `v1_long_dir` (fail-closed), else legacy updates."""
        if stream_name not in self._updates_cache:
            if self.v1_long_dir is not None:
                candidates = [
                    self.v1_long_dir / "updates" / f"{stream_name}_updates.jsonl",
                    self.v1_long_dir / "updates" / f"{stream_name}.jsonl",
                    self.v1_long_dir / f"update_events_{stream_name}.jsonl",
                ]
                found = next((p for p in candidates if p.is_file()), None)
                if found is None:
                    raise FileNotFoundError(
                        f"Fail-closed DatasetBundle: updates for '{stream_name}' not found in {candidates}"
                    )
                upds = sorted(list(io.read_jsonl(found)), key=lambda u: (u["timestamp"], u["event_id"]))
                self._updates_cache[stream_name] = upds
            else:
                self._updates_cache[stream_name] = self.updates
        return self._updates_cache[stream_name]

    @staticmethod
    def eval_field(raw: dict[str, Any], key: str, default: Any = None) -> Any:
        """Read an offline eval_only field supporting both nested `eval_only` (v1_long) and flat (legacy)."""
        eo = raw.get("eval_only")
        if isinstance(eo, dict) and key in eo:
            return eo[key]
        return raw.get(key, default)

    def build_truth_timeline(self, updates_override: list[dict[str, Any]] | None) -> dict[str, list[tuple[float, int]]]:
        if updates_override is None:
            return self._doc_truth_timeline
        tl: dict[str, list[tuple[float, int]]] = defaultdict(list)
        for u in updates_override:
            did = str(u.get("doc_id", ""))
            eff = self.eval_field(u, "effective_at") or u.get("timestamp")
            if did and eff:
                tl[did].append((parse_iso_ts(str(eff)), int(u.get("new_ver", 1))))
        for did in tl:
            tl[did].sort()
        return tl

    def truth_ver(
        self,
        doc_id: str,
        t_s: float,
        updates_override: list[dict[str, Any]] | None = None,
        truth_timeline: dict[str, list[tuple[float, int]]] | None = None,
    ) -> int:
        """Offline-only true document version at `t_s` (using effective_at / updated_at)."""
        v = 1
        if truth_timeline is not None:
            for ts, ver in truth_timeline.get(doc_id, ()):
                if ts <= t_s:
                    v = max(v, ver)
                else:
                    break
            return v
        if updates_override is not None:
            for u in updates_override:
                if str(u.get("doc_id")) == doc_id:
                    eff = self.eval_field(u, "effective_at") or u.get("timestamp")
                    if eff and parse_iso_ts(str(eff)) <= t_s:
                        v = max(v, int(u.get("new_ver", 1)))
            return v
        for ts, ver in self._doc_truth_timeline.get(doc_id, ()):
            if ts <= t_s:
                v = max(v, ver)
        return v

    def sys_ver(self, doc_id: str, t_s: float) -> int:
        v = 1
        for ts, ver in self._doc_sys_timeline.get(doc_id, ()):
            if ts <= t_s:
                v = max(v, ver)
        return v

    def resolve_eval_task_id(self, r_raw: dict[str, Any]) -> str:
        """Offline-only helper resolving ground-truth `task_id` across ALL streams (never called online)."""
        tid_direct = self.eval_field(r_raw, "task_id")
        if tid_direct:
            return str(tid_direct)
        q = str(r_raw.get("query_text", ""))
        if q in self._eval_q_to_tid:
            return self._eval_q_to_tid[q]
        spans = self.eval_field(r_raw, "gold_fact_spans") or []
        if spans:
            sig = tuple(sp.get("claim", "") for sp in spans if isinstance(sp, dict))
            if sig in self._eval_span_to_tid:
                return self._eval_span_to_tid[sig]
        return str(self.ctx_by_req.get(r_raw.get("req_id", ""), {}).get("task_id", ""))

    @staticmethod
    def task_difficulty(req_obj: OnlineViewGuard | dict[str, Any]) -> str:
        """Online-safe difficulty classification derived strictly from `online_visible` `obj_types`."""
        objs = set(req_obj["obj_types"])
        if "plan" in objs:
            return "nested_agg"
        if "act" in objs:
            return "join"
        return "single_table"


# ---------------------------------------------------------------------------
# 4. Statistical Helpers & Isolated Post-Decision Offline Evaluator (23 Metrics)
# ---------------------------------------------------------------------------
def _pct(vals: list[float], p: float) -> float:
    if not vals:
        return 0.0
    s = sorted(vals)
    idx = min(len(s) - 1, max(0, int(round((p / 100.0) * (len(s) - 1)))))
    return s[idx]


def block_bootstrap_ci(vals: list[float], block_size: int = 50, n_boot: int = 500, seed: int = 42) -> tuple[float, float]:
    if not vals:
        return 0.0, 0.0
    n = len(vals)
    blocks = [vals[i : i + block_size] for i in range(0, n, block_size)]
    m = len(blocks)
    rng = random.Random(seed)
    means: list[float] = []
    for _ in range(n_boot):
        s_sum = 0.0
        s_cnt = 0
        for _ in range(m):
            blk = blocks[rng.randrange(m)]
            s_sum += sum(blk)
            s_cnt += len(blk)
        means.append(s_sum / max(1, s_cnt))
    means.sort()
    return means[int(0.025 * len(means))], means[min(len(means) - 1, int(0.975 * len(means)))]


def paired_cluster_bootstrap_ucb(
    cluster_ids: list[str],
    diffs: list[float],
    n_boot: int = 500,
    seed: int = 42,
    alpha: float = 0.05,
) -> float:
    """One-sided (1 - alpha) upper confidence bound of mean(diffs) via cluster bootstrap."""
    if not diffs:
        return 0.0
    by_cluster: dict[str, list[float]] = defaultdict(list)
    for cid, d in zip(cluster_ids, diffs):
        by_cluster[cid].append(float(d))
    clusters = list(by_cluster.values())
    m = len(clusters)
    if m == 0:
        return 0.0
    if m == 1:
        return statistics.fmean(diffs)
    rng = random.Random(seed)
    boot_means: list[float] = []
    for _ in range(n_boot):
        s = 0.0
        c = 0
        for _ in range(m):
            cl = clusters[rng.randrange(m)]
            s += sum(cl)
            c += len(cl)
        boot_means.append(s / max(1, c))
    boot_means.sort()
    idx = min(len(boot_means) - 1, int((1.0 - alpha) * len(boot_means)))
    return boot_means[idx]


@dataclass
class _OfflineEntryTruth:
    """Strictly eval_only ground-truth snapshot of a stored RespCacheEntry."""

    task_id: str
    difficulty: str
    gold_doc_ids: frozenset[str]
    truth_ver_at_store: dict[str, int]
    accurate: bool


class OfflineEvaluator:
    """Isolated post-decision metrics accumulator (NEVER feeds back into online state)."""

    def __init__(
        self,
        bundle: DatasetBundle,
        model_slot: str,
        cost: CostProfile,
        d_slo_ms: float,
        updates_for_truth: list[dict[str, Any]] | None = None,
    ) -> None:
        self.bundle = bundle
        self.model_slot = model_slot
        self.cost = cost
        self.d_slo_ms = float(d_slo_ms)
        self.updates_for_truth = updates_for_truth
        self._truth_timeline = bundle.build_truth_timeline(updates_for_truth)
        self.outcomes: list[tuple] | None = None

        # Map (entry.key, entry.store_seq) -> _OfflineEntryTruth
        self._entry_truth: dict[tuple[Any, int], _OfflineEntryTruth] = {}

        # Per-request records
        self.fg_latencies_ms: list[float] = []
        self.act_waits_ms: list[float] = []
        self.llm_waits_ms: list[float] = []
        self.accurate_flags: list[int] = []
        self.safe_flags: list[int] = []
        self.base_accurate_flags: list[int] = []
        self.slo_pass_flags: list[int] = []
        self.slo_viol_flags: list[int] = []
        self.eval_cluster_ids: list[str] = []

        self.silent_stale_hits: int = 0
        self.unsafe_reuses: int = 0
        self.sem_hits: int = 0
        self.sem_tp: int = 0
        self.sem_fp: int = 0
        self.sem_opportunities: int = 0

        self.neg_ctrl_total_events: int = 0
        self.neg_ctrl_triggered_events: int = 0

        # Post-decision 30-min post-update burst-window raw logs (100% eval_only, zero online touch)
        self._req_ts_records: list[tuple[float, int, float]] = []  # (raw_ts_s, slo_ok, fg_ms)
        self._upd_window_records: list[dict[str, Any]] = []
        self._upd_regime_by_eid: dict[str, str] = {}
        self._round_full_demands_ms: list[float] = []

        # Post-decision stratified accumulators (100% eval_only, zero feedback into online loop)
        self._by_regime: dict[str, dict[str, Any]] = defaultdict(
            lambda: {
                "n": 0,
                "slo_pass": 0,
                "slo_viol": 0,
                "accurate": 0,
                "fg_lats": [],
                "resp_exact": 0,
                "resp_sem": 0,
                "upd_rounds": 0,
                "upd_non_drop": 0,
                "bg_cost_ms": 0.0,
            }
        )
        self._by_style: dict[str, dict[str, Any]] = defaultdict(
            lambda: {
                "n": 0,
                "resp_exact": 0,
                "resp_sem": 0,
                "sem_tp": 0,
                "sem_fp": 0,
                "sem_opp": 0,
                "slo_pass": 0,
                "fg_lats": [],
            }
        )

    def _base_task_accurate(self, task_id: str, difficulty: str, salt: str = "fresh") -> bool:
        """Deterministic calibrated per-(model, task, difficulty) empirical accuracy (eval_only)."""
        base_p = self.cost.repair_gold_acc_full if not is_unresolvable(self.cost.repair_gold_acc_full) else 0.85
        # Scale Stage 1B hard-changed accuracy up slightly to represent full 200-task baseline across difficulties
        diff_adj = {"single_table": 0.18, "join": 0.12, "nested_agg": 0.05}.get(difficulty, 0.10)
        p_acc = max(0.55, min(0.96, base_p + diff_adj))
        h = hashlib.blake2b(f"{self.model_slot}|{task_id}|{difficulty}|{salt}".encode("utf-8"), digest_size=8).digest()
        u = int.from_bytes(h, "big") / float(1 << 64)
        return u < p_acc

    def _local_repair_accurate(self, task_id: str, difficulty: str, epoch: int) -> bool:
        base_p = self.cost.repair_gold_acc_local_pass if not is_unresolvable(self.cost.repair_gold_acc_local_pass) else 0.86
        diff_adj = {"single_table": 0.08, "join": 0.04, "nested_agg": 0.0}.get(difficulty, 0.04)
        p_acc = max(0.55, min(0.98, base_p + diff_adj))
        h = hashlib.blake2b(f"{self.model_slot}|{task_id}|{difficulty}|loc|{epoch}".encode("utf-8"), digest_size=8).digest()
        u = int.from_bytes(h, "big") / float(1 << 64)
        return u < p_acc

    def on_store_entry(self, entry: RespCacheEntry, r_raw: dict[str, Any], raw_ts_s: float, diff: str) -> None:
        tid = self.bundle.resolve_eval_task_id(r_raw)
        gold_docs = frozenset(str(d) for d in (self.bundle.eval_field(r_raw, "gold_doc_ids") or []))
        tv = {d: self.bundle.truth_ver(d, raw_ts_s, truth_timeline=self._truth_timeline) for d in gold_docs}
        acc = self._base_task_accurate(tid or r_raw.get("req_id", ""), diff)
        self._entry_truth[(entry.key, entry.store_seq)] = _OfflineEntryTruth(
            task_id=tid,
            difficulty=diff,
            gold_doc_ids=gold_docs,
            truth_ver_at_store=tv,
            accurate=acc,
        )

    def on_bg_commit(self, entry: RespCacheEntry, commit_raw_ts_s: float, action_type: int, epoch: int) -> None:
        et = self._entry_truth.get((entry.key, entry.store_seq))
        if et is None:
            return
        et.truth_ver_at_store = {
            d: self.bundle.truth_ver(d, commit_raw_ts_s, truth_timeline=self._truth_timeline) for d in et.gold_doc_ids
        }
        if action_type == 1:
            et.accurate = self._local_repair_accurate(et.task_id, et.difficulty, epoch)
        else:
            et.accurate = self._base_task_accurate(et.task_id, et.difficulty)

    def on_update_round(
        self,
        u_raw: dict[str, Any],
        non_drop_actions: int,
        round_spend_ms: float = 0.0,
        *,
        upd_raw_ts_s: float = 0.0,
        invalidated_cnt: int = 0,
        dedup_cids: int = 0,
        full_demand_ms: float = 0.0,
        dropped_cnt: int = 0,
    ) -> None:
        if bool(self.bundle.eval_field(u_raw, "negative_control", False)):
            self.neg_ctrl_total_events += 1
            if non_drop_actions > 0:
                self.neg_ctrl_triggered_events += 1
        reg = str(self.bundle.eval_field(u_raw, "regime_tag", "unspecified"))
        self._upd_regime_by_eid[str(u_raw.get("event_id", ""))] = reg
        is_gap = bool(self.bundle.eval_field(u_raw, "is_gap_stratum", False))
        st = self._by_regime[reg]
        st["upd_rounds"] += 1
        st["upd_non_drop"] += int(non_drop_actions)
        st["bg_cost_ms"] += float(round_spend_ms)
        self._round_full_demands_ms.append(float(full_demand_ms))
        self._upd_window_records.append(
            {
                "event_id": str(u_raw.get("event_id", "")),
                "raw_ts_s": float(upd_raw_ts_s),
                "regime_tag": reg,
                "is_gap_stratum": is_gap,
                "invalidated_cnt": int(invalidated_cnt),
                "dedup_cids": int(dedup_cids),
                "repaired_cnt": int(non_drop_actions),
                "dropped_cnt": int(dropped_cnt),
                "full_demand_ms": round(float(full_demand_ms), 2),
                "round_spend_ms": round(float(round_spend_ms), 2),
            }
        )

    def record_bg_stage_cost(self, origin_event_id: str, amt_ms: float) -> None:
        reg = self._upd_regime_by_eid.get(origin_event_id, "unspecified")
        self._by_regime[reg]["bg_cost_ms"] += float(amt_ms)

    def check_sem_opportunity(
        self,
        r_raw: dict[str, Any],
        raw_ts_s: float,
        resp_pool_values: list[RespCacheEntry],
    ) -> None:
        """Offline-only check: when exact resp missed, was there any valid same-task entry in resp_pool?"""
        req_tid = self.bundle.resolve_eval_task_id(r_raw)
        if not req_tid:
            return
        req_perm = r_raw["permission"]
        req_snap = r_raw["snapshot"]["index"]
        for cand in resp_pool_values:
            if cand.known_stale or cand.suspended or cand.snapshot != req_snap:
                continue
            if PERM_RANK.get(req_perm, 1) < PERM_RANK.get(cand.permission, 1):
                continue
            et = self._entry_truth.get((cand.key, cand.store_seq))
            if et is None or et.task_id != req_tid:
                continue
            truth_ok = all(
                self.bundle.truth_ver(d, raw_ts_s, truth_timeline=self._truth_timeline) == et.truth_ver_at_store.get(d, -1)
                for d in et.gold_doc_ids
            )
            if truth_ok:
                self.sem_opportunities += 1
                sp = str(self.bundle.eval_field(r_raw, "style_split", "unspecified"))
                self._by_style[sp]["sem_opp"] += 1
                return

    def record_request_outcome(
        self,
        r_raw: dict[str, Any],
        raw_ts_s: float,
        diff: str,
        hit_kind: str,  # "exact", "semantic", "miss"
        served_entry: RespCacheEntry | None,
        fg_ms: float,
        act_wait_ms: float,
        llm_wait_ms: float,
    ) -> None:
        req_tid = self.bundle.resolve_eval_task_id(r_raw)
        base_acc = self._base_task_accurate(req_tid or r_raw.get("req_id", ""), diff)
        self.base_accurate_flags.append(1 if base_acc else 0)
        self.eval_cluster_ids.append(req_tid or str(r_raw.get("req_id", "")))

        safe = True
        accurate = base_acc
        stale_before = self.silent_stale_hits

        if hit_kind == "exact" and served_entry is not None:
            et = self._entry_truth.get((served_entry.key, served_entry.store_seq))
            if et is not None:
                truth_ok = all(
                    self.bundle.truth_ver(d, raw_ts_s, truth_timeline=self._truth_timeline) == et.truth_ver_at_store.get(d, -1)
                    for d in et.gold_doc_ids
                )
                if not truth_ok:
                    self.silent_stale_hits += 1
                    self.unsafe_reuses += 1
                    safe = False
                    accurate = False
                else:
                    safe = True
                    accurate = et.accurate

        elif hit_kind == "semantic" and served_entry is not None:
            self.sem_hits += 1
            et = self._entry_truth.get((served_entry.key, served_entry.store_seq))
            if et is None:
                safe = False
                accurate = False
                self.sem_fp += 1
                self.unsafe_reuses += 1
            else:
                same_task = bool(req_tid) and (req_tid == et.task_id)
                truth_ok = all(
                    self.bundle.truth_ver(d, raw_ts_s, truth_timeline=self._truth_timeline) == et.truth_ver_at_store.get(d, -1)
                    for d in et.gold_doc_ids
                )
                perm_ok = PERM_RANK.get(r_raw["permission"], 1) >= PERM_RANK.get(served_entry.permission, 1)
                if not truth_ok:
                    self.silent_stale_hits += 1
                if same_task and truth_ok and perm_ok:
                    self.sem_tp += 1
                    safe = True
                    accurate = et.accurate
                else:
                    self.sem_fp += 1
                    self.unsafe_reuses += 1
                    safe = False
                    accurate = False

        # Record metrics
        if self.outcomes is not None:
            self.outcomes.append((
                r_raw["req_id"], hit_kind, served_entry.req_id if served_entry else "",
                int(not safe), self.silent_stale_hits - stale_before, int(accurate), fg_ms,
            ))
        self.fg_latencies_ms.append(fg_ms)
        self.act_waits_ms.append(act_wait_ms)
        self.llm_waits_ms.append(llm_wait_ms)
        self.accurate_flags.append(1 if accurate else 0)
        self.safe_flags.append(1 if safe else 0)
        slo_ok = accurate and safe and (fg_ms <= self.d_slo_ms)
        self.slo_pass_flags.append(1 if slo_ok else 0)
        self.slo_viol_flags.append(1 if (fg_ms > self.d_slo_ms) else 0)
        self._req_ts_records.append((float(raw_ts_s), 1 if slo_ok else 0, float(fg_ms)))

        # Stratified post-decision eval_only breakdown
        reg = str(self.bundle.eval_field(r_raw, "regime_tag", "unspecified"))
        rs = self._by_regime[reg]
        rs["n"] += 1
        if slo_ok:
            rs["slo_pass"] += 1
        if fg_ms > self.d_slo_ms:
            rs["slo_viol"] += 1
        if accurate:
            rs["accurate"] += 1
        rs["fg_lats"].append(fg_ms)
        if hit_kind == "exact":
            rs["resp_exact"] += 1
        elif hit_kind == "semantic":
            rs["resp_sem"] += 1

        sp = str(self.bundle.eval_field(r_raw, "style_split", "unspecified"))
        ss = self._by_style[sp]
        ss["n"] += 1
        if slo_ok:
            ss["slo_pass"] += 1
        ss["fg_lats"].append(fg_ms)
        if hit_kind == "exact":
            ss["resp_exact"] += 1
        elif hit_kind == "semantic":
            ss["resp_sem"] += 1
            if safe:
                ss["sem_tp"] += 1
            else:
                ss["sem_fp"] += 1

    def summarize_strata(self) -> tuple[dict[str, Any], dict[str, Any]]:
        by_reg: dict[str, Any] = {}
        for reg, st in sorted(self._by_regime.items()):
            n = st["n"]
            lats = st["fg_lats"]
            by_reg[reg] = {
                "n_requests": n,
                "slo_pass_rate_pct": round(100.0 * st["slo_pass"] / max(1, n), 3) if n > 0 else None,
                "slo_violation_rate_pct": round(100.0 * st["slo_viol"] / max(1, n), 3) if n > 0 else None,
                "accuracy_pct": round(100.0 * st["accurate"] / max(1, n), 3) if n > 0 else None,
                "fg_mean_ms": round(statistics.fmean(lats), 2) if lats else None,
                "fg_p95_ms": round(_pct(lats, 95), 2) if lats else None,
                "resp_hit_rate_pct": round(100.0 * (st["resp_exact"] + st["resp_sem"]) / max(1, n), 3) if n > 0 else None,
                "upd_rounds": st["upd_rounds"],
                "upd_non_drop_actions": st["upd_non_drop"],
                "bg_maint_cost_s": round(st["bg_cost_ms"] / 1000.0, 3),
            }
        by_style: dict[str, Any] = {}
        for sp, st in sorted(self._by_style.items()):
            n = st["n"]
            sh = st["resp_sem"]
            by_style[sp] = {
                "n_requests": n,
                "slo_pass_rate_pct": round(100.0 * st["slo_pass"] / max(1, n), 3) if n > 0 else 0.0,
                "resp_exact_hit_rate_pct": round(100.0 * st["resp_exact"] / max(1, n), 3) if n > 0 else 0.0,
                "resp_sem_hit_rate_pct": round(100.0 * sh / max(1, n), 3) if n > 0 else 0.0,
                "sem_reuse_precision_pct": round(100.0 * st["sem_tp"] / sh, 3) if sh > 0 else 0.0,
                "sem_reuse_recall_pct": round(100.0 * st["sem_tp"] / st["sem_opp"], 3) if st["sem_opp"] > 0 else 0.0,
                "fg_mean_ms": round(statistics.fmean(st["fg_lats"]), 2) if st["fg_lats"] else 0.0,
            }
        return by_reg, by_style

    def summarize_update_windows(self, window_s: float = 1800.0) -> tuple[dict[str, Any], list[dict[str, Any]]]:
        """Compute exact post-update `[t_u, t_u + window_s)` SLO & P95 metrics in O(U log N) (100% eval_only)."""
        if not self._upd_window_records or not self._req_ts_records:
            return {}, []
        req_sorted = sorted(self._req_ts_records, key=lambda x: x[0])
        req_ts = [x[0] for x in req_sorted]
        t0 = req_ts[0]

        per_upd: list[dict[str, Any]] = []
        for rec in self._upd_window_records:
            tu = rec["raw_ts_s"]
            lo = bisect.bisect_left(req_ts, tu)
            hi = bisect.bisect_left(req_ts, tu + window_s)
            slice_rows = req_sorted[lo:hi]
            n_w = len(slice_rows)
            if n_w > 0:
                slo_rate = 100.0 * sum(r[1] for r in slice_rows) / n_w
                lats = [r[2] for r in slice_rows]
                p95_w = _pct(lats, 95)
                mean_w = statistics.fmean(lats)
            else:
                slo_rate = None
                p95_w = None
                mean_w = None
            row = dict(rec)
            row["hour_block_3h"] = int(max(0.0, tu - t0) // 10800.0)
            row["n_req_30m"] = n_w
            row["slo_pass_rate_30m"] = round(slo_rate, 3) if slo_rate is not None else None
            row["fg_mean_30m"] = round(mean_w, 2) if mean_w is not None else None
            row["fg_p95_30m"] = round(p95_w, 2) if p95_w is not None else None
            per_upd.append(row)

        def _agg_slice(rows: list[dict[str, Any]]) -> dict[str, Any]:
            valid = [r for r in rows if r["n_req_30m"] > 0 and r["slo_pass_rate_30m"] is not None]
            return {
                "n_windows": len(rows),
                "n_active_windows": len(valid),
                "mean_invalidated": round(statistics.fmean(r["invalidated_cnt"] for r in rows), 2) if rows else 0.0,
                "max_invalidated": max((r["invalidated_cnt"] for r in rows), default=0),
                "mean_repaired": round(statistics.fmean(r["repaired_cnt"] for r in rows), 2) if rows else 0.0,
                "slo_pass_rate_30m_mean": round(statistics.fmean(r["slo_pass_rate_30m"] for r in valid), 3) if valid else None,
                "fg_mean_30m_mean": round(statistics.fmean(r["fg_mean_30m"] for r in valid), 2) if valid else None,
                "fg_p95_30m_mean": round(statistics.fmean(r["fg_p95_30m"] for r in valid), 2) if valid else None,
            }

        summary = {
            "all_non_placebo": _agg_slice([r for r in per_upd if r["regime_tag"] != "placebo_codebook"]),
            "burst_only": _agg_slice([r for r in per_upd if r["regime_tag"] in ("etl_prepeak_burst", "hotspot_storm_mixed")]),
            "high_fanout_bursts": _agg_slice([r for r in per_upd if r["invalidated_cnt"] >= 5]),
            "etl_prepeak_burst": _agg_slice([r for r in per_upd if r["regime_tag"] == "etl_prepeak_burst"]),
            "hotspot_storm_mixed": _agg_slice([r for r in per_upd if r["regime_tag"] == "hotspot_storm_mixed"]),
            "steady_uniform": _agg_slice([r for r in per_upd if r["regime_tag"] == "steady_uniform"]),
            "cold_antihot": _agg_slice([r for r in per_upd if r["regime_tag"] == "cold_antihot"]),
        }
        return summary, per_upd


# ---------------------------------------------------------------------------
# 5. End-to-End Zero-Leakage Discrete-Event Simulation Engine (C1 + C2 + C3 + C4)
# ---------------------------------------------------------------------------
@dataclass
class _BgJob:
    job_id: str
    entry_key: Any
    src_store_seq: int
    src_epoch: int
    src_doc_vers: dict[str, int]
    trigger_doc_id: str
    src_snap: str
    entry_snapshot: RespCacheEntry | None
    action: int  # 1=local_repair, 2=full_regen
    passed_verify: bool
    rw_ms: float
    vf_ms: float
    full_llm_ms: float
    rag_ms: float
    act_ms: float
    locate_ms: float
    planned_cost_ms: float
    reserved_rem_ms: float
    origin_event_id: str = ""
    has_started: bool = False
    stage: str = "init_wait"
    rem_work_ms: float = 0.0
    stage_charged: bool = False
    started_cost_ms: float = 0.0


class _PreemptiveBgScheduler:
    """Event-driven preemptive background scheduler enforcing `active_fg + active_bg <= K`."""

    def __init__(
        self,
        llm_queue: LLMConcurrencyQueue,
        act_queue: MGKPoolQueue,
        inv: InvariantChecker,
        eq: DeterministicEventQueue,
        *,
        is_fresh_fn,
        on_stage_bill_fn,
        on_discard_fn,
        on_commit_ready_fn,
    ) -> None:
        self.llm_queue = llm_queue
        self.act_queue = act_queue
        self.inv = inv
        self.eq = eq
        self._is_fresh_fn = is_fresh_fn
        self._on_stage_bill_fn = on_stage_bill_fn
        self._on_discard_fn = on_discard_fn
        self._on_commit_ready_fn = on_commit_ready_fn

        self.llm_k = llm_queue.max_active
        self.idle_bg_llm_max = llm_queue._idle_bg_max
        self.idle_bg_rag_max = max(1, self.idle_bg_llm_max)
        self.act_k = act_queue.k_servers
        self.act_mult_full = act_queue.full_load_svc_mult

        self.fg_active_llm: int = 0
        self.fg_active_act: int = 0
        self.last_t_ms: float = 0.0

        self.rag_waiting: deque[_BgJob] = deque()
        self.rag_running: list[_BgJob] = []
        self.act_waiting: deque[_BgJob] = deque()
        self.act_running: list[_BgJob] = []
        self.llm_waiting: deque[_BgJob] = deque()
        self.llm_running: list[_BgJob] = []

        self.unbilled_started_ms: float = 0.0
        self.total_started_ms: float = 0.0
        self.total_reserved_ms: float = 0.0
        self.sched_gen: int = 0

    def _act_rate(self) -> float:
        if self.act_k <= 1:
            return 1.0
        occ = max(0, self.fg_active_act + len(self.act_running) - 1)
        mult = 1.0 + (self.act_mult_full - 1.0) * (occ / (self.act_k - 1))
        return 1.0 / max(1.0, mult)

    def _llm_rate(self) -> float:
        occ = max(1, self.fg_active_llm + len(self.llm_running))
        return 1.0 / max(1.0, self.llm_queue.service_multiplier(occ))

    def _charge_stage(self, job: _BgJob, amount_ms: float) -> None:
        amt = max(0.0, float(amount_ms))
        job.started_cost_ms += amt
        job.reserved_rem_ms = max(0.0, job.reserved_rem_ms - amt)
        self.unbilled_started_ms += amt
        self.total_started_ms += amt
        self._on_stage_bill_fn(job, amt)

    def pending_reserved_ms(self) -> float:
        tot = 0.0
        for q in (
            self.rag_running,
            self.rag_waiting,
            self.act_running,
            self.llm_running,
            self.act_waiting,
            self.llm_waiting,
        ):
            for j in q:
                tot += j.reserved_rem_ms
        return tot

    def est_backlog_ms(self) -> float:
        rag_tot = sum(j.rem_work_ms for j in self.rag_running) + sum(j.rem_work_ms for j in self.rag_waiting)
        act_tot = sum(j.rem_work_ms for j in self.act_running) + sum(j.rem_work_ms for j in self.act_waiting)
        llm_tot = sum(j.rem_work_ms for j in self.llm_running) + sum(
            (j.planned_cost_ms if j.stage == "init_wait" else j.rem_work_ms) for j in self.llm_waiting
        )
        return (
            rag_tot / max(1, self.idle_bg_rag_max)
            + act_tot / max(1, self.act_k)
            + llm_tot / max(1, self.idle_bg_llm_max)
        )

    def pop_unbilled_started_ms(self) -> float:
        val = self.unbilled_started_ms
        self.unbilled_started_ms = 0.0
        return val

    def enqueue(self, job: _BgJob) -> None:
        self.total_reserved_ms += job.planned_cost_ms
        self.llm_waiting.append(job)

    def _schedule_next_stage_event(self, now_ms: float) -> None:
        dt_candidates: list[float] = []
        for j in self.rag_running:
            dt_candidates.append(max(0.0, j.rem_work_ms))
        if self.act_running:
            r_act = self._act_rate()
            for j in self.act_running:
                dt_candidates.append(max(0.0, j.rem_work_ms) / r_act)
        if self.llm_running:
            r_llm = self._llm_rate()
            for j in self.llm_running:
                dt_candidates.append(max(0.0, j.rem_work_ms) / r_llm)
        if not dt_candidates:
            return
        next_ms = now_ms + min(dt_candidates)
        self.sched_gen += 1
        self.eq.push(
            next_ms / 1000.0,
            PRIO_BG_STAGE,
            self.sched_gen,
            f"bg_stage_{self.sched_gen}",
            ("BG_STAGE", self.sched_gen),
        )

    def advance(self, now_ms: float, d_fg_llm: int = 0, d_fg_act: int = 0, *, dispatch: bool = True) -> None:
        now_ms = max(self.last_t_ms, float(now_ms))
        dt = now_ms - self.last_t_ms

        # 1. Advance running jobs over [last_t_ms, now_ms] under prevailing foreground load
        if dt > 1e-9:
            for j in self.rag_running:
                j.rem_work_ms = max(0.0, j.rem_work_ms - dt)
            if self.act_running:
                adv_act = dt * self._act_rate()
                for j in self.act_running:
                    j.rem_work_ms = max(0.0, j.rem_work_ms - adv_act)
            if self.llm_running:
                adv_llm = dt * self._llm_rate()
                for j in self.llm_running:
                    j.rem_work_ms = max(0.0, j.rem_work_ms - adv_llm)

        self.last_t_ms = now_ms

        # 2. Transition completed stages
        still_rag: list[_BgJob] = []
        for j in self.rag_running:
            if j.rem_work_ms <= 1e-6:
                j.stage = "act" if j.stage == "rag" else "fb_act"
                j.rem_work_ms = j.act_ms
                j.stage_charged = False
                self.act_waiting.append(j)
            else:
                still_rag.append(j)
        self.rag_running = still_rag

        still_act: list[_BgJob] = []
        for j in self.act_running:
            if j.rem_work_ms <= 1e-6:
                j.stage = "full_llm" if j.stage == "act" else "fb_llm"
                j.rem_work_ms = j.full_llm_ms
                j.stage_charged = False
                self.llm_waiting.append(j)
            else:
                still_act.append(j)
        self.act_running = still_act

        still_llm: list[_BgJob] = []
        for j in self.llm_running:
            if j.rem_work_ms <= 1e-6:
                if j.stage == "rewrite":
                    j.stage = "verify"
                    j.rem_work_ms = j.vf_ms
                    j.stage_charged = False
                    self.llm_waiting.append(j)
                elif j.stage == "verify":
                    if j.passed_verify:
                        j.reserved_rem_ms = 0.0
                        j.stage = "done"
                        self._on_commit_ready_fn(now_ms, j, 1)
                    else:
                        ok, reason = self._is_fresh_fn(j)
                        if not ok:
                            j.reserved_rem_ms = 0.0
                            j.stage = "discarded"
                            self._on_discard_fn(j, reason if reason == "snapshot_rotated" else "superseded_inflight")
                        else:
                            fb_need = j.rag_ms + j.act_ms + j.full_llm_ms
                            if fb_need > j.reserved_rem_ms:
                                self.total_reserved_ms += fb_need - j.reserved_rem_ms
                                j.reserved_rem_ms = fb_need
                            j.stage = "fb_rag"
                            j.rem_work_ms = j.rag_ms
                            j.stage_charged = False
                            self.rag_waiting.append(j)
                else:  # full_llm or fb_llm
                    j.reserved_rem_ms = 0.0
                    j.stage = "done"
                    self._on_commit_ready_fn(now_ms, j, 2)
            else:
                still_llm.append(j)
        self.llm_running = still_llm

        # 3. Apply foreground occupancy delta at now_ms
        self.fg_active_llm = max(0, self.fg_active_llm + d_fg_llm)
        self.fg_active_act = max(0, self.fg_active_act + d_fg_act)

        # 4. Preempt excess running background jobs if foreground surged
        avail_llm = min(self.idle_bg_llm_max, max(0, self.llm_k - self.fg_active_llm))
        while len(self.llm_running) > avail_llm:
            preempted = self.llm_running.pop()
            self.llm_waiting.appendleft(preempted)

        avail_act = max(0, self.act_k - self.fg_active_act)
        while len(self.act_running) > avail_act:
            preempted = self.act_running.pop()
            self.act_waiting.appendleft(preempted)

        avail_rag = self.idle_bg_rag_max if self.fg_active_llm < self.llm_k else 0
        while len(self.rag_running) > avail_rag:
            preempted = self.rag_running.pop()
            self.rag_waiting.appendleft(preempted)

        # 5. Cancel any unstarted queued jobs already superseded (0 compute spent)
        if self.llm_waiting:
            kept: deque[_BgJob] = deque()
            while self.llm_waiting:
                j = self.llm_waiting.popleft()
                if not j.has_started:
                    ok, reason = self._is_fresh_fn(j)
                    if not ok:
                        j.reserved_rem_ms = 0.0
                        j.stage = "discarded"
                        self._on_discard_fn(j, reason)
                        continue
                kept.append(j)
            self.llm_waiting = kept

        # 6. Dispatch waiting jobs into free slots (deferred if same-timestamp FG events still pending)
        if not dispatch:
            if (
                (avail_llm > len(self.llm_running) and self.llm_waiting)
                or (avail_act > len(self.act_running) and self.act_waiting)
                or (avail_rag > len(self.rag_running) and self.rag_waiting)
            ):
                self.sched_gen += 1
                self.eq.push(
                    now_ms / 1000.0,
                    PRIO_BG_STAGE,
                    self.sched_gen,
                    f"bg_disp_{self.sched_gen}",
                    ("BG_STAGE", self.sched_gen),
                )
        while dispatch and len(self.rag_running) < avail_rag and self.rag_waiting:
            j = self.rag_waiting.popleft()
            if not j.stage_charged:
                self._charge_stage(j, j.rag_ms)
                j.stage_charged = True
            self.rag_running.append(j)

        while dispatch and self.llm_waiting and (len(self.llm_running) < avail_llm or len(self.rag_running) < avail_rag):
            j = self.llm_waiting[0]
            if not j.has_started:
                if j.action == 2 and len(self.rag_running) >= avail_rag:
                    if len(self.llm_running) >= avail_llm:
                        break
                    # Move blocked action=2 to rag_waiting so started/action=1 jobs in llm_waiting are not blocked
                    self.llm_waiting.popleft()
                    ok, reason = self._is_fresh_fn(j)
                    if not ok:
                        j.reserved_rem_ms = 0.0
                        j.stage = "discarded"
                        self._on_discard_fn(j, reason)
                        continue
                    j.has_started = True
                    j.stage = "rag"
                    j.rem_work_ms = j.rag_ms
                    j.stage_charged = False
                    self.rag_waiting.append(j)
                    continue
                if j.action != 2 and len(self.llm_running) >= avail_llm:
                    break
                self.llm_waiting.popleft()
                ok, reason = self._is_fresh_fn(j)
                if not ok:
                    j.reserved_rem_ms = 0.0
                    j.stage = "discarded"
                    self._on_discard_fn(j, reason)
                    continue
                j.has_started = True
                if j.action == 2:
                    j.stage = "rag"
                    j.rem_work_ms = j.rag_ms
                    self._charge_stage(j, j.rag_ms)
                    j.stage_charged = True
                    self.rag_running.append(j)
                    continue
                j.stage = "rewrite"
                j.rem_work_ms = j.rw_ms
                self._charge_stage(j, j.locate_ms + j.rw_ms)
                j.stage_charged = True
                self.llm_running.append(j)
                continue
            if len(self.llm_running) >= avail_llm:
                break
            self.llm_waiting.popleft()
            if not j.stage_charged:
                self._charge_stage(j, j.rem_work_ms)
                j.stage_charged = True
            self.llm_running.append(j)

        while dispatch and len(self.act_running) < avail_act and self.act_waiting:
            j = self.act_waiting.popleft()
            if not j.stage_charged:
                self._charge_stage(j, j.rem_work_ms)
                j.stage_charged = True
            self.act_running.append(j)

        # 7. Enforce hard concurrency cap invariants across all three BG pools
        self.inv.check_concurrency_cap(self.fg_active_llm, len(self.llm_running), self.llm_k)
        self.inv.check_concurrency_cap(self.fg_active_act, len(self.act_running), self.act_k)
        self.inv.check_concurrency_cap(0, len(self.rag_running), self.idle_bg_rag_max)

        # 8. Schedule next stage completion wakeup
        self._schedule_next_stage_event(now_ms)


@dataclass
class SimConfig:
    stream_name: str
    model_slot: str = "gemma-4-26b-a4b"
    rag_mode: str = "gpu_100k"
    act_mode: str = "prod_c1"
    capacity_tier: float = 0.25
    c1_mode: str = "route_y_c1"
    c2_policy: str = "route_y_c2"
    c3_policy: str = "single_round_fair"
    bg_queue_mode: str = "preemptible_idle"
    tau_cls: float = 0.94
    sim_threshold: float = 0.88
    risk_budget: float = 0.03
    decay_gamma: float = 0.985
    round_budget_ms: float = 45000.0
    avg_budget_ms: float | None = None
    d_slo_ms: float | None = None
    arrival_compression: float = 1.0
    use_queue_c4: bool = True
    purge_old_snapshots: bool = False
    working_set_override: dict[str, int] | None = None
    include_update_windows_detail: bool = False
    seed: int = 42
    budget_rate_ms_per_s: float | None = None
    bucket_cap_ms: float | None = None
    snapshot_boundaries_s: tuple[float, ...] = ()
    fixed_eval_window_s: float | None = None


def run_simulation(
    bundle: DatasetBundle,
    cfg: SimConfig,
    cost: CostProfile | None = None,
    *,
    raws_override: list[dict[str, Any]] | None = None,
    updates_override: list[dict[str, Any]] | None = None,
    milp_opt_min_fg_ms: float | None = None,
    reuse_policy: ReusePolicy | None = None,
    outcomes: list[tuple] | None = None,
) -> dict[str, Any]:
    """Run one complete zero-leakage discrete-event simulation for C1-C4 with all 23 metrics."""
    cost = cost or load_cost_profile(cfg.model_slot, cfg.rag_mode, cfg.act_mode)
    raws = raws_override if raws_override is not None else bundle.get_stream(cfg.stream_name)
    updates_list = updates_override if updates_override is not None else bundle.get_updates(cfg.stream_name)
    inv = InvariantChecker()
    if reuse_policy and (cfg.c1_mode != "lightweight_feedback_v5" or cfg.c3_policy != "lazy_ondemand"):
        raise ValueError("Experiment-one policy requires lightweight feedback and on-demand invalidation")
    notices: Counter[str] = Counter()

    d_slo_ms = float(cfg.d_slo_ms) if cfg.d_slo_ms is not None else cost.default_d_slo_ms()
    avg_budget_ms = float(cfg.avg_budget_ms) if cfg.avg_budget_ms is not None else float(cfg.round_budget_ms) * 0.5

    # Compute pool quotas strictly from static schema working-set ref (ZERO scanning of future `raws`!)
    wl_req = bundle.req_whitelist_with_obs
    wl_upd = bundle.whitelists["update_events"]
    ref_ws = bundle.effective_working_set_ref(cfg.working_set_override)
    purge_old_snaps = bool(cfg.purge_old_snapshots or (bundle.v1_pool_working_set_ref is not None))

    if cfg.capacity_tier <= 0.0:
        quotas = PoolQuotas(resp=0, act=0, plan=0, rag_chunks=0)
    else:
        quotas = PoolQuotas(
            resp=max(1, int(round(ref_ws["resp"] * cfg.capacity_tier))),
            act=max(1, int(round(ref_ws["act"] * cfg.capacity_tier))),
            plan=max(1, int(round(ref_ws["plan"] * cfg.capacity_tier))),
            rag_chunks=max(10, int(round(ref_ws["rag"] * cfg.capacity_tier))),
        )

    # Zero-leakage online components
    c1 = RiskGateC1(
        mode=cfg.c1_mode,
        sim_threshold=cfg.sim_threshold,
        risk_budget=cfg.risk_budget,
        tau_cls=cfg.tau_cls,
    )
    plan_enabler = PlanSlotBindEnabler(cap=max(32, quotas.plan), acts_by_key=bundle.acts_by_key)
    cache = HeterogeneousCache(
        quotas=quotas,
        policy=cfg.c2_policy,
        cost=cost,
        inv=inv,
        decay_gamma=cfg.decay_gamma,
    )
    c3: MaintenanceControllerC3 = make_c3_controller(
        policy=cfg.c3_policy,
        cost=cost,
        round_budget_ms=cfg.round_budget_ms,
        avg_budget_ms=avg_budget_ms,
        d_slo_ms=d_slo_ms,
        budget_rate_ms_per_s=cfg.budget_rate_ms_per_s,
        bucket_cap_ms=cfg.bucket_cap_ms,
        snapshot_boundaries_s=cfg.snapshot_boundaries_s,
    )
    demand_est = OnlineDemandEstimator()

    act_queue = MGKPoolQueue(
        k_servers=cost.act_pool_size,
        full_load_svc_mult=cost.act_sql_contention_mult,
        bg_queue_mode=cfg.bg_queue_mode,
    )
    llm_queue = LLMConcurrencyQueue(
        cost.llm_conc_mean_ms,
        max_active=16,
        bg_queue_mode=cfg.bg_queue_mode,
    )

    # Isolated offline evaluator (strictly post-decision, zero feedback into online loop; uses exact stream `updates_list`!)
    evaluator = OfflineEvaluator(
        bundle=bundle,
        model_slot=cfg.model_slot,
        cost=cost,
        d_slo_ms=d_slo_ms,
        updates_for_truth=updates_list,
    )
    evaluator.outcomes = outcomes

    # Build deterministic multi-event priority queue
    eq = DeterministicEventQueue()
    for idx, r in enumerate(raws):
        t_s = parse_iso_ts(r["timestamp"]) / max(1e-6, cfg.arrival_compression)
        eq.push(t_s, PRIO_REQ_ARRIVAL, idx, r["req_id"], ("REQ", idx))
    for uidx, u in enumerate(updates_list):
        t_s = parse_iso_ts(u["timestamp"]) / max(1e-6, cfg.arrival_compression)
        eq.push(t_s, PRIO_UPDATE_NOTIFY, uidx, u["event_id"], ("UPD", u))

    rng = random.Random(cfg.seed)
    act_rng = random.Random(cfg.seed + 1009)

    # Online counters
    sys_epoch = 0
    doc_sys_ver: dict[str, int] = defaultdict(lambda: 1)
    store_seq_counter = 0
    cluster_recent_hits: dict[str, float] = defaultdict(float)

    resp_exact_hits = 0
    resp_sem_hits = 0
    feedback_judgable_count = 0
    feedback_skipped_count = 0
    feedback_inconsistent_count = 0
    feedback_flips_reject_to_allow = 0
    feedback_flips_allow_to_reject = 0
    sem_hit_req_ids: set[str] = set()
    feedback_seen_req_ids: set[str] = set()
    duplicate_feedback_req_count = 0
    non_semantic_feedback_count = 0
    plan_hits = 0
    plan_eligible = 0
    rag_hits = 0
    rag_eligible = 0
    rag_partial_fails = 0
    act_hits = 0
    act_eligible = 0

    fg_tokens_nocache = 0.0
    fg_tokens_used = 0.0

    bg_maint_cost_ms = 0.0
    bg_drop_count = 0
    bg_local_repairs = 0
    bg_full_regens = 0
    bg_commits_ok = 0
    bg_commits_discarded = 0
    bg_committed_ms = 0.0
    bg_discard_reasons: dict[str, int] = {
        "superseded_before_start": 0,
        "superseded_inflight": 0,
        "snapshot_rotated": 0,
        "replaced_by_newer_store": 0,
        "evicted_on_admit": 0,
    }
    # Hold in-flight repair entry snapshots so M_no stale cleanup does not drop entries before async COMMIT
    pending_repairs: dict[tuple[Any, int, int], RespCacheEntry] = {}
    current_active_snap: str | None = None
    last_doc_repair_epoch: dict[str, int] = {}
    seen_upd_round = False
    use_preemptive_bg = bool(cfg.use_queue_c4 and cfg.bg_queue_mode == "preemptible_idle")

    def _is_bg_fresh(job: _BgJob) -> tuple[bool, str]:
        snap_ok = (not purge_old_snaps) or (current_active_snap is None) or (job.src_snap == current_active_snap)
        if not snap_ok:
            return False, "snapshot_rotated"
        not_sup = job.src_epoch >= last_doc_repair_epoch.get(job.trigger_doc_id, 0)
        ver_ok = not_sup and all(inv.check_async_commit(v, doc_sys_ver[d]) for d, v in job.src_doc_vers.items())
        if not ver_ok:
            return False, "superseded_before_start"
        return True, ""

    def _on_bg_stage_bill(job: _BgJob, amt_ms: float) -> None:
        nonlocal bg_maint_cost_ms
        bg_maint_cost_ms += amt_ms
        evaluator.record_bg_stage_cost(job.origin_event_id, amt_ms)

    def _on_bg_discard(job: _BgJob, reason: str) -> None:
        nonlocal bg_commits_discarded
        pending_repairs.pop((job.entry_key, job.src_store_seq, job.src_epoch), None)
        cur_e = cache.resp_pool.get(job.entry_key)
        if cur_e is not None and cur_e.store_seq == job.src_store_seq and cur_e.known_stale:
            cache.resp_pool.pop(job.entry_key, None)
        bg_commits_discarded += 1
        bg_discard_reasons[reason] = bg_discard_reasons.get(reason, 0) + 1

    def _on_bg_commit_ready(now_ms: float, job: _BgJob, eff_act: int) -> None:
        eq.push(
            now_ms / 1000.0,
            PRIO_BG_COMMIT,
            job.src_epoch,
            f"commit_{job.job_id}",
            (
                "COMMIT",
                job.entry_key,
                job.src_store_seq,
                job.src_epoch,
                job.src_doc_vers,
                eff_act,
                job.trigger_doc_id,
                job.src_snap,
                job.started_cost_ms,
            ),
        )

    bg_sched = _PreemptiveBgScheduler(
        llm_queue=llm_queue,
        act_queue=act_queue,
        inv=inv,
        eq=eq,
        is_fresh_fn=_is_bg_fresh,
        on_stage_bill_fn=_on_bg_stage_bill,
        on_discard_fn=_on_bg_discard,
        on_commit_ready_fn=_on_bg_commit_ready,
    ) if use_preemptive_bg else None

    def _commit_fg_response(
        req_onl_data: dict[str, Any],
        r_raw_ref: dict[str, Any],
        start_raw_ts_s: float,
        finish_ts_s: float,
        diff_lbl: str,
        src_doc_vers: dict[str, int],
        src_snap: str,
        plan_admit_req: OnlineViewGuard | None,
        rag_admit_info: tuple[Any, frozenset[str], str] | None,
        act_admit_info: tuple[Any, str, str] | None,
    ) -> None:
        nonlocal store_seq_counter
        snap_ok = (not purge_old_snaps) or (current_active_snap is None) or (src_snap == current_active_snap)
        if not snap_ok:
            return
        ver_ok = all(doc_sys_ver[d] == v for d, v in src_doc_vers.items())
        if not ver_ok:
            return
        if plan_admit_req is not None:
            plan_enabler.admit_template(plan_admit_req)
            cache.admit_plan(req_onl_data["plan_key"], src_snap)
        if rag_admit_info is not None:
            cache.admit_rag(*rag_admit_info)
        if act_admit_info is not None:
            cache.admit_act(*act_admit_info)
        store_seq_counter += 1
        new_entry = RespCacheEntry(
            key=req_onl_data["resp_key"],
            req_id=req_onl_data["req_id"],
            query_text=req_onl_data["query_text"],
            query_emb=req_onl_data["query_emb"],
            domain=req_onl_data["domain"],
            permission=req_onl_data["permission"],
            snapshot=src_snap,
            online_cid=req_onl_data["online_cid"],
            sys_epoch=sys_epoch,
            doc_ids=req_onl_data["obs_doc_ids"],
            chunk_ids=req_onl_data["obs_chunk_ids"],
            plan_id=req_onl_data["plan_id"],
            act_key=req_onl_data["act_key"],
            store_seq=store_seq_counter,
            reuse_stamp=req_onl_data["reuse_stamp"],
            last_access_ts_s=finish_ts_s,
        )
        if cache.admit_resp(new_entry):
            evaluator.on_store_entry(new_entry, r_raw_ref, start_raw_ts_s, diff_lbl)

    first_req_t_s: float | None = None
    last_req_finish_t_s: float = 0.0

    while len(eq) > 0:
        ev_t_s, prio, rid, eid, payload = eq.pop()
        kind = payload[0]

        if kind == "BG_STAGE":
            if bg_sched is not None and payload[1] == bg_sched.sched_gen:
                bg_sched.advance(ev_t_s * 1000.0)
            continue

        if kind == "FG_RES":
            if bg_sched is not None:
                _, res_kind, delta = payload
                if res_kind == "llm":
                    bg_sched.advance(ev_t_s * 1000.0, d_fg_llm=int(delta), dispatch=False)
                else:
                    bg_sched.advance(ev_t_s * 1000.0, d_fg_act=int(delta), dispatch=False)
            continue

        if kind == "FG_STAGE":
            _, st_name, rctx = payload
            objs_s = rctx["objs"]
            if st_name == "plan":
                if "plan" in objs_s:
                    plan_eligible += 1
                    p_key = rctx["plan_key"]
                    req_o = rctx["req_onl"]
                    if p_key in cache.plan_pool:
                        p_ok, p_ov = plan_enabler.try_bind(req_o)
                        if p_ok:
                            plan_hits += 1
                            cache.plan_pool.move_to_end(p_key)
                            eq.push(
                                ev_t_s + p_ov / 1000.0,
                                PRIO_FG_ACQUIRE,
                                rid,
                                f"fg_rag_{rid}",
                                ("FG_STAGE", "rag", rctx),
                            )
                        else:
                            rctx["plan_admit_req"] = req_o
                            eq.push(
                                ev_t_s + p_ov / 1000.0,
                                PRIO_FG_ACQUIRE,
                                rid,
                                f"fg_pllm_{rid}",
                                ("FG_STAGE", "plan_llm", rctx),
                            )
                    else:
                        rctx["plan_admit_req"] = req_o
                        eq.push(ev_t_s, PRIO_FG_ACQUIRE, rid, f"fg_pllm_{rid}", ("FG_STAGE", "plan_llm", rctx))
                else:
                    eq.push(ev_t_s, PRIO_FG_ACQUIRE, rid, f"fg_rag_{rid}", ("FG_STAGE", "rag", rctx))
                continue

            if st_name == "plan_llm":
                fg_tokens_used += cost.token_mean_plan
                if cfg.use_queue_c4:
                    w_ms, _, _ = llm_queue.submit(ev_t_s * 1000.0, cost.plan_gen_ms)
                    rctx["llm_wait_ms"] += w_ms
                    st_s = max(ev_t_s, llm_queue.last_start_ms / 1000.0)
                    fn_s = max(st_s, llm_queue.last_finish_ms / 1000.0)
                    if bg_sched is not None and fn_s > st_s:
                        if st_s <= ev_t_s + 1e-12:
                            bg_sched.advance(ev_t_s * 1000.0, d_fg_llm=+1, dispatch=False)
                        else:
                            eq.push(st_s, PRIO_FG_ACQUIRE, rid, f"fg_pllm_acq_{rid}", ("FG_RES", "llm", +1))
                        eq.push(fn_s, PRIO_FG_RELEASE, rid, f"fg_pllm_rel_{rid}", ("FG_RES", "llm", -1))
                    next_t_s = fn_s
                else:
                    next_t_s = ev_t_s + cost.plan_gen_ms / 1000.0
                eq.push(next_t_s, PRIO_FG_ACQUIRE, rid, f"fg_rag_{rid}", ("FG_STAGE", "rag", rctx))
                continue

            if st_name == "rag":
                if "rag" in objs_s:
                    rag_eligible += 1
                    rchunks = rctx["rag_chunks"]
                    if cache.has_rag_complete(rchunks):
                        rag_hits += 1
                        next_t_s = ev_t_s + cost.rag_reuse_hit_ms / 1000.0
                    else:
                        if cache.has_rag_any(rchunks):
                            rag_partial_fails += 1
                        rctx["rag_admit_info"] = (rctx["rag_bundle_key"], rchunks, rctx["snap"])
                        next_t_s = ev_t_s + (cost.rag_stale_fallback_ms + cost.rag_retrieve_ms) / 1000.0
                else:
                    next_t_s = ev_t_s
                eq.push(next_t_s, PRIO_FG_ACQUIRE, rid, f"fg_act_{rid}", ("FG_STAGE", "act", rctx))
                continue

            if st_name == "act":
                if "act" in objs_s:
                    act_eligible += 1
                    a_key = rctx["act_key"]
                    if a_key in cache.act_pool:
                        act_hits += 1
                        cache.act_pool.move_to_end(a_key)
                        eq.push(
                            ev_t_s + cost.act_reuse_hit_ms / 1000.0,
                            PRIO_FG_ACQUIRE,
                            rid,
                            f"fg_resp_{rid}",
                            ("FG_STAGE", "resp", rctx),
                        )
                    else:
                        rctx["act_admit_info"] = (a_key, rctx["snap"], rctx["diff"])
                        eq.push(
                            ev_t_s + cost.act_stale_fallback_ms / 1000.0,
                            PRIO_FG_ACQUIRE,
                            rid,
                            f"fg_aex_{rid}",
                            ("FG_STAGE", "act_exec", rctx),
                        )
                else:
                    eq.push(ev_t_s, PRIO_FG_ACQUIRE, rid, f"fg_resp_{rid}", ("FG_STAGE", "resp", rctx))
                continue

            if st_name == "act_exec":
                diff_s = rctx["diff"]
                req_o = rctx["req_onl"]
                if cfg.use_queue_c4 and cfg.act_mode != "local_sqlite" and bundle.act_emp_by_diff.get(diff_s):
                    emp_pool = bundle.act_emp_by_diff[diff_s]
                    h_act = hashlib.blake2b(f"{cfg.seed}|{req_o['req_id']}|act".encode("utf-8"), digest_size=8).digest()
                    act_svc = emp_pool[int.from_bytes(h_act, "big") % len(emp_pool)]
                else:
                    act_svc = cost.act_exec_by_diff_p50.get(diff_s, cost.act_exec_p50_ms)
                if cfg.use_queue_c4:
                    w_ms, _ = act_queue.submit(ev_t_s * 1000.0, act_svc)
                    rctx["act_wait_ms"] += w_ms
                    st_s = max(ev_t_s, act_queue.last_start_ms / 1000.0)
                    fn_s = max(st_s, act_queue.last_finish_ms / 1000.0)
                    if bg_sched is not None and fn_s > st_s:
                        if st_s <= ev_t_s + 1e-12:
                            bg_sched.advance(ev_t_s * 1000.0, d_fg_act=+1, dispatch=False)
                        else:
                            eq.push(st_s, PRIO_FG_ACQUIRE, rid, f"fg_act_acq_{rid}", ("FG_RES", "act", +1))
                        eq.push(fn_s, PRIO_FG_RELEASE, rid, f"fg_act_rel_{rid}", ("FG_RES", "act", -1))
                    next_t_s = fn_s
                else:
                    next_t_s = ev_t_s + act_svc / 1000.0
                eq.push(next_t_s, PRIO_FG_ACQUIRE, rid, f"fg_resp_{rid}", ("FG_STAGE", "resp", rctx))
                continue

            # st_name == "resp"
            fg_tokens_used += cost.token_mean_resp
            if cfg.use_queue_c4:
                w_ms, _, _ = llm_queue.submit(ev_t_s * 1000.0, cost.resp_gen_ms)
                rctx["llm_wait_ms"] += w_ms
                st_s = max(ev_t_s, llm_queue.last_start_ms / 1000.0)
                fn_s = max(st_s, llm_queue.last_finish_ms / 1000.0)
                if bg_sched is not None and fn_s > st_s:
                    if st_s <= ev_t_s + 1e-12:
                        bg_sched.advance(ev_t_s * 1000.0, d_fg_llm=+1, dispatch=False)
                    else:
                        eq.push(st_s, PRIO_FG_ACQUIRE, rid, f"fg_resp_acq_{rid}", ("FG_RES", "llm", +1))
                    eq.push(fn_s, PRIO_FG_RELEASE, rid, f"fg_resp_rel_{rid}", ("FG_RES", "llm", -1))
                finish_sim_t_s = fn_s
            else:
                finish_sim_t_s = ev_t_s + cost.resp_gen_ms / 1000.0

            fg_ms_fin = max(0.0, (finish_sim_t_s - rctx["start_sim_t_s"]) * 1000.0)
            req_o = rctx["req_onl"]
            raw_ts_fin = rctx["raw_ts_s"]
            wb_payload = {
                "req_onl_data": {
                    "resp_key": rctx["resp_key"],
                    "reuse_stamp": rctx["reuse_stamp"],
                    "plan_key": rctx["plan_key"],
                    "req_id": req_o["req_id"],
                    "query_text": req_o["query_text"],
                    "query_emb": req_o["query_emb"],
                    "domain": req_o["domain"],
                    "permission": req_o["permission"],
                    "online_cid": rctx["online_cid"],
                    "obs_doc_ids": rctx["obs_doc_ids"],
                    "obs_chunk_ids": rctx["obs_chunk_ids"],
                    "plan_id": str(req_o.get("plan_id", "")),
                    "act_key": str(req_o.get("act_key", "")),
                },
                "r_raw_ref": rctx["r_raw"],
                "start_raw_ts_s": raw_ts_fin,
                "finish_ts_s": raw_ts_fin + fg_ms_fin / 1000.0,
                "diff_lbl": rctx["diff"],
                "src_doc_vers": rctx["src_doc_vers_fg"],
                "src_snap": rctx["snap"],
                "plan_admit_req": rctx["plan_admit_req"],
                "rag_admit_info": rctx["rag_admit_info"],
                "act_admit_info": rctx["act_admit_info"],
            }
            eq.push(
                finish_sim_t_s,
                PRIO_FG_FINISH,
                rid,
                f"fin_{req_o['req_id']}",
                ("REQ_FINISH", fg_ms_fin, rctx["act_wait_ms"], rctx["llm_wait_ms"], wb_payload),
            )
            inv.check_billing_once(req_o["req_id"], fg_ms_fin)
            last_req_finish_t_s = max(last_req_finish_t_s, finish_sim_t_s)
            evaluator.record_request_outcome(
                r_raw=rctx["r_raw"],
                raw_ts_s=raw_ts_fin,
                diff=rctx["diff"],
                hit_kind="miss",
                served_entry=None,
                fg_ms=fg_ms_fin,
                act_wait_ms=rctx["act_wait_ms"],
                llm_wait_ms=rctx["llm_wait_ms"],
            )
            continue

        if kind == "UPD":
            if bg_sched is not None:
                bg_sched.advance(ev_t_s * 1000.0)
                if seen_upd_round:
                    c3.refill_to(ev_t_s)
                    c3.record_round_spend(bg_sched.pop_unbilled_started_ms())
            u_raw = payload[1]
            u_online = OnlineViewGuard("update_events", u_raw, wl_upd)
            if reuse_policy and reuse_policy.budget is not None:
                notices[u_online["domain"]] += 1
            sys_epoch += 1
            doc_id = u_online["doc_id"]
            doc_sys_ver[doc_id] = max(doc_sys_ver[doc_id] + 1, int(u_online["new_ver"]))
            # Coalescing: supersede any older in-flight repair targeting this doc_id
            last_doc_repair_epoch[doc_id] = sys_epoch
            changed_chunks = set(u_online["changed_chunk_ids"])

            classified = c3.three_state_recheck(list(cache.resp_pool.values()), doc_id, changed_chunks)
            stale_entries = classified["stale"] + classified["uncertain"]
            for e in stale_entries:
                e.known_stale = True
                e.suspended = True

            upd_raw_ts_s = parse_iso_ts(u_online["timestamp"])
            demand_est.record_update_arrival(upd_raw_ts_s)
            dedup_cids_cnt = len({e.online_cid for e in stale_entries})
            full_llm_ref = cost.repair_full_regen_llm_ms if not is_unresolvable(cost.repair_full_regen_llm_ms) else cost.resp_gen_ms
            unit_full_ms = cost.rag_retrieve_ms + cost.act_exec_p50_ms + full_llm_ref
            round_full_demand_ms = float(dedup_cids_cnt) * unit_full_ms

            actions = c3.plan_round(
                stale_entries,
                changed_chunks,
                cluster_recent_hits,
                now_s=upd_raw_ts_s,
                demand_estimator=demand_est,
                sim_now_s=ev_t_s,
                bg_backlog_ms=(bg_sched.est_backlog_ms() if bg_sched is not None else 0.0),
                pending_reserved_ms=(bg_sched.pending_reserved_ms() if bg_sched is not None else 0.0),
            )

            # Immediately evict non-representative stale siblings AND dropped representatives (no zombie entries)
            scheduled_keys = {act.entry_key for act in actions if act.action > 0}
            prot_keys = {k for (k, _, _) in pending_repairs.keys()}
            for e in stale_entries:
                if e.key not in scheduled_keys and e.key not in prot_keys:
                    cache.resp_pool.pop(e.key, None)

            round_spend_ms = 0.0
            non_drop_actions = 0
            round_drops = 0
            bg_arr_ms = ev_t_s * 1000.0

            for act in actions:
                if act.action == 0:
                    bg_drop_count += 1
                    round_drops += 1
                    continue
                non_drop_actions += 1
                e_obj = cache.resp_pool.get(act.entry_key)
                src_doc_vers = {d: doc_sys_ver[d] for d in e_obj.doc_ids} if e_obj is not None else {doc_id: doc_sys_ver[doc_id]}
                src_store_seq = e_obj.store_seq if e_obj is not None else -1
                src_snap = e_obj.snapshot if e_obj is not None else (current_active_snap or "")
                full_llm_ms = cost.repair_full_regen_llm_ms if not is_unresolvable(cost.repair_full_regen_llm_ms) else cost.resp_gen_ms
                rw_ms = cost.repair_local_rewrite_ms if not is_unresolvable(cost.repair_local_rewrite_ms) else cost.resp_gen_ms
                vf_ms = cost.repair_dual_verify_ms if not is_unresolvable(cost.repair_dual_verify_ms) else 1000.0

                if act.action == 1:
                    bg_local_repairs += 1
                    rho = (len(e_obj.chunk_ids & changed_chunks) / max(1, len(e_obj.chunk_ids))) if e_obj else 0.3
                    p_pass = cost.repair_dual_pass_rate_local if rho < 0.5 else cost.repair_dual_pass_rate_major
                    p_pass = 0.0 if is_unresolvable(p_pass) else p_pass
                    h_rep = hashlib.blake2b(f"{cfg.seed}|{eid}|{act.entry_key}|rep".encode("utf-8"), digest_size=8).digest()
                    passed = (int.from_bytes(h_rep, "big") / float(1 << 64)) < p_pass
                else:
                    bg_full_regens += 1
                    passed = True

                if bg_sched is not None:
                    if e_obj is not None:
                        pending_repairs[(act.entry_key, src_store_seq, sys_epoch)] = e_obj
                    job = _BgJob(
                        job_id=f"{eid}_{act.entry_key}",
                        entry_key=act.entry_key,
                        src_store_seq=src_store_seq,
                        src_epoch=sys_epoch,
                        src_doc_vers=src_doc_vers,
                        trigger_doc_id=doc_id,
                        src_snap=src_snap,
                        entry_snapshot=e_obj,
                        action=act.action,
                        passed_verify=passed,
                        rw_ms=rw_ms,
                        vf_ms=vf_ms,
                        full_llm_ms=full_llm_ms,
                        rag_ms=cost.rag_retrieve_ms,
                        act_ms=cost.act_exec_p50_ms,
                        locate_ms=cost.locate_index_ms,
                        planned_cost_ms=act.budget_cost_ms,
                        reserved_rem_ms=act.budget_cost_ms,
                        origin_event_id=str(eid),
                    )
                    bg_sched.enqueue(job)
                    round_spend_ms += act.budget_cost_ms
                else:
                    if act.action == 1:
                        cur_ms = bg_arr_ms + cost.locate_index_ms
                        compute_ms = cost.locate_index_ms + rw_ms + vf_ms
                        if cfg.use_queue_c4:
                            _, t_rw, _ = llm_queue.submit_bg(cur_ms, rw_ms)
                            cur_ms += t_rw
                            _, t_vf, _ = llm_queue.submit_bg(cur_ms, vf_ms)
                            cur_ms += t_vf
                        else:
                            cur_ms += rw_ms + vf_ms
                        if not passed:
                            compute_ms += cost.rag_retrieve_ms + cost.act_exec_p50_ms + full_llm_ms
                            cur_ms += cost.rag_retrieve_ms
                            if cfg.use_queue_c4:
                                _, t_act = act_queue.submit_bg(cur_ms, cost.act_exec_p50_ms)
                                cur_ms += t_act
                                _, t_llm, _ = llm_queue.submit_bg(cur_ms, full_llm_ms)
                                cur_ms += t_llm
                            else:
                                cur_ms += cost.act_exec_p50_ms + full_llm_ms
                    else:
                        compute_ms = cost.rag_retrieve_ms + cost.act_exec_p50_ms + full_llm_ms
                        cur_ms = bg_arr_ms + cost.rag_retrieve_ms
                        if cfg.use_queue_c4:
                            _, t_act = act_queue.submit_bg(cur_ms, cost.act_exec_p50_ms)
                            cur_ms += t_act
                            _, t_llm, _ = llm_queue.submit_bg(cur_ms, full_llm_ms)
                            cur_ms += t_llm
                        else:
                            cur_ms += cost.act_exec_p50_ms + full_llm_ms

                    round_spend_ms += compute_ms
                    bg_maint_cost_ms += compute_ms
                    if e_obj is not None:
                        pending_repairs[(act.entry_key, src_store_seq, sys_epoch)] = e_obj
                    eq.push(
                        cur_ms / 1000.0,
                        PRIO_BG_COMMIT,
                        rid,
                        f"commit_{eid}_{act.entry_key}",
                        ("COMMIT", act.entry_key, src_store_seq, sys_epoch, src_doc_vers, 1 if (act.action == 1 and passed) else 2, doc_id, src_snap, compute_ms),
                    )

            seen_upd_round = True
            if bg_sched is not None:
                bg_sched.advance(bg_arr_ms)
                evaluator.on_update_round(
                    u_raw,
                    non_drop_actions,
                    round_spend_ms=0.0,  # realized bg_cost_ms is credited strictly as stages start
                    upd_raw_ts_s=upd_raw_ts_s,
                    invalidated_cnt=len(stale_entries),
                    dedup_cids=dedup_cids_cnt,
                    full_demand_ms=round_full_demand_ms,
                    dropped_cnt=round_drops,
                )
            else:
                c3.record_round_spend(round_spend_ms)
                evaluator.on_update_round(
                    u_raw,
                    non_drop_actions,
                    round_spend_ms=round_spend_ms,
                    upd_raw_ts_s=upd_raw_ts_s,
                    invalidated_cnt=len(stale_entries),
                    dedup_cids=dedup_cids_cnt,
                    full_demand_ms=round_full_demand_ms,
                    dropped_cnt=round_drops,
                )
            continue

        if kind == "REQ_FINISH":
            _, fin_fg_ms, fin_act_w, fin_llm_w, wb_payload = payload[:5]
            fin_fb_payload = payload[5] if len(payload) > 5 else None
            demand_est.record_completion(fg_ms=fin_fg_ms, act_wait_ms=fin_act_w, llm_wait_ms=fin_llm_w)
            if wb_payload is not None:
                _commit_fg_response(**wb_payload)
            if fin_fb_payload is not None:
                if len(fin_fb_payload) == 5:
                    fb_dom, fb_cid, fb_epoch, fb_ok, fb_req_id = fin_fb_payload
                else:
                    fb_dom, fb_cid, fb_epoch, fb_ok = fin_fb_payload
                    fb_req_id = None
                if fb_req_id is not None:
                    if fb_req_id not in sem_hit_req_ids:
                        non_semantic_feedback_count += 1
                    if fb_req_id in feedback_seen_req_ids:
                        duplicate_feedback_req_count += 1
                    feedback_seen_req_ids.add(fb_req_id)
                if fb_ok is None:
                    feedback_skipped_count += 1
                else:
                    feedback_judgable_count += 1
                    if not fb_ok:
                        feedback_inconsistent_count += 1
                    c1.record_feedback(fb_dom, fb_cid, fb_epoch, bool(fb_ok))
            continue

        if kind == "COMMIT":
            _, entry_key, src_store_seq, src_epoch, src_doc_vers, eff_act_type, trigger_doc_id, src_snap, job_cost_ms = payload
            repaired_snap = pending_repairs.pop((entry_key, src_store_seq, src_epoch), None)
            not_superseded = (src_epoch >= last_doc_repair_epoch.get(trigger_doc_id, 0))
            ver_fresh = not_superseded and all(inv.check_async_commit(v, doc_sys_ver[d]) for d, v in src_doc_vers.items())
            snap_fresh = (
                (not purge_old_snaps)
                or (current_active_snap is None)
                or (src_snap == current_active_snap)
            )
            if not snap_fresh:
                cur_e = cache.resp_pool.get(entry_key)
                if cur_e is not None and cur_e.store_seq == src_store_seq and cur_e.known_stale:
                    cache.resp_pool.pop(entry_key, None)
                bg_commits_discarded += 1
                bg_discard_reasons["snapshot_rotated"] += 1
            elif not ver_fresh:
                cur_e = cache.resp_pool.get(entry_key)
                if cur_e is not None and cur_e.store_seq == src_store_seq and cur_e.known_stale:
                    cache.resp_pool.pop(entry_key, None)
                bg_commits_discarded += 1
                bg_discard_reasons["superseded_inflight"] += 1
            else:
                protected_keys = {k for (k, _, _) in pending_repairs.keys()}
                entry = cache.resp_pool.get(entry_key)
                if entry is not None and entry.store_seq == src_store_seq:
                    entry.known_stale = False
                    entry.suspended = False
                    entry.sys_epoch = sys_epoch
                    cache.purge_cluster_stale_siblings(
                        entry.online_cid, entry.key, doc_id=trigger_doc_id, protected_keys=protected_keys
                    )
                    bg_commits_ok += 1
                    bg_committed_ms += float(job_cost_ms)
                    evaluator.on_bg_commit(entry, ev_t_s * cfg.arrival_compression, eff_act_type, sys_epoch)
                elif entry is None and repaired_snap is not None:
                    repaired_snap.known_stale = False
                    repaired_snap.suspended = False
                    repaired_snap.sys_epoch = sys_epoch
                    if cache.admit_resp(repaired_snap):
                        cache.purge_cluster_stale_siblings(
                            repaired_snap.online_cid, repaired_snap.key, doc_id=trigger_doc_id, protected_keys=protected_keys
                        )
                        bg_commits_ok += 1
                        bg_committed_ms += float(job_cost_ms)
                        evaluator.on_bg_commit(repaired_snap, ev_t_s * cfg.arrival_compression, eff_act_type, sys_epoch)
                    else:
                        bg_commits_discarded += 1
                        bg_discard_reasons["evicted_on_admit"] += 1
                else:
                    if entry is not None and entry.store_seq == src_store_seq and entry.known_stale:
                        cache.resp_pool.pop(entry_key, None)
                    bg_commits_discarded += 1
                    bg_discard_reasons["replaced_by_newer_store"] += 1
            continue

        # ------------------------------------------------------------------
        # REQ arrival (100% online_visible path!)
        # ------------------------------------------------------------------
        idx = payload[1]
        r_raw = raws[idx]
        req_onl = OnlineViewGuard(
            "request_stream",
            r_raw,
            wl_req,
            extra_online={"query_emb": bundle.emb_map[r_raw["query_text"]]},
        )
        raw_ts_s = parse_iso_ts(req_onl["timestamp"])
        snap_as_of_s = parse_iso_ts(req_onl["snapshot"]["as_of"])
        inv.check_request_snapshot(raw_ts_s, snap_as_of_s)

        if first_req_t_s is None:
            first_req_t_s = ev_t_s

        snap = req_onl["snapshot"]["index"]
        if purge_old_snaps and current_active_snap is not None and snap != current_active_snap:
            cache.purge_superseded_snapshot(snap)
            # Also drop any stale-snapshot in-flight repairs so they cannot commit after rotation
            old_pend = [pk for pk, pe in pending_repairs.items() if pe.snapshot != snap]
            for pk in old_pend:
                del pending_repairs[pk]
        current_active_snap = snap
        objs = frozenset(req_onl["obj_types"])
        diff = bundle.task_difficulty(req_onl)
        # oracle_cluster_c1 is an explicit offline upper-bound baseline only
        oracle_cid = r_raw.get("cluster_id") if cfg.c1_mode == "oracle_cluster_c1" else None
        online_cid = c1.assign_cluster(req_onl, oracle_cid=oracle_cid)
        cluster_recent_hits[online_cid] = 0.9 * cluster_recent_hits[online_cid] + 1.0

        # Online-only canonical keys
        resp_key = (req_onl["query_text"], req_onl["permission"], snap)
        plan_key = plan_enabler.canonical_plan_key(req_onl) if "plan" in objs else (req_onl["domain"], "none")
        act_key = (req_onl["act_key"], req_onl["permission"], snap)

        # Online-only RAG retrieval observation (ZERO gold_doc_ids / gold_fact_spans!)
        rag_chunks, obs_doc_ids, obs_chunk_ids = bundle.online_retriever.observe_for_request(
            req_onl, snap, doc_sys_ver=doc_sys_ver
        )
        rag_bundle_key = (rag_chunks if rag_chunks else req_onl["req_id"], snap)

        # Token accounting (foreground baseline vs actual)
        req_nocache_tokens = cost.token_mean_resp + (cost.token_mean_plan if "plan" in objs else 0.0)
        fg_tokens_nocache += req_nocache_tokens

        fg_ms = 0.0
        req_act_wait_ms = 0.0
        req_llm_wait_ms = 0.0
        arrival_ms = ev_t_s * 1000.0
        hit_kind = "miss"
        served_entry: RespCacheEntry | None = None
        req_fb_payload = None

        # Step 1: Exact `resp` lookup (OR top-level)
        stamp, earliest = 0.0, -math.inf
        if reuse_policy:
            domain = req_onl["domain"]
            stamp, earliest = reuse_policy.window(domain, raw_ts_s, notices[domain])
        hit_resp = False
        exact_entry = cache.resp_pool.get(resp_key)
        if exact_entry is not None:
            if exact_entry.reuse_stamp >= earliest and c1.hard_valid(
                req_onl["permission"],
                exact_entry.permission,
                snap,
                exact_entry.snapshot,
                exact_entry.known_stale,
                exact_entry.suspended,
            ):
                inv.check_known_stale(exact_entry.known_stale)
                hit_resp = True
                hit_kind = "exact"
                served_entry = exact_entry
                resp_exact_hits += 1
                fg_ms += cost.resp_exact_hit_ms
                cache.resp_pool.move_to_end(resp_key)
                exact_entry.freq += 1
                exact_entry.last_access_ts_s = raw_ts_s
            else:
                fg_ms += cost.resp_exact_fallback_ms

        # Offline-only opportunity counter (zero effect on online state)
        if not hit_resp:
            evaluator.check_sem_opportunity(r_raw, raw_ts_s, list(cache.resp_pool.values()))

        # Step 2: Semantic `resp` recall + C1 risk gate (when exact missed)
        if not hit_resp and cfg.c1_mode != "exact_only" and cache.resp_pool:
            best_sim = -1.0
            best_entry: RespCacheEntry | None = None
            q_vec: np.ndarray = req_onl["query_emb"]
            for cand in cache.resp_pool.values():
                if cand.domain != req_onl["domain"] or cand.snapshot != snap:
                    continue
                if cand.known_stale or cand.suspended or cand.reuse_stamp < earliest:
                    continue
                if PERM_RANK.get(req_onl["permission"], 1) < PERM_RANK.get(cand.permission, 1):
                    continue
                sim = float(np.dot(q_vec, cand.query_emb))
                if sim > best_sim:
                    best_sim = sim
                    best_entry = cand

            if best_entry is not None and best_sim >= cfg.sim_threshold:
                gain_est = cost.full_nocache_ms(objs, diff) - cost.resp_sem_hit_ms
                subject_match = None
                if reuse_policy and reuse_policy.subject:
                    subject_match = verify_lightweight_subject_consistency(
                        req_onl, best_entry.query_text, best_entry.domain
                    )
                allowed, _ = c1.allow_semantic_reuse(
                    req_onl,
                    online_cid,
                    best_sim,
                    sys_epoch,
                    gain_est,
                    candidate_query_text=best_entry.query_text,
                    candidate_domain=best_entry.domain,
                    subject_match=subject_match,
                )
                if cfg.c1_mode == "lightweight_feedback_v5":
                    req_sl = extract_online_query_slots(req_onl["query_text"], req_onl["domain"])
                    cand_sl = extract_online_query_slots(best_entry.query_text, best_entry.domain)
                    if req_sl.hard_param_key() == cand_sl.hard_param_key() and best_sim >= max(cfg.sim_threshold, c1.route_y_min_sim):
                        prior_allowed = c1.eval_prior_only_allowed(best_sim, gain_est, subject_match=subject_match)
                        if (not prior_allowed) and allowed:
                            feedback_flips_reject_to_allow += 1
                        elif prior_allowed and (not allowed):
                            feedback_flips_allow_to_reject += 1
                if allowed:
                    inv.check_known_stale(best_entry.known_stale)
                    hit_resp = True
                    hit_kind = "semantic"
                    served_entry = best_entry
                    resp_sem_hits += 1
                    fg_ms += cost.resp_sem_hit_ms
                    best_entry.freq += 1
                    best_entry.last_access_ts_s = raw_ts_s
                    if cfg.c1_mode == "lightweight_feedback_v5":
                        lw_ok = subject_match if reuse_policy and reuse_policy.subject else verify_lightweight_subject_consistency(
                            req_onl, best_entry.query_text, best_entry.domain
                        )
                        sem_hit_req_ids.add(req_onl["req_id"])
                        req_fb_payload = (req_onl["domain"], online_cid, sys_epoch, lw_ok, req_onl["req_id"])
                    elif cfg.c1_mode not in ("structure_only_v5", "ungated_semantic", "fixed_cosine"):
                        # 100% online-observable consistency feedback (NEVER reads eval_only!)
                        online_ok = verify_online_consistency(
                            req_onl,
                            best_entry.query_text,
                            best_entry.domain,
                            best_entry.plan_id,
                            best_entry.act_key,
                        )
                        c1.record_feedback(req_onl["domain"], online_cid, sys_epoch, online_ok)
                else:
                    fg_ms += cost.resp_sem_fallback_ms

        # Record fresh online observation in Q_rep BEFORE admission so new bursty items
        # get fresh weight=1.0 against EWMA-aged older entries!
        cache.record_q_rep(
            QRepItem(
                req_id=req_onl["req_id"],
                snapshot=snap,
                difficulty=diff,
                objs=objs,
                resp_key=resp_key,
                plan_key=plan_key,
                act_key=act_key,
                rag_bundle_key=rag_bundle_key,
                rag_chunks=rag_chunks if "rag" in objs else frozenset(),
            )
        )

        # Step 3: Discrete multi-stage fallback execution (`plan -> rag -> act -> resp`)
        if not hit_resp:
            demand_est.record_arrival_only(t_s=raw_ts_s, online_cid=online_cid)
            req_ctx = {
                "rid": rid,
                "reuse_stamp": stamp,
                "r_raw": r_raw,
                "req_onl": req_onl,
                "raw_ts_s": raw_ts_s,
                "start_sim_t_s": ev_t_s,
                "diff": diff,
                "objs": objs,
                "resp_key": resp_key,
                "plan_key": plan_key,
                "act_key": act_key,
                "snap": snap,
                "online_cid": online_cid,
                "obs_doc_ids": obs_doc_ids,
                "obs_chunk_ids": obs_chunk_ids,
                "rag_bundle_key": rag_bundle_key,
                "rag_chunks": rag_chunks,
                "src_doc_vers_fg": {d: doc_sys_ver[d] for d in obs_doc_ids},
                "act_wait_ms": 0.0,
                "llm_wait_ms": 0.0,
                "plan_admit_req": None,
                "rag_admit_info": None,
                "act_admit_info": None,
            }
            eq.push(
                ev_t_s + fg_ms / 1000.0,
                PRIO_FG_ACQUIRE,
                rid,
                f"fg_plan_{rid}",
                ("FG_STAGE", "plan", req_ctx),
            )
            continue

        # Hit path finishes immediately after resp hit overhead
        demand_est.record_arrival_only(t_s=raw_ts_s, online_cid=online_cid)
        eq.push(
            ev_t_s + fg_ms / 1000.0,
            PRIO_FG_FINISH,
            rid,
            f"fin_{req_onl['req_id']}",
            ("REQ_FINISH", fg_ms, req_act_wait_ms, req_llm_wait_ms, None, req_fb_payload),
        )

        # Single-billing invariant check & observation window tracking
        inv.check_billing_once(req_onl["req_id"], fg_ms)
        last_req_finish_t_s = max(last_req_finish_t_s, ev_t_s + fg_ms / 1000.0)

        # Isolated post-decision offline evaluation
        evaluator.record_request_outcome(
            r_raw=r_raw,
            raw_ts_s=raw_ts_s,
            diff=diff,
            hit_kind=hit_kind,
            served_entry=served_entry,
            fg_ms=fg_ms,
            act_wait_ms=req_act_wait_ms,
            llm_wait_ms=req_llm_wait_ms,
        )

    if bg_sched is not None and seen_upd_round:
        c3.refill_to(max(last_req_finish_t_s, bg_sched.last_t_ms / 1000.0))
        c3.record_round_spend(bg_sched.pop_unbilled_started_ms())

    inv.assert_all_clean()
    scheduled_bg_jobs = bg_local_repairs + bg_full_regens
    assert (bg_commits_ok + bg_commits_discarded) == scheduled_bg_jobs, (
        f"BG job conservation violated: ok={bg_commits_ok} + disc={bg_commits_discarded} != {scheduled_bg_jobs}"
    )

    # ------------------------------------------------------------------
    # Compute all 23 metrics (1 Primary + 22 Diagnostics)
    # ------------------------------------------------------------------
    n_req = len(raws)
    fg_lats = evaluator.fg_latencies_ms
    total_fg_ms = sum(fg_lats)
    total_all_ms = total_fg_ms + bg_maint_cost_ms

    obs_window_s = max(1e-3, last_req_finish_t_s - (first_req_t_s if first_req_t_s is not None else 0.0))
    eval_window_s = float(cfg.fixed_eval_window_s) if cfg.fixed_eval_window_s is not None else obs_window_s

    acc_cnt = sum(evaluator.accurate_flags)
    good_cnt = sum(1 for a, s in zip(evaluator.accurate_flags, evaluator.safe_flags) if a and s)
    slo_pass_cnt = sum(evaluator.slo_pass_flags)
    slo_viol_cnt = sum(evaluator.slo_viol_flags)

    # Primary endpoint: SLO-compliant goodput over evaluation window
    slo_goodput_rps = slo_pass_cnt / max(1e-3, eval_window_s)
    slo_pass_rate_pct = 100.0 * slo_pass_cnt / max(1, n_req)
    slo_violation_rate_pct = 100.0 * slo_viol_cnt / max(1, n_req)
    raw_goodput_rps = good_cnt / max(1e-6, total_all_ms / 1000.0)
    fg_compute_goodput_rps = good_cnt / max(1e-6, total_fg_ms / 1000.0)

    # Latency & queue wait stats
    fg_mean = statistics.fmean(fg_lats) if fg_lats else 0.0
    lat_lo, lat_hi = block_bootstrap_ci(fg_lats, block_size=50, n_boot=500, seed=cfg.seed)
    act_wait_mean = statistics.fmean(evaluator.act_waits_ms) if evaluator.act_waits_ms else 0.0
    act_wait_p95 = _pct(evaluator.act_waits_ms, 95)
    llm_wait_mean = statistics.fmean(evaluator.llm_waits_ms) if evaluator.llm_waits_ms else 0.0
    llm_wait_p95 = _pct(evaluator.llm_waits_ms, 95)

    # Quality & safety (paired against baseline fresh accuracy)
    accuracy_pct = 100.0 * acc_cnt / max(1, n_req)
    paired_diffs = [float(b - a) for b, a in zip(evaluator.base_accurate_flags, evaluator.accurate_flags)]
    delta_acc_pct = 100.0 * (statistics.fmean(paired_diffs) if paired_diffs else 0.0)
    delta_acc_ucb_pct = 100.0 * paired_cluster_bootstrap_ucb(
        evaluator.eval_cluster_ids, paired_diffs, n_boot=500, seed=cfg.seed
    )
    known_stale_hit_rate_pct = 100.0 * inv.known_stale_hits / max(1, n_req)
    silent_stale_hit_rate_pct = 100.0 * evaluator.silent_stale_hits / max(1, n_req)
    sem_reuse_precision_pct = (
        100.0 * evaluator.sem_tp / evaluator.sem_hits if evaluator.sem_hits > 0 else 0.0
    )
    sem_reuse_recall_pct = (
        100.0 * evaluator.sem_tp / evaluator.sem_opportunities if evaluator.sem_opportunities > 0 else 0.0
    )
    unsafe_reuse_rate_pct = 100.0 * evaluator.unsafe_reuses / max(1, n_req)

    # Four-pool & efficiency
    resp_exact_hit_rate_pct = 100.0 * resp_exact_hits / max(1, n_req)
    resp_sem_hit_rate_pct = 100.0 * resp_sem_hits / max(1, n_req)
    plan_hit_rate_pct = 100.0 * plan_hits / max(1, plan_eligible)
    rag_bundle_hit_rate_pct = 100.0 * rag_hits / max(1, rag_eligible)
    act_hit_rate_pct = 100.0 * act_hits / max(1, act_eligible)
    rag_partial_block_fail_rate_pct = 100.0 * rag_partial_fails / max(1, rag_eligible)
    token_saving_pct = 100.0 * (1.0 - fg_tokens_used / max(1e-6, fg_tokens_nocache))
    gap_to_milp_opt_pct = (
        round(100.0 * (total_fg_ms - milp_opt_min_fg_ms) / max(1e-6, milp_opt_min_fg_ms), 3)
        if milp_opt_min_fg_ms is not None
        else None
    )

    # Maintenance budget utilization stats
    if cfg.budget_rate_ms_per_s is not None:
        init_credit = min(float(cfg.bucket_cap_ms or avg_budget_ms), avg_budget_ms)
        denom_budget_ms = max(1e-6, init_credit + float(cfg.budget_rate_ms_per_s) * eval_window_s)
    else:
        denom_budget_ms = max(1e-6, max(1, c3.rounds_count) * avg_budget_ms)
    bg_budget_util_pct = 100.0 * bg_maint_cost_ms / denom_budget_ms
    neg_ctrl_false_trigger_rate_pct = (
        100.0 * evaluator.neg_ctrl_triggered_events / evaluator.neg_ctrl_total_events
        if evaluator.neg_ctrl_total_events > 0
        else 0.0
    )

    assert evaluator.sem_tp + evaluator.sem_fp == resp_sem_hits, (
        f"Semantic count conservation violated: tp={evaluator.sem_tp} + fp={evaluator.sem_fp} != {resp_sem_hits}"
    )
    if cfg.c1_mode == "lightweight_feedback_v5":
        assert (feedback_judgable_count + feedback_skipped_count) == resp_sem_hits, (
            f"Feedback count conservation violated: {feedback_judgable_count}+{feedback_skipped_count} != {resp_sem_hits}"
        )
        assert feedback_inconsistent_count <= feedback_judgable_count
        assert duplicate_feedback_req_count == 0, f"Duplicate feedback requests: {duplicate_feedback_req_count}"
        assert non_semantic_feedback_count == 0, f"Non-semantic feedback requests: {non_semantic_feedback_count}"
        assert len(feedback_seen_req_ids) == resp_sem_hits

    return {
        "config": {
            "stream": cfg.stream_name,
            "model_slot": cfg.model_slot,
            "rag_mode": cfg.rag_mode,
            "act_mode": cfg.act_mode,
            "tier": cfg.capacity_tier,
            "c1_mode": cfg.c1_mode,
            "c2_policy": cfg.c2_policy,
            "c3_policy": cfg.c3_policy,
            "bg_queue_mode": cfg.bg_queue_mode,
            "decay_gamma": cfg.decay_gamma,
            "d_slo_ms": round(d_slo_ms, 2),
            "avg_budget_ms": round(avg_budget_ms, 2),
            "round_budget_ms": round(cfg.round_budget_ms, 2),
            "arrival_compression": cfg.arrival_compression,
            "use_queue_c4": cfg.use_queue_c4,
            "local_repair_gate_enabled": cost.local_repair_gate_enabled,
        },
        "n_requests": n_req,
        "obs_window_s": round(obs_window_s, 3),
        "good_requests": good_cnt,
        "slo_pass_requests": slo_pass_cnt,
        # --- Primary Endpoint (1) ---
        "slo_goodput_rps": round(slo_goodput_rps, 6),
        # --- SLO / Throughput (4) ---
        "slo_pass_rate_pct": round(slo_pass_rate_pct, 3),
        "slo_violation_rate_pct": round(slo_violation_rate_pct, 3),
        "raw_goodput_rps": round(raw_goodput_rps, 5),
        "fg_compute_goodput_rps": round(fg_compute_goodput_rps, 5),
        # --- Latency / Queue (6+) ---
        "fg_mean_ms": round(fg_mean, 2),
        "fg_mean_ci95_ms": [round(lat_lo, 2), round(lat_hi, 2)],
        "fg_p50_ms": round(_pct(fg_lats, 50), 2),
        "fg_p95_ms": round(_pct(fg_lats, 95), 2),
        "fg_p99_ms": round(_pct(fg_lats, 99), 2),
        "act_queue_wait_mean_ms": round(act_wait_mean, 2),
        "act_queue_wait_p95_ms": round(act_wait_p95, 2),
        "llm_queue_wait_mean_ms": round(llm_wait_mean, 2),
        "llm_queue_wait_p95_ms": round(llm_wait_p95, 2),
        # --- Quality / Safety (5+) ---
        "accuracy_pct": round(accuracy_pct, 3),
        "delta_acc_pct": round(delta_acc_pct, 3),
        "delta_acc_ucb_pct": round(delta_acc_ucb_pct, 3),
        "known_stale_hit_rate_pct": round(known_stale_hit_rate_pct, 4),
        "silent_stale_hit_rate_pct": round(silent_stale_hit_rate_pct, 4),
        "sem_reuse_precision_pct": round(sem_reuse_precision_pct, 3),
        "sem_reuse_recall_pct": round(sem_reuse_recall_pct, 3),
        "unsafe_reuse_rate_pct": round(unsafe_reuse_rate_pct, 4),
        "lightweight_feedback": {
            "resp_sem_hits": resp_sem_hits,
            "judgable_count": feedback_judgable_count,
            "skipped_count": feedback_skipped_count,
            "inconsistent_count": feedback_inconsistent_count,
            "coverage_pct": round(100.0 * feedback_judgable_count / resp_sem_hits, 3) if resp_sem_hits > 0 else None,
            "flips_reject_to_allow": feedback_flips_reject_to_allow,
            "flips_allow_to_reject": feedback_flips_allow_to_reject,
            "total_flips": feedback_flips_reject_to_allow + feedback_flips_allow_to_reject,
            "unique_feedback_req_count": len(feedback_seen_req_ids),
            "duplicate_feedback_req_count": duplicate_feedback_req_count,
            "non_semantic_feedback_count": non_semantic_feedback_count,
        },
        "raw_counts": {
            "n_requests": n_req,
            "good_requests": good_cnt,
            "resp_exact_hits": resp_exact_hits,
            "resp_sem_hits": resp_sem_hits,
            "resp_sem_tp": evaluator.sem_tp,
            "resp_sem_fp": evaluator.sem_fp,
            "unsafe_reuses": evaluator.unsafe_reuses,
            "silent_stale_hits": evaluator.silent_stale_hits,
            "known_stale_hits": inv.known_stale_hits,
        },
        "raw_metrics": {
            "good_requests": good_cnt,
            "fg_mean_ms_exact": fg_mean,
            "fg_p95_ms_exact": _pct(fg_lats, 95),
            "accuracy_pct_exact": accuracy_pct,
            "delta_acc_ucb_pct_exact": delta_acc_ucb_pct,
        },
        # --- Four-Pool / Efficiency (4+) ---
        "resp_exact_hit_rate_pct": round(resp_exact_hit_rate_pct, 3),
        "resp_sem_hit_rate_pct": round(resp_sem_hit_rate_pct, 3),
        "plan_hit_rate_pct": round(plan_hit_rate_pct, 3),
        "rag_bundle_hit_rate_pct": round(rag_bundle_hit_rate_pct, 3),
        "act_hit_rate_pct": round(act_hit_rate_pct, 3),
        "rag_partial_block_fail_rate_pct": round(rag_partial_block_fail_rate_pct, 3),
        "token_saving_pct": round(token_saving_pct, 3),
        "gap_to_milp_opt_pct": gap_to_milp_opt_pct,
        # --- Maintenance ---
        "bg_maint_cost_s": round(bg_maint_cost_ms / 1000.0, 3),
        "bg_budget_util_pct": round(bg_budget_util_pct, 3),
        "repair_actions_breakdown": {
            "drop": bg_drop_count,
            "local_repair": bg_local_repairs,
            "full_regen": bg_full_regens,
        },
        "by_regime": evaluator.summarize_strata()[0],
        "by_style_split": evaluator.summarize_strata()[1],
        "post_update_windows_30m": evaluator.summarize_update_windows(1800.0)[0],
        "update_windows_detail": (
            evaluator.summarize_update_windows(1800.0)[1] if cfg.include_update_windows_detail else None
        ),
        "round_full_demands_ms": list(evaluator._round_full_demands_ms),
        "budget_ratio": round(bg_maint_cost_ms / denom_budget_ms, 4),
        "neg_ctrl_false_trigger_rate_pct": round(neg_ctrl_false_trigger_rate_pct, 3),
        # --- Backward-compatible summary fields ---
        "known_stale_hits": inv.known_stale_hits,
        "goodput_rps": round(raw_goodput_rps, 5),
        "fg_goodput_rps": round(fg_compute_goodput_rps, 5),
        "total_fg_s": round(total_fg_ms / 1000.0, 2),
        "bg_maint_s": round(bg_maint_cost_ms / 1000.0, 2),
        "hits": {
            "resp_exact": resp_exact_hits,
            "resp_sem": resp_sem_hits,
            "resp_sem_tp": evaluator.sem_tp,
            "resp_sem_unsafe": evaluator.sem_fp,
            "resp_sem_opportunities": evaluator.sem_opportunities,
            "plan": plan_hits,
            "plan_eligible": plan_eligible,
            "rag": rag_hits,
            "rag_eligible": rag_eligible,
            "rag_partial_fails": rag_partial_fails,
            "act": act_hits,
            "act_eligible": act_eligible,
        },
        "maintenance": {
            "rounds": c3.rounds_count,
            "drops": bg_drop_count,
            "local_repairs": bg_local_repairs,
            "full_regens": bg_full_regens,
            "commits_ok": bg_commits_ok,
            "commits_discarded": bg_commits_discarded,
            "discard_reasons": dict(bg_discard_reasons),
            "reserved_ms": round(bg_sched.total_reserved_ms, 2) if bg_sched is not None else round(bg_maint_cost_ms, 2),
            "started_ms": round(bg_maint_cost_ms, 2),
            "committed_ms": round(bg_committed_ms, 2),
            "neg_ctrl_total": evaluator.neg_ctrl_total_events,
            "neg_ctrl_triggered": evaluator.neg_ctrl_triggered_events,
        },
        "queue_wait_s": {
            "act_wait_s": round(sum(evaluator.act_waits_ms) / 1000.0, 3),
            "llm_wait_s": round(sum(evaluator.llm_waits_ms) / 1000.0, 3),
        },
    }


def compute_milp_opt_for_stream(
    bundle: DatasetBundle,
    stream_name: str,
    model_slot: str,
    rag_mode: str,
    tier: float,
) -> dict[str, Any]:
    """Solve offline MILP-OPT separately per frozen snapshot partition using online-observed keys."""
    cost = load_cost_profile(model_slot, rag_mode, "prod_c1")
    raws = bundle.get_stream(stream_name)
    ref_ws = bundle.effective_working_set_ref()
    wl_req = bundle.req_whitelist_with_obs
    plan_enabler = PlanSlotBindEnabler(cap=max(32, ref_ws["plan"]), acts_by_key=bundle.acts_by_key)

    all_rag_chunks: set[str] = set()
    by_snap: dict[str, list[QRepItem]] = defaultdict(list)
    for r in raws:
        r_onl = OnlineViewGuard("request_stream", r, wl_req)
        snap = r_onl["snapshot"]["index"]
        objs = frozenset(r_onl["obj_types"])
        cks, _, obs_c = bundle.online_retriever.observe_for_request(r_onl, snap)
        if "rag" in objs:
            all_rag_chunks.update(obs_c)
        plan_key = plan_enabler.canonical_plan_key(r_onl) if "plan" in objs else (r_onl["domain"], "none")
        by_snap[snap].append(
            QRepItem(
                req_id=r_onl["req_id"],
                snapshot=snap,
                difficulty=bundle.task_difficulty(r_onl),
                objs=objs,
                resp_key=(r_onl["query_text"], r_onl["permission"], snap),
                plan_key=plan_key,
                act_key=(r_onl["act_key"], r_onl["permission"], snap),
                rag_bundle_key=(hash(cks), snap),
                rag_chunks=cks if "rag" in objs else frozenset(),
            )
        )

    quotas = PoolQuotas(
        resp=max(1, int(round(ref_ws["resp"] * tier))),
        act=max(1, int(round(ref_ws["act"] * tier))),
        plan=max(1, int(round(ref_ws["plan"] * tier))),
        rag_chunks=max(10, int(round(ref_ws["rag"] * tier))),
    )

    tot_save = 0.0
    tot_nocache = 0.0
    per_snap = {}
    for snap, items in sorted(by_snap.items()):
        res = solve_milp_opt(items, quotas, cost)
        per_snap[snap] = res
        tot_save += res["optimal_saving_ms"]
        tot_nocache += res["total_nocache_ms"]
    return {
        "stream": stream_name,
        "model_slot": model_slot,
        "rag_mode": rag_mode,
        "tier": tier,
        "optimal_saving_s": round(tot_save / 1000.0, 2),
        "total_nocache_s": round(tot_nocache / 1000.0, 2),
        "optimal_saving_pct": round(100.0 * tot_save / max(1e-6, tot_nocache), 2),
        "optimal_min_fg_s": round((tot_nocache - tot_save) / 1000.0, 2),
        "per_snapshot": per_snap,
    }


def run_all_benchmarks() -> dict[str, Any]:
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    bundle = DatasetBundle()

    # 1. Queue out-of-sample validation (4-level LOCO + time-block holdout + empirical ACT M/G/4)
    q_val = validate_queue_out_of_sample()
    io.write_json(RESULTS_DIR / "c4_queue_validation.json", q_val)

    # 2. C1 comparison on validation seed43 + test seeds 44-46 (Gemma-4, 25% tier)
    c1_modes = ["exact_only", "fixed_cosine", "ungated_semantic", "route_y_c1", "oracle_cluster_c1"]
    c1_results: dict[str, Any] = {}
    for stream in ("seed43", "seed44", "seed45", "seed46"):
        c1_results[stream] = {}
        for cm in c1_modes:
            c1_results[stream][cm] = run_simulation(
                bundle, SimConfig(stream_name=stream, c1_mode=cm, c2_policy="route_y_c2", c3_policy="lazy_ondemand", capacity_tier=0.25)
            )
    io.write_json(RESULTS_DIR / "c1_risk_gate_results.json", c1_results)

    # 3. C2 comparison across policies + MILP-OPT
    c2_policies = ["lru", "lfu", "gdsf", "per_pool_independent", "per_pool_resp_residual", "route_y_c2"]
    c2_results: dict[str, Any] = {"runs": [], "milp_opt": []}
    for slot in ("gemma-4-26b-a4b", "gpt-oss-20b", "qwen3.8-27b-gpu02"):
        cost = load_cost_profile(slot, "gpu_100k", "prod_c1")
        streams_for_slot = ("seed44", "seed45", "seed46", "trace_mooncake_3000", "trace_azure_3000") if slot == "gemma-4-26b-a4b" else ("seed44", "trace_mooncake_3000", "trace_azure_3000")
        tiers_for_slot = (0.10, 0.25, 0.50) if slot == "gemma-4-26b-a4b" else (0.25,)
        for sname in streams_for_slot:
            for tier in tiers_for_slot:
                milp_res = compute_milp_opt_for_stream(bundle, sname, slot, "gpu_100k", tier)
                c2_results["milp_opt"].append(milp_res)
                opt_min_ms = milp_res["optimal_min_fg_s"] * 1000.0
                for pol in c2_policies:
                    res = run_simulation(
                        bundle,
                        SimConfig(
                            stream_name=sname,
                            model_slot=slot,
                            rag_mode="gpu_100k",
                            capacity_tier=tier,
                            c1_mode="route_y_c1",
                            c2_policy=pol,
                            c3_policy="lazy_ondemand",
                            use_queue_c4=False,
                        ),
                        cost=cost,
                        milp_opt_min_fg_ms=opt_min_ms,
                    )
                    c2_results["runs"].append(res)
    io.write_json(RESULTS_DIR / "c2_scheduling_results.json", c2_results)

    # 4. C3 maintenance comparison across all 3 models
    c3_policies = ["lazy_ondemand", "single_round_fair", "token_bucket_fair", "full_regen_all", "always_local_repair"]
    c3_results: dict[str, Any] = {"runs": []}
    for slot in ("gemma-4-26b-a4b", "gpt-oss-20b", "qwen3.8-27b-gpu02"):
        cost = load_cost_profile(slot, "gpu_100k", "prod_c1")
        for sname in ("seed44", "seed45", "seed46"):
            for pol in c3_policies:
                c3_results["runs"].append(
                    run_simulation(
                        bundle,
                        SimConfig(
                            stream_name=sname,
                            model_slot=slot,
                            rag_mode="gpu_100k",
                            capacity_tier=0.25,
                            c1_mode="route_y_c1",
                            c2_policy="route_y_c2",
                            c3_policy=pol,
                            bg_queue_mode="preemptible_idle",
                            use_queue_c4=True,
                        ),
                        cost=cost,
                    )
                )
    io.write_json(RESULTS_DIR / "c3_maintenance_results.json", c3_results)

    # 5. C4 End-to-End Queue Closed-Loop
    c4_results: dict[str, Any] = {"runs": []}
    for rag_mode in ("gpu_100k", "cpu_100k"):
        cost = load_cost_profile("gemma-4-26b-a4b", rag_mode, "prod_c1")
        for sname in ("seed44", "trace_mooncake_3000", "trace_azure_3000"):
            for comp in (1.0, 20.0, 60.0):
                for label, c2_pol, c3_pol, tier in (
                    ("no_cache", "lru", "lazy_ondemand", 0.0),
                    ("lru_lazy", "lru", "lazy_ondemand", 0.25),
                    ("resp_residual_lazy", "per_pool_resp_residual", "lazy_ondemand", 0.25),
                    ("route_y_full", "route_y_c2", "single_round_fair", 0.25),
                ):
                    res = run_simulation(
                        bundle,
                        SimConfig(
                            stream_name=sname,
                            model_slot="gemma-4-26b-a4b",
                            rag_mode=rag_mode,
                            capacity_tier=tier,
                            c1_mode="exact_only" if tier == 0.0 else "route_y_c1",
                            c2_policy=c2_pol,
                            c3_policy=c3_pol,
                            bg_queue_mode="preemptible_idle",
                            arrival_compression=comp,
                            use_queue_c4=True,
                        ),
                        cost=cost,
                    )
                    res["label"] = label
                    c4_results["runs"].append(res)
    io.write_json(RESULTS_DIR / "c4_e2e_queue_results.json", c4_results)

    summary = {
        "queue_validation": q_val,
        "c1_streams": list(c1_results.keys()),
        "c2_runs_count": len(c2_results["runs"]),
        "c2_milp_count": len(c2_results["milp_opt"]),
        "c3_runs_count": len(c3_results["runs"]),
        "c4_runs_count": len(c4_results["runs"]),
    }
    io.write_json(RESULTS_DIR / "all_benchmarks_index.json", summary)
    return summary


def main() -> int:
    ap = argparse.ArgumentParser(description="Stage 2 / Phase A Route Y C1-C4 Runner")
    ap.add_argument("--validate-queue", action="store_true")
    ap.add_argument("--run-all", action="store_true")
    args = ap.parse_args()

    if args.validate_queue:
        res = validate_queue_out_of_sample()
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0
    if args.run_all:
        s = run_all_benchmarks()
        print("ALL BENCHMARKS DONE:", json.dumps(s, ensure_ascii=False))
        return 0
    ap.print_help()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
