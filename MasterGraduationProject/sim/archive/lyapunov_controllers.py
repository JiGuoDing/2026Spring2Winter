"""Archival snapshot (2026-12-09) of Lyapunov-based C3 controllers removed from active sim/.

Kept strictly for historical audit traceability against `sim/results/v1_long_v11/` and
`sim/results/v1_long_v12/`. Never imported by active simulation modules or tests.
"""
from __future__ import annotations

import statistics
from typing import Any


def _pct_vals(vals: list[float], p: float) -> float:
    if not vals:
        return 0.0
    s = sorted(vals)
    idx = min(len(s) - 1, max(0, int(round((p / 100.0) * (len(s) - 1)))))
    return float(s[idx])


class LyapunovMCKPController:
    """Archived v1 cross-round Lyapunov Drift-Plus-Penalty + Inner Exact MCKP Controller."""

    def __init__(
        self,
        cost: Any,
        avg_budget_ms: float = 15000.0,
        round_budget_ms: float = 45000.0,
        lyapunov_v: float = 1.0,
        lambda_0: float = 0.25,
        fallback_reserve_ratio: float = 0.20,
        d_slo_ms: float | None = None,
    ) -> None:
        self.policy = "lyapunov_mckp"
        self.cost = cost
        self.avg_budget_ms = float(avg_budget_ms)
        self.round_budget_ms = float(round_budget_ms)
        self.lyapunov_v = float(lyapunov_v)
        self.lambda_0 = max(0.0, float(lambda_0))
        self.fallback_reserve_ratio = float(fallback_reserve_ratio)
        self.d_slo_ms = float(d_slo_ms) if d_slo_ms is not None else cost.default_d_slo_ms()
        self.rounds_count: int = 0
        self.total_spend_ms: float = 0.0
        self.z_queue: float = 0.0
        self.z_history: list[float] = []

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
            "p95": round(_pct_vals(self.z_history, 95), 2),
            "max": round(max(self.z_history), 2),
            "final": round(self.z_history[-1], 2),
        }


class LyapunovMCKPControllerV2:
    """Archived v2 Wall-Clock Signed-Balance Lyapunov + Completion-Aware Exact MCKP."""

    def __init__(
        self,
        cost: Any,
        avg_budget_ms: float = 15000.0,
        round_budget_ms: float = 45000.0,
        lyapunov_v: float = 1.0,
        lambda_0: float = 0.25,
        d_slo_ms: float | None = None,
        budget_rate_ms_per_s: float | None = None,
        bucket_cap_ms: float | None = None,
        q_max_ms: float | None = None,
        snapshot_boundaries_s: tuple[float, ...] = (),
    ) -> None:
        self.policy = "lyapunov_mckp_v2"
        self.cost = cost
        self.avg_budget_ms = float(avg_budget_ms)
        self.round_budget_ms = float(round_budget_ms)
        self.lyapunov_v = float(lyapunov_v)
        self.lambda_0 = max(0.0, float(lambda_0))
        self.d_slo_ms = float(d_slo_ms) if d_slo_ms is not None else cost.default_d_slo_ms()
        self.budget_rate_ms_per_s = float(budget_rate_ms_per_s) if budget_rate_ms_per_s is not None else 0.0
        self.bucket_cap_ms = float(bucket_cap_ms) if bucket_cap_ms is not None else max(self.avg_budget_ms, self.round_budget_ms)
        self.snapshot_boundaries_s = tuple(sorted(float(x) for x in snapshot_boundaries_s))
        self._last_refill_sim_s: float = 0.0
        self.rounds_count: int = 0
        self.total_spend_ms: float = 0.0
        self.r_max_ms: float = max(1.0, self.bucket_cap_ms)
        self.q_max_ms: float = max(1.0, float(q_max_ms) if q_max_ms is not None else self.r_max_ms)
        self.s_balance_ms: float = min(self.r_max_ms, self.avg_budget_ms)
        self.z_queue: float = max(0.0, self.r_max_ms - self.s_balance_ms)
        self.z_history: list[float] = []

    def refill_to(self, sim_now_s: float) -> None:
        dt = max(0.0, float(sim_now_s) - self._last_refill_sim_s)
        self._last_refill_sim_s = max(self._last_refill_sim_s, float(sim_now_s))
        if self.budget_rate_ms_per_s > 0.0:
            self.s_balance_ms = min(self.r_max_ms, self.s_balance_ms + self.budget_rate_ms_per_s * dt)
            self.z_queue = max(0.0, self.r_max_ms - self.s_balance_ms)

    def update_virtual_queue(self, round_spend_ms: float) -> float:
        spend = max(0.0, float(round_spend_ms))
        self.rounds_count += 1
        self.total_spend_ms += spend
        self.s_balance_ms = min(self.r_max_ms, self.s_balance_ms - spend)
        self.z_queue = max(0.0, self.r_max_ms - self.s_balance_ms)
        self.z_history.append(self.z_queue)
        return self.z_queue

    def z_stats(self) -> dict[str, float]:
        if not self.z_history:
            return {"mean": 0.0, "p95": 0.0, "max": 0.0, "final": 0.0}
        return {
            "mean": round(statistics.fmean(self.z_history), 2),
            "p95": round(_pct_vals(self.z_history, 95), 2),
            "max": round(max(self.z_history), 2),
            "final": round(self.z_history[-1], 2),
        }
