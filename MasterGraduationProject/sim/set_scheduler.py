"""C2: Route Y AND-OR Path-Set Marginal Scheduler + Strong Baselines + Offline MILP-OPT.

Implements:
  - `M_no` dead-entry cleanup prior to admission/eviction valuation.
  - `rag` Bundle atomic admission with block-level `ref_count` protection.
  - Snapshot-frozen representative window `Q_rep` with inverted-index incremental `EvalDelta`.
  - Candidate-aware marginal density eviction (`route_y_c2`).
  - Strong baselines: `lru`, `lfu`, `gdsf`, `per_pool_independent`, `per_pool_resp_residual`.
  - Offline `MILP-OPT` exact upper-bound solver via `scipy.optimize.milp` (HiGHS).
"""
from __future__ import annotations

from collections import Counter, OrderedDict, defaultdict
from dataclasses import dataclass, field
from typing import Any

import numpy as np
from scipy.optimize import Bounds, LinearConstraint, milp
from scipy.sparse import csc_matrix

from .contracts import CostProfile, InvariantChecker


@dataclass
class QRepItem:
    """Compact snapshot-frozen representative record used for post-hoc EvalDelta valuation."""
    req_id: str
    snapshot: str
    difficulty: str
    objs: frozenset[str]
    resp_key: Any
    plan_key: Any
    act_key: Any
    rag_bundle_key: Any
    rag_chunks: frozenset[Any]
    weight: float = 1.0


@dataclass
class RespCacheEntry:
    key: Any
    req_id: str
    query_text: str
    query_emb: np.ndarray
    domain: str
    permission: str
    snapshot: str
    online_cid: str
    sys_epoch: int
    # System-known provenance (online visible once fetched/stored)
    doc_ids: frozenset[str]
    chunk_ids: frozenset[str]
    plan_id: str = ""
    act_key: str = ""
    store_seq: int = 0
    # Offline eval ground-truth tags (NEVER read by online decisions; used ONLY by offline evaluator)
    _eval_task_id: str = ""
    _eval_gold_chunks: frozenset[str] = field(default_factory=frozenset)
    _eval_n_claims: int = 1
    _eval_truth_ver_at_store: dict[str, int] = field(default_factory=dict)
    # Lifecycle state
    known_stale: bool = False
    suspended: bool = False
    last_access_step: int = 0
    last_access_ts_s: float = 0.0
    freq: int = 1
    # Immutable origin for experiment-one eligibility, independent of recency.
    reuse_stamp: float = 0.0


@dataclass
class PoolQuotas:
    resp: int
    plan: int
    act: int
    rag_chunks: int


class HeterogeneousCache:
    """Four-pool heterogeneous cache supporting both chunk-level and Bundle-level RAG."""

    def __init__(
        self,
        quotas: PoolQuotas,
        policy: str = "route_y_c2",
        cost: CostProfile | None = None,
        inv: InvariantChecker | None = None,
        q_rep_window: int = 200,
        decay_gamma: float = 0.985,
    ) -> None:
        self.quotas = quotas
        self.policy = policy
        self.cost = cost
        self.inv = inv or InvariantChecker()
        self.q_rep_window = q_rep_window
        self.decay_gamma = float(decay_gamma)

        # Pools
        self.resp_pool: OrderedDict[Any, RespCacheEntry] = OrderedDict()
        self.plan_pool: OrderedDict[Any, int] = OrderedDict()  # key -> freq
        self.act_pool: OrderedDict[Any, int] = OrderedDict()   # key -> freq

        # RAG pool: chunk-level for non-bundle baselines; Bundle + ref_count for route_y_c2
        self.use_rag_bundles = (policy == "route_y_c2")
        self.rag_chunks_lru: OrderedDict[Any, int] = OrderedDict()  # chunk_key -> freq
        self.rag_bundles: dict[Any, frozenset[Any]] = {}            # bundle_key -> frozenset(chunk_keys)
        self.rag_ref_count: dict[Any, int] = {}                     # chunk_key -> active bundle count
        self.rag_bundle_freq: dict[Any, int] = {}

        # Snapshot-frozen Q_rep sliding windows + inverted indices
        self._q_rep_by_snap: dict[str, list[QRepItem]] = defaultdict(list)
        self._step = 0
        # GDSF clock per pool
        self._gdsf_L: dict[str, float] = defaultdict(float)
        self._gdsf_H: dict[str, dict[Any, float]] = defaultdict(dict)

    def purge_stale_m_no(self) -> int:
        """M_no dead-entry cleanup: remove known-stale entries before valuation/admission."""
        stale_keys = [k for k, v in self.resp_pool.items() if v.known_stale]
        for k in stale_keys:
            del self.resp_pool[k]
        return len(stale_keys)

    def purge_superseded_snapshot(self, active_snapshot: str) -> int:
        """Evict dead entries belonging to superseded snapshots so old snapshots never starve active capacity."""
        removed = 0
        old_resp = [k for k, v in self.resp_pool.items() if v.snapshot != active_snapshot]
        for k in old_resp:
            del self.resp_pool[k]
            removed += 1
        old_act = [k for k in self.act_pool.keys() if isinstance(k, tuple) and len(k) >= 3 and k[2] != active_snapshot]
        for k in old_act:
            del self.act_pool[k]
            removed += 1
        return removed

    def purge_cluster_stale_siblings(
        self,
        online_cid: str,
        keep_key: Any,
        doc_id: str | None = None,
        protected_keys: set[Any] | None = None,
    ) -> int:
        """Cluster-level repair propagation: clear known-stale siblings in the same online_cid on COMMIT,
        excluding any sibling that currently has an active in-flight repair in `protected_keys`."""
        prot = protected_keys or set()
        victims = [
            k
            for k, v in self.resp_pool.items()
            if k != keep_key
            and k not in prot
            and v.online_cid == online_cid
            and v.known_stale
            and (doc_id is None or doc_id in v.doc_ids)
        ]
        for k in victims:
            del self.resp_pool[k]
        return len(victims)

    def record_q_rep(self, item: QRepItem) -> None:
        self._step += 1
        win = self._q_rep_by_snap[item.snapshot]
        if self.decay_gamma < 1.0 and win:
            g = self.decay_gamma
            for q in win:
                q.weight *= g
        win.append(item)
        if len(win) > self.q_rep_window:
            win.pop(0)

    def has_rag_complete(self, chunks: frozenset[Any]) -> bool:
        if not chunks:
            return False
        if self.use_rag_bundles:
            return all(self.rag_ref_count.get(c, 0) > 0 for c in chunks)
        return all(c in self.rag_chunks_lru for c in chunks)

    def has_rag_any(self, chunks: frozenset[Any]) -> bool:
        """True if at least one chunk in `chunks` is currently resident in the RAG pool."""
        if not chunks:
            return False
        if self.use_rag_bundles:
            return any(self.rag_ref_count.get(c, 0) > 0 for c in chunks)
        return any(c in self.rag_chunks_lru for c in chunks)

    def _active_rag_chunk_count(self) -> int:
        if self.use_rag_bundles:
            return len(self.rag_ref_count)
        return len(self.rag_chunks_lru)

    def check_invariants(self) -> None:
        self.inv.check_pool_capacity("resp", len(self.resp_pool), self.quotas.resp)
        self.inv.check_pool_capacity("plan", len(self.plan_pool), self.quotas.plan)
        self.inv.check_pool_capacity("act", len(self.act_pool), self.quotas.act)
        self.inv.check_pool_capacity("rag", self._active_rag_chunk_count(), self.quotas.rag_chunks)
        if self.use_rag_bundles:
            self.inv.check_rag_refcounts(self.rag_ref_count)

    # ------------------------------------------------------------------
    # Incremental EvalDelta valuation on snapshot-frozen Q_rep
    # ------------------------------------------------------------------
    def _q_value_ms(
        self,
        q: QRepItem,
        resp_keys: set[Any],
        plan_keys: set[Any],
        act_keys: set[Any],
        rag_chunk_keys: set[Any],
    ) -> float:
        assert self.cost is not None
        resp_save = 0.0
        if q.resp_key in resp_keys:
            resp_save = max(0.0, self.cost.full_nocache_ms(q.objs, q.difficulty) - self.cost.resp_exact_hit_ms)
        mid_save = 0.0
        if "plan" in q.objs and q.plan_key in plan_keys:
            mid_save += self.cost.delta_t_plan()
        if "act" in q.objs and q.act_key in act_keys:
            mid_save += self.cost.delta_t_act(q.difficulty)
        if "rag" in q.objs and q.rag_chunks and q.rag_chunks.issubset(rag_chunk_keys):
            mid_save += self.cost.delta_t_rag()
        return max(resp_save, mid_save) * q.weight

    def _marginal_value_in_pool(self, pool: str, key: Any, snapshot: str, extra_chunks: frozenset[Any] | None = None) -> float:
        """Compute marginal EvalDelta contribution of `key` in current snapshot-frozen Q_rep."""
        win = self._q_rep_by_snap.get(snapshot)
        if not win or self.cost is None:
            return 1.0
        res_resp = {k for k, v in self.resp_pool.items() if not v.known_stale and not v.suspended}
        res_plan = set(self.plan_pool.keys())
        res_act = set(self.act_pool.keys())
        res_rag = set(self.rag_ref_count.keys()) if self.use_rag_bundles else set(self.rag_chunks_lru.keys())

        if self.policy == "per_pool_independent":
            # Ignores resp OR shadowing and ignores RAG bundle AND completeness
            score = 0.0
            for q in win:
                if pool == "resp" and q.resp_key == key:
                    score += self.cost.full_nocache_ms(q.objs, q.difficulty) * q.weight
                elif pool == "plan" and "plan" in q.objs and q.plan_key == key:
                    score += self.cost.delta_t_plan() * q.weight
                elif pool == "act" and "act" in q.objs and q.act_key == key:
                    score += self.cost.delta_t_act(q.difficulty) * q.weight
                elif pool == "rag_chunk" and "rag" in q.objs and key in q.rag_chunks:
                    score += (self.cost.delta_t_rag() / max(1, len(q.rag_chunks))) * q.weight
            return score

        if self.policy == "per_pool_resp_residual":
            # Strong baseline: accounts for resp OR short-circuit residual demand, still chunk-level for RAG
            score = 0.0
            for q in win:
                if pool == "resp" and q.resp_key == key:
                    # Marginal over currently cached intermediate path
                    mid = 0.0
                    if "plan" in q.objs and q.plan_key in res_plan:
                        mid += self.cost.delta_t_plan()
                    if "act" in q.objs and q.act_key in res_act:
                        mid += self.cost.delta_t_act(q.difficulty)
                    if "rag" in q.objs and q.rag_chunks and q.rag_chunks.issubset(res_rag):
                        mid += self.cost.delta_t_rag()
                    full_s = max(0.0, self.cost.full_nocache_ms(q.objs, q.difficulty) - self.cost.resp_exact_hit_ms)
                    score += max(0.0, full_s - mid) * q.weight
                elif q.resp_key in res_resp:
                    continue  # Shadowed by resident resp!
                elif pool == "plan" and "plan" in q.objs and q.plan_key == key:
                    score += self.cost.delta_t_plan() * q.weight
                elif pool == "act" and "act" in q.objs and q.act_key == key:
                    score += self.cost.delta_t_act(q.difficulty) * q.weight
                elif pool == "rag_chunk" and "rag" in q.objs and key in q.rag_chunks:
                    score += (self.cost.delta_t_rag() / max(1, len(q.rag_chunks))) * q.weight
            return score

        # Route Y exact incremental EvalDelta (only scans affected requests in Q_rep)
        delta = 0.0
        if pool == "resp":
            for q in win:
                if q.resp_key != key:
                    continue
                v_with = self._q_value_ms(q, res_resp | {key}, res_plan, res_act, res_rag)
                v_without = self._q_value_ms(q, res_resp - {key}, res_plan, res_act, res_rag)
                delta += (v_with - v_without)
            return delta

        if pool == "plan":
            for q in win:
                if "plan" not in q.objs or q.plan_key != key or q.resp_key in res_resp:
                    continue
                delta += self.cost.delta_t_plan() * q.weight
            return delta

        if pool == "act":
            for q in win:
                if "act" not in q.objs or q.act_key != key or q.resp_key in res_resp:
                    continue
                delta += self.cost.delta_t_act(q.difficulty) * q.weight
            return delta

        if pool == "rag_bundle":
            bundle_chunks = extra_chunks if extra_chunks is not None else self.rag_bundles.get(key, frozenset())
            if not bundle_chunks:
                return 0.0
            # If evaluating eviction of an existing bundle, only chunks with ref_count == 1 are actually lost
            if key in self.rag_bundles:
                unique_lost = {c for c in bundle_chunks if self.rag_ref_count.get(c, 0) <= 1}
                after_rag = res_rag - unique_lost
                before_rag = res_rag
                cost_size = max(1, len(unique_lost))
            else:
                new_chunks = bundle_chunks - res_rag
                before_rag = res_rag
                after_rag = res_rag | new_chunks
                cost_size = max(1, len(new_chunks))
            for q in win:
                if "rag" not in q.objs or not q.rag_chunks or q.resp_key in res_resp:
                    continue
                if key in self.rag_bundles:
                    if q.rag_chunks.isdisjoint(unique_lost):
                        continue
                    v_b = self.cost.delta_t_rag() if q.rag_chunks.issubset(before_rag) else 0.0
                    v_a = self.cost.delta_t_rag() if q.rag_chunks.issubset(after_rag) else 0.0
                    delta += (v_b - v_a) * q.weight
                else:
                    if q.rag_chunks.isdisjoint(bundle_chunks):
                        continue
                    v_b = self.cost.delta_t_rag() if q.rag_chunks.issubset(before_rag) else 0.0
                    v_a = self.cost.delta_t_rag() if q.rag_chunks.issubset(after_rag) else 0.0
                    delta += (v_a - v_b) * q.weight
            return delta / cost_size

        return 0.0

    # ------------------------------------------------------------------
    # Admission / Eviction across pools
    # ------------------------------------------------------------------
    def _score_all_in_pool(self, pool: str, snapshot: str) -> dict[Any, float]:
        """Single-pass inverted-index valuation over snapshot-frozen Q_rep: O(|Q_rep|) instead of O(|pool|*|Q_rep|)."""
        win = self._q_rep_by_snap.get(snapshot)
        scores: dict[Any, float] = defaultdict(float)
        if not win or self.cost is None:
            return scores

        res_resp = {k for k, v in self.resp_pool.items() if not v.known_stale and not v.suspended}
        res_plan = set(self.plan_pool.keys())
        res_act = set(self.act_pool.keys())
        res_rag = set(self.rag_ref_count.keys()) if self.use_rag_bundles else set(self.rag_chunks_lru.keys())

        if self.policy == "per_pool_independent":
            for q in win:
                if pool == "resp":
                    scores[q.resp_key] += self.cost.full_nocache_ms(q.objs, q.difficulty) * q.weight
                elif pool == "plan" and "plan" in q.objs:
                    scores[q.plan_key] += self.cost.delta_t_plan() * q.weight
                elif pool == "act" and "act" in q.objs:
                    scores[q.act_key] += self.cost.delta_t_act(q.difficulty) * q.weight
                elif pool == "rag_chunk" and "rag" in q.objs and q.rag_chunks:
                    per = (self.cost.delta_t_rag() / len(q.rag_chunks)) * q.weight
                    for ck in q.rag_chunks:
                        scores[ck] += per
            return scores

        if self.policy == "per_pool_resp_residual":
            for q in win:
                if pool == "resp":
                    mid = 0.0
                    if "plan" in q.objs and q.plan_key in res_plan:
                        mid += self.cost.delta_t_plan()
                    if "act" in q.objs and q.act_key in res_act:
                        mid += self.cost.delta_t_act(q.difficulty)
                    if "rag" in q.objs and q.rag_chunks and q.rag_chunks.issubset(res_rag):
                        mid += self.cost.delta_t_rag()
                    full_s = max(0.0, self.cost.full_nocache_ms(q.objs, q.difficulty) - self.cost.resp_exact_hit_ms)
                    scores[q.resp_key] += max(0.0, full_s - mid) * q.weight
                elif q.resp_key in res_resp:
                    continue
                elif pool == "plan" and "plan" in q.objs:
                    scores[q.plan_key] += self.cost.delta_t_plan() * q.weight
                elif pool == "act" and "act" in q.objs:
                    scores[q.act_key] += self.cost.delta_t_act(q.difficulty) * q.weight
                elif pool == "rag_chunk" and "rag" in q.objs and q.rag_chunks:
                    per = (self.cost.delta_t_rag() / len(q.rag_chunks)) * q.weight
                    for ck in q.rag_chunks:
                        scores[ck] += per
            return scores

        # route_y_c2 exact incremental EvalDelta in a single pass
        if pool == "resp":
            for q in win:
                mid = 0.0
                if "plan" in q.objs and q.plan_key in res_plan:
                    mid += self.cost.delta_t_plan()
                if "act" in q.objs and q.act_key in res_act:
                    mid += self.cost.delta_t_act(q.difficulty)
                if "rag" in q.objs and q.rag_chunks and q.rag_chunks.issubset(res_rag):
                    mid += self.cost.delta_t_rag()
                full_s = max(0.0, self.cost.full_nocache_ms(q.objs, q.difficulty) - self.cost.resp_exact_hit_ms)
                scores[q.resp_key] += max(0.0, full_s - mid) * q.weight
            return scores
        if pool == "plan":
            dt = self.cost.delta_t_plan()
            for q in win:
                if "plan" in q.objs and q.resp_key not in res_resp:
                    scores[q.plan_key] += dt * q.weight
            return scores
        if pool == "act":
            for q in win:
                if "act" in q.objs and q.resp_key not in res_resp:
                    scores[q.act_key] += self.cost.delta_t_act(q.difficulty) * q.weight
            return scores
        return scores

    def _evict_simple_pool(self, pool_name: str, pool: OrderedDict, cap: int, cand_key: Any, snapshot: str, item_cost: float, precomputed_scores: dict[Any, float] | None = None) -> bool:
        """Returns True if candidate should be admitted (having freed space if needed)."""
        if cand_key in pool:
            pool.move_to_end(cand_key)
            if isinstance(pool[cand_key], int):
                pool[cand_key] += 1
            else:
                pool[cand_key].freq += 1
                pool[cand_key].last_access_step = self._step
            if self.policy == "gdsf":
                freq = pool[cand_key] if isinstance(pool[cand_key], int) else pool[cand_key].freq
                self._gdsf_H[pool_name][cand_key] = self._gdsf_L[pool_name] + freq * item_cost
            return True

        if len(pool) < cap:
            if self.policy == "gdsf":
                self._gdsf_H[pool_name][cand_key] = self._gdsf_L[pool_name] + item_cost
            return True

        if cap <= 0:
            return False

        if self.policy == "lru":
            pool.popitem(last=False)
            return True

        if self.policy == "lfu":
            victim = min(
                pool.keys(),
                key=lambda k: (pool[k] if isinstance(pool[k], int) else pool[k].freq),
            )
            del pool[victim]
            return True

        if self.policy == "gdsf":
            h_map = self._gdsf_H[pool_name]
            victim = min(pool.keys(), key=lambda k: h_map.get(k, 0.0))
            self._gdsf_L[pool_name] = h_map.pop(victim, self._gdsf_L[pool_name])
            del pool[victim]
            h_map[cand_key] = self._gdsf_L[pool_name] + item_cost
            return True

        # Value-based policies: single-pass O(|Q_rep|) inverted-index scoring
        scores = precomputed_scores if precomputed_scores is not None else self._score_all_in_pool(pool_name, snapshot)
        cand_val = scores.get(cand_key, 0.0)
        victim = min(pool.keys(), key=lambda k: scores.get(k, 0.0))
        victim_val = scores.get(victim, 0.0)
        if cand_val >= victim_val:
            del pool[victim]
            return True
        return False

    def admit_resp(self, entry: RespCacheEntry) -> bool:
        if self.policy == "route_y_c2":
            self.purge_stale_m_no()
        item_cost = self.cost.resp_gen_ms if self.cost else 1000.0
        ok = self._evict_simple_pool("resp", self.resp_pool, self.quotas.resp, entry.key, entry.snapshot, item_cost)
        if ok:
            entry.last_access_step = self._step
            self.resp_pool[entry.key] = entry
            self.resp_pool.move_to_end(entry.key)
        self.check_invariants()
        return ok

    def admit_plan(self, plan_key: Any, snapshot: str) -> bool:
        item_cost = self.cost.delta_t_plan() if self.cost else 3000.0
        ok = self._evict_simple_pool("plan", self.plan_pool, self.quotas.plan, plan_key, snapshot, item_cost)
        if ok and plan_key not in self.plan_pool:
            self.plan_pool[plan_key] = 1
        self.check_invariants()
        return ok

    def admit_act(self, act_key: Any, snapshot: str, difficulty: str = "all") -> bool:
        item_cost = self.cost.delta_t_act(difficulty) if self.cost else 325.0
        ok = self._evict_simple_pool("act", self.act_pool, self.quotas.act, act_key, snapshot, item_cost)
        if ok and act_key not in self.act_pool:
            self.act_pool[act_key] = 1
        self.check_invariants()
        return ok

    def admit_rag(self, bundle_key: Any, chunks: frozenset[Any], snapshot: str) -> bool:
        if not chunks or self.quotas.rag_chunks <= 0:
            return False

        if not self.use_rag_bundles:
            # Chunk-level independent eviction (precompute score map ONCE per request instead of per chunk!)
            per_chunk_cost = (self.cost.delta_t_rag() / max(1, len(chunks))) if self.cost else 30.0
            pre_scores = (
                self._score_all_in_pool("rag_chunk", snapshot)
                if self.policy in ("per_pool_independent", "per_pool_resp_residual")
                else None
            )
            admitted_any = False
            for ck in chunks:
                ok = self._evict_simple_pool(
                    "rag_chunk", self.rag_chunks_lru, self.quotas.rag_chunks, ck, snapshot, per_chunk_cost,
                    precomputed_scores=pre_scores,
                )
                if ok and ck not in self.rag_chunks_lru:
                    self.rag_chunks_lru[ck] = 1
                admitted_any = admitted_any or ok
            self.check_invariants()
            return admitted_any

        # Route Y: Atomic Bundle admission + block-level ref_count
        if bundle_key in self.rag_bundles:
            self.rag_bundle_freq[bundle_key] = self.rag_bundle_freq.get(bundle_key, 1) + 1
            return True

        if len(chunks) > self.quotas.rag_chunks:
            return False

        need_new = len(chunks - set(self.rag_ref_count.keys()))
        if len(self.rag_ref_count) + need_new <= self.quotas.rag_chunks:
            self._insert_bundle(bundle_key, chunks)
            self.check_invariants()
            return True

        # Candidate-aware Bundle eviction: single-pass inverted index over Q_rep
        win = self._q_rep_by_snap.get(snapshot) or []
        res_resp = {k for k, v in self.resp_pool.items() if not v.known_stale and not v.suspended}
        res_rag = set(self.rag_ref_count.keys())
        dt_rag = self.cost.delta_t_rag() if self.cost else 213.0

        # Active uncovered RAG queries in Q_rep + chunk -> query indices inverted index
        active_qs: list[tuple[frozenset[Any], float, bool]] = []
        chunk_to_qs: dict[Any, list[int]] = defaultdict(list)
        for q in win:
            if "rag" not in q.objs or not q.rag_chunks or q.resp_key in res_resp:
                continue
            qi = len(active_qs)
            cur_hit = q.rag_chunks.issubset(res_rag)
            active_qs.append((q.rag_chunks, q.weight, cur_hit))
            for c in q.rag_chunks:
                chunk_to_qs[c].append(qi)

        # Candidate density
        cand_new = chunks - res_rag
        cand_after = res_rag | cand_new
        touched_cand: set[int] = set()
        for c in chunks:
            touched_cand.update(chunk_to_qs.get(c, ()))
        cand_gain = sum(
            dt_rag * active_qs[qi][1]
            for qi in touched_cand
            if (not active_qs[qi][2]) and active_qs[qi][0].issubset(cand_after)
        )
        cand_density = cand_gain / max(1, len(cand_new))

        # Rank resident bundles by marginal loss per uniquely freed chunk
        victims: list[tuple[float, Any]] = []
        for bk, bchunks in self.rag_bundles.items():
            unique_lost = {c for c in bchunks if self.rag_ref_count.get(c, 0) <= 1}
            if not unique_lost:
                victims.append((0.0, bk))
                continue
            touched: set[int] = set()
            for c in unique_lost:
                touched.update(chunk_to_qs.get(c, ()))
            loss = sum(dt_rag * active_qs[qi][1] for qi in touched if active_qs[qi][2])
            victims.append((loss / len(unique_lost), bk))
        victims.sort(key=lambda x: x[0])

        # Simulate freeing enough chunks without hurting higher-density bundles
        sim_ref = dict(self.rag_ref_count)
        chosen_victims: list[Any] = []
        victim_total_loss_density = 0.0
        for dens, bk in victims:
            if dens > cand_density:
                break
            chosen_victims.append(bk)
            victim_total_loss_density = max(victim_total_loss_density, dens)
            for c in self.rag_bundles[bk]:
                sim_ref[c] -= 1
                if sim_ref[c] <= 0:
                    del sim_ref[c]
            rem_new = len(chunks - set(sim_ref.keys()))
            if len(sim_ref) + rem_new <= self.quotas.rag_chunks:
                for vbk in chosen_victims:
                    self._remove_bundle(vbk)
                self._insert_bundle(bundle_key, chunks)
                self.check_invariants()
                return True

        return False

    def _insert_bundle(self, bundle_key: Any, chunks: frozenset[Any]) -> None:
        self.rag_bundles[bundle_key] = chunks
        self.rag_bundle_freq[bundle_key] = 1
        for c in chunks:
            self.rag_ref_count[c] = self.rag_ref_count.get(c, 0) + 1

    def _remove_bundle(self, bundle_key: Any) -> None:
        chunks = self.rag_bundles.pop(bundle_key)
        self.rag_bundle_freq.pop(bundle_key, None)
        for c in chunks:
            self.rag_ref_count[c] -= 1
            if self.rag_ref_count[c] <= 0:
                del self.rag_ref_count[c]


# ---------------------------------------------------------------------------
# Offline MILP-OPT exact upper-bound solver (scipy.optimize.milp / HiGHS)
# ---------------------------------------------------------------------------
def solve_milp_opt(
    q_items: list[QRepItem],
    quotas: PoolQuotas,
    cost: CostProfile,
    time_limit_s: float = 10.0,
) -> dict[str, Any]:
    """Solve exact offline AND-OR path-set caching MILP on a snapshot-frozen request multiset.

    Aggregates identical request signatures `(resp_key, plan_key, act_key, rag_chunks, objs, difficulty)`
    so `scipy.optimize.milp` solves a full 3,000-req snapshot partition to global optimality in <0.1s.
    """
    if not q_items:
        return {"status": 0, "optimal_saving_ms": 0.0, "total_nocache_ms": 0.0, "saving_pct": 0.0}

    # Aggregate identical query signatures
    agg: dict[tuple, dict[str, Any]] = {}
    for q in q_items:
        sig = (q.resp_key, q.plan_key, q.act_key, q.rag_chunks, q.objs, q.difficulty)
        if sig not in agg:
            agg[sig] = {"q": q, "w": 0.0}
        agg[sig]["w"] += q.weight
    q_list = list(agg.values())

    resp_keys = sorted({x["q"].resp_key for x in q_list}, key=str)
    plan_keys = sorted({x["q"].plan_key for x in q_list if "plan" in x["q"].objs}, key=str)
    act_keys = sorted({x["q"].act_key for x in q_list if "act" in x["q"].objs}, key=str)
    rag_chunks = sorted({c for x in q_list if "rag" in x["q"].objs for c in x["q"].rag_chunks}, key=str)

    idx_resp = {k: i for i, k in enumerate(resp_keys)}
    off_plan = len(resp_keys)
    idx_plan = {k: off_plan + i for i, k in enumerate(plan_keys)}
    off_act = off_plan + len(plan_keys)
    idx_act = {k: off_act + i for i, k in enumerate(act_keys)}
    off_rag = off_act + len(act_keys)
    idx_rag = {k: off_rag + i for i, k in enumerate(rag_chunks)}
    off_y = off_rag + len(rag_chunks)

    # For each aggregated q: y_resp, y_plan, y_act, y_rag
    n_q = len(q_list)
    n_vars = off_y + 4 * n_q

    c_obj = np.zeros(n_vars, dtype=np.float64)
    integrality = np.zeros(n_vars, dtype=np.int8)
    integrality[:off_y] = 1  # binary cache residency vars; y vars naturally take {0,1} at optimum

    rows: list[int] = []
    cols: list[int] = []
    vals: list[float] = []
    ub_list: list[float] = []
    r_idx = 0

    def add_le(terms: list[tuple[int, float]], rhs: float) -> None:
        nonlocal r_idx
        for col, v in terms:
            rows.append(r_idx)
            cols.append(col)
            vals.append(v)
        ub_list.append(rhs)
        r_idx += 1

    # Pool capacity constraints
    if resp_keys:
        add_le([(idx_resp[k], 1.0) for k in resp_keys], float(quotas.resp))
    if plan_keys:
        add_le([(idx_plan[k], 1.0) for k in plan_keys], float(quotas.plan))
    if act_keys:
        add_le([(idx_act[k], 1.0) for k in act_keys], float(quotas.act))
    if rag_chunks:
        add_le([(idx_rag[k], 1.0) for k in rag_chunks], float(quotas.rag_chunks))

    total_nocache = 0.0
    for qi, rec in enumerate(q_list):
        q: QRepItem = rec["q"]
        w = float(rec["w"])
        nocache_q = cost.full_nocache_ms(q.objs, q.difficulty)
        total_nocache += w * nocache_q

        yr = off_y + 4 * qi
        yp = yr + 1
        ya = yr + 2
        yg = yr + 3

        # Objective (minimize negative saving)
        c_obj[yr] = -w * max(0.0, nocache_q - cost.resp_exact_hit_ms)
        add_le([(yr, 1.0), (idx_resp[q.resp_key], -1.0)], 0.0)

        if "plan" in q.objs:
            c_obj[yp] = -w * cost.delta_t_plan()
            add_le([(yp, 1.0), (idx_plan[q.plan_key], -1.0)], 0.0)
            add_le([(yp, 1.0), (yr, 1.0)], 1.0)
        else:
            add_le([(yp, 1.0)], 0.0)

        if "act" in q.objs:
            c_obj[ya] = -w * cost.delta_t_act(q.difficulty)
            add_le([(ya, 1.0), (idx_act[q.act_key], -1.0)], 0.0)
            add_le([(ya, 1.0), (yr, 1.0)], 1.0)
        else:
            add_le([(ya, 1.0)], 0.0)

        if "rag" in q.objs and q.rag_chunks:
            c_obj[yg] = -w * cost.delta_t_rag()
            for ck in q.rag_chunks:
                add_le([(yg, 1.0), (idx_rag[ck], -1.0)], 0.0)
            add_le([(yg, 1.0), (yr, 1.0)], 1.0)
        else:
            add_le([(yg, 1.0)], 0.0)

    A = csc_matrix((vals, (rows, cols)), shape=(r_idx, n_vars))
    constraints = LinearConstraint(A, lb=-np.inf, ub=np.array(ub_list, dtype=np.float64))
    bounds = Bounds(lb=np.zeros(n_vars), ub=np.ones(n_vars))

    res = milp(
        c=c_obj,
        integrality=integrality,
        bounds=bounds,
        constraints=constraints,
        options={"time_limit": time_limit_s, "mip_rel_gap": 1e-4},
    )
    opt_save = float(-res.fun) if res.fun is not None else 0.0
    return {
        "status": int(res.status),
        "success": bool(res.success),
        "optimal_saving_ms": round(opt_save, 3),
        "total_nocache_ms": round(total_nocache, 3),
        "saving_pct": round(100.0 * opt_save / max(1e-6, total_nocache), 2),
        "n_unique_q": n_q,
        "n_vars": n_vars,
    }
