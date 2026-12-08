"""C3: Update-Triggered Maintenance, Zero-Leakage Online Demand Estimator & Lyapunov + MCKP Controller.

Implements:
  - Deterministic three-state recheck (`valid`, `uncertain`, `stale`) triggered at
    update notification time `notified_at` (never peeking at `effective_at`).
  - Online-cluster fixed-representative deduplication.
  - Strict model x deployment paired 95% CI lower bound > 0 gate for `a=1` (`local_repair`),
    combined with per-candidate `rho < 0.5` and expected net-cost check.
  - Zero-leakage `OnlineDemandEstimator` using ONLY past online arrivals, recency,
    past-only 24h time-of-day load histogram, and current foreground queue wait EMA.
  - Exact inner Multiple-Choice Knapsack Problem (MCKP) solver under hard per-round
    budget cap `B_max_round` and fallback reserve.
  - Outer Lyapunov virtual queue `Z_{t+1} = max(Z_t + b_t - B_bar, 0)` in
    `LyapunovMCKPController` (`c3_policy="lyapunov_mckp"`).
  - Full baseline suite: `lazy_ondemand`, `full_regen_all`, `always_local_repair`,
    `token_bucket_fixed`, `single_round_mckp` (alias `route_y_c3_mckp`), `lyapunov_mckp`.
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
    """Update-triggered C3 controller supporting single-round MCKP, Lyapunov+MCKP, and baselines."""

    def __init__(
        self,
        policy: str,
        cost: CostProfile,
        round_budget_ms: float = 30000.0,
        fallback_reserve_ratio: float = 0.20,
        token_bucket_rate_ms: float = 15000.0,
        token_bucket_cap_ms: float = 45000.0,
        avg_budget_ms: float | None = None,
        lyapunov_v: float = 1.0,
        d_slo_ms: float | None = None,
    ) -> None:
        self.policy = policy
        self.cost = cost
        self.round_budget_ms = float(round_budget_ms)
        self.fallback_reserve_ratio = float(fallback_reserve_ratio)
        self.avg_budget_ms = float(avg_budget_ms) if avg_budget_ms is not None else float(token_bucket_rate_ms)
        # Fair budget parity: token bucket refills at long-term average budget B_bar and caps at round_budget_ms
        self.token_bucket_rate_ms = self.avg_budget_ms
        self.token_bucket_cap_ms = max(self.avg_budget_ms, float(round_budget_ms))
        self.bucket_tokens_ms = self.avg_budget_ms
        self.lyapunov_v = float(lyapunov_v)
        self.d_slo_ms = float(d_slo_ms) if d_slo_ms is not None else cost.default_d_slo_ms()
        self.rounds_count: int = 0
        self.total_spend_ms: float = 0.0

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

    def plan_round(
        self,
        stale_entries: list[RespCacheEntry],
        changed_chunks: set[str],
        future_hit_estimator: dict[str, float],
        now_s: float = 0.0,
        demand_estimator: OnlineDemandEstimator | None = None,
    ) -> list[MaintenanceAction]:
        if not stale_entries or self.policy == "lazy_ondemand":
            return [MaintenanceAction(e.key, 0, 0.0, 0.0) for e in stale_entries]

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

    def update_virtual_queue(self, round_spend_ms: float) -> float:
        """Record realized round spend; overridden by `LyapunovMCKPController` to track Z_t."""
        self.rounds_count += 1
        self.total_spend_ms += max(0.0, float(round_spend_ms))
        return 0.0

    def z_stats(self) -> dict[str, float]:
        return {"mean": 0.0, "p95": 0.0, "max": 0.0, "final": 0.0}


class LyapunovMCKPController(MaintenanceControllerC3):
    """Cross-round Lyapunov Drift-Plus-Penalty + Inner Exact MCKP Controller (`c3_policy='lyapunov_mckp'`).

    Outer virtual queue:
        Z_{t+1} = max(Z_t + b_t - B_bar, 0)
    Inner exact MCKP at round t:
        max_{a_i in A_i} sum_i (V * U_i^SLO(a_i) - (Z_t / B_bar) * c_i(a_i))
        s.t. sum_i c_i(a_i) <= B_max_round * (1 - fallback_reserve_ratio)
    where A_i = {0, 1, 2} iff strict Stage 1B paired 95% CI lower bound > 0 and rho < 0.5,
    and A_i = {0, 2} otherwise (automatically disabling local_repair on gpt-oss & Qwen3.8).
    """

    def __init__(
        self,
        cost: CostProfile,
        avg_budget_ms: float = 15000.0,
        round_budget_ms: float = 45000.0,
        lyapunov_v: float = 1.0,
        lambda_0: float = 0.25,
        fallback_reserve_ratio: float = 0.20,
        d_slo_ms: float | None = None,
    ) -> None:
        super().__init__(
            policy="lyapunov_mckp",
            cost=cost,
            round_budget_ms=round_budget_ms,
            fallback_reserve_ratio=fallback_reserve_ratio,
            avg_budget_ms=avg_budget_ms,
            lyapunov_v=lyapunov_v,
            d_slo_ms=d_slo_ms,
        )
        self.lambda_0: float = max(0.0, float(lambda_0))
        self.z_queue: float = 0.0
        self.z_history: list[float] = []

    def plan_round(
        self,
        stale_entries: list[RespCacheEntry],
        changed_chunks: set[str],
        future_hit_estimator: dict[str, float],
        now_s: float = 0.0,
        demand_estimator: OnlineDemandEstimator | None = None,
    ) -> list[MaintenanceAction]:
        if not stale_entries:
            return []

        by_cid = self._dedup_by_online_cluster(stale_entries)
        c = self.cost
        z_price = self.z_queue / max(1.0, self.avg_budget_ms)
        # Explicit pre-registered base price lambda_0 + virtual-queue shadow price Z_t / B_bar
        eff_price = self.lambda_0 + z_price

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

            # Drift-plus-penalty objective: V * U_i^SLO(a) - (1 + Z_t / B_bar) * c_i(a)
            full_dpp = self.lyapunov_v * u_slo_ms - eff_price * full_regen_ms
            loc_dpp = self.lyapunov_v * u_slo_ms - eff_price * loc_exp_cost

            cands.append(
                RepairCandidate(
                    entry_key=e.key,
                    online_cid=cid,
                    rho_est=rho_est,
                    expected_future_hits=exp_hits,
                    local_cost_ms=loc_exp_cost,
                    local_gain_ms=loc_dpp,
                    local_allowed=loc_allowed,
                    full_cost_ms=full_regen_ms,
                    full_gain_ms=full_dpp,
                )
            )

        usable_budget = self.round_budget_ms * (1.0 - self.fallback_reserve_ratio)
        return solve_exact_mckp(cands, budget_ms=usable_budget)

    def update_virtual_queue(self, round_spend_ms: float) -> float:
        spend = max(0.0, float(round_spend_ms))
        self.rounds_count += 1
        self.total_spend_ms += spend
        self.z_queue = max(0.0, self.z_queue + spend - self.avg_budget_ms)
        self.z_history.append(self.z_queue)
        return self.z_queue

    def z_stats(self) -> dict[str, float]:
        if not self.z_history:
            return {"mean": 0.0, "p95": 0.0, "max": 0.0, "final": 0.0}
        return {
            "mean": round(statistics.fmean(self.z_history), 2),
            "p95": round(_pct(self.z_history, 95), 2),
            "max": round(max(self.z_history), 2),
            "final": round(self.z_history[-1], 2),
        }


def make_c3_controller(
    policy: str,
    cost: CostProfile,
    round_budget_ms: float = 30000.0,
    avg_budget_ms: float | None = None,
    lyapunov_v: float = 1.0,
    lambda_0: float = 0.25,
    fallback_reserve_ratio: float = 0.20,
    d_slo_ms: float | None = None,
) -> MaintenanceControllerC3:
    """Factory returning `LyapunovMCKPController` for `lyapunov_mckp` or `MaintenanceControllerC3` otherwise."""
    if policy == "lyapunov_mckp":
        b_bar = float(avg_budget_ms) if avg_budget_ms is not None else float(round_budget_ms) * 0.5
        return LyapunovMCKPController(
            cost=cost,
            avg_budget_ms=b_bar,
            round_budget_ms=round_budget_ms,
            lyapunov_v=lyapunov_v,
            lambda_0=lambda_0,
            fallback_reserve_ratio=fallback_reserve_ratio,
            d_slo_ms=d_slo_ms,
        )
    return MaintenanceControllerC3(
        policy=policy,
        cost=cost,
        round_budget_ms=round_budget_ms,
        fallback_reserve_ratio=fallback_reserve_ratio,
        avg_budget_ms=avg_budget_ms,
        lyapunov_v=lyapunov_v,
        d_slo_ms=d_slo_ms,
    )
