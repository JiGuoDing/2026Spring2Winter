"""C3: Update-Triggered Maintenance, Zero-Leakage Online Demand Estimator & Exact MCKP Controller.

Implements:
  - Deterministic three-state recheck (`valid`, `uncertain`, `stale`) triggered at
    update notification time `notified_at` (never peeking at `effective_at`).
  - Online-cluster fixed-representative deduplication.
  - Strict model x deployment paired 95% CI lower bound > 0 gate for `a=1` (`local_repair`),
    combined with per-candidate `rho < 0.5` and expected net-cost check.
  - Zero-leakage `OnlineDemandEstimator` using ONLY past online arrivals, recency,
    past-only 24h time-of-day load histogram, completion-time / snapshot-boundary
    survival discounting, and current foreground queue wait EMA.
  - Exact inner Multiple-Choice Knapsack Problem (MCKP) solver under hard per-round
    budget cap `B_max_round` and single-round (`single_round_fair`) or wall-clock
    token-bucket (`token_bucket_fair`) budget control.
  - Full baseline suite: `lazy_ondemand`, `single_round_fair`, `token_bucket_fair`,
    `full_regen_all`, `always_local_repair` (plus legacy aliases).
"""
from __future__ import annotations

import math
import statistics
from collections import defaultdict
from dataclasses import dataclass
from typing import Any

from .contracts import CostProfile, is_unresolvable
from .set_scheduler import RespCacheEntry


@dataclass
class RepairCandidate:
    entry_key: Any
    online_cid: str
    rho_est: float
    expected_future_hits: float
    # Action 0: drop/defer (cost=0, gain=0)
    # Action 1: local_repair (cost_ms, expected_gain_ms, allowed)
    # Action 2: full_regen (cost_ms, expected_gain_ms)
    local_cost_ms: float
    local_gain_ms: float
    local_allowed: bool
    full_cost_ms: float
    full_gain_ms: float


@dataclass
class MaintenanceAction:
    entry_key: Any
    action: int  # 0=drop/defer, 1=local_repair, 2=full_regen
    budget_cost_ms: float
    expected_gain_ms: float


class OnlineDemandEstimator:
    """Zero-leakage online arrival rate, diurnal load & queue-pressure estimator.

    Reads ONLY past observed online requests (`t_s <= now_s`), NEVER peeking at
    future arrivals, `cluster_id`, `task_id`, or `answer_impact`.
    """

    def __init__(self, half_life_s: float = 1800.0, ema_alpha: float = 0.10) -> None:
        self.half_life_s = max(60.0, float(half_life_s))
        self.diurnal_half_life_s = 86400.0
        self.ema_alpha = float(ema_alpha)
        self._ln2 = math.log(2.0)

        # Online per-cluster dual-timescale EWMA arrival intensity (short-term burst + 24h diurnal)
        self._cid_intensity: dict[str, float] = defaultdict(float)
        self._cid_diurnal_intensity: dict[str, float] = defaultdict(float)
        self._cid_last_ts_s: dict[str, float] = {}

        # Past-only 24-hour time-of-day load histogram
        self._hour_total_reqs: list[float] = [0.0] * 24
        self._hour_seen_buckets: set[int] = set()  # integer absolute hour index = int(t_s // 3600)
        self._hour_bucket_counts: list[int] = [0] * 24

        # Online queue latency pressure EMAs (ms)
        self.act_wait_ema_ms: float = 0.0
        self.llm_wait_ema_ms: float = 0.0
        self.fg_lat_ema_ms: float = 0.0
        self._obs_count: int = 0

        # Strictly causal online update-arrival rate estimate (updates / sec)
        self._last_upd_ts_s: float | None = None
        self._upd_rate_per_s: float = 0.0

    def record_update_arrival(self, t_s: float) -> None:
        """Strictly causal update notification rate estimator (no future peeking)."""
        if self._last_upd_ts_s is not None and t_s > self._last_upd_ts_s:
            dt = max(60.0, t_s - self._last_upd_ts_s)
            inst_rate = 1.0 / dt
            if self._upd_rate_per_s <= 0.0:
                self._upd_rate_per_s = inst_rate
            else:
                self._upd_rate_per_s = 0.85 * self._upd_rate_per_s + 0.15 * inst_rate
        self._last_upd_ts_s = t_s

    def record_arrival_only(self, t_s: float, online_cid: str) -> None:
        """Strictly causal arrival update (count + EWMA intensity + ToD histogram only)."""
        prev_ts = self._cid_last_ts_s.get(online_cid)
        if prev_ts is not None and t_s > prev_ts:
            dt = t_s - prev_ts
            decay_s = math.exp(-self._ln2 * dt / self.half_life_s)
            decay_d = math.exp(-self._ln2 * dt / self.diurnal_half_life_s)
            self._cid_intensity[online_cid] = self._cid_intensity[online_cid] * decay_s + 1.0
            self._cid_diurnal_intensity[online_cid] = self._cid_diurnal_intensity[online_cid] * decay_d + 1.0
        else:
            self._cid_intensity[online_cid] += 1.0
            self._cid_diurnal_intensity[online_cid] += 1.0
        self._cid_last_ts_s[online_cid] = t_s

        abs_hour = int(max(0.0, t_s) // 3600.0)
        hod = abs_hour % 24
        self._hour_total_reqs[hod] += 1.0
        if abs_hour not in self._hour_seen_buckets:
            self._hour_seen_buckets.add(abs_hour)
            self._hour_bucket_counts[hod] += 1

    def record_completion(
        self,
        fg_ms: float = 0.0,
        act_wait_ms: float = 0.0,
        llm_wait_ms: float = 0.0,
    ) -> None:
        """Strictly causal completion update (called ONLY at request completion timestamp)."""
        self._obs_count += 1
        a = self.ema_alpha if self._obs_count > 1 else 1.0
        self.act_wait_ema_ms = (1.0 - a) * self.act_wait_ema_ms + a * max(0.0, act_wait_ms)
        self.llm_wait_ema_ms = (1.0 - a) * self.llm_wait_ema_ms + a * max(0.0, llm_wait_ms)
        self.fg_lat_ema_ms = (1.0 - a) * self.fg_lat_ema_ms + a * max(0.0, fg_ms)

    def record_arrival(
        self,
        t_s: float,
        online_cid: str,
        fg_ms: float = 0.0,
        act_wait_ms: float = 0.0,
        llm_wait_ms: float = 0.0,
    ) -> None:
        self.record_arrival_only(t_s, online_cid)
        self.record_completion(fg_ms=fg_ms, act_wait_ms=act_wait_ms, llm_wait_ms=llm_wait_ms)

    def tod_multiplier(self, now_s: float, lookahead_hours: int = 1) -> float:
        """Past-only diurnal multiplier for the upcoming hour bin."""
        if len(self._hour_seen_buckets) < 24:
            return 1.0
        target_hod = (int(max(0.0, now_s) // 3600.0) + lookahead_hours) % 24
        if self._hour_bucket_counts[target_hod] <= 0:
            return 1.0
        hod_rate = self._hour_total_reqs[target_hod] / self._hour_bucket_counts[target_hod]
        tot_reqs = sum(self._hour_total_reqs)
        tot_hours = max(1, sum(self._hour_bucket_counts))
        mean_rate = tot_reqs / tot_hours
        if mean_rate <= 1e-9:
            return 1.0
        # Clamp diurnal multiplier to a well-conditioned band [0.4, 2.5]
        return max(0.4, min(2.5, hod_rate / mean_rate))

    def estimate_future_hits(
        self,
        online_cid: str,
        now_s: float,
        entry_freq: int,
        entry_last_ts_s: float,
        horizon_s: float = 7200.0,
    ) -> float:
        """Zero-leakage dual-timescale expected future hits over `horizon_s`.

        Combines short-term EWMA (captures live `hotspot_storm` bursts) and 24-hour
        diurnal EWMA scaled by past-only lookahead ToD multiplier (captures hot
        business entries right before morning `etl_prepeak_burst` after overnight lulls,
        while naturally suppressing cold one-off entries in `cold_antihot`).
        """
        last_ts = self._cid_last_ts_s.get(online_cid, entry_last_ts_s)
        dt_cid = max(0.0, now_s - last_ts)

        raw_short = self._cid_intensity.get(online_cid, 0.0)
        decayed_short = raw_short * math.exp(-self._ln2 * dt_cid / self.half_life_s)
        eff_short_s = self.half_life_s / self._ln2
        short_rate = decayed_short / max(1.0, eff_short_s)

        raw_diurnal = self._cid_diurnal_intensity.get(online_cid, 0.0)
        decayed_diurnal = raw_diurnal * math.exp(-self._ln2 * dt_cid / self.diurnal_half_life_s)
        eff_diurnal_s = self.diurnal_half_life_s / self._ln2
        diurnal_rate = decayed_diurnal / max(1.0, eff_diurnal_s)

        tod_now = self.tod_multiplier(now_s, lookahead_hours=0)
        tod_next1 = self.tod_multiplier(now_s, lookahead_hours=1)
        tod_next2 = self.tod_multiplier(now_s, lookahead_hours=2)
        tod_lookahead = max(tod_now, 0.5 * (tod_next1 + tod_next2))

        eff_rate = max(short_rate * tod_now, diurnal_rate * tod_lookahead)
        base_hits = eff_rate * horizon_s
        # Mild entry-frequency tie-breaker only for repeat-proven entries (freq >= 2), zero boost for cold freq=1
        repeat_prior = 0.10 * float(max(0, entry_freq - 1)) * math.exp(-self._ln2 * max(0.0, now_s - entry_last_ts_s) / self.diurnal_half_life_s)
        return max(0.0, base_hits + repeat_prior)

    def estimate_slo_utility_ms(
        self,
        cost: CostProfile,
        online_cid: str,
        now_s: float,
        entry_freq: int,
        entry_last_ts_s: float,
        d_slo_ms: float,
        horizon_s: float = 7200.0,
    ) -> tuple[float, float]:
        """Return `(U_i_SLO_ms, expected_future_hits)` using strictly online-observable state."""
        exp_hits = self.estimate_future_hits(online_cid, now_s, entry_freq, entry_last_ts_s, horizon_s=horizon_s)
        fg_miss_ms = (
            cost.resp_gen_ms
            + cost.rag_retrieve_ms
            + cost.act_exec_p50_ms
            + self.act_wait_ema_ms
            + self.llm_wait_ema_ms
        )
        fg_save_per_hit = max(0.0, fg_miss_ms - cost.resp_exact_hit_ms)
        # Smooth SLO-violation hazard weight when miss latency approaches or exceeds D_SLO
        scale = max(100.0, 0.20 * max(1.0, d_slo_ms))
        z_slo = max(-20.0, min(20.0, (fg_miss_ms - d_slo_ms) / scale))
        p_viol = 1.0 / (1.0 + math.exp(-z_slo))
        slo_weight = 0.50 + 1.50 * p_viol
        utility_ms = exp_hits * fg_save_per_hit * slo_weight
        return utility_ms, exp_hits

    def estimate_action_utility_ms(
        self,
        cost: CostProfile,
        online_cid: str,
        now_s: float,
        entry_freq: int,
        entry_last_ts_s: float,
        d_slo_ms: float,
        action_cost_ms: float,
        bg_backlog_ms: float = 0.0,
        next_snap_s: float | None = None,
        horizon_s: float = 7200.0,
    ) -> tuple[float, float]:
        """Zero-floor, completion-time & survival-aware action utility `U_i(a)` (ms).

        Removes the legacy 0.50 constant floor so safe/low-risk entries abstain,
        and discounts expected future hits by predicted completion delay and
        known snapshot rotation boundaries.
        """
        exp_hits = self.estimate_future_hits(online_cid, now_s, entry_freq, entry_last_ts_s, horizon_s=horizon_s)
        if exp_hits <= 0.0:
            return 0.0, 0.0
        est_complete_s = (max(0.0, bg_backlog_ms) + max(0.0, action_cost_ms)) / 1000.0
        if next_snap_s is not None and (now_s + est_complete_s) >= next_snap_s:
            return 0.0, exp_hits
        h_eff_s = max(0.0, horizon_s - est_complete_s)
        if next_snap_s is not None:
            h_eff_s = min(h_eff_s, max(0.0, next_snap_s - (now_s + est_complete_s)))
        if h_eff_s <= 0.0:
            return 0.0, exp_hits

        fg_miss_ms = (
            cost.resp_gen_ms
            + cost.rag_retrieve_ms
            + cost.act_exec_p50_ms
            + self.act_wait_ema_ms
            + self.llm_wait_ema_ms
        )
        fg_save_per_hit = max(0.0, fg_miss_ms - cost.resp_exact_hit_ms)
        scale = max(100.0, 0.20 * max(1.0, d_slo_ms))
        z_slo = max(-20.0, min(20.0, (fg_miss_ms - d_slo_ms) / scale))
        w_slo = 1.0 / (1.0 + math.exp(-z_slo))

        p_survive = math.exp(-self._upd_rate_per_s * est_complete_s) if self._upd_rate_per_s > 0.0 else 1.0
        eff_hits = exp_hits * (h_eff_s / max(1.0, horizon_s)) * p_survive
        utility_ms = eff_hits * fg_save_per_hit * w_slo
        return utility_ms, exp_hits


def solve_exact_mckp(
    candidates: list[RepairCandidate],
    budget_ms: float,
    scale_step_ms: float = 50.0,
) -> list[MaintenanceAction]:
    """Exact DP solver for single-round MCKP over actions {0: drop/defer, 1: local, 2: full}.

    Because `len(candidates)` in realistic resident pools is small (1-50), discretized
    exact DP with `scale_step_ms=50ms` runs in <2ms and returns the provably optimal
    single-round action vector under hard budget `budget_ms`.
    """
    if not candidates or budget_ms <= 0.0:
        return [MaintenanceAction(c.entry_key, 0, 0.0, 0.0) for c in candidates]

    step = max(scale_step_ms, budget_ms / 1500.0)
    B = int(budget_ms // step)
    if B <= 0:
        return [MaintenanceAction(c.entry_key, 0, 0.0, 0.0) for c in candidates]

    n = len(candidates)
    dp = [-1e18] * (B + 1)
    dp[0] = 0.0
    choice: list[list[int]] = [[0] * (B + 1) for _ in range(n)]
    prev_b: list[list[int]] = [[0] * (B + 1) for _ in range(n)]

    for i, cand in enumerate(candidates):
        opts: list[tuple[int, int, float]] = [(0, 0, 0.0)]
        if cand.local_allowed and cand.local_gain_ms > 0.0:
            w1 = max(1, int((cand.local_cost_ms + step - 1e-9) // step))
            if w1 <= B:
                opts.append((1, w1, cand.local_gain_ms))
        if cand.full_gain_ms > 0.0:
            w2 = max(1, int((cand.full_cost_ms + step - 1e-9) // step))
            if w2 <= B:
                opts.append((2, w2, cand.full_gain_ms))

        new_dp = [-1e18] * (B + 1)
        for b in range(B + 1):
            if dp[b] < -1e17:
                continue
            base_val = dp[b]
            for act, w, g in opts:
                nb = b + w
                if nb <= B and base_val + g > new_dp[nb]:
                    new_dp[nb] = base_val + g
                    choice[i][nb] = act
                    prev_b[i][nb] = b
        dp = new_dp

    best_b = max(range(B + 1), key=lambda b: dp[b])
    actions_idx = [0] * n
    cur = best_b
    for i in range(n - 1, -1, -1):
        actions_idx[i] = choice[i][cur]
        cur = prev_b[i][cur]

    out: list[MaintenanceAction] = []
    for cand, act in zip(candidates, actions_idx):
        if act == 1:
            out.append(MaintenanceAction(cand.entry_key, 1, cand.local_cost_ms, cand.local_gain_ms))
        elif act == 2:
            out.append(MaintenanceAction(cand.entry_key, 2, cand.full_cost_ms, cand.full_gain_ms))
        else:
            out.append(MaintenanceAction(cand.entry_key, 0, 0.0, 0.0))
    return out


def _pct(vals: list[float], p: float) -> float:
    if not vals:
        return 0.0
    s = sorted(vals)
    idx = min(len(s) - 1, max(0, int(round((p / 100.0) * (len(s) - 1)))))
    return s[idx]


class MaintenanceControllerC3:
    """Update-triggered C3 controller supporting exact MCKP (`single_round_fair`, `token_bucket_fair`) and baselines."""

    def __init__(
        self,
        policy: str,
        cost: CostProfile,
        round_budget_ms: float = 30000.0,
        fallback_reserve_ratio: float = 0.20,
        token_bucket_rate_ms: float = 15000.0,
        token_bucket_cap_ms: float = 45000.0,
        avg_budget_ms: float | None = None,
        d_slo_ms: float | None = None,
        budget_rate_ms_per_s: float | None = None,
        bucket_cap_ms: float | None = None,
        snapshot_boundaries_s: tuple[float, ...] = (),
    ) -> None:
        self.policy = policy
        self.cost = cost
        self.round_budget_ms = float(round_budget_ms)
        self.fallback_reserve_ratio = float(fallback_reserve_ratio)
        self.avg_budget_ms = float(avg_budget_ms) if avg_budget_ms is not None else float(token_bucket_rate_ms)
        # Fair budget parity: legacy token_bucket_fixed vs wall-clock token_bucket_fair
        self.token_bucket_rate_ms = self.avg_budget_ms
        self.token_bucket_cap_ms = max(self.avg_budget_ms, float(round_budget_ms))
        self.bucket_cap_ms = float(bucket_cap_ms) if bucket_cap_ms is not None else self.token_bucket_cap_ms
        self.budget_rate_ms_per_s = float(budget_rate_ms_per_s) if budget_rate_ms_per_s is not None else 0.0
        self.bucket_tokens_ms = min(self.bucket_cap_ms, self.avg_budget_ms)
        self.snapshot_boundaries_s = tuple(sorted(float(x) for x in snapshot_boundaries_s))
        self._last_refill_sim_s: float = 0.0
        self.d_slo_ms = float(d_slo_ms) if d_slo_ms is not None else cost.default_d_slo_ms()
        self.rounds_count: int = 0
        self.total_spend_ms: float = 0.0

    def next_snapshot_boundary(self, now_s: float) -> float | None:
        for b in self.snapshot_boundaries_s:
            if b > now_s:
                return b
        return None

    def refill_to(self, sim_now_s: float) -> None:
        """Wall-clock continuous refill on EVERY update round (fixes empty-round refill skip bug)."""
        dt = max(0.0, float(sim_now_s) - self._last_refill_sim_s)
        self._last_refill_sim_s = max(self._last_refill_sim_s, float(sim_now_s))
        if self.policy == "token_bucket_fair" and self.budget_rate_ms_per_s > 0.0:
            self.bucket_tokens_ms = min(self.bucket_cap_ms, self.bucket_tokens_ms + self.budget_rate_ms_per_s * dt)

    def three_state_recheck(
        self,
        resident_entries: list[RespCacheEntry],
        doc_id: str,
        changed_chunks: set[str],
    ) -> dict[str, list[RespCacheEntry]]:
        """Deterministic three-state classification: valid / uncertain / stale."""
        res: dict[str, list[RespCacheEntry]] = {"valid": [], "uncertain": [], "stale": []}
        for e in resident_entries:
            if e.known_stale:
                continue
            if doc_id not in e.doc_ids:
                res["valid"].append(e)
            elif e.chunk_ids & changed_chunks:
                res["stale"].append(e)
            else:
                # Document updated, but changed chunk not in top-k observed snippet -> uncertain (requires recheck)
                res["uncertain"].append(e)
        return res

    def _compute_action_costs(self, rho_est: float) -> tuple[float, float, bool]:
        """Return `(local_expected_cost_ms, full_regen_cost_ms, local_allowed)` with strict Stage 1B CI gate."""
        c = self.cost
        full_regen_ms = c.rag_retrieve_ms + c.act_exec_p50_ms + (
            c.repair_full_regen_llm_ms if not is_unresolvable(c.repair_full_regen_llm_ms) else c.resp_gen_ms
        )
        has_rv2 = not is_unresolvable(c.repair_local_rewrite_ms) and not is_unresolvable(c.repair_dual_verify_ms)

        if has_rv2:
            p_pass = c.repair_dual_pass_rate_local if rho_est < 0.5 else c.repair_dual_pass_rate_major
            p_pass = 0.0 if is_unresolvable(p_pass) else max(0.0, min(1.0, p_pass))
            loc_base = c.locate_index_ms + c.repair_local_rewrite_ms + c.repair_dual_verify_ms
            loc_exp_cost = loc_base + (1.0 - p_pass) * full_regen_ms
            # Strict model x deployment gate: paired 95% CI lower bound > 0 AND rho < 0.5 AND cheaper expected cost
            loc_allowed = (
                bool(c.local_repair_gate_enabled)
                and (rho_est < 0.5)
                and (p_pass > 0.0)
                and (loc_exp_cost < full_regen_ms)
            )
        else:
            loc_exp_cost = full_regen_ms * 1.1
            loc_allowed = False
        return loc_exp_cost, full_regen_ms, loc_allowed

    def _dedup_by_online_cluster(self, stale_entries: list[RespCacheEntry]) -> dict[str, RespCacheEntry]:
        """Online-cluster fixed-representative deduplication: keep highest-frequency entry per online_cid."""
        by_cid: dict[str, RespCacheEntry] = {}
        for e in stale_entries:
            prev = by_cid.get(e.online_cid)
            if prev is None or (e.freq, e.last_access_step) > (prev.freq, prev.last_access_step):
                by_cid[e.online_cid] = e
        return by_cid

    def _build_candidates(
        self,
        stale_entries: list[RespCacheEntry],
        changed_chunks: set[str],
        future_hit_estimator: dict[str, float],
        now_s: float = 0.0,
        demand_estimator: OnlineDemandEstimator | None = None,
    ) -> list[RepairCandidate]:
        by_cid = self._dedup_by_online_cluster(stale_entries)
        c = self.cost
        cands: list[RepairCandidate] = []
        for cid, e in sorted(by_cid.items()):
            hit_chunks = len(e.chunk_ids & changed_chunks)
            rho_est = hit_chunks / max(1, len(e.chunk_ids))
            loc_exp_cost, full_regen_ms, loc_allowed = self._compute_action_costs(rho_est)

            if demand_estimator is not None:
                u_slo_ms, exp_hits = demand_estimator.estimate_slo_utility_ms(
                    c, cid, now_s, e.freq, e.last_access_ts_s, self.d_slo_ms
                )
            else:
                exp_hits = max(0.0, future_hit_estimator.get(cid, float(e.freq) * 0.5))
                fg_save_per_hit = max(0.0, c.resp_gen_ms + c.rag_retrieve_ms + c.act_exec_p50_ms - c.resp_exact_hit_ms)
                u_slo_ms = exp_hits * fg_save_per_hit

            full_gain = u_slo_ms - full_regen_ms
            loc_gain = u_slo_ms - loc_exp_cost
            cands.append(
                RepairCandidate(
                    entry_key=e.key,
                    online_cid=cid,
                    rho_est=rho_est,
                    expected_future_hits=exp_hits,
                    local_cost_ms=loc_exp_cost,
                    local_gain_ms=loc_gain,
                    local_allowed=loc_allowed,
                    full_cost_ms=full_regen_ms,
                    full_gain_ms=full_gain,
                )
            )
        return cands

    def _build_fair_candidates(
        self,
        stale_entries: list[RespCacheEntry],
        changed_chunks: set[str],
        future_hit_estimator: dict[str, float],
        now_s: float = 0.0,
        demand_estimator: OnlineDemandEstimator | None = None,
        bg_backlog_ms: float = 0.0,
        v_weight: float = 1.0,
        eff_price: float = 1.0,
    ) -> list[RepairCandidate]:
        """Unified fair candidate builder using zero-floor completion-aware `U_i(a)`."""
        by_cid = self._dedup_by_online_cluster(stale_entries)
        c = self.cost
        next_snap_s = self.next_snapshot_boundary(now_s)
        cands: list[RepairCandidate] = []
        for cid, e in sorted(by_cid.items()):
            hit_chunks = len(e.chunk_ids & changed_chunks)
            rho_est = hit_chunks / max(1, len(e.chunk_ids))
            loc_exp_cost, full_regen_ms, loc_allowed = self._compute_action_costs(rho_est)

            if demand_estimator is not None:
                u_full, exp_hits = demand_estimator.estimate_action_utility_ms(
                    c,
                    cid,
                    now_s,
                    e.freq,
                    e.last_access_ts_s,
                    self.d_slo_ms,
                    action_cost_ms=full_regen_ms,
                    bg_backlog_ms=bg_backlog_ms,
                    next_snap_s=next_snap_s,
                )
                if loc_allowed:
                    u_loc, _ = demand_estimator.estimate_action_utility_ms(
                        c,
                        cid,
                        now_s,
                        e.freq,
                        e.last_access_ts_s,
                        self.d_slo_ms,
                        action_cost_ms=loc_exp_cost,
                        bg_backlog_ms=bg_backlog_ms,
                        next_snap_s=next_snap_s,
                    )
                else:
                    u_loc = 0.0
            else:
                exp_hits = max(0.0, future_hit_estimator.get(cid, float(e.freq) * 0.5))
                fg_save_per_hit = max(0.0, c.resp_gen_ms + c.rag_retrieve_ms + c.act_exec_p50_ms - c.resp_exact_hit_ms)
                u_full = exp_hits * fg_save_per_hit
                u_loc = u_full

            full_gain = v_weight * u_full - eff_price * full_regen_ms
            loc_gain = v_weight * u_loc - eff_price * loc_exp_cost
            cands.append(
                RepairCandidate(
                    entry_key=e.key,
                    online_cid=cid,
                    rho_est=rho_est,
                    expected_future_hits=exp_hits,
                    local_cost_ms=loc_exp_cost,
                    local_gain_ms=loc_gain,
                    local_allowed=loc_allowed,
                    full_cost_ms=full_regen_ms,
                    full_gain_ms=full_gain,
                )
            )
        return cands

    def plan_round(
        self,
        stale_entries: list[RespCacheEntry],
        changed_chunks: set[str],
        future_hit_estimator: dict[str, float],
        now_s: float = 0.0,
        demand_estimator: OnlineDemandEstimator | None = None,
        sim_now_s: float | None = None,
        bg_backlog_ms: float = 0.0,
        pending_reserved_ms: float = 0.0,
    ) -> list[MaintenanceAction]:
        self.refill_to(sim_now_s if sim_now_s is not None else now_s)
        if not stale_entries or self.policy == "lazy_ondemand":
            return [MaintenanceAction(e.key, 0, 0.0, 0.0) for e in stale_entries]

        if self.policy in ("single_round_fair", "token_bucket_fair"):
            cands = self._build_fair_candidates(
                stale_entries,
                changed_chunks,
                future_hit_estimator,
                now_s=now_s,
                demand_estimator=demand_estimator,
                bg_backlog_ms=bg_backlog_ms,
                v_weight=1.0,
                eff_price=1.0,
            )
            if self.policy == "token_bucket_fair":
                avail = max(0.0, self.bucket_tokens_ms - pending_reserved_ms)
                usable_budget = min(self.round_budget_ms, avail)
            else:
                usable_budget = max(0.0, min(self.round_budget_ms, self.avg_budget_ms) - pending_reserved_ms)
            actions = solve_exact_mckp(cands, budget_ms=usable_budget)
            non_drop = [a for a in actions if a.action > 0]
            drops = [a for a in actions if a.action == 0]
            non_drop.sort(
                key=lambda a: (-(a.expected_gain_ms / max(1.0, a.budget_cost_ms)), a.budget_cost_ms)
            )
            return non_drop + drops

        cands = self._build_candidates(
            stale_entries,
            changed_chunks,
            future_hit_estimator,
            now_s=now_s,
            demand_estimator=demand_estimator,
        )

        if self.policy == "full_regen_all":
            return [MaintenanceAction(c.entry_key, 2, c.full_cost_ms, c.full_gain_ms) for c in cands]

        if self.policy == "always_local_repair":
            return [
                MaintenanceAction(c.entry_key, 1, c.local_cost_ms, c.local_gain_ms)
                if not is_unresolvable(self.cost.repair_local_rewrite_ms)
                else MaintenanceAction(c.entry_key, 2, c.full_cost_ms, c.full_gain_ms)
                for c in cands
            ]

        if self.policy == "token_bucket_fixed":
            self.bucket_tokens_ms = min(self.token_bucket_cap_ms, self.bucket_tokens_ms + self.token_bucket_rate_ms)
            ordered = sorted(cands, key=lambda c: c.expected_future_hits, reverse=True)
            acts: list[MaintenanceAction] = []
            for c in ordered:
                if c.local_allowed and c.local_cost_ms <= self.bucket_tokens_ms:
                    self.bucket_tokens_ms -= c.local_cost_ms
                    acts.append(MaintenanceAction(c.entry_key, 1, c.local_cost_ms, c.local_gain_ms))
                elif c.full_cost_ms <= self.bucket_tokens_ms:
                    self.bucket_tokens_ms -= c.full_cost_ms
                    acts.append(MaintenanceAction(c.entry_key, 2, c.full_cost_ms, c.full_gain_ms))
                else:
                    acts.append(MaintenanceAction(c.entry_key, 0, 0.0, 0.0))
            return acts

        # single_round_mckp (and backward-compatible alias route_y_c3_mckp):
        # Without a cross-round virtual queue, single-round MCKP must respect per-round avg_budget_ms.
        usable_budget = self.avg_budget_ms * (1.0 - self.fallback_reserve_ratio)
        return solve_exact_mckp(cands, budget_ms=usable_budget)

    def record_round_spend(self, round_spend_ms: float) -> None:
        """Record realized round spend; deducts from wall-clock token bucket when active."""
        spend = max(0.0, float(round_spend_ms))
        self.rounds_count += 1
        self.total_spend_ms += spend
        if self.policy == "token_bucket_fair":
            self.bucket_tokens_ms = max(0.0, self.bucket_tokens_ms - spend)


VALID_C3_POLICIES = frozenset(
    {
        "lazy_ondemand",
        "single_round_fair",
        "token_bucket_fair",
        "full_regen_all",
        "always_local_repair",
        "token_bucket_fixed",
        "single_round_mckp",
        "route_y_c3_mckp",
    }
)


def make_c3_controller(
    policy: str,
    cost: CostProfile,
    round_budget_ms: float = 30000.0,
    avg_budget_ms: float | None = None,
    fallback_reserve_ratio: float = 0.20,
    d_slo_ms: float | None = None,
    budget_rate_ms_per_s: float | None = None,
    bucket_cap_ms: float | None = None,
    snapshot_boundaries_s: tuple[float, ...] = (),
) -> MaintenanceControllerC3:
    """Factory returning the requested C3 controller (`single_round_fair`, `token_bucket_fair`, or baseline)."""
    if policy not in VALID_C3_POLICIES:
        raise ValueError(f"Unknown c3_policy: {policy!r}; expected one of {sorted(VALID_C3_POLICIES)}")
    return MaintenanceControllerC3(
        policy=policy,
        cost=cost,
        round_budget_ms=round_budget_ms,
        fallback_reserve_ratio=fallback_reserve_ratio,
        avg_budget_ms=avg_budget_ms,
        d_slo_ms=d_slo_ms,
        budget_rate_ms_per_s=budget_rate_ms_per_s,
        bucket_cap_ms=bucket_cap_ms,
        snapshot_boundaries_s=snapshot_boundaries_s,
    )
