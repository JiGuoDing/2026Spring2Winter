"""Plan 结构化参数模板与本地确定性槽位绑定模块（思路 1）。

设计原则：
1. 严格遵守 dataset/contracts/ONLINE_EVAL_SPLIT.json 的在线/评测字段隔离，
   仅读取 request_stream 的 online_visible 字段，严禁读取 cluster_id / gold_doc_ids /
   gold_fact_spans / tasks.jsonl。
2. 遵循真实缓存生命周期：冷启动未命中时由规划模型生成 plan_text，再抽离参数槽位
   沉淀为 PlanTemplate；后续命中同结构模板时在本地完成槽位绑定与四项硬前置门控，
   跳过规划模型调用；任一门控不通过时记录探测耗时并回退从头规划。
3. 本模块既服务于 measure_plan_slot_binding.py 的配对标定，也可直接被 C1–C4
   离散事件仿真原型导入复用。
"""
from __future__ import annotations

import re
import time
from dataclasses import dataclass, field
from typing import Any

# 与 dataset/contracts/ONLINE_EVAL_SPLIT.json 严格一致的在线可见字段白名单
ONLINE_VISIBLE_REQ_FIELDS: frozenset[str] = frozenset(
    {
        "req_id",
        "timestamp",
        "query_text",
        "query_emb",
        "plan_id",
        "act_key",
        "domain",
        "permission",
        "snapshot",
        "obj_types",
    }
)

VALID_PERMISSIONS: frozenset[str] = frozenset({"public", "staff", "restricted"})
VALID_SNAPSHOTS: frozenset[str] = frozenset({"v0", "v1", "v2"})
VALID_KEY_MODES: frozenset[str] = frozenset({"domain_pattern", "plan_id_pattern", "pattern_only"})

# ---- 预编译正则（纯本地确定性解析） ----
_RE_DATE_RANGE = re.compile(r"(\d{4}-\d{2}-\d{2})\s*至\s*(\d{4}-\d{2}-\d{2})")
_RE_CN_MONTH = re.compile(r"（\s*20\d{2}\s*年\s*\d{1,2}(?:[—\-~至]\d{1,2})?\s*月\s*）")
_RE_FILTER_CLAUSE = re.compile(
    r"(?:统计口径(?:为|：)|口径按|请按)([^？。]+?)(?:的口径给出结果|给出结果|[？。]|$)"
)
_RE_STATUS_CODE = re.compile(r"状态码\s*([a-zA-Z0-9_]+)")
_RE_ENTITY_CODE = re.compile(r"\b([A-Z]{2}\d{2,4})\b")
_RE_TOP_K = re.compile(r"前\s*(\d+)\s*个")
_RE_LIMIT_N = re.compile(r"最多返回\s*(\d+)\s*条")
_RE_DECIMALS = re.compile(r"保留\s*(\d+)\s*位小数")
_RE_ACT_KEY_IN_TEXT = re.compile(r"\bact_[a-zA-Z0-9_]+\b")
_RE_PLAN_ID_IN_TEXT = re.compile(r"\bplan_\d{2}\b")

_METRIC_CANDIDATES: tuple[str, ...] = (
    "毛金额",
    "净金额",
    "成本额",
    "折扣额",
    "税额",
    "金额",
    "数量",
    "平均耗时",
    "调用次数",
    "记录数",
)

_DIM_CANDIDATES: tuple[str, ...] = (
    "客户所属大区编码",
    "门店所属大区编码",
    "渠道类型编码",
    "商品状态",
    "事件类型",
    "同一门店",
    "同一客户",
    "同一渠道",
    "客户",
    "门店",
    "渠道",
)

# 7 类算子结构的规范化 4 步参数化骨架（与主模型生成计划的四段式结构对齐）
CANONICAL_SKELETONS: dict[str, tuple[str, ...]] = {
    "window_topk": (
        "1. 检索与解析(RAG)：核对 {domain} 域主表（{plan_id}）及维表口径，确认 {group_dim}、{metric_name} 及过滤字段（{filters}）。",
        "2. 数据取数(ACT)：在快照 {snapshot}（权限 {permission}）下调用只读工具 {act_key}，按时间窗 {time_window} 过滤（{filters}）并按 {group_dim} 汇总 {metric_name}。",
        "3. 逻辑计算(ACT/Logic)：对汇总结果应用窗口函数排名（RANK/DENSE_RANK），按 {metric_name} 降序筛选前 {top_k} 个 {group_dim} 并保留名次。",
        "4. 校验与作答(RESP)：核对时间窗 {time_window} 与口径一致性，输出 Top-{top_k} 结果并附证据块。",
    ),
    "window_monthly_top1": (
        "1. 检索与解析(RAG)：核对 {domain} 域主表（{plan_id}）、日期维与业务维表字段，确认 {group_dim}、{metric_name} 及过滤条件（{filters}）。",
        "2. 数据取数(ACT)：在快照 {snapshot}（权限 {permission}）下调用只读工具 {act_key}，按时间窗 {time_window} 与条件（{filters}）按月及 {group_dim} 汇总 {metric_name}。",
        "3. 逻辑计算(ACT/Logic)：按月份分区应用窗口函数排名，保留每月 {metric_name} 最高的 {group_dim}。",
        "4. 校验与作答(RESP)：校验跨月时间窗 {time_window} 完整性与口径一致，输出各月首位结果并附证据块。",
    ),
    "window_monthly_mom": (
        "1. 检索与解析(RAG)：核对 {domain} 域主表（{plan_id}）与日期维关联键，确认 {metric_name} 及过滤条件（{filters}）。",
        "2. 数据取数(ACT)：在快照 {snapshot}（权限 {permission}）下调用只读工具 {act_key}，按时间窗 {time_window} 与条件（{filters}）按月汇总 {metric_name}。",
        "3. 逻辑计算(ACT/Logic)：按月份排序应用 LAG 窗口函数计算相邻月份的 {metric_name} 环比增减额。",
        "4. 校验与作答(RESP)：校验跨月序列连续性与口径一致，输出各月汇总及环比结果并附证据块。",
    ),
    "above_entity_avg_rows": (
        "1. 检索与解析(RAG)：核对 {domain} 域主表（{plan_id}）单据号、{group_dim} 与 {metric_name} 字段定义及口径（{filters}）。",
        "2. 数据取数(ACT)：在快照 {snapshot}（权限 {permission}）下调用只读工具 {act_key}，按时间窗 {time_window} 过滤（{filters}）并计算 {group_dim} 区间平均 {metric_name}。",
        "3. 逻辑计算(ACT/Logic)：筛选 {metric_name} 高于 {group_dim} 平均水平的业务单号，按 {metric_name} 降序截断最多返回 {limit_n} 条。",
        "4. 校验与作答(RESP)：校验返回条数上限（≤{limit_n}）及口径（{filters}），输出清单并附证据块。",
    ),
    "above_group_avg": (
        "1. 检索与解析(RAG)：核对 {domain} 域主表（{plan_id}）与关联维表字段，确认 {group_dim}、{metric_name} 及过滤口径（{filters}）。",
        "2. 数据取数(ACT)：在快照 {snapshot}（权限 {permission}）下调用只读工具 {act_key}，按时间窗 {time_window} 过滤（{filters}）并按 {group_dim} 分组汇总 {metric_name}。",
        "3. 逻辑计算(ACT/Logic)：计算全部 {group_dim} 组汇总均值，过滤保留高于组平均水平的分组并按 {metric_name} 降序排列。",
        "4. 校验与作答(RESP)：确认比较基准为组均值且口径一致，输出入榜分组并附证据块。",
    ),
    "exists_semijoin": (
        "1. 检索与解析(RAG)：核对 {domain} 域主表（{plan_id}）与目标维表关联键，确认实体编码 {entity_code}、{metric_name} 与过滤口径（{filters}）。",
        "2. 数据取数(ACT)：在快照 {snapshot}（权限 {permission}）下调用只读工具 {act_key}，按时间窗 {time_window} 与口径（{filters}）过滤事实记录。",
        "3. 逻辑计算(ACT/Logic)：构造 EXISTS 半连接仅保留可关联至 {group_dim}={entity_code} 维表记录的明细并求 {metric_name} 合计。",
        "4. 校验与作答(RESP)：核对半连接防重复放大与口径一致性，输出合计结果并附证据块。",
    ),
    "group_ratio": (
        "1. 检索与解析(RAG)：核对 {domain} 域主表（{plan_id}）与关联维表口径，确认 {group_dim}、{metric_name} 与过滤条件（{filters}）。",
        "2. 数据取数(ACT)：在快照 {snapshot}（权限 {permission}）下调用只读工具 {act_key}，按时间窗 {time_window} 过滤（{filters}）并按 {group_dim} 汇总 {metric_name}。",
        "3. 逻辑计算(ACT/Logic)：计算全部分组 {metric_name} 总和作为分母，求各组占比（保留 {decimal_places} 位小数）并按比例降序排列。",
        "4. 校验与作答(RESP)：校验各组占比之和与小数精度（{decimal_places} 位），输出结果并附证据块。",
    ),
    "two_stage_entity_agg": (
        "1. 检索与解析(RAG)：核对 {domain} 域主表（{plan_id}）实体键 {group_dim}、{metric_name} 字段定义及口径（{filters}）。",
        "2. 数据取数(ACT)：在快照 {snapshot}（权限 {permission}）下调用只读工具 {act_key}，按时间窗 {time_window} 与口径（{filters}）先按 {group_dim} 聚合 {metric_name}。",
        "3. 逻辑计算(ACT/Logic)：基于第一阶段聚合结果做二次汇总，计算有业务实体数、户均 {metric_name} 与最高 {metric_name}。",
        "4. 校验与作答(RESP)：校验两阶段聚合口径与时间窗 {time_window}，输出汇总指标并附证据块。",
    ),
}

PATTERN_REQUIRED_SLOTS: dict[str, tuple[str, ...]] = {
    "window_topk": ("time_window", "filters", "act_key", "metric_name", "group_dim", "top_k"),
    "window_monthly_top1": ("time_window", "filters", "act_key", "metric_name", "group_dim"),
    "window_monthly_mom": ("time_window", "filters", "act_key", "metric_name"),
    "above_entity_avg_rows": ("time_window", "filters", "act_key", "metric_name", "group_dim", "limit_n"),
    "above_group_avg": ("time_window", "filters", "act_key", "metric_name", "group_dim"),
    "exists_semijoin": ("time_window", "filters", "act_key", "metric_name", "entity_code"),
    "group_ratio": ("time_window", "filters", "act_key", "metric_name", "group_dim", "decimal_places"),
    "two_stage_entity_agg": ("time_window", "filters", "act_key", "metric_name", "group_dim"),
}


def project_online_request(req: dict[str, Any]) -> dict[str, Any]:
    """严格投影在线可见字段，确保在线逻辑永远不接触 eval_only 字段。"""
    return {k: req[k] for k in ONLINE_VISIBLE_REQ_FIELDS if k in req}


@dataclass(frozen=True)
class PlanSlots:
    """从单条在线请求中确定性提取的结构模式与参数槽位。"""

    req_id: str
    domain: str
    plan_id: str
    act_key: str
    permission: str
    snapshot: str
    query_pattern: str
    time_window: str
    start_date: str
    end_date: str
    filters: str
    exclude_deleted: bool
    currency_cny: bool
    status_code: str
    metric_name: str
    group_dim: str
    entity_code: str
    top_k: str
    limit_n: str
    decimal_places: str
    checks_traversed: int = 0

    def as_binding_dict(self) -> dict[str, str]:
        return {
            "domain": self.domain,
            "plan_id": self.plan_id,
            "act_key": self.act_key,
            "permission": self.permission,
            "snapshot": self.snapshot,
            "time_window": self.time_window,
            "filters": self.filters,
            "status_code": self.status_code,
            "metric_name": self.metric_name,
            "group_dim": self.group_dim,
            "entity_code": self.entity_code,
            "top_k": self.top_k,
            "limit_n": self.limit_n,
            "decimal_places": self.decimal_places,
        }


@dataclass(frozen=True)
class PlanTemplate:
    """由模型首次生成计划抽象沉淀的参数化计划模板。"""

    template_id: str
    source_req_id: str
    created_at: str
    domain: str
    plan_id: str
    query_pattern: str
    canonical_steps: tuple[str, ...]
    abstracted_llm_text: str
    required_slots: tuple[str, ...]
    source_concrete_markers: tuple[str, ...] = field(default_factory=tuple)


@dataclass(frozen=True)
class BindResult:
    """一次本地槽位绑定与硬前置门控的执行结果。"""

    ok: bool
    reason: str
    bound_steps: tuple[str, ...]
    bound_llm_text: str
    slots: PlanSlots
    template_id: str
    source_req_id: str
    elapsed_ms: float
    checks_traversed: int


def classify_query_pattern(query_text: str) -> tuple[str, int]:
    """根据在线查询文本判定结构算子模式，同时返回检查分支数。"""
    checks = 1
    if "窗口函数" in query_text:
        checks += 1
        if "环比" in query_text or "相邻月份" in query_text:
            return "window_monthly_mom", checks
        if "每月" in query_text or "按月" in query_text:
            return "window_monthly_top1", checks
        return "window_topk", checks
    checks += 1
    if "EXISTS" in query_text or "半连接" in query_text:
        return "exists_semijoin", checks
    checks += 1
    if "高于" in query_text and "同一" in query_text and "平均水平" in query_text:
        return "above_entity_avg_rows", checks
    checks += 1
    if "高于" in query_text and "平均水平" in query_text:
        return "above_group_avg", checks
    checks += 1
    if "比例" in query_text or "占比" in query_text:
        return "group_ratio", checks
    checks += 1
    if "先按" in query_text and ("户均" in query_text or "再给出" in query_text):
        return "two_stage_entity_agg", checks
    return "unknown", checks


def extract_plan_slots(req: dict[str, Any]) -> PlanSlots:
    """仅基于 online_visible 字段提取参数槽位与算子结构模式。"""
    safe_req = project_online_request(req)
    q = str(safe_req.get("query_text") or "")
    snap_raw = safe_req.get("snapshot")
    snap = snap_raw.get("index", "") if isinstance(snap_raw, dict) else str(snap_raw or "")

    pattern, checks = classify_query_pattern(q)

    m_date = _RE_DATE_RANGE.search(q)
    checks += 1
    if m_date:
        start_d, end_d = m_date.group(1), m_date.group(2)
        tw = f"{start_d} 至 {end_d}"
    else:
        start_d, end_d, tw = "", "", ""

    m_flt = _RE_FILTER_CLAUSE.search(q)
    checks += 1
    flt = m_flt.group(1).strip(" ，、。；") if m_flt else ""

    m_st = _RE_STATUS_CODE.search(flt or q)
    checks += 1
    status_code = m_st.group(1) if m_st else ""

    m_ent = _RE_ENTITY_CODE.search(q)
    checks += 1
    entity_code = m_ent.group(1) if m_ent else ""

    m_topk = _RE_TOP_K.search(q)
    checks += 1
    top_k = m_topk.group(1) if m_topk else ""

    m_lim = _RE_LIMIT_N.search(q)
    checks += 1
    limit_n = m_lim.group(1) if m_lim else ""

    m_dec = _RE_DECIMALS.search(q)
    checks += 1
    decimal_places = m_dec.group(1) if m_dec else ""

    metric_name = ""
    for cand in _METRIC_CANDIDATES:
        checks += 1
        if cand in q:
            metric_name = cand
            break

    group_dim = ""
    for cand in _DIM_CANDIDATES:
        checks += 1
        if cand in q:
            group_dim = cand
            break

    return PlanSlots(
        req_id=str(safe_req.get("req_id") or ""),
        domain=str(safe_req.get("domain") or ""),
        plan_id=str(safe_req.get("plan_id") or ""),
        act_key=str(safe_req.get("act_key") or ""),
        permission=str(safe_req.get("permission") or ""),
        snapshot=snap,
        query_pattern=pattern,
        time_window=tw,
        start_date=start_d,
        end_date=end_d,
        filters=flt,
        exclude_deleted=("剔除作废行" in flt or "剔除作废行" in q),
        currency_cny=("人民币记账口径" in flt or "人民币记账口径" in q),
        status_code=status_code,
        metric_name=metric_name,
        group_dim=group_dim,
        entity_code=entity_code,
        top_k=top_k,
        limit_n=limit_n,
        decimal_places=decimal_places,
        checks_traversed=checks,
    )


def abstract_plan_template(
    req: dict[str, Any],
    raw_plan_text: str,
    slots: PlanSlots | None = None,
) -> PlanTemplate | None:
    """将模型首次生成的 plan_text 抽离参数槽位，沉淀为可跨请求复用的 PlanTemplate。"""
    safe_req = project_online_request(req)
    sl = slots or extract_plan_slots(safe_req)
    if sl.query_pattern not in CANONICAL_SKELETONS:
        return None

    # 将模型原始生成文本中的具体参数值替换为占位符，防止跨题复用时源任务值残留
    abs_txt = raw_plan_text or ""
    abs_txt = _RE_DATE_RANGE.sub("{time_window}", abs_txt)
    abs_txt = _RE_CN_MONTH.sub("", abs_txt)
    abs_txt = _RE_ACT_KEY_IN_TEXT.sub("{act_key}", abs_txt)
    abs_txt = _RE_PLAN_ID_IN_TEXT.sub("{plan_id}", abs_txt)
    if sl.status_code:
        abs_txt = abs_txt.replace(sl.status_code, "{status_code}")
    if sl.entity_code:
        abs_txt = abs_txt.replace(sl.entity_code, "{entity_code}")
    if sl.top_k:
        abs_txt = _RE_TOP_K.sub("前 {top_k} 个", abs_txt)
    if sl.limit_n:
        abs_txt = _RE_LIMIT_N.sub("最多返回 {limit_n} 条", abs_txt)

    markers = tuple(
        m
        for m in (sl.time_window, sl.act_key, sl.entity_code, sl.status_code)
        if m
    )
    return PlanTemplate(
        template_id=f"tpl::{sl.domain}::{sl.query_pattern}::{sl.req_id}",
        source_req_id=sl.req_id,
        created_at=str(safe_req.get("timestamp") or ""),
        domain=sl.domain,
        plan_id=sl.plan_id,
        query_pattern=sl.query_pattern,
        canonical_steps=CANONICAL_SKELETONS[sl.query_pattern],
        abstracted_llm_text=abs_txt,
        required_slots=PATTERN_REQUIRED_SLOTS[sl.query_pattern],
        source_concrete_markers=markers,
    )


def bind_and_validate(
    template: PlanTemplate,
    req: dict[str, Any],
    acts_by_key: dict[str, dict[str, Any]],
    *,
    require_same_domain: bool = True,
    require_same_plan_id: bool = False,
) -> BindResult:
    """对候选模板执行参数提取、四项硬前置门控与本地槽位绑定。"""
    t0 = time.perf_counter()
    slots = extract_plan_slots(req)
    checks = slots.checks_traversed

    def _fail(reason: str) -> BindResult:
        dt = (time.perf_counter() - t0) * 1000.0
        return BindResult(
            ok=False,
            reason=reason,
            bound_steps=(),
            bound_llm_text="",
            slots=slots,
            template_id=template.template_id,
            source_req_id=template.source_req_id,
            elapsed_ms=dt,
            checks_traversed=checks,
        )

    # 门控 1：查询结构模式（及可选域/表边界）兼容校验
    checks += 1
    if slots.query_pattern == "unknown" or slots.query_pattern != template.query_pattern:
        return _fail(f"pattern_mismatch:{slots.query_pattern}!={template.query_pattern}")
    if require_same_domain:
        checks += 1
        if slots.domain != template.domain:
            return _fail(f"domain_mismatch:{slots.domain}!={template.domain}")
    if require_same_plan_id:
        checks += 1
        if slots.plan_id != template.plan_id:
            return _fail(f"plan_id_mismatch:{slots.plan_id}!={template.plan_id}")

    # 门控 2：目标只读工具存在性与 readonly 属性校验
    checks += 1
    act_meta = acts_by_key.get(slots.act_key)
    if not act_meta or not bool(act_meta.get("readonly", False)):
        return _fail(f"act_unavailable_or_non_readonly:{slots.act_key}")

    # 门控 3：权限与快照合法性校验
    checks += 2
    if slots.permission not in VALID_PERMISSIONS:
        return _fail(f"invalid_permission:{slots.permission}")
    if slots.snapshot not in VALID_SNAPSHOTS:
        return _fail(f"invalid_snapshot:{slots.snapshot}")

    # 门控 4：全部必填槽位完整性校验
    bind_map = slots.as_binding_dict()
    for slot_name in template.required_slots:
        checks += 1
        if not bind_map.get(slot_name):
            return _fail(f"missing_required_slot:{slot_name}")

    # 槽位填充：生成结构化绑定步骤
    bound_steps = tuple(step.format(**bind_map) for step in template.canonical_steps)
    checks += len(bound_steps)

    # 同步填充抽象后的模型文本（供日志审计或下游上下文使用）
    bound_llm_text = template.abstracted_llm_text
    for k, v in bind_map.items():
        if v:
            bound_llm_text = bound_llm_text.replace("{" + k + "}", v)

    # 防残留自检：确保跨题复用时模板步骤中不残留与当前请求不同的源任务具体标记
    joined_steps = "\n".join(bound_steps)
    cur_values = set(bind_map.values())
    for src_marker in template.source_concrete_markers:
        checks += 1
        if src_marker and src_marker not in cur_values and src_marker in joined_steps:
            return _fail(f"source_value_leak:{src_marker}")

    dt = (time.perf_counter() - t0) * 1000.0
    return BindResult(
        ok=True,
        reason="ok",
        bound_steps=bound_steps,
        bound_llm_text=bound_llm_text,
        slots=slots,
        template_id=template.template_id,
        source_req_id=template.source_req_id,
        elapsed_ms=dt,
        checks_traversed=checks,
    )


class PlanTemplateCache:
    """支持三种检索粒度的在线参数化计划模板缓存。"""

    def __init__(self, acts_by_key: dict[str, dict[str, Any]], key_mode: str = "domain_pattern") -> None:
        if key_mode not in VALID_KEY_MODES:
            raise ValueError(f"不支持的 key_mode: {key_mode}，可选 {sorted(VALID_KEY_MODES)}")
        self.acts_by_key = acts_by_key
        self.key_mode = key_mode
        self._store: dict[tuple[str, ...], PlanTemplate] = {}

    def _make_key(self, slots: PlanSlots) -> tuple[str, ...]:
        if self.key_mode == "domain_pattern":
            return (slots.domain, slots.query_pattern)
        if self.key_mode == "plan_id_pattern":
            return (slots.plan_id, slots.query_pattern)
        return (slots.query_pattern,)

    def __len__(self) -> int:
        return len(self._store)

    def lookup_and_bind(self, req: dict[str, Any]) -> BindResult | None:
        """命中缓存则执行本地绑定与门控；未命中（冷启动）返回 None。"""
        slots = extract_plan_slots(req)
        tpl = self._store.get(self._make_key(slots))
        if tpl is None:
            return None
        return bind_and_validate(
            tpl,
            req,
            self.acts_by_key,
            require_same_domain=(self.key_mode != "pattern_only"),
            require_same_plan_id=(self.key_mode == "plan_id_pattern"),
        )

    def admit_from_llm_plan(self, req: dict[str, Any], raw_plan_text: str) -> PlanTemplate | None:
        """冷启动或回退生成成功后，抽离槽位并将参数化模板写入缓存。"""
        slots = extract_plan_slots(req)
        tpl = abstract_plan_template(req, raw_plan_text, slots=slots)
        if tpl is None:
            return None
        self._store[self._make_key(slots)] = tpl
        return tpl
