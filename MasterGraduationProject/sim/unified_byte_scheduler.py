"""Fifth-draft Exp 2 shared byte-budget simulation and historical policies.

Current Alg. 1-2 is implemented by sim.gdsf.GDSF. Equation and algorithm numbers
below refer to the archived path-valuation chapter (2026-12-15 snapshot).
  - Unified byte accounting across `resp`, `plan`, `act`, and atomic `rag` bundles
    with shared physical chunk `ref_count` (last-reference release) and mandatory
    dependency/index byte billing (suspended entries stay billed until evicted).
  - Hard invariant `total_bytes <= budget_bytes` asserted after every mutation.
  - Online request-rate `lambda_e` and confirmed-invalidation-rate `mu_e` estimation
    (deduplicated per update event; unverified/unchanged rechecks do not inflate `mu_e`),
    yielding `P_clean(e) = lambda_e / (lambda_e + mu_e)` (Eq. 1-4).
  - Inverted-index incremental path marginal net savings `Delta V_q(E | M)` (Eq. 1-2/1-3)
    and transactional trial eviction (Alg. 1-2) with stale-generation commit guard.
  - Five historical Exp 2 policies:
      * `fixed_quota_path_v5`
      * `unified_independent_v5`
      * `unified_lru_v5`
      * `unified_path_no_pclean_v5`
      * `unified_path_full_v5`
  - Zero-pollution shadow decision audit for the three target scenarios.
"""
from __future__ import annotations

import hashlib
import math
import random
import statistics
import time
from collections import OrderedDict, defaultdict
from dataclasses import dataclass, field
from typing import Any

import numpy as np

from .c4_queue_and_runner import (
    DatasetBundle,
    LLMConcurrencyQueue,
    MGKPoolQueue,
    OfflineEvaluator,
    SimConfig,
    _pct,
    paired_cluster_bootstrap_ucb,
)
from .contracts import (
    PERM_RANK,
    PRIO_FG_ACQUIRE,
    PRIO_FG_FINISH,
    PRIO_FG_RELEASE,
    PRIO_REQ_ARRIVAL,
    PRIO_UPDATE_NOTIFY,
    CostProfile,
    DeterministicEventQueue,
    InvariantChecker,
    OnlineViewGuard,
    is_unresolvable,
    load_cost_profile,
    parse_iso_ts,
)
from .online_cluster import (
    PlanSlotBindEnabler,
    RiskGateC1,
    verify_lightweight_subject_consistency,
)
from .set_scheduler import RespCacheEntry
from .safe_reuse import ReusePolicy

GDSF_POLICIES = ("unified_gdsf_cover", "unified_gdsf_global", "unified_gdsf_group",
                 "unified_gdsf_residual", "unified_gdsf_avoided", "fixed_gdsf_avoided")
VALID_EXP2_POLICIES = frozenset({
    *GDSF_POLICIES,
    "fixed_quota_path_v5",
    "unified_independent_v5",
    "unified_lru_v5",
    "unified_path_no_pclean_v5",
    "unified_path_full_v5",
})


def _chunk_base_id(c: Any) -> str:
    """Extract canonical chunk_id string from either `(chunk_id, snapshot)` tuples or bare strings."""
    if isinstance(c, (tuple, list)) and c:
        return str(c[0])
    return str(c)


def _utf8_len(s: str) -> int:
    return len(str(s).encode("utf-8"))


def estimate_resp_bytes(
    query_text: str,
    doc_ids: frozenset[str],
    chunk_ids: frozenset[str],
    *,
    answer_chars: int = 420,
) -> int:
    """Deterministic UTF-8 payload + embedding index + dependency record bytes for `resp`."""
    payload_bytes = _utf8_len(query_text) + answer_chars * 2
    emb_index_bytes = 512 * 4 + 64
    dep_bytes = 96 + len(doc_ids) * 28 + len(chunk_ids) * 36
    return payload_bytes + emb_index_bytes + dep_bytes


def estimate_plan_bytes(plan_key: Any, *, steps_chars: int = 240) -> int:
    return 128 + _utf8_len(str(plan_key)) + steps_chars * 2 + 64


def estimate_act_bytes(act_key: Any, *, row_bytes: int = 1024) -> int:
    return 128 + _utf8_len(str(act_key)) + row_bytes + 96


def estimate_chunk_bytes(chunk_id: str, chunk_text_len: int = 380) -> int:
    return 64 + _utf8_len(chunk_id) + max(256, chunk_text_len * 2)


def estimate_rag_bundle_meta_bytes(chunks: frozenset[str]) -> int:
    return 160 + len(chunks) * 48


@dataclass
class ByteCacheItem:
    """Uniform wrapper for cached items across all four classes under unified byte budget."""

    uid: tuple[str, Any]  # (obj_type, canonical_key)
    obj_type: str         # "resp" | "plan" | "act" | "rag"
    key: Any
    size_bytes: int       # non-chunk fixed bytes (full size for resp/plan/act; meta+index for rag)
    snapshot: str
    last_access_step: int = 0
    last_access_ts_s: float = 0.0
    suspended: bool = False
    known_stale: bool = False
    generation: int = 0
    # Type-specific fields
    resp_entry: RespCacheEntry | None = None
    rag_chunks: frozenset[str] = field(default_factory=frozenset)
    doc_ids: frozenset[str] = field(default_factory=frozenset)


@dataclass
class QRepByteItem:
    """Recent representative request record for Eq. (1-2)/(1-3) path marginal valuation."""

    req_id: str
    snapshot: str
    difficulty: str
    objs: frozenset[str]
    resp_uid: tuple[str, Any]
    plan_uid: tuple[str, Any] | None
    rag_uid: tuple[str, Any] | None
    rag_chunks: frozenset[str]
    act_uid: tuple[str, Any] | None
    ts_s: float = 0.0
    resp_miss_at_arrival: bool = False
    t0_ms: float = 0.0
    act_exec_ms: float = 0.0
    has_plan: bool = False
    has_rag: bool = False
    has_act: bool = False

    def all_uids(self) -> tuple[tuple[str, Any], ...]:
        out = [self.resp_uid]
        if self.plan_uid is not None:
            out.append(self.plan_uid)
        if self.rag_uid is not None:
            out.append(self.rag_uid)
        if self.act_uid is not None:
            out.append(self.act_uid)
        return tuple(out)


class UnifiedByteCache:
    """Unified byte-budget cache implementing Alg. 1-2 with shared chunk ref_count & O(rd) reval."""

    def __init__(
        self,
        *,
        budget_bytes: int,
        policy: str,
        cost: CostProfile,
        fixed_pool_quotas: dict[str, int] | None = None,
        chunk_byte_map: dict[str, int] | None = None,
        q_rep_window: int = 2000,
        rate_window_s: float = 7200.0,
        enable_shadow_audit: bool = True,
    ) -> None:
        if policy not in VALID_EXP2_POLICIES:
            raise ValueError(f"Unsupported Exp 2 policy: {policy!r}")
        if policy in GDSF_POLICIES and type(self) is UnifiedByteCache:
            raise ValueError("Instantiate sim.gdsf.GDSF for a GDSF policy")
        self.budget_bytes = max(0, int(budget_bytes))
        self.policy = policy
        self.cost = cost
        self.fixed_pool_quotas = dict(fixed_pool_quotas or {})
        self.chunk_byte_map = dict(chunk_byte_map or {})
        self.q_rep_window = max(16, int(q_rep_window))
        self.rate_window_s = max(60.0, float(rate_window_s))
        self.enable_shadow_audit = bool(enable_shadow_audit)

        self.items: dict[tuple[str, Any], ByteCacheItem] = {}
        self.pool_bytes: dict[str, int] = {"resp": 0, "plan": 0, "act": 0, "rag": 0}
        self.chunk_ref_count: dict[str, int] = {}
        self.chunk_bytes_res: dict[str, int] = {}
        self.total_bytes: int = 0
        self.peak_total_bytes: int = 0
        self.peak_pool_bytes: dict[str, int] = {"resp": 0, "plan": 0, "act": 0, "rag": 0}
        self.pool_bytes_at_peak: dict[str, int] = dict(self.pool_bytes)

        # Compatibility mirror for RespCacheEntry scans
        self.resp_pool: OrderedDict[Any, RespCacheEntry] = OrderedDict()
        self.plan_keys: set[Any] = set()
        self.act_keys: set[Any] = set()
        self.rag_bundles: dict[Any, frozenset[str]] = {}

        # Recent window Q_rep and inverted index uid / chunk -> list[QRepByteItem]
        self._q_rep: list[QRepByteItem] = []
        self._inv_uid: dict[tuple[str, Any], list[QRepByteItem]] = defaultdict(list)
        self._inv_q_chunk: dict[Any, list[QRepByteItem]] = defaultdict(list)
        self._inv_chunk: dict[Any, set[Any]] = defaultdict(set)
        self._inv_chunk_by_id: dict[str, set[Any]] = defaultdict(set)

        # Online arrival & confirmed invalidation rates per uid / dependency
        self._req_events: dict[tuple[str, Any], list[float]] = defaultdict(list)
        self._inv_events: dict[tuple[str, Any], list[tuple[float, str]]] = defaultdict(list)
        self._doc_inv_events: dict[str, list[tuple[float, str]]] = defaultdict(list)
        self._chunk_inv_events: dict[str, list[tuple[float, str]]] = defaultdict(list)
        self._seen_inv_dedup: set[tuple[str, tuple[str, Any]]] = set()
        self._first_obs_ts_s: float | None = None
        self._step = 0
        self._gen_counter = 0

        # Accounting & audit metrics
        self.reval_req_total = 0
        self.eviction_steps_total = 0
        self.committed_eviction_steps_total = 0
        self.trial_admissions_total = 0
        self.trial_rollbacks_total = 0
        self.mgmt_overhead_ms_total = 0.0
        self.shadow_audit_overhead_ms_total = 0.0
        self.stale_rag_removed_total = 0
        self.pclean_scored_total = 0
        self.pclean_observed_total = 0
        self.shadow_audit = {
            "resp_vs_intermediate_opportunities": 0,
            "resp_vs_intermediate_diff": 0,
            "shared_chunk_opportunities": 0,
            "shared_chunk_diff": 0,
            "high_mu_opportunities": 0,
            "high_mu_reordered": 0,
            "committed_eviction_steps": 0,
            "committed_resp_vs_intermediate_opportunities": 0,
            "committed_resp_vs_intermediate_diff": 0,
            "committed_high_mu_opportunities": 0,
            "committed_high_mu_reordered": 0,
        }

    def _chunk_size(self, cid: str) -> int:
        if cid in self.chunk_byte_map:
            return self.chunk_byte_map[cid]
        sz = estimate_chunk_bytes(cid)
        self.chunk_byte_map[cid] = sz
        return sz

    def incremental_bytes(self, uid: tuple[str, Any], obj_type: str, size_bytes: int, rag_chunks: frozenset[str] = frozenset()) -> int:
        """Compute s(e | M) = S(M u {e}) - S(M)."""
        if uid in self.items:
            return 0
        if obj_type != "rag":
            return size_bytes
        new_chunks_b = sum(self._chunk_size(c) for c in rag_chunks if self.chunk_ref_count.get(c, 0) == 0)
        return size_bytes + new_chunks_b

    def releasable_bytes(self, item: ByteCacheItem) -> int:
        """Compute bytes freed if `item` is evicted from current resident set."""
        if item.obj_type != "rag":
            return item.size_bytes
        freed_chunks = sum(
            self.chunk_bytes_res.get(c, self._chunk_size(c))
            for c in item.rag_chunks
            if self.chunk_ref_count.get(c, 0) == 1
        )
        return item.size_bytes + freed_chunks

    def _assert_budget(self) -> None:
        if self.policy == "fixed_quota_path_v5":
            for pt, q_b in self.fixed_pool_quotas.items():
                if self.pool_bytes[pt] > q_b:
                    raise AssertionError(f"Pool {pt} byte budget exceeded: {self.pool_bytes[pt]} > {q_b}")
        if self.total_bytes > self.budget_bytes:
            raise AssertionError(f"Total byte budget exceeded: {self.total_bytes} > {self.budget_bytes}")

    def _add_item_raw(self, item: ByteCacheItem) -> None:
        assert item.uid not in self.items
        self._gen_counter += 1
        item.generation = self._gen_counter
        self.items[item.uid] = item
        self.pool_bytes[item.obj_type] += item.size_bytes
        self.total_bytes += item.size_bytes
        if item.obj_type == "resp" and item.resp_entry is not None:
            self.resp_pool[item.key] = item.resp_entry
            self.resp_pool.move_to_end(item.key)
        elif item.obj_type == "plan":
            self.plan_keys.add(item.key)
        elif item.obj_type == "act":
            self.act_keys.add(item.key)
        elif item.obj_type == "rag":
            self.rag_bundles[item.key] = item.rag_chunks
            for bc in {_chunk_base_id(c) for c in item.rag_chunks}:
                self._inv_chunk_by_id[bc].add(item.key)
            for c in item.rag_chunks:
                prev = self.chunk_ref_count.get(c, 0)
                self.chunk_ref_count[c] = prev + 1
                self._inv_chunk[c].add(item.key)
                if prev == 0:
                    cb = self._chunk_size(c)
                    self.chunk_bytes_res[c] = cb
                    self.pool_bytes["rag"] += cb
                    self.total_bytes += cb
        for pt, val in self.pool_bytes.items():
            if val > self.peak_pool_bytes[pt]:
                self.peak_pool_bytes[pt] = val
        if self.total_bytes > self.peak_total_bytes:
            self.peak_total_bytes = self.total_bytes
            self.pool_bytes_at_peak = dict(self.pool_bytes)

    def _remove_item_raw(self, uid: tuple[str, Any]) -> ByteCacheItem | None:
        item = self.items.pop(uid, None)
        if item is None:
            return None
        self.pool_bytes[item.obj_type] -= item.size_bytes
        self.total_bytes -= item.size_bytes
        if item.obj_type == "resp":
            self.resp_pool.pop(item.key, None)
        elif item.obj_type == "plan":
            self.plan_keys.discard(item.key)
        elif item.obj_type == "act":
            self.act_keys.discard(item.key)
        elif item.obj_type == "rag":
            self.rag_bundles.pop(item.key, None)
            for bc in {_chunk_base_id(c) for c in item.rag_chunks}:
                self._inv_chunk_by_id[bc].discard(item.key)
                if not self._inv_chunk_by_id[bc]:
                    self._inv_chunk_by_id.pop(bc, None)
            for c in item.rag_chunks:
                self._inv_chunk[c].discard(item.key)
                if not self._inv_chunk[c]:
                    self._inv_chunk.pop(c, None)
                cnt = self.chunk_ref_count.get(c, 0)
                if cnt <= 1:
                    self.chunk_ref_count.pop(c, None)
                    cb = self.chunk_bytes_res.pop(c, 0)
                    self.pool_bytes["rag"] -= cb
                    self.total_bytes -= cb
                else:
                    self.chunk_ref_count[c] = cnt - 1
        return item

    def has_rag_complete(self, req_chunks: frozenset[str]) -> bool:
        if not req_chunks:
            return False
        return all(self.chunk_ref_count.get(c, 0) > 0 for c in req_chunks)

    def has_rag_any(self, req_chunks: frozenset[str]) -> bool:
        return any(self.chunk_ref_count.get(c, 0) > 0 for c in req_chunks)

    def record_access_hit(self, uid: tuple[str, Any], ts_s: float) -> None:
        self._step += 1
        it = self.items.get(uid)
        if it is not None:
            it.last_access_step = self._step
            it.last_access_ts_s = ts_s
            if it.obj_type == "resp" and it.key in self.resp_pool:
                self.resp_pool.move_to_end(it.key)

    def record_rag_chunk_hit(self, req_chunks: frozenset[Any], bundle_key: Any, ts_s: float) -> None:
        """Credit access on exact bundle if resident, plus all resident bundles supplying chunks."""
        self._step += 1
        credited_uids: set[tuple[str, Any]] = set()
        exact_uid = ("rag", bundle_key)
        if exact_uid in self.items:
            credited_uids.add(exact_uid)
        for c in req_chunks:
            for bk in self._inv_chunk.get(c, ()):
                ruid = ("rag", bk)
                if ruid in self.items:
                    credited_uids.add(ruid)
        for ruid in credited_uids:
            it = self.items[ruid]
            it.last_access_step = self._step
            it.last_access_ts_s = ts_s

    def _observe_ts(self, ts_s: float) -> None:
        if self._first_obs_ts_s is None or ts_s < self._first_obs_ts_s:
            self._first_obs_ts_s = ts_s

    def record_rate_request(self, uid: tuple[str, Any], ts_s: float) -> None:
        self._observe_ts(ts_s)
        lst = self._req_events[uid]
        lst.append(ts_s)
        cutoff = ts_s - self.rate_window_s
        while lst and lst[0] < cutoff:
            lst.pop(0)

    def record_confirmed_invalidation(self, event_id: str, uid: tuple[str, Any], ts_s: float) -> None:
        self._observe_ts(ts_s)
        dedup_k = (event_id, uid)
        if dedup_k in self._seen_inv_dedup:
            return
        self._seen_inv_dedup.add(dedup_k)
        self._inv_events[uid].append((ts_s, str(event_id)))

    def _rates_and_pclean(
        self,
        uid: tuple[str, Any],
        now_s: float,
        *,
        use_pclean: bool,
        count_coverage: bool = False,
        item: ByteCacheItem | None = None,
    ) -> tuple[float, float]:
        reqs = self._req_events.get(uid)
        if not reqs:
            return 0.0, 1.0
        cutoff = now_s - self.rate_window_s
        while reqs and reqs[0] < cutoff:
            reqs.pop(0)
        if not reqs:
            return 0.0, 1.0
        elapsed_obs_s = max(60.0, now_s - (self._first_obs_ts_s if self._first_obs_ts_s is not None else now_s))
        lam_denom = min(self.rate_window_s, elapsed_obs_s)
        lam = len(reqs) / lam_denom

        ev_ids: set[str] = set()
        invs = self._inv_events.get(uid)
        if invs:
            for _, eid in invs:
                ev_ids.add(eid)

        if item is not None:
            if item.obj_type == "resp" and item.resp_entry is not None:
                for c in item.resp_entry.chunk_ids:
                    for _, eid in self._chunk_inv_events.get(c, ()):
                        ev_ids.add(eid)
                for d in item.resp_entry.doc_ids:
                    for _, eid in self._doc_inv_events.get(d, ()):
                        ev_ids.add(eid)
            elif item.obj_type == "rag" and item.rag_chunks:
                for c in item.rag_chunks:
                    for _, eid in self._chunk_inv_events.get(_chunk_base_id(c), ()):
                        ev_ids.add(eid)

        has_obs = bool(ev_ids)
        mu_denom = max(self.rate_window_s, elapsed_obs_s)
        mu = (len(ev_ids) / mu_denom) if has_obs else 0.0

        if count_coverage:
            self.pclean_scored_total += 1
            if has_obs:
                self.pclean_observed_total += 1

        if (not use_pclean) or (not has_obs):
            return lam, 1.0
        return lam, lam / max(1e-12, lam + mu)

    def record_q_rep(self, item: QRepByteItem) -> None:
        self._observe_ts(item.ts_s)
        self._step += 1
        self._q_rep.append(item)
        for uid in item.all_uids():
            self._inv_uid[uid].append(item)
        for c in item.rag_chunks:
            self._inv_q_chunk[c].append(item)
        cutoff_s = item.ts_s - self.rate_window_s
        while self._q_rep and (self._q_rep[0].ts_s < cutoff_s or len(self._q_rep) > self.q_rep_window):
            old = self._q_rep.pop(0)
            for uid in old.all_uids():
                lst = self._inv_uid.get(uid)
                if lst and lst[0] is old:
                    lst.pop(0)
                elif lst:
                    self._inv_uid[uid] = [x for x in lst if x is not old]
                if not self._inv_uid.get(uid):
                    self._inv_uid.pop(uid, None)
            for c in old.rag_chunks:
                clst = self._inv_q_chunk.get(c)
                if clst and clst[0] is old:
                    clst.pop(0)
                elif clst:
                    self._inv_q_chunk[c] = [x for x in clst if x is not old]
                if not self._inv_q_chunk.get(c):
                    self._inv_q_chunk.pop(c, None)

    def _active_key_set(self, extra_uid: tuple[str, Any] | None = None, drop_uid: tuple[str, Any] | None = None) -> tuple[set[tuple[str, Any]], set[str]]:
        active_uids = {uid for uid, it in self.items.items() if (not it.suspended) and (not it.known_stale) and uid != drop_uid}
        if extra_uid is not None:
            active_uids.add(extra_uid)
        active_chunks: set[str] = set()
        for uid in active_uids:
            it = self.items.get(uid)
            if it is not None and it.obj_type == "rag":
                active_chunks.update(it.rag_chunks)
        return active_uids, active_chunks

    def _path_net_savings(
        self,
        q: QRepByteItem,
        active_uids: set[tuple[str, Any]],
        active_chunks: set[str],
        extra_chunks: frozenset[str] = frozenset(),
        allow_resp_path: bool = True,
    ) -> float:
        """Compute Eq. (1-2) V(q | M) = max_{p in P_safe, Req(p)<=M} [T0(q) - T(q,p)]."""
        if q.t0_ms > 0.0:
            t0 = q.t0_ms
            has_plan = q.has_plan
            has_rag = q.has_rag
            has_act = q.has_act
            act_exec_ms = q.act_exec_ms
        else:
            t0 = self.cost.full_nocache_ms(q.objs, q.difficulty)
            has_plan = "plan" in q.objs
            has_rag = "rag" in q.objs
            has_act = "act" in q.objs
            act_exec_ms = self.cost.act_exec_by_diff_p50.get(q.difficulty, self.cost.act_exec_p50_ms)

        # Path A: direct resp hit (only when reachable in arrival P_safe or evaluating resp itself)
        if allow_resp_path and (q.resp_uid in active_uids):
            t_resp = self.cost.resp_exact_hit_ms
            best = max(0.0, t0 - t_resp)
        else:
            best = 0.0

        # Path B: intermediate step reuse + generation
        t_rem = self.cost.resp_gen_ms
        if has_plan:
            if q.plan_uid in active_uids:
                t_rem += self.cost.plan_slot_bind_hit_ms
            else:
                t_rem += self.cost.plan_gen_ms
        if has_rag:
            if q.rag_chunks and all((c in active_chunks or c in extra_chunks) for c in q.rag_chunks):
                t_rem += self.cost.rag_reuse_hit_ms
            else:
                t_rem += self.cost.rag_stale_fallback_ms + self.cost.rag_retrieve_ms
        if has_act:
            if q.act_uid in active_uids:
                t_rem += self.cost.act_reuse_hit_ms
            else:
                t_rem += self.cost.act_stale_fallback_ms + act_exec_ms
        return max(best, max(0.0, t0 - t_rem))

    def _independent_gain(self, obj_type: str, difficulty: str = "join") -> float:
        if obj_type == "resp":
            return max(0.0, self.cost.full_nocache_ms(frozenset({"plan", "rag", "act", "resp"}), difficulty) - self.cost.resp_exact_hit_ms)
        if obj_type == "plan":
            return max(0.0, self.cost.plan_gen_ms - self.cost.plan_slot_bind_hit_ms)
        if obj_type == "rag":
            return max(0.0, self.cost.rag_retrieve_ms - self.cost.rag_reuse_hit_ms)
        if obj_type == "act":
            return max(0.0, self.cost.act_exec_p50_ms - self.cost.act_reuse_hit_ms)
        return 0.0

    def _relevant_queries_for_item(
        self,
        uid: tuple[str, Any],
        obj_type: str,
        rag_chunks: frozenset[Any],
    ) -> list[QRepByteItem]:
        base = self._inv_uid.get(uid, [])
        if obj_type != "rag" or not rag_chunks:
            return base
        merged: list[QRepByteItem] = []
        seen_ids: set[int] = set()
        for q in base:
            qid = id(q)
            if qid not in seen_ids:
                seen_ids.add(qid)
                merged.append(q)
        for c in rag_chunks:
            for q in self._inv_q_chunk.get(c, ()):
                qid = id(q)
                if qid not in seen_ids:
                    seen_ids.add(qid)
                    merged.append(q)
        return merged

    def _marginal_gain_G(
        self,
        uid: tuple[str, Any],
        obj_type: str,
        rag_chunks: frozenset[str],
        *,
        is_present: bool,
        mode: str,
        active_state: tuple[set[tuple[str, Any]], set[str]] | None = None,
    ) -> tuple[float, int]:
        """Compute Eq. (1-3) G_e(M) or independent stage gain, returning (gain_ms, reval_cnt)."""
        rel = self._relevant_queries_for_item(uid, obj_type, rag_chunks)
        if not rel:
            return 0.0, 0
        if mode == "independent":
            return statistics.fmean(self._independent_gain(obj_type, q.difficulty) for q in rel), len(rel)
        if active_state is not None:
            active_uids, active_chunks = active_state
        else:
            active_uids, active_chunks = self._active_key_set()
        gains: list[float] = []
        if is_present:
            drop_uids = active_uids - {uid}
            if obj_type == "rag" and rag_chunks:
                lost_chunks = {
                    c
                    for c in rag_chunks
                    if not any(
                        ("rag", bk) in drop_uids
                        for bk in self._inv_chunk.get(c, ())
                    )
                }
                drop_chunks = (active_chunks - lost_chunks) if lost_chunks else active_chunks
            else:
                drop_chunks = active_chunks
            for q in rel:
                allow_r = (obj_type == "resp") or (not q.resp_miss_at_arrival)
                v_with = self._path_net_savings(q, active_uids, active_chunks, allow_resp_path=allow_r)
                v_without = self._path_net_savings(q, drop_uids, drop_chunks, allow_resp_path=allow_r)
                gains.append(max(0.0, v_with - v_without))
        else:
            add_uids = active_uids | {uid}
            for q in rel:
                allow_r = (obj_type == "resp") or (not q.resp_miss_at_arrival)
                v_without = self._path_net_savings(q, active_uids, active_chunks, allow_resp_path=allow_r)
                v_with = self._path_net_savings(q, add_uids, active_chunks, extra_chunks=rag_chunks, allow_resp_path=allow_r)
                gains.append(max(0.0, v_with - v_without))
        return statistics.fmean(gains) if gains else 0.0, len(rel)

    def _item_unit_time_value_H(
        self,
        uid: tuple[str, Any],
        obj_type: str,
        rag_chunks: frozenset[str],
        now_s: float,
        *,
        is_present: bool,
        count_coverage: bool = False,
        active_state: tuple[set[tuple[str, Any]], set[str]] | None = None,
        item: ByteCacheItem | None = None,
    ) -> tuple[float, int]:
        """Compute H(e | M) = lambda_e * P_clean(e) * G_e(M) (ms/s)."""
        use_pclean = self.policy != "unified_path_no_pclean_v5"
        mode = "independent" if self.policy == "unified_independent_v5" else "path"
        lam, p_clean = self._rates_and_pclean(
            uid, now_s, use_pclean=use_pclean, count_coverage=count_coverage, item=item
        )
        if lam <= 0.0:
            return 0.0, 0
        g_ms, reval = self._marginal_gain_G(
            uid, obj_type, rag_chunks, is_present=is_present, mode=mode, active_state=active_state
        )
        return lam * p_clean * g_ms, reval

    def _shadow_audit_on_candidate(
        self,
        cand_uid: tuple[str, Any],
        cand_type: str,
        cand_chunks: frozenset[str],
        now_s: float,
    ) -> None:
        """Zero-pollution read-only shadow comparison on candidate admission (Scenario 2)."""
        if (not self.enable_shadow_audit) or self.policy != "unified_path_full_v5":
            return
        t0 = time.perf_counter()
        rel = self._relevant_queries_for_item(cand_uid, cand_type, cand_chunks)
        if not rel:
            self.shadow_audit_overhead_ms_total += (time.perf_counter() - t0) * 1000.0
            return
        # 2) Shared chunk bundle completion (some chunks already resident, bundle missing >=1 chunk)
        if cand_type == "rag" and cand_chunks:
            res_cnt = sum(1 for c in cand_chunks if self.chunk_ref_count.get(c, 0) > 0)
            if 0 < res_cnt < len(cand_chunks):
                self.shadow_audit["shared_chunk_opportunities"] += 1
                g_path, _ = self._marginal_gain_G(cand_uid, cand_type, cand_chunks, is_present=False, mode="path")
                g_ind, _ = self._marginal_gain_G(cand_uid, cand_type, cand_chunks, is_present=False, mode="independent")
                if abs(g_path - g_ind) > 1e-6:
                    self.shadow_audit["shared_chunk_diff"] += 1
        self.shadow_audit_overhead_ms_total += (time.perf_counter() - t0) * 1000.0

    def admit_or_replace(
        self,
        new_item: ByteCacheItem,
        now_s: float,
    ) -> bool:
        """Algorithm 1-2 transactional admission & replacement under strict byte budget."""
        t_start = time.perf_counter()
        self.trial_admissions_total += 1
        if new_item.uid in self.items:
            # Existing object refresh: update metadata without double-billing
            old = self.items[new_item.uid]
            old.last_access_step = self._step + 1
            old.last_access_ts_s = now_s
            old.suspended = False
            old.known_stale = False
            if new_item.resp_entry is not None:
                old.resp_entry = new_item.resp_entry
                self.resp_pool[new_item.key] = new_item.resp_entry
            self._assert_budget()
            self.mgmt_overhead_ms_total += (time.perf_counter() - t_start) * 1000.0
            return True

        # Check single-object oversized rejection
        if self.policy == "fixed_quota_path_v5":
            cap_limit = self.fixed_pool_quotas[new_item.obj_type]
            cand_raw_bytes = self.incremental_bytes(new_item.uid, new_item.obj_type, new_item.size_bytes, new_item.rag_chunks)
            if cand_raw_bytes > cap_limit:
                self.mgmt_overhead_ms_total += (time.perf_counter() - t_start) * 1000.0
                return False
        else:
            cand_raw_bytes = self.incremental_bytes(new_item.uid, new_item.obj_type, new_item.size_bytes, new_item.rag_chunks)
            if cand_raw_bytes > self.budget_bytes:
                self.mgmt_overhead_ms_total += (time.perf_counter() - t_start) * 1000.0
                return False

        # Read-only shadow decision audit (does NOT alter cache state or get billed on target metric)
        self._shadow_audit_on_candidate(new_item.uid, new_item.obj_type, new_item.rag_chunks, now_s)

        t_algo0 = time.perf_counter()
        # Fast path: fits directly without eviction
        inc_b = self.incremental_bytes(new_item.uid, new_item.obj_type, new_item.size_bytes, new_item.rag_chunks)
        fits_now = (
            (self.pool_bytes[new_item.obj_type] + inc_b <= self.fixed_pool_quotas[new_item.obj_type])
            if self.policy == "fixed_quota_path_v5"
            else (self.total_bytes + inc_b <= self.budget_bytes)
        )
        if fits_now:
            self._step += 1
            new_item.last_access_step = self._step
            new_item.last_access_ts_s = now_s
            self._add_item_raw(new_item)
            self._assert_budget()
            self.mgmt_overhead_ms_total += (time.perf_counter() - t_algo0) * 1000.0
            return True

        # Transactional trial eviction (Alg. 1-2 steps 3-4)
        saved_resp_order = list(self.resp_pool.keys())
        saved_gen_counter = self._gen_counter
        evicted_log: list[tuple[ByteCacheItem, int]] = []
        trial_shadow_log: list[tuple[bool, bool, bool, bool]] = []
        cum_loss_H = 0.0
        rolled_back = False
        shadow_dt_s = 0.0

        while True:
            inc_b = self.incremental_bytes(new_item.uid, new_item.obj_type, new_item.size_bytes, new_item.rag_chunks)
            fits = (
                (self.pool_bytes[new_item.obj_type] + inc_b <= self.fixed_pool_quotas[new_item.obj_type])
                if self.policy == "fixed_quota_path_v5"
                else (self.total_bytes + inc_b <= self.budget_bytes)
            )
            if fits:
                break

            cands = [
                it for it in self.items.values()
                if (self.policy != "fixed_quota_path_v5" or it.obj_type == new_item.obj_type)
                and self.releasable_bytes(it) > 0
            ]
            if not cands:
                rolled_back = True
                break

            if self.policy == "unified_lru_v5":
                # Suspended/stale entries evicted first, then oldest LRU
                victim = min(cands, key=lambda it: (0 if (it.suspended or it.known_stale) else 1, it.last_access_step))
                victim_H = 0.0
            else:
                base_active_state = self._active_key_set()
                base_active_uids = base_active_state[0]
                is_full_audit = self.enable_shadow_audit and (self.policy == "unified_path_full_v5")
                use_pclean = self.policy != "unified_path_no_pclean_v5"
                mode = "independent" if self.policy == "unified_independent_v5" else "path"

                best_victim: ByteCacheItem | None = None
                best_density = float("inf")
                best_H = 0.0

                has_resp_inter = False
                best_ind_victim: ByteCacheItem | None = None
                best_ind_density = float("inf")

                has_high_mu = False
                best_nop_victim: ByteCacheItem | None = None
                best_nop_density = float("inf")

                for it in cands:
                    rel_b = self.releasable_bytes(it)
                    if it.suspended or it.known_stale:
                        h_val, rv = 0.0, 0
                        h_ind = 0.0
                        h_nop = 0.0
                    else:
                        lam, p_clean = self._rates_and_pclean(
                            it.uid, now_s, use_pclean=use_pclean, count_coverage=True, item=it
                        )
                        if lam <= 0.0:
                            h_val, rv = 0.0, 0
                            h_ind = 0.0
                            h_nop = 0.0
                        else:
                            g_ms, rv = self._marginal_gain_G(
                                it.uid, it.obj_type, it.rag_chunks,
                                is_present=True, mode=mode, active_state=base_active_state,
                            )
                            h_val = lam * p_clean * g_ms
                            if is_full_audit:
                                t_sh = time.perf_counter()
                                if p_clean < 0.999:
                                    has_high_mu = True
                                h_nop = lam * g_ms
                                rel_q_it = self._relevant_queries_for_item(it.uid, it.obj_type, it.rag_chunks)
                                if it.obj_type in ("act", "rag", "plan") and any(
                                    q.resp_uid in base_active_uids for q in rel_q_it
                                ):
                                    has_resp_inter = True
                                g_ind, _ = self._marginal_gain_G(
                                    it.uid, it.obj_type, it.rag_chunks,
                                    is_present=True, mode="independent", active_state=base_active_state,
                                )
                                h_ind = lam * p_clean * g_ind
                                shadow_dt_s += time.perf_counter() - t_sh
                    self.reval_req_total += rv
                    inv_b = max(1, rel_b)
                    density = h_val / inv_b
                    # Tie-break by oldest last_access_step
                    if (density < best_density - 1e-15) or (
                        abs(density - best_density) <= 1e-15 and (best_victim is None or it.last_access_step < best_victim.last_access_step)
                    ):
                        best_density = density
                        best_victim = it
                        best_H = h_val

                    if is_full_audit:
                        t_sh = time.perf_counter()
                        d_ind = h_ind / inv_b
                        if (d_ind < best_ind_density - 1e-15) or (
                            abs(d_ind - best_ind_density) <= 1e-15 and (best_ind_victim is None or it.last_access_step < best_ind_victim.last_access_step)
                        ):
                            best_ind_density = d_ind
                            best_ind_victim = it

                        d_nop = h_nop / inv_b
                        if (d_nop < best_nop_density - 1e-15) or (
                            abs(d_nop - best_nop_density) <= 1e-15 and (best_nop_victim is None or it.last_access_step < best_nop_victim.last_access_step)
                        ):
                            best_nop_density = d_nop
                            best_nop_victim = it
                        shadow_dt_s += time.perf_counter() - t_sh

                if best_victim is None:
                    rolled_back = True
                    break
                if is_full_audit:
                    t_sh = time.perf_counter()
                    resp_diff = has_resp_inter and (best_ind_victim is not None and best_ind_victim.uid != best_victim.uid)
                    nop_diff = has_high_mu and (best_nop_victim is not None and best_nop_victim.uid != best_victim.uid)
                    if has_resp_inter:
                        self.shadow_audit["resp_vs_intermediate_opportunities"] += 1
                        if resp_diff:
                            self.shadow_audit["resp_vs_intermediate_diff"] += 1
                    if has_high_mu:
                        self.shadow_audit["high_mu_opportunities"] += 1
                        if nop_diff:
                            self.shadow_audit["high_mu_reordered"] += 1
                    trial_shadow_log.append((has_resp_inter, resp_diff, has_high_mu, nop_diff))
                    shadow_dt_s += time.perf_counter() - t_sh
                victim = best_victim
                victim_H = best_H

            orig_gen = victim.generation
            removed = self._remove_item_raw(victim.uid)
            if removed is None:
                rolled_back = True
                break
            evicted_log.append((removed, orig_gen))
            cum_loss_H += victim_H
            self.eviction_steps_total += 1

        if not rolled_back and self.policy != "unified_lru_v5":
            # Step 4: Re-evaluate candidate gain on remaining set M'
            cand_H, rv_c = self._item_unit_time_value_H(
                new_item.uid, new_item.obj_type, new_item.rag_chunks, now_s,
                is_present=False, count_coverage=True, item=new_item,
            )
            self.reval_req_total += rv_c
            if cand_H <= cum_loss_H:
                rolled_back = True

        if rolled_back:
            # Rollback trial evictions cleanly, restoring original resp_pool order & generations
            for rem, orig_gen in reversed(evicted_log):
                self._add_item_raw(rem)
                rem.generation = orig_gen
            self._gen_counter = saved_gen_counter
            if self.resp_pool:
                for rk in saved_resp_order:
                    if rk in self.resp_pool:
                        self.resp_pool.move_to_end(rk)
            self.trial_rollbacks_total += 1
            self._assert_budget()
            algo_dt_s = max(0.0, (time.perf_counter() - t_algo0) - shadow_dt_s)
            self.mgmt_overhead_ms_total += algo_dt_s * 1000.0
            self.shadow_audit_overhead_ms_total += shadow_dt_s * 1000.0
            return False

        self.committed_eviction_steps_total += len(evicted_log)
        if self.enable_shadow_audit:
            t_shc = time.perf_counter()
            self.shadow_audit["committed_eviction_steps"] += len(evicted_log)
            for h_resp, d_resp, h_mu, d_mu in trial_shadow_log:
                if h_resp:
                    self.shadow_audit["committed_resp_vs_intermediate_opportunities"] += 1
                    if d_resp:
                        self.shadow_audit["committed_resp_vs_intermediate_diff"] += 1
                if h_mu:
                    self.shadow_audit["committed_high_mu_opportunities"] += 1
                    if d_mu:
                        self.shadow_audit["committed_high_mu_reordered"] += 1
            shadow_dt_s += time.perf_counter() - t_shc

        self._step += 1
        new_item.last_access_step = self._step
        new_item.last_access_ts_s = now_s
        self._add_item_raw(new_item)
        self._assert_budget()
        algo_dt_s = max(0.0, (time.perf_counter() - t_algo0) - shadow_dt_s)
        self.mgmt_overhead_ms_total += algo_dt_s * 1000.0
        self.shadow_audit_overhead_ms_total += shadow_dt_s * 1000.0
        return True

    def on_update_event(self, event_id: str, doc_id: str, changed_chunks: set[str], ts_s: float) -> dict[str, int]:
        """Handle update arrival: suspend/invalidate affected resp and rag entries."""
        t0 = time.perf_counter()
        self._observe_ts(ts_s)
        stale_resp_uids: list[tuple[str, Any]] = []
        confirmed_resp = 0
        pending_resp = 0
        for uid, it in list(self.items.items()):
            if it.obj_type == "resp" and it.resp_entry is not None:
                if doc_id in it.resp_entry.doc_ids:
                    it.suspended = True
                    it.known_stale = True
                    it.resp_entry.suspended = True
                    it.resp_entry.known_stale = True
                    if (not changed_chunks) or bool(changed_chunks & it.resp_entry.chunk_ids):
                        confirmed_resp += 1
                        self.record_confirmed_invalidation(event_id, uid, ts_s)
                        stale_resp_uids.append(uid)
                    else:
                        pending_resp += 1

        # Remove confirmed-invalidated resp entries per Section 1.3.1 / Exp 2 protocol
        for uid in stale_resp_uids:
            self._remove_item_raw(uid)

        # Invalidate RAG bundles referencing changed chunks (or all chunks of doc_id if chunk ids unknown)
        stale_rag_uids: list[tuple[str, Any]] = []
        if changed_chunks:
            for c in changed_chunks:
                bc = _chunk_base_id(c)
                for bkey in list(self._inv_chunk_by_id.get(bc, set())):
                    ruid = ("rag", bkey)
                    if ruid in self.items:
                        self.record_confirmed_invalidation(event_id, ruid, ts_s)
                        stale_rag_uids.append(ruid)
        else:
            doc_prefix = f"{doc_id}#"
            for uid, it in list(self.items.items()):
                if it.obj_type == "rag" and any(
                    _chunk_base_id(rc) == doc_id or _chunk_base_id(rc).startswith(doc_prefix)
                    for rc in it.rag_chunks
                ):
                    self.record_confirmed_invalidation(event_id, uid, ts_s)
                    stale_rag_uids.append(uid)
        unique_stale_rag = set(stale_rag_uids)
        for ruid in unique_stale_rag:
            self._remove_item_raw(ruid)
        self.stale_rag_removed_total += len(unique_stale_rag)

        # Track dependency-level confirmed invalidations across full observable horizon (deduplicated per event_id)
        eid_s = str(event_id)
        if changed_chunks:
            for c in changed_chunks:
                bc = _chunk_base_id(c)
                clst = self._chunk_inv_events[bc]
                if not clst or clst[-1][1] != eid_s:
                    clst.append((ts_s, eid_s))
        else:
            dlst = self._doc_inv_events[doc_id]
            if not dlst or dlst[-1][1] != eid_s:
                dlst.append((ts_s, eid_s))

        self._assert_budget()
        self.mgmt_overhead_ms_total += (time.perf_counter() - t0) * 1000.0
        return {"confirmed_resp_removed": len(stale_resp_uids), "pending_resp": pending_resp, "stale_rag_removed": len(unique_stale_rag)}

    def purge_superseded_snapshot(self, event_id: str, active_snap: str, ts_s: float) -> int:
        removed = 0
        for uid, it in list(self.items.items()):
            if it.obj_type in ("resp", "act") and it.snapshot != active_snap:
                self.record_confirmed_invalidation(event_id, uid, ts_s)
                self._remove_item_raw(uid)
                removed += 1
        self._assert_budget()
        return removed


def calibrate_v5_byte_budget(
    bundle: DatasetBundle,
    val_stream_name: str = "v1_val_2",
    budget_fraction: float = 0.25,
    *,
    model_slot: str = "gemma-4-26b-a4b",
    rag_mode: str = "gpu_100k",
    act_mode: str = "prod_c1",
    d_slo_ms: float | None = 6738.67,
    reuse_policy: ReusePolicy | None = None,
    calibration_trace: list[tuple] | None = None,
) -> dict[str, Any]:
    """Calibrate B_max as `budget_fraction` of peak live resident working-set bytes on `v1_val_2`."""
    raws = bundle.get_stream(val_stream_name)
    updates = bundle.get_updates(val_stream_name)
    wl_req = bundle.req_whitelist_with_obs
    plan_enabler = PlanSlotBindEnabler(cap=256, acts_by_key=bundle.acts_by_key)

    # Cumulative deduplicated accounting kept for transparency/comparison
    upd_events = sorted(((parse_iso_ts(u["timestamp"]), idx, u) for idx, u in enumerate(updates)), key=lambda x: (x[0], x[1]))
    doc_sys_ver: dict[str, int] = defaultdict(lambda: 1)
    u_idx = 0

    seen_resp: dict[Any, int] = {}
    seen_plan: dict[Any, int] = {}
    seen_act: dict[Any, int] = {}
    seen_rag_meta: dict[Any, int] = {}
    seen_chunks: dict[str, int] = {}

    for r_raw in raws:
        ts_s = parse_iso_ts(r_raw["timestamp"])
        while u_idx < len(upd_events) and upd_events[u_idx][0] <= ts_s:
            _, _, u = upd_events[u_idx]
            doc_sys_ver[u["doc_id"]] = max(doc_sys_ver[u["doc_id"]] + 1, int(u["new_ver"]))
            u_idx += 1

        req_onl = OnlineViewGuard(
            "request_stream",
            r_raw,
            wl_req,
            extra_online={"query_emb": bundle.emb_map[r_raw["query_text"]]},
        )
        snap = req_onl["snapshot"]["index"]
        objs = frozenset(req_onl["obj_types"])
        rag_chunks, obs_doc_ids, obs_chunk_ids = bundle.online_retriever.observe_for_request(
            req_onl, snap, doc_sys_ver=doc_sys_ver
        )
        dep_ver_sig = tuple(sorted((d, doc_sys_ver[d]) for d in obs_doc_ids))

        rk = (req_onl["query_text"], req_onl["permission"], snap, dep_ver_sig)
        if rk not in seen_resp:
            seen_resp[rk] = estimate_resp_bytes(req_onl["query_text"], obs_doc_ids, obs_chunk_ids)

        if "plan" in objs:
            pk = (plan_enabler.canonical_plan_key(req_onl), req_onl["domain"])
            if pk not in seen_plan:
                seen_plan[pk] = estimate_plan_bytes(pk)

        if "act" in objs:
            ak = (req_onl["act_key"], req_onl["permission"], snap)
            if ak not in seen_act:
                seen_act[ak] = estimate_act_bytes(ak)

        if "rag" in objs and rag_chunks:
            bg_key = (rag_chunks, snap)
            if bg_key not in seen_rag_meta:
                seen_rag_meta[bg_key] = estimate_rag_bundle_meta_bytes(rag_chunks)
            for c in rag_chunks:
                if c not in seen_chunks:
                    seen_chunks[c] = estimate_chunk_bytes(c)

    bytes_by_pool = {
        "resp": sum(seen_resp.values()),
        "plan": sum(seen_plan.values()),
        "act": sum(seen_act.values()),
        "rag": sum(seen_rag_meta.values()) + sum(seen_chunks.values()),
    }
    total_dedup_bytes = sum(bytes_by_pool.values())

    # Run unbounded simulation strictly on `v1_val_2` to measure actual concurrent live peak working set
    unbounded_lock = {
        "budget_bytes": 10**9,
        "fixed_pool_quotas_bytes": {"resp": 10**9, "plan": 10**9, "act": 10**9, "rag": 10**9},
    }
    val_unbounded = run_v5_byte_simulation(
        bundle,
        stream_name=val_stream_name,
        policy="unified_lru_v5",
        budget_lock=unbounded_lock,
        model_slot=model_slot,
        rag_mode=rag_mode,
        act_mode=act_mode,
        seed=42,
        d_slo_ms=d_slo_ms,
        reuse_policy=reuse_policy,
        outcomes=calibration_trace,
    )
    peak_live_total_bytes = int(val_unbounded["peak_total_bytes"])
    peak_live_pool_bytes = {k: int(v) for k, v in val_unbounded["peak_pool_bytes"].items()}

    budget_bytes = max(4096, int(round(peak_live_total_bytes * float(budget_fraction))))

    # Largest-remainder allocation from `peak_live_pool_bytes` summing strictly to `budget_bytes`
    peak_pool_sum = max(1, sum(peak_live_pool_bytes.values()))
    exact_shares = {k: (peak_live_pool_bytes[k] / peak_pool_sum) * budget_bytes for k in peak_live_pool_bytes}
    fixed_quotas = {k: int(math.floor(v)) for k, v in exact_shares.items()}
    rem = budget_bytes - sum(fixed_quotas.values())
    order = sorted(peak_live_pool_bytes.keys(), key=lambda k: (exact_shares[k] - fixed_quotas[k], k), reverse=True)
    for k in order[:rem]:
        fixed_quotas[k] += 1
    assert sum(fixed_quotas.values()) == budget_bytes

    return {
        "validation_stream": val_stream_name,
        "budget_fraction": float(budget_fraction),
        "calibration_basis": "peak_live_resident_bytes",
        "peak_live_total_bytes": peak_live_total_bytes,
        "peak_live_pool_bytes": peak_live_pool_bytes,
        "dedup_counts": {
            "resp": len(seen_resp),
            "plan": len(seen_plan),
            "act": len(seen_act),
            "rag_bundles": len(seen_rag_meta),
            "rag_unique_chunks": len(seen_chunks),
        },
        "dedup_bytes_by_pool": bytes_by_pool,
        "total_dedup_bytes": total_dedup_bytes,
        "budget_bytes": budget_bytes,
        "fixed_pool_quotas_bytes": fixed_quotas,
    }


def run_v5_byte_simulation(
    bundle: DatasetBundle,
    *,
    stream_name: str,
    policy: str,
    budget_lock: dict[str, Any],
    model_slot: str = "gemma-4-26b-a4b",
    rag_mode: str = "gpu_100k",
    act_mode: str = "prod_c1",
    seed: int = 42,
    d_slo_ms: float | None = 6738.67,
    enable_shadow_audit: bool = True,
    observations: dict | None = None,
    reuse_policy: ReusePolicy | None = None,
    outcomes: list[tuple] | None = None,
    call_trace: dict | None = None,
) -> dict[str, Any]:
    """Byte-budget replay. Omitting reuse_policy preserves the historical gate."""
    if policy not in VALID_EXP2_POLICIES:
        raise ValueError(f"Unsupported Exp 2 policy: {policy!r}")

    cost = load_cost_profile(model_slot, rag_mode, act_mode)
    raws = bundle.get_stream(stream_name)
    updates_list = bundle.get_updates(stream_name)
    wl_req = bundle.req_whitelist_with_obs
    wl_upd = bundle.whitelists["update_events"]
    inv = InvariantChecker()

    c1 = RiskGateC1(
        mode="lightweight_feedback_v5",
        sim_threshold=0.88,
        risk_budget=0.03,
        tau_cls=0.94,
    )
    plan_enabler = PlanSlotBindEnabler(cap=128, acts_by_key=bundle.acts_by_key)
    cache_type = UnifiedByteCache
    if policy in GDSF_POLICIES:
        from .gdsf import GDSF
        cache_type = GDSF
    cache = cache_type(
        budget_bytes=int(budget_lock["budget_bytes"]),
        policy=policy,
        cost=cost,
        fixed_pool_quotas=budget_lock["fixed_pool_quotas_bytes"],
        enable_shadow_audit=enable_shadow_audit,
    )

    act_queue = MGKPoolQueue(
        k_servers=cost.act_pool_size,
        full_load_svc_mult=cost.act_sql_contention_mult,
        bg_queue_mode="preemptible_idle",
    )
    llm_queue = LLMConcurrencyQueue(
        cost.llm_conc_mean_ms,
        max_active=16,
        bg_queue_mode="preemptible_idle",
    )
    eff_d_slo_ms = float(d_slo_ms) if d_slo_ms is not None else cost.default_d_slo_ms()
    def record_outcome(**kw):
        previous = evaluator.unsafe_reuses
        evaluator.record_request_outcome(**kw)
        if observations is not None:
            key = kw["r_raw"]["req_id"]
            if key in observations:
                raise ValueError(f"Duplicate request {key}")
            observations[key] = (kw["fg_ms"], kw["hit_kind"], int(evaluator.accurate_flags[-1]),
                                 evaluator.unsafe_reuses - previous)

    evaluator = OfflineEvaluator(
        bundle=bundle,
        model_slot=model_slot,
        cost=cost,
        d_slo_ms=eff_d_slo_ms,
        updates_for_truth=updates_list,
    )
    evaluator.outcomes = outcomes
    notices: dict[str, int] = defaultdict(int)

    eq = DeterministicEventQueue()
    for idx, r in enumerate(raws):
        t_s = parse_iso_ts(r["timestamp"])
        eq.push(t_s, PRIO_REQ_ARRIVAL, idx, r["req_id"], ("REQ", idx))
    for uidx, u in enumerate(updates_list):
        t_s = parse_iso_ts(u["timestamp"])
        eq.push(t_s, PRIO_UPDATE_NOTIFY, uidx, u["event_id"], ("UPD", u))

    sys_epoch = 0
    doc_sys_ver: dict[str, int] = defaultdict(lambda: 1)
    store_seq_counter = 0
    current_active_snap: str | None = None

    resp_exact_hits = 0
    resp_sem_hits = 0
    plan_hits = 0
    plan_eligible = 0
    rag_hits = 0
    rag_eligible = 0
    rag_partial_fails = 0
    act_hits = 0
    act_eligible = 0
    fg_tokens_nocache = 0.0
    fg_tokens_used = 0.0
    first_req_t_s: float | None = None
    last_req_finish_t_s = 0.0

    def _commit_fg_wb(
        *,
        req_onl_data: dict[str, Any],
        r_raw_ref: dict[str, Any],
        start_raw_ts_s: float,
        finish_ts_s: float,
        diff_lbl: str,
        src_doc_vers: dict[str, int],
        src_snap: str,
        plan_admit_req: OnlineViewGuard | None,
        rag_admit_info: tuple[Any, frozenset[str], str] | None,
        act_admit_info: tuple[Any, str] | None,
    ) -> None:
        nonlocal store_seq_counter
        if current_active_snap is not None and src_snap != current_active_snap:
            return
        if not all(doc_sys_ver[d] == v for d, v in src_doc_vers.items()):
            return

        if plan_admit_req is not None:
            plan_enabler.admit_template(plan_admit_req)
            pk = req_onl_data["plan_key"]
            p_item = ByteCacheItem(
                uid=("plan", pk), obj_type="plan", key=pk,
                size_bytes=estimate_plan_bytes(pk), snapshot=src_snap,
            )
            cache.admit_or_replace(p_item, finish_ts_s)

        if rag_admit_info is not None:
            bkey, rchunks, rsnap = rag_admit_info
            if rchunks:
                r_item = ByteCacheItem(
                    uid=("rag", bkey), obj_type="rag", key=bkey,
                    size_bytes=estimate_rag_bundle_meta_bytes(rchunks),
                    snapshot=rsnap, rag_chunks=rchunks,
                )
                cache.admit_or_replace(r_item, finish_ts_s)

        if act_admit_info is not None:
            ak, asnap = act_admit_info
            a_item = ByteCacheItem(
                uid=("act", ak), obj_type="act", key=ak,
                size_bytes=estimate_act_bytes(ak), snapshot=asnap,
            )
            cache.admit_or_replace(a_item, finish_ts_s)

        store_seq_counter += 1
        entry = RespCacheEntry(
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
        r_item = ByteCacheItem(
            uid=("resp", req_onl_data["resp_key"]),
            obj_type="resp",
            key=req_onl_data["resp_key"],
            size_bytes=estimate_resp_bytes(
                req_onl_data["query_text"], req_onl_data["obs_doc_ids"], req_onl_data["obs_chunk_ids"]
            ),
            snapshot=src_snap,
            resp_entry=entry,
            doc_ids=req_onl_data["obs_doc_ids"],
        )
        if cache.admit_or_replace(r_item, finish_ts_s):
            evaluator.on_store_entry(entry, r_raw_ref, start_raw_ts_s, diff_lbl)

    while len(eq) > 0:
        ev_t_s, _, rid, _, payload = eq.pop()
        kind = payload[0]

        if kind == "FG_RES":
            continue

        if kind == "FG_STAGE":
            _, st_name, rctx = payload
            objs_s = rctx["objs"]
            if call_trace is not None and st_name in ("rag", "act", "resp"):
                rctx[st_name + "_start"] = ev_t_s
            if st_name == "plan":
                if "plan" in objs_s:
                    plan_eligible += 1
                    p_key = rctx["plan_key"]
                    req_o = rctx["req_onl"]
                    if p_key in cache.plan_keys:
                        p_ok, p_ov = plan_enabler.try_bind(req_o)
                        if p_ok:
                            plan_hits += 1
                            cache.record_access_hit(("plan", p_key), ev_t_s)
                            eq.push(ev_t_s + p_ov / 1000.0, PRIO_FG_ACQUIRE, rid, f"fg_rag_{rid}", ("FG_STAGE", "rag", rctx))
                        else:
                            rctx["plan_admit_req"] = req_o
                            eq.push(ev_t_s + p_ov / 1000.0, PRIO_FG_ACQUIRE, rid, f"fg_pllm_{rid}", ("FG_STAGE", "plan_llm", rctx))
                    else:
                        rctx["plan_admit_req"] = req_o
                        eq.push(ev_t_s, PRIO_FG_ACQUIRE, rid, f"fg_pllm_{rid}", ("FG_STAGE", "plan_llm", rctx))
                else:
                    eq.push(ev_t_s, PRIO_FG_ACQUIRE, rid, f"fg_rag_{rid}", ("FG_STAGE", "rag", rctx))
                continue

            if st_name == "plan_llm":
                fg_tokens_used += cost.token_mean_plan
                w_ms, _, _ = llm_queue.submit(ev_t_s * 1000.0, cost.plan_gen_ms)
                rctx["llm_wait_ms"] += w_ms
                fn_s = max(ev_t_s, llm_queue.last_finish_ms / 1000.0)
                eq.push(fn_s, PRIO_FG_ACQUIRE, rid, f"fg_rag_{rid}", ("FG_STAGE", "rag", rctx))
                continue

            if st_name == "rag":
                if "rag" in objs_s:
                    rag_eligible += 1
                    rchunks = rctx["rag_chunks"]
                    if cache.has_rag_complete(rchunks):
                        rag_hits += 1
                        cache.record_rag_chunk_hit(rchunks, rctx["rag_bundle_key"], ev_t_s)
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
                    if a_key in cache.act_keys:
                        act_hits += 1
                        cache.record_access_hit(("act", a_key), ev_t_s)
                        eq.push(ev_t_s + cost.act_reuse_hit_ms / 1000.0, PRIO_FG_ACQUIRE, rid, f"fg_resp_{rid}", ("FG_STAGE", "resp", rctx))
                    else:
                        rctx["act_admit_info"] = (a_key, rctx["snap"])
                        eq.push(ev_t_s + cost.act_stale_fallback_ms / 1000.0, PRIO_FG_ACQUIRE, rid, f"fg_aex_{rid}", ("FG_STAGE", "act_exec", rctx))
                else:
                    eq.push(ev_t_s, PRIO_FG_ACQUIRE, rid, f"fg_resp_{rid}", ("FG_STAGE", "resp", rctx))
                continue

            if st_name == "act_exec":
                diff_s = rctx["diff"]
                req_o = rctx["req_onl"]
                if act_mode != "local_sqlite" and bundle.act_emp_by_diff.get(diff_s):
                    emp_pool = bundle.act_emp_by_diff[diff_s]
                    h_act = hashlib.blake2b(f"{seed}|{req_o['req_id']}|act".encode("utf-8"), digest_size=8).digest()
                    act_svc = emp_pool[int.from_bytes(h_act, "big") % len(emp_pool)]
                else:
                    act_svc = cost.act_exec_by_diff_p50.get(diff_s, cost.act_exec_p50_ms)
                w_ms, _ = act_queue.submit(ev_t_s * 1000.0, act_svc)
                rctx["act_wait_ms"] += w_ms
                fn_s = max(ev_t_s, act_queue.last_finish_ms / 1000.0)
                eq.push(fn_s, PRIO_FG_ACQUIRE, rid, f"fg_resp_{rid}", ("FG_STAGE", "resp", rctx))
                continue

            # st_name == "resp"
            fg_tokens_used += cost.token_mean_resp
            w_ms, _, _ = llm_queue.submit(ev_t_s * 1000.0, cost.resp_gen_ms)
            rctx["llm_wait_ms"] += w_ms
            finish_sim_t_s = max(ev_t_s, llm_queue.last_finish_ms / 1000.0)
            fg_ms_fin = max(0.0, (finish_sim_t_s - rctx["start_sim_t_s"]) * 1000.0)
            req_o = rctx["req_onl"]
            raw_ts_fin = rctx["raw_ts_s"]
            if call_trace is not None:
                call_trace[req_o["req_id"]] = (
                    int(rctx["plan_admit_req"] is not None),
                    int(rctx["rag_admit_info"] is not None),
                    int(rctx["act_admit_info"] is not None),
                    rctx["llm_wait_ms"], rctx["act_wait_ms"],
                    (rctx["rag_start"] - rctx["start_sim_t_s"]) * 1000,
                    (rctx["act_start"] - rctx["rag_start"]) * 1000,
                    (rctx["resp_start"] - rctx["act_start"]) * 1000,
                    (finish_sim_t_s - rctx["resp_start"]) * 1000,
                )
            wb_payload = {
                "req_onl_data": {
                    "reuse_stamp": rctx["reuse_stamp"],
                    "resp_key": rctx["resp_key"],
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
                "finish_ts_s": finish_sim_t_s,
                "diff_lbl": rctx["diff"],
                "src_doc_vers": rctx["src_doc_vers_fg"],
                "src_snap": rctx["snap"],
                "plan_admit_req": rctx["plan_admit_req"],
                "rag_admit_info": rctx["rag_admit_info"],
                "act_admit_info": rctx["act_admit_info"],
            }
            eq.push(finish_sim_t_s, PRIO_FG_FINISH, rid, f"fin_{req_o['req_id']}", ("REQ_FINISH", fg_ms_fin, wb_payload, None))
            inv.check_billing_once(req_o["req_id"], fg_ms_fin)
            last_req_finish_t_s = max(last_req_finish_t_s, finish_sim_t_s)
            record_outcome(
                r_raw=rctx["r_raw"], raw_ts_s=raw_ts_fin, diff=rctx["diff"], hit_kind="miss",
                served_entry=None, fg_ms=fg_ms_fin, act_wait_ms=rctx["act_wait_ms"], llm_wait_ms=rctx["llm_wait_ms"],
            )
            continue

        if kind == "UPD":
            u_raw = payload[1]
            u_online = OnlineViewGuard("update_events", u_raw, wl_upd)
            if reuse_policy and reuse_policy.budget is not None:
                notices[u_online["domain"]] += 1
            sys_epoch += 1
            doc_id = u_online["doc_id"]
            doc_sys_ver[doc_id] = max(doc_sys_ver[doc_id] + 1, int(u_online["new_ver"]))
            changed_chunks = set(u_online["changed_chunk_ids"])
            cache.on_update_event(u_online["event_id"], doc_id, changed_chunks, ev_t_s)
            continue

        if kind == "REQ_FINISH":
            _, _, wb_payload, fb_payload = payload
            if wb_payload is not None:
                _commit_fg_wb(**wb_payload)
            if fb_payload is not None:
                fb_dom, fb_cid, fb_epoch, fb_ok = fb_payload
                if fb_ok is not None:
                    c1.record_feedback(fb_dom, fb_cid, fb_epoch, bool(fb_ok))
            continue

        # REQ arrival
        idx = payload[1]
        r_raw = raws[idx]
        req_onl = OnlineViewGuard(
            "request_stream", r_raw, wl_req, extra_online={"query_emb": bundle.emb_map[r_raw["query_text"]]}
        )
        raw_ts_s = parse_iso_ts(req_onl["timestamp"])
        inv.check_request_snapshot(raw_ts_s, parse_iso_ts(req_onl["snapshot"]["as_of"]))
        if first_req_t_s is None:
            first_req_t_s = ev_t_s

        snap = req_onl["snapshot"]["index"]
        if current_active_snap is not None and snap != current_active_snap:
            cache.purge_superseded_snapshot(f"snap_{snap}", snap, ev_t_s)
        current_active_snap = snap

        objs = frozenset(req_onl["obj_types"])
        diff = bundle.task_difficulty(req_onl)
        online_cid = c1.assign_cluster(req_onl)
        resp_key = (req_onl["query_text"], req_onl["permission"], snap)
        plan_key = plan_enabler.canonical_plan_key(req_onl) if "plan" in objs else (req_onl["domain"], "none")
        act_key = (req_onl["act_key"], req_onl["permission"], snap)

        rag_chunks, obs_doc_ids, obs_chunk_ids = bundle.online_retriever.observe_for_request(
            req_onl, snap, doc_sys_ver=doc_sys_ver
        )
        rag_bundle_key = (rag_chunks if rag_chunks else req_onl["req_id"], snap)

        fg_tokens_nocache += cost.token_mean_resp + (cost.token_mean_plan if "plan" in objs else 0.0)
        fg_ms = 0.0
        hit_kind = "miss"
        served_entry: RespCacheEntry | None = None
        hit_resp = False

        stamp, earliest = 0.0, -math.inf
        if reuse_policy:
            domain = req_onl["domain"]
            stamp, earliest = reuse_policy.window(domain, raw_ts_s, notices[domain])
        exact_entry = cache.resp_pool.get(resp_key)
        if exact_entry is not None and exact_entry.reuse_stamp >= earliest and c1.hard_valid(
            req_onl["permission"], exact_entry.permission, snap, exact_entry.snapshot,
            exact_entry.known_stale, exact_entry.suspended,
        ):
            inv.check_known_stale(exact_entry.known_stale)
            hit_resp = True
            hit_kind = "exact"
            served_entry = exact_entry
            resp_exact_hits += 1
            fg_ms += cost.resp_exact_hit_ms
            cache.record_access_hit(("resp", resp_key), ev_t_s)

        if not hit_resp:
            evaluator.check_sem_opportunity(r_raw, raw_ts_s, list(cache.resp_pool.values()))

        fb_payload = None
        best_entry: RespCacheEntry | None = None
        if not hit_resp and cache.resp_pool:
            best_sim = -1.0
            q_vec: np.ndarray = req_onl["query_emb"]
            for cand in cache.resp_pool.values():
                if cand.domain != req_onl["domain"] or cand.snapshot != snap or cand.known_stale or cand.suspended:
                    continue
                if cand.reuse_stamp < earliest:
                    continue
                if PERM_RANK.get(req_onl["permission"], 1) < PERM_RANK.get(cand.permission, 1):
                    continue
                sim = float(np.dot(q_vec, cand.query_emb))
                if sim > best_sim:
                    best_sim = sim
                    best_entry = cand

            if best_entry is not None and best_sim >= 0.88:
                gain_est = cost.full_nocache_ms(objs, diff) - cost.resp_sem_hit_ms
                subject_match = None
                if reuse_policy and reuse_policy.subject:
                    subject_match = verify_lightweight_subject_consistency(
                        req_onl, best_entry.query_text, best_entry.domain
                    )
                allowed, _ = c1.allow_semantic_reuse(
                    req_onl, online_cid, best_sim, sys_epoch, gain_est,
                    candidate_query_text=best_entry.query_text, candidate_domain=best_entry.domain,
                    subject_match=subject_match,
                )
                if allowed:
                    inv.check_known_stale(best_entry.known_stale)
                    hit_resp = True
                    hit_kind = "semantic"
                    served_entry = best_entry
                    resp_sem_hits += 1
                    fg_ms += cost.resp_sem_hit_ms
                    cache.record_access_hit(("resp", best_entry.key), ev_t_s)
                    lw_ok = subject_match if reuse_policy and reuse_policy.subject else verify_lightweight_subject_consistency(
                        req_onl, best_entry.query_text, best_entry.domain
                    )
                    fb_payload = (req_onl["domain"], online_cid, sys_epoch, lw_ok)
                else:
                    fg_ms += cost.resp_sem_fallback_ms

        # Record online request rates and Q_rep AFTER resp lookup so semantic hits credit best_entry.key
        eff_resp_key = best_entry.key if (hit_resp and hit_kind == "semantic" and best_entry is not None) else resp_key
        cache.record_rate_request(("resp", eff_resp_key), ev_t_s)
        if "plan" in objs:
            cache.record_rate_request(("plan", plan_key), ev_t_s)
        if "rag" in objs and rag_chunks:
            cache.record_rate_request(("rag", rag_bundle_key), ev_t_s)
        if "act" in objs:
            cache.record_rate_request(("act", act_key), ev_t_s)

        cache.record_q_rep(
            QRepByteItem(
                req_id=req_onl["req_id"], snapshot=snap, difficulty=diff, objs=objs,
                resp_uid=("resp", eff_resp_key),
                plan_uid=("plan", plan_key) if "plan" in objs else None,
                rag_uid=("rag", rag_bundle_key) if ("rag" in objs and rag_chunks) else None,
                rag_chunks=rag_chunks if "rag" in objs else frozenset(),
                act_uid=("act", act_key) if "act" in objs else None,
                ts_s=ev_t_s,
                resp_miss_at_arrival=not hit_resp,
                t0_ms=cost.full_nocache_ms(objs, diff),
                act_exec_ms=cost.act_exec_by_diff_p50.get(diff, cost.act_exec_p50_ms),
                has_plan="plan" in objs,
                has_rag="rag" in objs,
                has_act="act" in objs,
            )
        )

        if not hit_resp:
            rctx = {
                "rid": rid, "r_raw": r_raw, "req_onl": req_onl, "raw_ts_s": raw_ts_s,
                "reuse_stamp": stamp,
                "start_sim_t_s": ev_t_s, "diff": diff, "objs": objs,
                "resp_key": resp_key, "plan_key": plan_key, "act_key": act_key,
                "snap": snap, "online_cid": online_cid,
                "obs_doc_ids": obs_doc_ids, "obs_chunk_ids": obs_chunk_ids,
                "rag_bundle_key": rag_bundle_key, "rag_chunks": rag_chunks,
                "src_doc_vers_fg": {d: doc_sys_ver[d] for d in obs_doc_ids},
                "act_wait_ms": 0.0, "llm_wait_ms": 0.0,
                "plan_admit_req": None, "rag_admit_info": None, "act_admit_info": None,
            }
            eq.push(ev_t_s + fg_ms / 1000.0, PRIO_FG_ACQUIRE, rid, f"fg_plan_{rid}", ("FG_STAGE", "plan", rctx))
            continue

        fin_t = ev_t_s + fg_ms / 1000.0
        eq.push(fin_t, PRIO_FG_FINISH, rid, f"fin_{req_onl['req_id']}", ("REQ_FINISH", fg_ms, None, fb_payload))
        inv.check_billing_once(req_onl["req_id"], fg_ms)
        last_req_finish_t_s = max(last_req_finish_t_s, fin_t)
        record_outcome(
            r_raw=r_raw, raw_ts_s=raw_ts_s, diff=diff, hit_kind=hit_kind,
            served_entry=served_entry, fg_ms=fg_ms, act_wait_ms=0.0, llm_wait_ms=0.0,
        )

    n_req = len(raws)
    fg_lats = evaluator.fg_latencies_ms
    acc_cnt = sum(evaluator.accurate_flags)
    paired_diffs = [float(b - a) for b, a in zip(evaluator.base_accurate_flags, evaluator.accurate_flags)]
    delta_acc_ucb_pct = 100.0 * paired_cluster_bootstrap_ucb(
        evaluator.eval_cluster_ids, paired_diffs, n_boot=500, seed=seed
    )
    obs_window_s = max(1e-6, last_req_finish_t_s - (first_req_t_s or 0.0))

    return {
        "stream": stream_name,
        "policy": policy,
        **({"gdsf_checks": cache.audit()} if policy in GDSF_POLICIES else {}),
        "budget_bytes": cache.budget_bytes,
        "peak_total_bytes": cache.peak_total_bytes,
        "peak_pool_bytes": dict(cache.peak_pool_bytes),
        "final_total_bytes": cache.total_bytes,
        "final_pool_bytes": dict(cache.pool_bytes),
        "n_requests": n_req,
        "obs_window_s": round(obs_window_s, 3),
        "fg_mean_ms": round(statistics.fmean(fg_lats), 2),
        "fg_p50_ms": round(_pct(fg_lats, 50), 2),
        "fg_p95_ms": round(_pct(fg_lats, 95), 2),
        "act_queue_wait_mean_ms": round(statistics.fmean(evaluator.act_waits_ms), 2),
        "llm_queue_wait_mean_ms": round(statistics.fmean(evaluator.llm_waits_ms), 2),
        "accuracy_pct": round(100.0 * acc_cnt / max(1, n_req), 3),
        "delta_acc_ucb_pct": round(delta_acc_ucb_pct, 3),
        "known_stale_hit_rate_pct": round(100.0 * inv.known_stale_hits / max(1, n_req), 4),
        "silent_stale_hit_rate_pct": round(100.0 * evaluator.silent_stale_hits / max(1, n_req), 4),
        "unsafe_reuse_rate_pct": round(100.0 * evaluator.unsafe_reuses / max(1, n_req), 4),
        "resp_exact_hit_rate_pct": round(100.0 * resp_exact_hits / max(1, n_req), 3),
        "resp_sem_hit_rate_pct": round(100.0 * resp_sem_hits / max(1, n_req), 3),
        "plan_hit_rate_pct": round(100.0 * plan_hits / max(1, plan_eligible), 3),
        "rag_bundle_hit_rate_pct": round(100.0 * rag_hits / max(1, rag_eligible), 3),
        "act_hit_rate_pct": round(100.0 * act_hits / max(1, act_eligible), 3),
        "rag_partial_block_fail_rate_pct": round(100.0 * rag_partial_fails / max(1, rag_eligible), 3),
        "token_saving_pct": round(100.0 * (1.0 - fg_tokens_used / max(1e-6, fg_tokens_nocache)), 3),
        "calls": {
            "plan_llm_calls": plan_eligible - plan_hits,
            "rag_calls": rag_eligible - rag_hits,
            "act_calls": act_eligible - act_hits,
            "resp_llm_calls": n_req - resp_exact_hits - resp_sem_hits,
        },
        "scheduler_mgmt": {
            "trial_admissions": cache.trial_admissions_total,
            "trial_rollbacks": cache.trial_rollbacks_total,
            "eviction_steps": cache.eviction_steps_total,
            "committed_eviction_steps": cache.committed_eviction_steps_total,
            "reval_req_total": cache.reval_req_total,
            "mgmt_overhead_ms_total": round(cache.mgmt_overhead_ms_total, 2),
            "shadow_audit_overhead_ms_total": round(cache.shadow_audit_overhead_ms_total, 2),
            "stale_rag_removed_total": cache.stale_rag_removed_total,
            "pclean_observed_coverage_pct": (
                round(100.0 * cache.pclean_observed_total / cache.pclean_scored_total, 3)
                if cache.pclean_scored_total > 0
                else 0.0
            ),
        },
        "shadow_audit": dict(cache.shadow_audit),
    }
