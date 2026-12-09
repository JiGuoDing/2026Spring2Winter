"""Core contracts for Route Y simulation:
  1. Strict ONLINE_EVAL_SPLIT.json zero-leakage guard (`OnlineViewGuard`).
  2. Authoritative 10-path EvalPath cost model (`CostProfile`, `UNRESOLVABLE` on missing).
  3. Deterministic 5-event priority queue `(event_time_s, priority, round_id, entry_id)`.
  4. Runtime checker for all 8 algorithm invariants (`InvariantChecker`).
"""
from __future__ import annotations

import csv
import heapq
import math
import sys
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

import numpy as np

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DATASET_ROOT = PROJECT_ROOT / "dataset"
if str(DATASET_ROOT) not in sys.path:
    sys.path.insert(0, str(DATASET_ROOT))

from common import io  # noqa: E402

SPLIT_CONTRACT_PATH = DATASET_ROOT / "contracts" / "ONLINE_EVAL_SPLIT.json"
PARAMS_PATH = DATASET_ROOT / "config" / "params.json"
MODEL_CMP_PATH = DATASET_ROOT / "costs" / "model_comparison.json"
ACT_PROD_CSV = DATASET_ROOT / "costs" / "act_prod_costs.csv"
ACT_PROD_300_JSONL = DATASET_ROOT / "embeddings" / "calibration" / "act_prod_300.jsonl"
ACT_PLAN_POOL_PATH = DATASET_ROOT / "events" / "act_plan_pool.json"
MODEL_CONC_CSV = DATASET_ROOT / "costs" / "model_concurrency_costs.csv"
FALLBACK_CSV = DATASET_ROOT / "costs" / "fallback_costs.csv"
REPAIR_V2_SUMMARY = DATASET_ROOT / "costs" / "repair_v2" / "repair_v2_summary.json"
EMB_PATH = DATASET_ROOT / "embeddings" / "query_embeddings.npz"

UNRESOLVABLE = float("nan")

# Event priorities for deterministic tie-breaking at equal timestamp
PRIO_UPDATE_NOTIFY = 0
PRIO_FG_RELEASE = 1
PRIO_FG_FINISH = 2
PRIO_BG_COMMIT = 3
PRIO_FG_ACQUIRE = 4
PRIO_BG_STAGE = 5
PRIO_BG_START = PRIO_BG_STAGE
PRIO_REQ_ARRIVAL = 6
PRIO_METRIC_TICK = 7

PERM_RANK = {"public": 1, "staff": 2, "restricted": 3}
SNAP_TO_VER = {"v0": 1, "v1": 2, "v2": 3, "s0": 1, "s1": 2, "s2": 3, "s3": 4, "s4": 5, "s5": 6, "s6": 7, "s7": 8}


def parse_snap_ver(snap: str) -> int:
    """Parse snapshot identifier (`v0..vN` or `s0..sN`) to 1-based version integer."""
    if snap in SNAP_TO_VER:
        return SNAP_TO_VER[snap]
    if len(snap) >= 2 and snap[0] in ("v", "s") and snap[1:].isdigit():
        return int(snap[1:]) + 1
    return 1


class LeakageError(RuntimeError):
    """Raised when online code attempts to read an eval_only field."""


def is_unresolvable(val: float) -> bool:
    return math.isnan(val)


def parse_iso_ts(ts: str) -> float:
    """Convert ISO UTC timestamp to seconds since 2024-05-15T00:00:00Z."""
    s = ts.strip()
    if s.endswith("Z"):
        s = s[:-1] + "+00:00"
    dt = datetime.fromisoformat(s)
    base = datetime.fromisoformat("2024-05-15T00:00:00+00:00")
    return (dt - base).total_seconds()


def load_online_whitelists() -> dict[str, set[str]]:
    spec = io.read_json(SPLIT_CONTRACT_PATH)
    return {tbl: set(cfg["online_visible"]) for tbl, cfg in spec["tables"].items()}


class OnlineViewGuard:
    """Strict whitelist wrapper enforcing ONLINE_EVAL_SPLIT.json."""

    __slots__ = ("_table", "_allowed", "_data")

    def __init__(
        self,
        table: str,
        raw: dict[str, Any],
        allowed: set[str],
        extra_online: dict[str, Any] | None = None,
    ) -> None:
        self._table = table
        self._allowed = allowed
        self._data = {k: raw[k] for k in allowed if k in raw}
        if extra_online:
            for k, v in extra_online.items():
                if k not in allowed:
                    raise LeakageError(f"[{table}] 禁止注入非白名单在线字段: {k}")
                self._data[k] = v

    def __getitem__(self, key: str) -> Any:
        if key not in self._allowed:
            raise LeakageError(f"[{self._table}] 在线算法严禁读取 eval_only 字段: {key}")
        return self._data[key]

    def get(self, key: str, default: Any = None) -> Any:
        if key not in self._allowed:
            raise LeakageError(f"[{self._table}] 在线算法严禁读取 eval_only 字段: {key}")
        return self._data.get(key, default)

    def keys(self) -> set[str]:
        return set(self._data.keys())


@dataclass(frozen=True)
class CostProfile:
    model_slot: str
    rag_mode: str
    act_mode: str
    # Local lookup / check / fallback overheads (measured=1)
    resp_exact_hit_ms: float = 0.0084
    resp_sem_hit_ms: float = 1.41
    resp_exact_fallback_ms: float = 0.0005
    resp_sem_fallback_ms: float = 0.0096
    rag_reuse_hit_ms: float = 0.0081
    rag_stale_fallback_ms: float = 0.0013
    act_reuse_hit_ms: float = 0.0084
    act_stale_fallback_ms: float = 0.0004
    plan_slot_bind_hit_ms: float = 0.0143
    plan_slot_bind_fallback_ms: float = 0.0076
    locate_index_ms: float = 0.0110
    # Heavy execution stage costs (measured)
    rag_retrieve_ms: float = 213.0
    act_exec_p50_ms: float = 324.9785
    act_exec_mean_ms: float = 1016.9270
    act_exec_by_diff_p50: dict[str, float] = field(default_factory=dict)
    act_exec_by_diff_mean: dict[str, float] = field(default_factory=dict)
    plan_gen_ms: float = UNRESOLVABLE
    resp_gen_ms: float = UNRESOLVABLE
    # Stage 1B SQL-injected repair_v2 measured stats (UNRESOLVABLE until Stage 1B completes)
    repair_local_rewrite_ms: float = UNRESOLVABLE
    repair_dual_verify_ms: float = UNRESOLVABLE
    repair_full_regen_llm_ms: float = UNRESOLVABLE
    repair_dual_pass_rate_local: float = UNRESOLVABLE
    repair_dual_pass_rate_major: float = UNRESOLVABLE
    repair_gold_acc_local_pass: float = UNRESOLVABLE
    repair_gold_acc_full: float = UNRESOLVABLE
    # Model x deployment paired 95% CI lower bound gate for a=1 (local_repair)
    repair_local_net_saving_ci95_lo_all: float = UNRESOLVABLE
    repair_local_net_saving_ci95_lo_local: float = UNRESOLVABLE
    local_repair_gate_enabled: bool = False
    # Measured token estimates (plan vs resp)
    token_mean_plan: float = 460.0
    token_mean_resp: float = 865.0
    # Empirical SQLite I/O contention factor under full pool load (derived from act_prod_costs.csv)
    act_sql_contention_mult: float = 1.55
    # Concurrency curves (c -> mean_ms)
    llm_conc_mean_ms: dict[int, float] = field(default_factory=dict)
    llm_conc_p50_ms: dict[int, float] = field(default_factory=dict)
    act_conc_p50_ms: dict[int, float] = field(default_factory=dict)
    act_conc_mean_ms: dict[int, float] = field(default_factory=dict)
    act_pool_size: int = 4

    def default_d_slo_ms(self) -> float:
        """Model- and deployment-scaled default foreground SLO threshold (ms)."""
        base = self.resp_gen_ms + self.rag_retrieve_ms + self.act_exec_p50_ms
        if is_unresolvable(base):
            return 10000.0
        return round(base * 1.8, 2)

    def delta_t_plan(self) -> float:
        return max(0.0, self.plan_gen_ms - self.plan_slot_bind_hit_ms)

    def delta_t_rag(self) -> float:
        return max(0.0, self.rag_retrieve_ms - self.rag_reuse_hit_ms)

    def delta_t_act(self, difficulty: str = "all") -> float:
        base = self.act_exec_by_diff_p50.get(difficulty, self.act_exec_p50_ms)
        return max(0.0, base - self.act_reuse_hit_ms)

    def full_nocache_ms(self, obj_types: set[str], difficulty: str = "all") -> float:
        total = self.resp_gen_ms
        if "plan" in obj_types:
            total += self.plan_gen_ms
        if "rag" in obj_types:
            total += self.rag_retrieve_ms
        if "act" in obj_types:
            total += self.act_exec_by_diff_p50.get(difficulty, self.act_exec_p50_ms)
        return total


def load_cost_profile(
    model_slot: str = "gemma-4-26b-a4b",
    rag_mode: str = "gpu_100k",
    act_mode: str = "prod_c1",
) -> CostProfile:
    mc = io.read_json(MODEL_CMP_PATH)["models"]
    if model_slot not in mc:
        raise ValueError(f"Unknown model_slot: {model_slot}")
    m300 = mc[model_slot]["main_300"]

    rag_ms_map = {
        "gpu_100k": 213.0,
        "cpu_100k": 1922.4,
        "local_bm25": 6.16,
    }
    if rag_mode not in rag_ms_map:
        raise ValueError(f"Unknown rag_mode: {rag_mode}")

    # Load ACT prod costs
    act_by_diff_p50: dict[str, float] = {}
    act_by_diff_mean: dict[str, float] = {}
    act_conc_p50: dict[int, float] = {}
    act_conc_mean: dict[int, float] = {}
    sql_exec_conc_mean: dict[int, float] = {}
    target_act_c = 8 if act_mode in ("act_c8", "prod_c8") else 1
    with ACT_PROD_CSV.open("r", encoding="utf-8", newline="") as f:
        for r in csv.DictReader(f):
            c = int(r["concurrency"])
            d = r["difficulty"]
            if r["stage"] == "sql_execute" and d == "all":
                sql_exec_conc_mean[c] = float(r["mean_ms"])
            if r["stage"] != "e2e_client":
                continue
            if c == target_act_c:
                act_by_diff_p50[d] = float(r["p50_ms"])
                act_by_diff_mean[d] = float(r["mean_ms"])
            if d == "all":
                act_conc_p50[c] = float(r["p50_ms"])
                act_conc_mean[c] = float(r["mean_ms"])

    if 1 in sql_exec_conc_mean and sql_exec_conc_mean[1] > 0.0:
        ratios = [sql_exec_conc_mean[c] / sql_exec_conc_mean[1] for c in (8, 16) if c in sql_exec_conc_mean]
        act_sql_contention_mult = sum(ratios) / len(ratios) if ratios else 1.55
    else:
        act_sql_contention_mult = 1.55

    if act_mode == "local_sqlite":
        act_p50 = 1.16
        act_mean = 1.16
        act_by_diff_p50 = {k: 1.16 for k in ("all", "single_table", "join", "nested_agg")}
        act_by_diff_mean = dict(act_by_diff_p50)
    else:
        act_p50 = act_by_diff_p50.get("all", 324.9785)
        act_mean = act_by_diff_mean.get("all", 1016.9270)

    # Load LLM concurrency curves
    llm_conc_mean: dict[int, float] = {}
    llm_conc_p50: dict[int, float] = {}
    with MODEL_CONC_CSV.open("r", encoding="utf-8", newline="") as f:
        for r in csv.DictReader(f):
            if r["model_slot"] == model_slot:
                c = int(r["concurrency"])
                llm_conc_mean[c] = float(r["mean_ms"])
                llm_conc_p50[c] = float(r["p50_ms"])

    # Map (rag_mode, act_mode) to Stage 1B deployment_e2e key
    if rag_mode == "local_bm25" or act_mode == "local_sqlite":
        dep_key = "local_bm25_act"
    elif rag_mode == "cpu_100k":
        dep_key = "prod_rag_cpu_act_c8"
    else:
        dep_key = "prod_rag_gpu_act_c1"

    # Load Stage 1B SQL-injected repair_v2 summary if present
    rep_rw = UNRESOLVABLE
    rep_vf = UNRESOLVABLE
    rep_full = UNRESOLVABLE
    rep_pass_loc = UNRESOLVABLE
    rep_pass_maj = UNRESOLVABLE
    rep_acc_loc = UNRESOLVABLE
    rep_acc_full = UNRESOLVABLE
    rep_ci_lo_all = UNRESOLVABLE
    rep_ci_lo_loc = UNRESOLVABLE
    local_gate_enabled = False
    if REPAIR_V2_SUMMARY.is_file():
        rv2 = io.read_json(REPAIR_V2_SUMMARY).get("models", {}).get(model_slot)
        if rv2:
            st_all = rv2["strata"].get("changed_all_30", {})
            st_loc = rv2["strata"].get("local_change_rho_lt_05", {})
            st_maj = rv2["strata"].get("major_change_rho_ge_05", {})
            if st_all.get("n_pairs", 0) > 0:
                rep_rw = float(st_all["local_rewrite_mean_ms"])
                rep_vf = float(st_all["dual_verify_mean_ms"])
                rep_full = float(st_all["full_regen_llm_mean_ms"])
                rep_acc_loc = float(st_all["local_with_fallback_e2e_gold_pass_pct_ci"]["point"]) / 100.0
                rep_acc_full = float(st_all["full_gold_num_pass_pct_ci"]["point"]) / 100.0
                dep_all = st_all.get("deployment_e2e", {}).get(dep_key, {})
                if "net_saving_pct_clustered_ci" in dep_all:
                    rep_ci_lo_all = float(dep_all["net_saving_pct_clustered_ci"]["ci95_lo"])
            if st_loc.get("n_pairs", 0) > 0:
                rep_pass_loc = float(st_loc["local_dual_pass_pct_ci"]["point"]) / 100.0
                dep_loc = st_loc.get("deployment_e2e", {}).get(dep_key, {})
                if "net_saving_pct_clustered_ci" in dep_loc:
                    rep_ci_lo_loc = float(dep_loc["net_saving_pct_clustered_ci"]["ci95_lo"])
            if st_maj.get("n_pairs", 0) > 0:
                rep_pass_maj = float(st_maj["local_dual_pass_pct_ci"]["point"]) / 100.0
            # Strict paired 95% CI lower bound > 0 gate for a=1 (local_repair)
            if (
                not is_unresolvable(rep_ci_lo_loc)
                and not is_unresolvable(rep_ci_lo_all)
                and rep_ci_lo_loc > 0.0
                and rep_ci_lo_all > 0.0
            ):
                local_gate_enabled = True

    # Token split proportional to measured plan_mean_ms vs resp_mean_ms
    tok_tot = float(m300.get("token_mean", 1324.5))
    p_ms = float(m300.get("plan_mean_ms", m300["plan_p50_ms"]))
    r_ms = float(m300.get("resp_mean_ms", m300["resp_p50_ms"]))
    plan_share = p_ms / max(1.0, p_ms + r_ms)
    tok_plan = round(tok_tot * plan_share, 2)
    tok_resp = round(tok_tot * (1.0 - plan_share), 2)

    return CostProfile(
        model_slot=model_slot,
        rag_mode=rag_mode,
        act_mode=act_mode,
        rag_retrieve_ms=rag_ms_map[rag_mode],
        act_exec_p50_ms=act_p50,
        act_exec_mean_ms=act_mean,
        act_exec_by_diff_p50=act_by_diff_p50,
        act_exec_by_diff_mean=act_by_diff_mean,
        plan_gen_ms=float(m300["plan_p50_ms"]),
        resp_gen_ms=float(m300["resp_p50_ms"]),
        repair_local_rewrite_ms=rep_rw,
        repair_dual_verify_ms=rep_vf,
        repair_full_regen_llm_ms=rep_full,
        repair_dual_pass_rate_local=rep_pass_loc,
        repair_dual_pass_rate_major=rep_pass_maj,
        repair_gold_acc_local_pass=rep_acc_loc,
        repair_gold_acc_full=rep_acc_full,
        repair_local_net_saving_ci95_lo_all=rep_ci_lo_all,
        repair_local_net_saving_ci95_lo_local=rep_ci_lo_loc,
        local_repair_gate_enabled=local_gate_enabled,
        token_mean_plan=tok_plan,
        token_mean_resp=tok_resp,
        act_sql_contention_mult=act_sql_contention_mult,
        llm_conc_mean_ms=llm_conc_mean,
        llm_conc_p50_ms=llm_conc_p50,
        act_conc_p50_ms=act_conc_p50,
        act_conc_mean_ms=act_conc_mean,
    )


class DeterministicEventQueue:
    """Strict 4-tuple priority queue `(event_time_s, priority, round_id, entry_id)`."""

    def __init__(self) -> None:
        self._heap: list[tuple[float, int, int, str, int, Any]] = []
        self._seq = 0

    def push(self, event_time_s: float, priority: int, round_id: int, entry_id: str, payload: Any) -> None:
        self._seq += 1
        heapq.heappush(self._heap, (float(event_time_s), int(priority), int(round_id), str(entry_id), self._seq, payload))

    def pop(self) -> tuple[float, int, int, str, Any]:
        t, prio, rid, eid, _, payload = heapq.heappop(self._heap)
        return t, prio, rid, eid, payload

    def __len__(self) -> int:
        return len(self._heap)


@dataclass
class InvariantChecker:
    """Enforces 8 core runtime invariants across the simulation."""
    known_stale_hits: int = 0
    future_snapshot_leaks: int = 0
    double_billing_errors: int = 0
    neg_refcount_errors: int = 0
    capacity_overflow_errors: int = 0
    stale_async_commits: int = 0
    neg_latency_errors: int = 0
    leakage_violations: int = 0
    concurrency_cap_errors: int = 0
    _billed_reqs: set[str] = field(default_factory=set)

    def check_request_snapshot(self, req_time_s: float, snap_as_of_s: float) -> None:
        if snap_as_of_s > req_time_s + 1e-6:
            self.future_snapshot_leaks += 1
            raise AssertionError(f"Invariant violation: future snapshot leak ({snap_as_of_s} > {req_time_s})")

    def check_billing_once(self, req_id: str, fg_ms: float) -> None:
        if req_id in self._billed_reqs:
            self.double_billing_errors += 1
            raise AssertionError(f"Invariant violation: request {req_id} billed twice")
        if fg_ms < -1e-9 or math.isnan(fg_ms):
            self.neg_latency_errors += 1
            raise AssertionError(f"Invariant violation: invalid fg_ms={fg_ms} on {req_id}")
        self._billed_reqs.add(req_id)

    def check_known_stale(self, is_known_stale: bool) -> None:
        if is_known_stale:
            self.known_stale_hits += 1
            raise AssertionError("Invariant violation: known-stale cache entry served to foreground request")

    def check_pool_capacity(self, pool_name: str, current: int, cap: int) -> None:
        if current > cap:
            self.capacity_overflow_errors += 1
            raise AssertionError(f"Invariant violation: pool {pool_name} overflow ({current} > {cap})")

    def check_rag_refcounts(self, ref_counts: dict[Any, int]) -> None:
        for k, v in ref_counts.items():
            if v < 0:
                self.neg_refcount_errors += 1
                raise AssertionError(f"Invariant violation: negative ref_count={v} for rag chunk {k}")

    def check_async_commit(self, commit_ver: int, current_sys_ver: int) -> bool:
        if commit_ver != current_sys_ver:
            return False  # safely discarded; not a violation unless committed
        return True

    def check_concurrency_cap(self, fg_active: int, bg_active: int, max_k: int) -> None:
        if fg_active + bg_active > max_k:
            self.concurrency_cap_errors += 1
            raise AssertionError(
                f"Invariant violation: fg+bg concurrency cap exceeded ({fg_active}+{bg_active} > {max_k})"
            )

    def assert_all_clean(self) -> None:
        total = (
            self.known_stale_hits
            + self.future_snapshot_leaks
            + self.double_billing_errors
            + self.neg_refcount_errors
            + self.capacity_overflow_errors
            + self.stale_async_commits
            + self.neg_latency_errors
            + self.leakage_violations
            + self.concurrency_cap_errors
        )
        assert total == 0, f"Simulation invariants violated: {self}"


def load_query_embeddings_map() -> dict[str, np.ndarray]:
    z = np.load(EMB_PATH, allow_pickle=False)
    texts = z["query_texts"].tolist()
    embs = z["embeddings"].astype(np.float32)
    return {t: embs[i] for i, t in enumerate(texts)}
