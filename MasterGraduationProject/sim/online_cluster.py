"""C1: Zero-leakage online incremental clustering + version-aware risk gate (Alg.1).

Integrates:
  - Online incremental cosine clustering using ONLY `domain` + `query_emb`
    (enforced via `OnlineViewGuard`).
  - Zero-leakage online query-slot extraction & consistency verifier (comparing
    date ranges, status filters, entity codes, metrics, grouping dimensions,
    aggregation patterns, and subject keywords purely from online-visible fields).
  - Version-aware same-cluster Beta-Bernoulli UCB risk gate controlling semantic
    reuse risk under quality/safety constraints.
  - `plan_slot_binding.py` as engineering enabler for positive-saving `plan` pool
    using exact `extract_plan_slots`, `abstract_plan_template`, `bind_and_validate`.
  - C1 baselines: `exact_only`, `fixed_cosine`, `ungated_semantic`, `route_y_c1`,
    and offline `oracle_cluster_c1`.
"""
from __future__ import annotations

import json
import math
import re
import sys
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np

from .contracts import ACT_PLAN_POOL_PATH, PERM_RANK, OnlineViewGuard

COSTS_DIR = Path(__file__).resolve().parents[1] / "dataset" / "costs"
if str(COSTS_DIR) not in sys.path:
    sys.path.insert(0, str(COSTS_DIR))

import plan_slot_binding as psb  # noqa: E402

_RE_DATE = re.compile(r"(\d{4}-\d{2}-\d{2})\s*至\s*(\d{4}-\d{2}-\d{2})")
_RE_STATUS = re.compile(r"状态码\s*([a-zA-Z0-9_]+)")
_RE_ENTITY = re.compile(r"\b([A-Z]{2}\d{2,4})\b")
_RE_TOPK = re.compile(r"前\s*(\d+)\s*个")
_RE_LIMIT = re.compile(r"最多返回\s*(\d+)\s*条")
_RE_DEC = re.compile(r"保留\s*(\d+)\s*位小数")
_RE_QUOTED = re.compile(r"「([^」]+)」")
_RE_CN_PAREN = re.compile(r"（[^）]*）")
_RE_FILTER_TAIL = re.compile(r"(?:统计口径(?:为|：)|口径按|请按).*$")
_RE_SUBJECT_TERM = re.compile(
    r"(?:统计|汇总|计算|找出|查看|给出|查询|确认)?([\u4e00-\u9fffA-Za-z0-9_]{2,12})(?:的(?:毛金额|净金额|成本额|折扣额|税额|金额|数量|「|指标|比率|占比|平均耗时|调用次数|记录数)|按(?:事件类型|执行状态|是否部分周期|月|客户|门店|渠道|商品状态)|中(?:毛金额|净金额|成本额|折扣额|税额|金额|数量))"
)
_RE_VALID_SNAP = re.compile(r"^[vs]\d+$")

_ONLINE_METRICS: tuple[str, ...] = (
    "毛金额",
    "净金额",
    "成本额",
    "折扣额",
    "税额",
    "平均耗时",
    "调用次数",
    "记录数",
    "比率",
    "占比",
    "环比",
    "加权平均值",
    "指标增量",
    "指标值",
    "数量",
    "金额",
)

_ONLINE_DIMS: tuple[str, ...] = (
    "客户所属大区编码",
    "门店所属大区编码",
    "渠道类型编码",
    "商品状态",
    "事件类型",
    "执行状态",
    "是否部分周期",
    "同一门店",
    "同一客户",
    "同一渠道",
    "按月",
    "客户",
    "门店",
    "渠道",
)

_BOILERPLATE_PREFIXES: tuple[str, ...] = (
    "请帮忙查一下：",
    "请帮我查一下：",
    "帮我查一下：",
    "请查一下：",
    "想确认",
    "请问",
    "麻烦查一下：",
)

_CACHED_ACTS_BY_KEY: dict[str, dict[str, Any]] | None = None


def _load_default_acts_by_key() -> dict[str, dict[str, Any]]:
    global _CACHED_ACTS_BY_KEY
    if _CACHED_ACTS_BY_KEY is None:
        with ACT_PLAN_POOL_PATH.open("r", encoding="utf-8") as f:
            data = json.load(f)
        _CACHED_ACTS_BY_KEY = {a["act_key"]: a for a in data.get("acts", [])}
    return _CACHED_ACTS_BY_KEY


@dataclass(frozen=True)
class OnlineQuerySlots:
    """100% online-observable structured slots extracted purely from `query_text` + `domain`."""

    domain: str
    query_pattern: str
    dates: tuple[tuple[str, str], ...]
    status_codes: tuple[str, ...]
    entity_codes: tuple[str, ...]
    top_k: tuple[str, ...]
    limit_n: tuple[str, ...]
    decimal_places: tuple[str, ...]
    quoted_terms: tuple[str, ...]
    metrics: tuple[str, ...]
    dims: tuple[str, ...]
    exclude_deleted: bool
    currency_cny: bool
    subject_terms: tuple[str, ...]

    def hard_param_key(self) -> tuple[Any, ...]:
        """Critical numeric/filter/metric/dimension slots that must match for safe semantic reuse."""
        return (
            self.domain,
            self.query_pattern,
            self.dates,
            self.status_codes,
            self.entity_codes,
            self.top_k,
            self.limit_n,
            self.decimal_places,
            self.quoted_terms,
            self.metrics,
            self.dims,
            self.exclude_deleted,
            self.currency_cny,
        )


def extract_online_query_slots(query_text: str, domain: str) -> OnlineQuerySlots:
    """Deterministically parse online-visible `query_text` into structured parameter slots."""
    q = str(query_text or "")
    pat, _ = psb.classify_query_pattern(q)

    core = q.strip()
    for pfx in _BOILERPLATE_PREFIXES:
        if core.startswith(pfx):
            core = core[len(pfx) :]
    core = _RE_FILTER_TAIL.sub("", core)
    core = _RE_DATE.sub("", core)
    core = _RE_CN_PAREN.sub("", core)
    raw_subjs = _RE_SUBJECT_TERM.findall(core)
    # Strip trailing punctuation/particles from extracted table/entity keywords
    cleaned_subjs = tuple(sorted({s.strip(" ，、。；：？") for s in raw_subjs if s.strip(" ，、。；：？")}))

    return OnlineQuerySlots(
        domain=str(domain or ""),
        query_pattern=pat,
        dates=tuple(_RE_DATE.findall(q)),
        status_codes=tuple(_RE_STATUS.findall(q)),
        entity_codes=tuple(_RE_ENTITY.findall(q)),
        top_k=tuple(_RE_TOPK.findall(q)),
        limit_n=tuple(_RE_LIMIT.findall(q)),
        decimal_places=tuple(_RE_DEC.findall(q)),
        quoted_terms=tuple(_RE_QUOTED.findall(q)),
        metrics=tuple(m for m in _ONLINE_METRICS if m in q),
        dims=tuple(d for d in _ONLINE_DIMS if d in q),
        exclude_deleted=("剔除作废行" in q),
        currency_cny=("人民币记账口径" in q),
        subject_terms=cleaned_subjs,
    )


def verify_lightweight_subject_consistency(
    req_onl: OnlineViewGuard,
    cand_query_text: str,
    cand_domain: str,
) -> bool | None:
    """Fifth-draft lightweight feedback check: compares ONLY deduplicated `subject_terms`.

    NEVER reads `plan_id` or `act_key`. Returns `None` if either side has empty
    subject terms (undecidable; caller skips updating cluster/domain counts).
    """
    req_slots = extract_online_query_slots(req_onl["query_text"], req_onl["domain"])
    cand_slots = extract_online_query_slots(cand_query_text, cand_domain)
    if not req_slots.subject_terms or not cand_slots.subject_terms:
        return None
    return req_slots.subject_terms == cand_slots.subject_terms


def verify_online_consistency(
    req_onl: OnlineViewGuard,
    cand_query_text: str,
    cand_domain: str,
    cand_plan_id: str = "",
    cand_act_key: str = "",
) -> bool:
    """100% online-observable consistency verifier for RiskGateC1 feedback.

    Compares parsed online query slots (date range, domain, entity/table keywords,
    metric keywords, status filter, aggregation pattern) and online-visible tool/plan
    signatures between the incoming request and the reused cached entry.
    NEVER reads any `eval_only` field.
    """
    req_slots = extract_online_query_slots(req_onl["query_text"], req_onl["domain"])
    cand_slots = extract_online_query_slots(cand_query_text, cand_domain)
    if req_slots.hard_param_key() != cand_slots.hard_param_key():
        return False
    if req_slots.subject_terms != cand_slots.subject_terms:
        return False
    req_plan_id = req_onl.get("plan_id", "")
    req_act_key = req_onl.get("act_key", "")
    if cand_plan_id and req_plan_id and cand_plan_id != req_plan_id:
        return False
    if cand_act_key and req_act_key and cand_act_key != req_act_key:
        return False
    return True


class OnlineClusterer:
    """Zero-leakage streaming same-domain cosine centroid clusterer."""

    def __init__(self, tau_cls: float = 0.94) -> None:
        self.tau_cls = float(tau_cls)
        # domain -> list of [sum_vec, unit_centroid, count, cluster_id]
        self._clusters: dict[str, list[list[Any]]] = defaultdict(list)

    def assign(self, req: OnlineViewGuard) -> str:
        dom: str = req["domain"]
        vec: np.ndarray = req["query_emb"]
        c_list = self._clusters[dom]
        best_idx = -1
        best_sim = -1.0
        for idx, c in enumerate(c_list):
            sim = float(np.dot(vec, c[1]))
            if sim > best_sim:
                best_sim = sim
                best_idx = idx
        if best_idx >= 0 and best_sim >= self.tau_cls:
            c = c_list[best_idx]
            c[0] = c[0] + vec
            norm = float(np.linalg.norm(c[0]))
            c[1] = c[0] / norm if norm > 1e-12 else vec
            c[2] += 1
            return str(c[3])
        cid = f"online_{dom}_{len(c_list):03d}"
        c_list.append([vec.copy(), vec.copy(), 1, cid])
        return cid


@dataclass
class ClusterRiskStats:
    """Version-aware Beta-Bernoulli risk statistics for a (cluster, sys_ver_epoch)."""

    unsafe_count: float = 0.0
    total_count: float = 0.0

    def risk_ucb(self, alpha_prior: float = 0.5, beta_prior: float = 4.5, z_conf: float = 1.645) -> float:
        a = alpha_prior + self.unsafe_count
        b = beta_prior + max(0.0, self.total_count - self.unsafe_count)
        mean = a / (a + b)
        var = (a * b) / (((a + b) ** 2) * (a + b + 1.0))
        return min(1.0, mean + z_conf * math.sqrt(max(0.0, var)))


def subject_prior_similarity(sim: float, match: bool | None) -> float:
    """Use only after checking the raw similarity floor. Conflicts are vetoed separately."""
    return 1.0 - (1.0 - sim) / 3.0 if match is True else sim


class RiskGateC1:
    """Version-aware same-cluster feedback borrowing risk gate for semantic `resp` reuse."""

    def __init__(
        self,
        mode: str = "route_y_c1",
        sim_threshold: float = 0.88,
        risk_budget: float = 0.03,
        tau_cls: float = 0.94,
        z_conf: float = 1.645,
        route_y_min_sim: float = 0.92,
    ) -> None:
        self.mode = mode
        self.sim_threshold = float(sim_threshold)
        self.risk_budget = float(risk_budget)
        self.z_conf = float(z_conf)
        self.route_y_min_sim = float(route_y_min_sim)
        self.clusterer = OnlineClusterer(tau_cls=tau_cls)
        # (cluster_id, version_epoch) -> ClusterRiskStats
        self._stats: dict[tuple[str, int], ClusterRiskStats] = defaultdict(ClusterRiskStats)
        # Domain-level fallback prior
        self._dom_stats: dict[tuple[str, int], ClusterRiskStats] = defaultdict(ClusterRiskStats)

    def assign_cluster(self, req: OnlineViewGuard, oracle_cid: str | None = None) -> str:
        if self.mode == "oracle_cluster_c1" and oracle_cid is not None:
            return oracle_cid
        return self.clusterer.assign(req)

    def hard_valid(
        self,
        req_perm: str,
        cached_perm: str,
        req_snap: str,
        cached_snap: str,
        entry_known_stale: bool,
        entry_suspended: bool,
    ) -> bool:
        if entry_known_stale or entry_suspended:
            return False
        if req_snap != cached_snap:
            return False
        # Permission monotonicity: narrow requester cannot reuse wider-privilege cached entry
        if PERM_RANK.get(req_perm, 1) < PERM_RANK.get(cached_perm, 1):
            return False
        return True

    def allow_semantic_reuse(
        self,
        req: OnlineViewGuard,
        online_cid: str,
        sim: float,
        sys_epoch: int,
        delta_t_gain_ms: float,
        penalty_ms: float = 0.0,
        candidate_query_text: str | None = None,
        candidate_domain: str | None = None,
        subject_match: bool | None = None,
    ) -> tuple[bool, float]:
        """Return `(allowed, estimated_risk_ucb)` using strictly online-visible information."""
        if self.mode == "exact_only":
            return False, 1.0
        if sim < self.sim_threshold:
            return False, 1.0
        if self.mode == "ungated_semantic":
            return True, 0.0
        if self.mode == "fixed_cosine":
            # Static cosine threshold baseline (0.95) without structured slot check or risk feedback
            return (sim >= max(self.sim_threshold, 0.95)), 0.0

        # route_y_c1, oracle_cluster_c1, structure_only_v5, lightweight_feedback_v5:
        # Step A: Online structured parameter guard (dates, status, entities, metrics, dims, pattern)
        if candidate_query_text is not None:
            req_slots = extract_online_query_slots(req["query_text"], req["domain"])
            cand_slots = extract_online_query_slots(candidate_query_text, candidate_domain or req["domain"])
            if req_slots.hard_param_key() != cand_slots.hard_param_key():
                return False, 1.0

        # Step B: Minimum semantic similarity floor for risk-gated reuse
        eff_min_sim = max(self.sim_threshold, self.route_y_min_sim)
        if sim < eff_min_sim:
            return False, 1.0

        if self.mode == "structure_only_v5":
            return True, 0.0

        if subject_match is False:
            return False, 1.0
        sim = subject_prior_similarity(sim, subject_match)

        # Step C: Version-aware same-cluster Empirical Bayes Beta-Bernoulli UCB gate
        st = self._stats[(online_cid, sys_epoch)]
        dom_st = self._dom_stats[(req["domain"], sys_epoch)]
        borrowed_unsafe = st.unsafe_count + 0.15 * dom_st.unsafe_count
        borrowed_total = st.total_count + 0.15 * dom_st.total_count
        eff = ClusterRiskStats(unsafe_count=borrowed_unsafe, total_count=borrowed_total)

        # Similarity-calibrated Beta prior: sharp risk penalty as cosine drops toward floor
        sim_margin = max(0.0, min(1.0, (sim - eff_min_sim) / max(1e-6, 1.0 - eff_min_sim)))
        alpha_p = max(0.02, 0.95 * ((1.0 - sim_margin) ** 1.5))
        beta_p = 8.0 + 32.0 * sim_margin
        risk_ucb = eff.risk_ucb(alpha_prior=alpha_p, beta_prior=beta_p, z_conf=self.z_conf)

        if risk_ucb > self.risk_budget:
            return False, risk_ucb
        if penalty_ms > 0.0 and (1.0 - risk_ucb) * delta_t_gain_ms - risk_ucb * penalty_ms <= 0.0:
            return False, risk_ucb
        return True, risk_ucb

    def eval_prior_only_allowed(
        self,
        sim: float,
        delta_t_gain_ms: float,
        penalty_ms: float = 0.0,
        subject_match: bool | None = None,
    ) -> bool:
        """Read-only shadow check using ONLY similarity Beta prior (zero feedback stats)."""
        eff_min_sim = max(self.sim_threshold, self.route_y_min_sim)
        if sim < eff_min_sim or subject_match is False:
            return False
        sim = subject_prior_similarity(sim, subject_match)
        sim_margin = max(0.0, min(1.0, (sim - eff_min_sim) / max(1e-6, 1.0 - eff_min_sim)))
        alpha_p = max(0.02, 0.95 * ((1.0 - sim_margin) ** 1.5))
        beta_p = 8.0 + 32.0 * sim_margin
        risk_ucb = ClusterRiskStats(unsafe_count=0.0, total_count=0.0).risk_ucb(
            alpha_prior=alpha_p, beta_prior=beta_p, z_conf=self.z_conf
        )
        if risk_ucb > self.risk_budget:
            return False
        if penalty_ms > 0.0 and (1.0 - risk_ucb) * delta_t_gain_ms - risk_ucb * penalty_ms <= 0.0:
            return False
        return True

    def record_feedback(self, domain: str, online_cid: str, sys_epoch: int, is_safe: bool) -> None:
        st = self._stats[(online_cid, sys_epoch)]
        st.total_count += 1.0
        if not is_safe:
            st.unsafe_count += 1.0
        dst = self._dom_stats[(domain, sys_epoch)]
        dst.total_count += 1.0
        if not is_safe:
            dst.unsafe_count += 1.0


class PlanSlotBindEnabler:
    """Thin online wrapper over `dataset/costs/plan_slot_binding.py` (engineering enabler)."""

    def __init__(self, cap: int = 60, acts_by_key: dict[str, dict[str, Any]] | None = None) -> None:
        self.cap = max(1, int(cap))
        self.acts_by_key = acts_by_key if acts_by_key is not None else _load_default_acts_by_key()
        self._templates: dict[tuple[str, str], psb.PlanTemplate] = {}

    @staticmethod
    def _to_online_dict(req: OnlineViewGuard) -> tuple[dict[str, Any], bool]:
        """Project online request dict and validate snapshot compatibility without modifying dataset/."""
        raw_online = {k: req[k] for k in req.keys() if k != "query_emb"}
        snap_raw = raw_online.get("snapshot")
        snap_idx = snap_raw.get("index", "") if isinstance(snap_raw, dict) else str(snap_raw or "")
        snap_valid = bool(_RE_VALID_SNAP.match(snap_idx))
        if snap_valid and snap_idx not in psb.VALID_SNAPSHOTS:
            # Normalize v1_long snapshot tags (e.g. s0..s7) to v0 solely for psb gate 3
            raw_online = dict(raw_online)
            if isinstance(snap_raw, dict):
                snap_copy = dict(snap_raw)
                snap_copy["index"] = "v0"
                raw_online["snapshot"] = snap_copy
            else:
                raw_online["snapshot"] = "v0"
        return raw_online, snap_valid

    def canonical_plan_key(self, req: OnlineViewGuard) -> tuple[str, str]:
        """Canonical `(domain, query_pattern)` key matching `PlanTemplateCache(key_mode='domain_pattern')`."""
        raw_online, _ = self._to_online_dict(req)
        slots = psb.extract_plan_slots(raw_online)
        return (slots.domain, slots.query_pattern)

    def try_bind(self, req: OnlineViewGuard) -> tuple[bool, float]:
        """Attempt zero-LLM deterministic slot binding; returns `(hit, local_overhead_ms)`."""
        raw_online, snap_valid = self._to_online_dict(req)
        if not snap_valid:
            return False, 0.0076
        slots = psb.extract_plan_slots(raw_online)
        key = (slots.domain, slots.query_pattern)
        tpl = self._templates.get(key)
        if tpl is None:
            return False, 0.0076
        res = psb.bind_and_validate(
            tpl,
            raw_online,
            self.acts_by_key,
            require_same_domain=True,
            require_same_plan_id=False,
        )
        if res.ok:
            return True, 0.0143
        return False, 0.0076

    def admit_template(self, req: OnlineViewGuard, plan_text: str = "") -> bool:
        """Abstract LLM-generated plan into a reusable `PlanTemplate` and store in template cache."""
        raw_online, snap_valid = self._to_online_dict(req)
        if not snap_valid:
            return False
        slots = psb.extract_plan_slots(raw_online)
        tpl = psb.abstract_plan_template(
            raw_online,
            plan_text or "1. 检索与解析(RAG)；2. 数据取数(ACT)；3. 逻辑计算；4. 校验与作答(RESP)。",
            slots=slots,
        )
        if tpl is None:
            return False
        key = (slots.domain, slots.query_pattern)
        if key not in self._templates and len(self._templates) >= self.cap:
            oldest = next(iter(self._templates))
            del self._templates[oldest]
        self._templates[key] = tpl
        return True
