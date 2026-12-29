# -*- coding: utf-8 -*-
"""v2 租户建档、元数据驱动依赖展开、配额预检与两阶段异步开通引擎。"""
import asyncio
import json
import re
import uuid
from typing import Any

from fastapi import HTTPException

from .audit import append_audit
from .db import admin_conn
from .models_sql import ensure_tenant_business_schema, inspect_tenant_db_metadata, tenant_schema_name

TIER_RANK = {"L0": 0, "L1": 1, "L2": 2, "L3": 3}

VETO_LABELS = {
    "external_crd": "B 类外部主体且需运行自定义控制器/CRD",
    "reg_independent_cluster": "法规或集团要求独立物理集群与独立等保定级边界",
    "secret_data": "承载涉密或极高敏感数据，禁止共享内核与存储池",
    "unreviewed_compute": "运行未经安全审查的高风险不可控算力负载",
    "special_approval": "经集团信息化主管部门安全评审特批需独立部署",
}

INDUSTRY_CODE_MAP = {
    "NE": "ne", "TH": "th", "HY": "hy", "PV": "pv", "ES": "es", "IP": "ip",
}


def evaluate_bdrs(b: int, d: int, r: int, s: int, veto_flags: list[str], trust_class: str = "A") -> dict[str, Any]:
    for val, name in ((b, "B"), (d, "D"), (r, "R"), (s, "S")):
        if not (1 <= val <= 5):
            raise HTTPException(status_code=400, detail=f"{name} 评分须在 1–5 之间")
    total = b + d + r + s
    base_tier = "L0" if total <= 6 else ("L1" if total <= 9 else ("L2" if total <= 13 else "L3"))
    final_tier = base_tier
    reasons: list[str] = []
    if trust_class == "B" and TIER_RANK[final_tier] < TIER_RANK["L2"]:
        final_tier = "L2"
        reasons.append("B 类外部主体严禁进入共享宿主机资源池，最低按 L2 处理")
    valid_vetos = [f for f in veto_flags if f in VETO_LABELS]
    if trust_class == "A" and "external_crd" in valid_vetos:
        raise HTTPException(status_code=400, detail="强制升档条件“B 类外部主体且需运行自定义控制器/CRD”仅适用于 B 类外部主体")
    if valid_vetos:
        final_tier = "L3"
        reasons.extend(VETO_LABELS[f] for f in valid_vetos)
    return {
        "b_score": b, "d_score": d, "r_score": r, "s_score": s,
        "total_score": total, "base_tier": base_tier,
        "veto_flags": valid_vetos, "resulting_tier": final_tier, "reasons": reasons,
    }


def load_catalog_map(cur) -> dict[str, dict[str, Any]]:
    cur.execute("SELECT * FROM service_catalog_item ORDER BY is_mandatory DESC, default_mode, service_id")
    cmap = {}
    for r in cur.fetchall():
        d = dict(r)
        d["cpu_footprint"] = float(d["cpu_footprint"] or 0)
        d["dependencies"] = list(d.get("dependencies_json") or [])
        d["quota_footprint"] = dict(d.get("quota_footprint_json") or {})
        cmap[d["service_id"]] = d
    return cmap


def validate_no_dep_cycles(catalog_map: dict[str, dict[str, Any]]) -> None:
    visiting: set[str] = set()
    visited: set[str] = set()

    def dfs(sid: str) -> None:
        if sid in visiting:
            raise RuntimeError(f"服务目录存在循环依赖: {sid}")
        if sid in visited or sid not in catalog_map:
            return
        visiting.add(sid)
        for dep in catalog_map[sid]["dependencies"]:
            dfs(dep)
        visiting.remove(sid)
        visited.add(sid)

    for s in catalog_map:
        dfs(s)


def expand_services_with_deps(catalog_map: dict[str, dict[str, Any]], requested: list[str], *, include_mandatory: bool = True) -> list[str]:
    """返回拓扑有序且去重后的服务集合：必选 ∪ 选配 ∪ 递归前置依赖。"""
    validate_no_dep_cycles(catalog_map)
    seeds: list[str] = []
    if include_mandatory:
        seeds.extend(sid for sid, item in catalog_map.items() if item["is_mandatory"])
    for sid in requested:
        if sid not in catalog_map:
            raise HTTPException(status_code=400, detail=f"未知服务编号: {sid}")
        if sid not in seeds:
            seeds.append(sid)

    ordered: list[str] = []
    seen: set[str] = set()

    def visit(sid: str) -> None:
        if sid in seen:
            return
        seen.add(sid)
        for dep in catalog_map[sid]["dependencies"]:
            if dep not in catalog_map:
                raise HTTPException(status_code=400, detail=f"服务 {sid} 依赖未知前置服务 {dep}")
            visit(dep)
        ordered.append(sid)

    for s in seeds:
        visit(s)
    return ordered


def calc_reserved_cpu(catalog_map: dict[str, dict[str, Any]], service_ids: list[str]) -> float:
    return round(sum(float(catalog_map[sid]["cpu_footprint"]) for sid in set(service_ids) if sid in catalog_map), 2)


def resolve_service_mode(item: dict[str, Any], tier: str) -> str:
    """统一执行表 9 隔离档位与交付模式约束（必选共性入口按 metadata 豁免）。"""
    if item["is_mandatory"]:
        return item["default_mode"]
    if TIER_RANK[tier] < TIER_RANK[item["min_isolation_tier"]]:
        raise HTTPException(status_code=400, detail=f"服务「{item['service_name']}」最低要求 {item['min_isolation_tier']}，当前定档为 {tier}")
    if tier == "L3" and item["default_mode"] == "C" and item.get("mode_c_access") == "redirect":
        raise HTTPException(status_code=400, detail=f"L3 强隔离档位外部接入须经审批走网关受控代理，禁止选择单点跳转类服务（{item['service_name']}）")
    if tier in ("L2", "L3") and item["default_mode"] == "A":
        avail = item.get("available_modes") or []
        if "B" in avail:
            return "B"
        tier_label = "强隔离" if tier == "L3" else "强化隔离"
        raise HTTPException(status_code=400, detail=f"{tier_label}档位 {tier} 禁止共享业务服务「{item['service_name']}」落入模式 A（当前仅模式 A 可用，请取消勾选）")
    if tier == "L0" and item["default_mode"] == "B":
        raise HTTPException(status_code=400, detail=f"L0 配置隔离档位原则上不分配模式 B 独占算力服务（{item['service_name']}）")
    return item["default_mode"]


def generate_sequential_tenant_id(cur, parent_id: str, industry_code: str) -> str:
    if not re.match(r"^[A-Za-z0-9]{2,4}$", industry_code):
        raise HTTPException(status_code=400, detail="业态代码仅允许 2–4 位英文字母或数字")
    ind_seg = INDUSTRY_CODE_MAP.get(industry_code.upper(), industry_code[:2].lower()).ljust(2, "x")
    prefix = (parent_id[:4] + ind_seg).lower()
    cur.execute(
        """
        SELECT tenant_id FROM platform_tenant WHERE tenant_id LIKE %s
        UNION
        SELECT tenant_id FROM reserved_tenant_ids WHERE tenant_id LIKE %s
        """,
        (prefix + "%", prefix + "%"),
    )
    max_seq = 0
    for r in cur.fetchall():
        tail = r["tenant_id"][6:]
        if tail.isdigit():
            max_seq = max(max_seq, int(tail))
    tid = f"{prefix}{max_seq + 1:04d}"
    tenant_schema_name(tid)
    return tid


def _pick_default_pool(cur, region_code: str, tier: str) -> dict[str, Any]:
    tier_scope = "L1" if tier in ("L0", "L1") else "L2"
    cur.execute(
        """
        SELECT * FROM resource_pool
        WHERE region_code = %s AND tier_scope = %s
        ORDER BY pool_id LIMIT 1
        """,
        (region_code, tier_scope),
    )
    row = cur.fetchone()
    if not row:
        raise HTTPException(
            status_code=400,
            detail=f"区域 {region_code} 暂无匹配的 {tier_scope} 隔离资源池（严禁强隔离租户回退到共享资源池）",
        )
    return row


def _check_onboarding_constraints(
    cur,
    *,
    parent_id: str,
    industry_code: str,
    cpu_limit: float,
    api_qps_limit: int,
    b_score: int,
    d_score: int,
    r_score: int,
    s_score: int,
    trust_class: str,
    veto_flags: list[str],
    service_ids: list[str],
    lock: bool = False,
) -> dict[str, Any]:
    score = evaluate_bdrs(b_score, d_score, r_score, s_score, veto_flags, trust_class)
    tier = score["resulting_tier"]

    sql_p = "SELECT tenant_id, tenant_name, region_code, isolation_tier FROM platform_tenant WHERE tenant_id = %s AND level = 1"
    if lock:
        sql_p += " FOR UPDATE"
    cur.execute(sql_p, (parent_id,))
    parent = cur.fetchone()
    if not parent:
        raise HTTPException(status_code=400, detail="二级租户必须挂接在合法的一级父租户下")
    if TIER_RANK[tier] < TIER_RANK[parent["isolation_tier"]]:
        raise HTTPException(status_code=400, detail=f"子租户隔离档位（{tier}）不得低于所属一级父租户安全基线（{parent['isolation_tier']}）")

    pool = _pick_default_pool(cur, parent["region_code"], tier)
    if pool and lock:
        cur.execute("SELECT * FROM resource_pool WHERE pool_id=%s FOR UPDATE", (pool["pool_id"],))
        pool = cur.fetchone()

    pool_safe = float(pool["safe_cpu_limit"])
    cur.execute(
        """
        SELECT COALESCE(SUM(q.cpu_limit), 0) AS pool_used
        FROM platform_tenant t
        JOIN LATERAL (
            SELECT cpu_limit FROM tenant_quota WHERE tenant_id = t.tenant_id AND is_active = TRUE ORDER BY quota_id DESC LIMIT 1
        ) q ON TRUE
        WHERE t.pool_id = %s AND t.status <> 'Archived'
        """,
        (pool["pool_id"],),
    )
    pool_used = float(cur.fetchone()["pool_used"])
    if round(pool_used + cpu_limit, 6) > pool_safe:
        raise HTTPException(
            status_code=400,
            detail=f"资源池容量校验未通过：{pool['pool_name']} 安全上限 {pool_safe} 核，已分配 {pool_used} 核，本次申请 {cpu_limit} 核超出可用容量",
        )

    cur.execute("SELECT cpu_limit, api_qps_limit FROM tenant_quota WHERE tenant_id = %s AND is_active = TRUE ORDER BY quota_id DESC LIMIT 1", (parent_id,))
    pq = cur.fetchone()
    parent_cpu = float(pq["cpu_limit"])
    parent_qps = int(pq["api_qps_limit"])

    cur.execute(
        """
        SELECT COALESCE(SUM(q.cpu_limit), 0) AS used_cpu,
               COALESCE(SUM(q.api_qps_limit), 0) AS used_qps
        FROM platform_tenant t
        JOIN LATERAL (
            SELECT cpu_limit, api_qps_limit FROM tenant_quota WHERE tenant_id = t.tenant_id AND is_active = TRUE ORDER BY quota_id DESC LIMIT 1
        ) q ON TRUE
        WHERE t.parent_id = %s AND t.status <> 'Archived'
        """,
        (parent_id,),
    )
    cs = cur.fetchone()
    used_cpu = float(cs["used_cpu"])
    used_qps = int(cs["used_qps"])
    if round(used_cpu + cpu_limit, 6) > round(parent_cpu, 6):
        raise HTTPException(status_code=400, detail=f"父子配额校验未通过：{parent['tenant_name']} CPU 总额 {parent_cpu} 核，已分配 {used_cpu} 核，本次申请 {cpu_limit} 核超出可用额度")
    if used_qps + api_qps_limit > parent_qps:
        raise HTTPException(status_code=400, detail=f"父子配额校验未通过：{parent['tenant_name']} 窗口总额 {parent_qps} 次/10秒，已分配 {used_qps}，本次申请 {api_qps_limit} 超出可用额度")

    cmap = load_catalog_map(cur)
    expanded = expand_services_with_deps(cmap, service_ids, include_mandatory=True)
    reserved_cpu = calc_reserved_cpu(cmap, expanded)
    if reserved_cpu > cpu_limit:
        raise HTTPException(status_code=400, detail=f"服务开销预检未通过：已选服务含依赖与必选服务预占合计 {reserved_cpu} 核，高于申请配额 {cpu_limit} 核")

    resolved_modes: dict[str, str] = {}
    auto_deps = [s for s in expanded if s not in service_ids and not cmap[s]["is_mandatory"]]
    heavy_services = []
    for sid in expanded:
        resolved_modes[sid] = resolve_service_mode(cmap[sid], tier)
        if cmap[sid]["provision_class"] == "heavy_dedicated" or cmap[sid]["quota_footprint"].get("dedicated_db"):
            heavy_services.append(sid)

    return {
        "parent": parent,
        "pool": pool,
        "score": score,
        "tier": tier,
        "parent_cpu_limit": parent_cpu,
        "parent_cpu_used": used_cpu,
        "parent_cpu_after": round(used_cpu + cpu_limit, 2),
        "parent_qps_limit": parent_qps,
        "parent_qps_used": used_qps,
        "parent_qps_after": used_qps + api_qps_limit,
        "expanded_services": expanded,
        "auto_added_dependencies": auto_deps,
        "reserved_cpu": reserved_cpu,
        "resolved_modes": resolved_modes,
        "heavy_services": heavy_services,
        "catalog_map": cmap,
    }


class OnboardingPreviewError(Exception):
    """建档预检失败异常：保留原 HTTP 状态码与字符串 detail，同级透传结构化三账本诊断。"""

    def __init__(self, status_code: int, detail: str, diagnostics: dict[str, Any] | None = None):
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail
        self.diagnostics = diagnostics


def _collect_preview_diagnostics(
    cur,
    *,
    parent_id: str,
    cpu_limit: float,
    api_qps_limit: int,
    b_score: int,
    d_score: int,
    r_score: int,
    s_score: int,
    trust_class: str,
    veto_flags: list[str],
    service_ids: list[str],
) -> tuple[dict[str, Any] | None, str | None, dict[str, Any] | None]:
    """仅用于建档 preview：同步汇总父级行政额度、目标物理池与服务预占三账本，按原顺序返回首个错误原因。"""
    score = evaluate_bdrs(b_score, d_score, r_score, s_score, veto_flags, trust_class)
    tier = score["resulting_tier"]

    cur.execute(
        "SELECT tenant_id, tenant_name, region_code, isolation_tier FROM platform_tenant WHERE tenant_id = %s AND level = 1",
        (parent_id,),
    )
    parent = cur.fetchone()
    if not parent:
        return None, "二级租户必须挂接在合法的一级父租户下", None

    first_error: str | None = None
    if TIER_RANK[tier] < TIER_RANK[parent["isolation_tier"]]:
        first_error = f"子租户隔离档位（{tier}）不得低于所属一级父租户安全基线（{parent['isolation_tier']}）"

    tier_scope = "L1" if tier in ("L0", "L1") else "L2"
    cur.execute(
        "SELECT * FROM resource_pool WHERE region_code = %s AND tier_scope = %s ORDER BY pool_id LIMIT 1",
        (parent["region_code"], tier_scope),
    )
    pool = cur.fetchone()
    pool_safe = float(pool["safe_cpu_limit"]) if pool else 0.0
    pool_used = 0.0
    pool_after = 0.0
    pool_remaining = 0.0
    pool_overflow = 0.0
    pool_ok = False
    if pool:
        cur.execute(
            """
            SELECT COALESCE(SUM(q.cpu_limit), 0) AS pool_used
            FROM platform_tenant t
            JOIN LATERAL (
                SELECT cpu_limit FROM tenant_quota WHERE tenant_id = t.tenant_id AND is_active = TRUE ORDER BY quota_id DESC LIMIT 1
            ) q ON TRUE
            WHERE t.pool_id = %s AND t.status <> 'Archived'
            """,
            (pool["pool_id"],),
        )
        pool_used = float(cur.fetchone()["pool_used"])
        pool_after = round(pool_used + cpu_limit, 6)
        pool_remaining = round(max(0.0, pool_safe - pool_used), 6)
        pool_overflow = round(max(0.0, pool_after - pool_safe), 6)
        pool_ok = pool_after <= pool_safe
        if not pool_ok and first_error is None:
            first_error = f"资源池容量校验未通过：{pool['pool_name']} 安全上限 {pool_safe} 核，已分配 {pool_used} 核，本次申请 {cpu_limit} 核超出可用容量"
    elif first_error is None:
        first_error = f"区域 {parent['region_code']} 暂无匹配的 {tier_scope} 隔离资源池（严禁强隔离租户回退到共享资源池）"

    cur.execute(
        "SELECT cpu_limit, api_qps_limit FROM tenant_quota WHERE tenant_id = %s AND is_active = TRUE ORDER BY quota_id DESC LIMIT 1",
        (parent_id,),
    )
    pq = cur.fetchone()
    parent_cpu = float(pq["cpu_limit"])
    parent_qps = int(pq["api_qps_limit"])
    cur.execute(
        """
        SELECT COALESCE(SUM(q.cpu_limit), 0) AS used_cpu,
               COALESCE(SUM(q.api_qps_limit), 0) AS used_qps
        FROM platform_tenant t
        JOIN LATERAL (
            SELECT cpu_limit, api_qps_limit FROM tenant_quota WHERE tenant_id = t.tenant_id AND is_active = TRUE ORDER BY quota_id DESC LIMIT 1
        ) q ON TRUE
        WHERE t.parent_id = %s AND t.status <> 'Archived'
        """,
        (parent_id,),
    )
    cs = cur.fetchone()
    used_cpu = float(cs["used_cpu"])
    used_qps = int(cs["used_qps"])
    parent_cpu_after = round(used_cpu + cpu_limit, 6)
    parent_cpu_remaining = round(max(0.0, parent_cpu - used_cpu), 6)
    parent_cpu_overflow = round(max(0.0, parent_cpu_after - parent_cpu), 6)
    parent_qps_after = used_qps + api_qps_limit
    parent_ok = (parent_cpu_after <= round(parent_cpu, 6)) and (parent_qps_after <= parent_qps)
    if parent_cpu_after > round(parent_cpu, 6) and first_error is None:
        first_error = f"父子配额校验未通过：{parent['tenant_name']} CPU 总额 {parent_cpu} 核，已分配 {used_cpu} 核，本次申请 {cpu_limit} 核超出可用额度"
    elif parent_qps_after > parent_qps and first_error is None:
        first_error = f"父子配额校验未通过：{parent['tenant_name']} 窗口总额 {parent_qps} 次/10秒，已分配 {used_qps}，本次申请 {api_qps_limit} 超出可用额度"

    cmap = load_catalog_map(cur)
    expanded: list[str] = []
    auto_deps: list[str] = []
    mandatory_ids = [sid for sid, item in cmap.items() if item["is_mandatory"]]
    reserved_cpu: float | None = None
    service_shortfall = 0.0
    service_ok = False
    resolved_modes: dict[str, str] = {}
    heavy_services: list[str] = []
    try:
        expanded = expand_services_with_deps(cmap, service_ids, include_mandatory=True)
        reserved_cpu = calc_reserved_cpu(cmap, expanded)
        service_shortfall = round(max(0.0, reserved_cpu - cpu_limit), 2)
        service_ok = reserved_cpu <= cpu_limit
        auto_deps = [s for s in expanded if s not in service_ids and not cmap[s]["is_mandatory"]]
        if not service_ok and first_error is None:
            first_error = f"服务开销预检未通过：已选服务含依赖与必选服务预占合计 {reserved_cpu} 核，高于申请配额 {cpu_limit} 核"
        for sid in expanded:
            resolved_modes[sid] = resolve_service_mode(cmap[sid], tier)
            if cmap[sid]["provision_class"] == "heavy_dedicated" or cmap[sid]["quota_footprint"].get("dedicated_db"):
                heavy_services.append(sid)
    except HTTPException as exc:
        if first_error is None:
            first_error = str(exc.detail)
    except RuntimeError as exc:
        if first_error is None:
            first_error = str(exc)

    diagnostics = {
        "parent_name": parent["tenant_name"],
        "parent_cpu_limit": parent_cpu,
        "parent_cpu_used": used_cpu,
        "parent_cpu_remaining": parent_cpu_remaining,
        "parent_cpu_after": parent_cpu_after,
        "parent_cpu_overflow": parent_cpu_overflow,
        "parent_qps_limit": parent_qps,
        "parent_qps_used": used_qps,
        "parent_qps_after": parent_qps_after,
        "parent_ok": parent_ok,
        "pool_id": pool["pool_id"] if pool else None,
        "pool_name": pool["pool_name"] if pool else None,
        "pool_tier_scope": tier_scope,
        "pool_safe_cpu_limit": pool_safe,
        "pool_allocated_cpu": pool_used,
        "pool_remaining_cpu": pool_remaining,
        "pool_cpu_after": pool_after,
        "pool_overflow_cpu": pool_overflow,
        "pool_ok": pool_ok,
        "requested_cpu": float(cpu_limit),
        "reserved_cpu": reserved_cpu,
        "service_shortfall_cpu": service_shortfall,
        "service_ok": service_ok,
        "selected_count": len(set(service_ids) - set(mandatory_ids)),
        "auto_dep_count": len(auto_deps),
        "mandatory_count": len(mandatory_ids),
        "expanded_services": expanded,
        "auto_added_dependencies": auto_deps,
    }
    meta = {
        "parent": parent,
        "pool": pool,
        "score": score,
        "tier": tier,
        "parent_cpu_limit": parent_cpu,
        "parent_cpu_used": used_cpu,
        "parent_cpu_after": parent_cpu_after,
        "parent_qps_limit": parent_qps,
        "parent_qps_used": used_qps,
        "parent_qps_after": parent_qps_after,
        "expanded_services": expanded,
        "auto_added_dependencies": auto_deps,
        "reserved_cpu": reserved_cpu if reserved_cpu is not None else 0.0,
        "resolved_modes": resolved_modes,
        "heavy_services": heavy_services,
        "pool_safe_cpu_limit": pool_safe,
        "pool_allocated_cpu": pool_used,
        "pool_remaining_cpu": pool_remaining,
        "pool_cpu_after": pool_after,
    }
    return meta, first_error, diagnostics


def preview_tenant_onboarding(**kwargs) -> dict[str, Any]:
    with admin_conn() as conn, conn.cursor() as cur:
        res, first_error, diagnostics = _collect_preview_diagnostics(
            cur,
            parent_id=kwargs["parent_id"],
            cpu_limit=kwargs["cpu_limit"],
            api_qps_limit=kwargs["api_qps_limit"],
            b_score=kwargs["b_score"],
            d_score=kwargs["d_score"],
            r_score=kwargs["r_score"],
            s_score=kwargs["s_score"],
            trust_class=kwargs["trust_class"],
            veto_flags=kwargs["veto_flags"],
            service_ids=kwargs["service_ids"],
        )
        if first_error or not res:
            raise OnboardingPreviewError(400, first_error or "预检未通过", diagnostics)
        next_tid = generate_sequential_tenant_id(cur, kwargs["parent_id"], kwargs["industry_code"])
    return {
        "eligible": True,
        "predicted_tenant_id": next_tid,
        "parent_name": res["parent"]["tenant_name"],
        "pool_id": res["pool"]["pool_id"] if res["pool"] else None,
        "pool_name": res["pool"]["pool_name"] if res["pool"] else None,
        "pool_safe_cpu_limit": res["pool_safe_cpu_limit"],
        "pool_allocated_cpu": res["pool_allocated_cpu"],
        "pool_remaining_cpu": res["pool_remaining_cpu"],
        "pool_cpu_after": res["pool_cpu_after"],
        "score": res["score"],
        "parent_cpu_limit": res["parent_cpu_limit"],
        "parent_cpu_used": res["parent_cpu_used"],
        "parent_cpu_after": res["parent_cpu_after"],
        "parent_qps_limit": res["parent_qps_limit"],
        "parent_qps_used": res["parent_qps_used"],
        "parent_qps_after": res["parent_qps_after"],
        "expanded_services": res["expanded_services"],
        "auto_added_dependencies": res["auto_added_dependencies"],
        "reserved_cpu": res["reserved_cpu"],
        "resolved_modes": res["resolved_modes"],
        "heavy_services": res["heavy_services"],
        "diagnostics": diagnostics,
    }


def create_tenant_and_provision(
    *,
    tenant_name: str,
    parent_id: str,
    industry_code: str,
    cpu_limit: float,
    api_qps_limit: int,
    b_score: int,
    d_score: int,
    r_score: int,
    s_score: int,
    trust_class: str,
    veto_flags: list[str],
    service_ids: list[str],
    simulate_stage2_failure_service: str | None,
    template_id: str | None,
    self_managed_enabled: bool,
    actor_id: str,
    actor_name: str,
    request_id: str,
) -> dict[str, Any]:
    with admin_conn() as conn, conn.cursor() as cur:
        chk = _check_onboarding_constraints(
            cur,
            parent_id=parent_id, industry_code=industry_code,
            cpu_limit=cpu_limit, api_qps_limit=api_qps_limit,
            b_score=b_score, d_score=d_score, r_score=r_score, s_score=s_score,
            trust_class=trust_class, veto_flags=veto_flags,
            service_ids=service_ids, lock=True,
        )
        parent = chk["parent"]
        pool = chk["pool"]
        tier = chk["tier"]
        expanded = chk["expanded_services"]
        resolved_modes = chk["resolved_modes"]
        cmap = chk["catalog_map"]

        tid = generate_sequential_tenant_id(cur, parent_id, industry_code)
        cost_center = f"CC-{parent['region_code']}-{industry_code.upper()}"
        cur.execute(
            """
            INSERT INTO platform_tenant
            (tenant_id, tenant_name, parent_id, level, region_code, industry_code,
             cost_center, pool_id, trust_class, isolation_tier, self_managed_enabled, status)
            VALUES (%s,%s,%s,2,%s,%s,%s,%s,%s,%s,%s,'Provisioning')
            """,
            (tid, tenant_name, parent_id, parent["region_code"], industry_code.upper(), cost_center, pool["pool_id"] if pool else None, trust_class, tier, bool(self_managed_enabled)),
        )
        cur.execute("INSERT INTO reserved_tenant_ids (tenant_id, note) VALUES (%s, %s) ON CONFLICT DO NOTHING", (tid, f"创建租户 {tenant_name}"))
        cur.execute(
            """
            INSERT INTO tenant_score (tenant_id, b_score, d_score, r_score, s_score, total_score, veto_flags, resulting_tier)
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s)
            """,
            (tid, b_score, d_score, r_score, s_score, chk["score"]["total_score"], chk["score"]["veto_flags"], tier),
        )
        cur.execute(
            """
            INSERT INTO tenant_quota (tenant_id, template_id, cpu_limit, cpu_request, cpu_usage_sample, api_qps_limit, instance_limit, version, is_active)
            VALUES (%s,%s,%s,%s,%s,%s,2,1,TRUE)
            """,
            (tid, template_id or f"tpl-{tier.lower()}-ne", cpu_limit, chk["reserved_cpu"], 0.2, api_qps_limit),
        )
        org_id = f"org-{tid}-01"
        cur.execute(
            "INSERT INTO demo_orgs (org_id, tenant_id, org_name, org_type) VALUES (%s,%s,%s,'场站')",
            (org_id, tid, f"{tenant_name}本部"),
        )
        # 独立自管租户默认不向一级省公司管理员自动授权；常规托管租户仅授所属父级实际管理员
        if not self_managed_enabled:
            cur.execute("SELECT user_id FROM demo_memberships WHERE tenant_id = %s AND role_code = 'l1_tenant_admin' AND enabled = TRUE", (parent_id,))
            for r in cur.fetchall():
                admin_uid = r["user_id"]
                cur.execute(
                    """
                    INSERT INTO demo_memberships (user_id, tenant_id, role_code, org_ids, all_orgs, can_view_sensitive, enabled)
                    VALUES (%s, %s, 'l1_tenant_admin', '{}', TRUE, TRUE, TRUE)
                    ON CONFLICT (user_id, tenant_id) DO NOTHING
                    """,
                    (admin_uid, tid),
                )
                for sid in expanded:
                    cur.execute(
                        "INSERT INTO member_service_grant (tenant_id, user_id, service_id) VALUES (%s,%s,%s) ON CONFLICT DO NOTHING",
                        (tid, admin_uid, sid),
                    )
        else:
            cur.execute(
                "INSERT INTO tenant_lifecycle_event (tenant_id, stage, step_name, from_state, to_state, detail) VALUES (%s,'建档审批','独立自管隔离策略','Pending','Provisioning','独立自管模式：默认未自动授予一级省公司管理员访问权限')",
                (tid,),
            )
        for sid in expanded:
            cur.execute(
                """
                INSERT INTO tenant_subscription (subscription_id, tenant_id, service_id, delivery_mode, status, runtime_state, version)
                VALUES (%s,%s,%s,%s,'Pending','NotApplicable',1)
                """,
                (f"sub-{tid}-{sid.replace('svc-', '')}", tid, sid, resolved_modes[sid]),
            )
        cur.execute(
            """
            INSERT INTO tenant_lifecycle_event (tenant_id, stage, step_name, from_state, to_state, detail)
            VALUES (%s,'建档审批','单事务建档','Pending','Provisioning',%s)
            """,
            (tid, f"定档 {tier}（T={chk['score']['total_score']}），预占 {chk['reserved_cpu']}/{cpu_limit} 核，开始两阶段开通"),
        )

    try:
        ev = append_audit(
            tenant_id=tid, actor_id=actor_id, actor_name=actor_name,
            action="TENANT_CREATE_APPROVED", target=f"tenant:{tid}", outcome="SUCCESS",
            detail=f"新建二级租户 {tenant_name}（定档 {tier}，预占 {chk['reserved_cpu']} 核，服务 {expanded}）",
            request_id=request_id,
        )
        audit_ref = f"#{ev['seq_no']}"
    except Exception as exc:
        import sys
        print(f"[onboarding] WARN: audit write failed for {tid}: {exc}", file=sys.stderr)
        try:
            with admin_conn() as c_comp, c_comp.cursor() as cur_comp:
                cur_comp.execute(
                    "INSERT INTO tenant_lifecycle_event (tenant_id, stage, step_name, from_state, to_state, detail) VALUES (%s,'审计补偿','待补写审计事件','SUCCESS','PendingAudit',%s)",
                    (tid, f"审计写入异常需补偿：{str(exc)[:180]}"),
                )
        except Exception as comp_exc:
            print(f"[onboarding] ERROR: audit compensation log failed for {tid}: {comp_exc}", file=sys.stderr)
        audit_ref = "PENDING_COMPENSATION"

    mandatory_ids = [sid for sid in expanded if cmap[sid]["is_mandatory"]]
    optional_ids = [sid for sid in expanded if not cmap[sid]["is_mandatory"]]
    task = asyncio.create_task(
        _run_two_stage_pipeline(tid, mandatory_ids, optional_ids, resolved_modes, cmap, simulate_stage2_failure_service, actor_id, actor_name)
    )
    _register_onboarding_task(tid, task)
    return {
        "tenant_id": tid,
        "tenant_name": tenant_name,
        "status": "Provisioning",
        "score": chk["score"],
        "reserved_cpu": chk["reserved_cpu"],
        "expanded_services": expanded,
        "auto_added_dependencies": chk["auto_added_dependencies"],
        "resolved_modes": resolved_modes,
        "audit_ref": audit_ref,
    }


_ACTIVE_ONBOARDING_TASKS: dict[str, asyncio.Task] = {}


async def cancel_all_onboarding_tasks() -> None:
    """在重置演示数据前取消并等待全部在途开通任务退出，避免回写脏数据。"""
    tasks = [t for t in _ACTIVE_ONBOARDING_TASKS.values() if not t.done()]
    for t in tasks:
        t.cancel()
    if tasks:
        await asyncio.gather(*tasks, return_exceptions=True)


def _register_onboarding_task(tenant_id: str, task: asyncio.Task) -> None:
    _ACTIVE_ONBOARDING_TASKS[tenant_id] = task


def _blocked_deps_from_db(cur, tenant_id: str, deps: list[str]) -> list[str]:
    if not deps:
        return []
    cur.execute(
        "SELECT service_id, status FROM tenant_subscription WHERE tenant_id=%s AND service_id = ANY(%s)",
        (tenant_id, deps),
    )
    dep_status = {r["service_id"]: r["status"] for r in cur.fetchall()}
    return [d for d in deps if dep_status.get(d) != "Ready"]


async def _run_two_stage_pipeline(
    tenant_id: str,
    mandatory_ids: list[str],
    optional_ids: list[str],
    resolved_modes: dict[str, str],
    cmap: dict[str, dict[str, Any]],
    fail_service_id: str | None,
    actor_id: str,
    actor_name: str,
) -> None:
    try:
        base_steps = [
            ("命名空间基线", "原型模拟：下发租户逻辑命名空间基线"),
            ("Capsule Tenant", "原型模拟：写入父子配额继承关系"),
            ("Keycloak 用户组", "原型模拟：建立管理员组与人员映射"),
            ("Harbor 镜像项目", "原型模拟：登记租户制品空间"),
            ("Ceph 对象存储桶", "原型模拟：分配租户独立存储桶与配额"),
            ("Git 只读配置快照", "原型模拟：生成租户初始配置快照"),
        ]
        for step, detail in base_steps:
            await asyncio.sleep(0.28)
            with admin_conn() as conn, conn.cursor() as cur:
                cur.execute("SELECT status FROM platform_tenant WHERE tenant_id=%s FOR UPDATE", (tenant_id,))
                trow = cur.fetchone()
                if not trow or trow["status"] != "Provisioning":
                    return
                cur.execute(
                    "INSERT INTO tenant_lifecycle_event (tenant_id, stage, step_name, from_state, to_state, detail) VALUES (%s,'阶段一·底座创建',%s,'Provisioning','Provisioning',%s)",
                    (tenant_id, step, detail),
                )

        with admin_conn() as conn, conn.cursor() as cur:
            cur.execute("SELECT status FROM platform_tenant WHERE tenant_id=%s FOR UPDATE", (tenant_id,))
            trow = cur.fetchone()
            if not trow or trow["status"] != "Provisioning":
                return
            schema = ensure_tenant_business_schema(cur, tenant_id)
            for mid in mandatory_ids:
                cur.execute(
                    "UPDATE tenant_subscription SET status='Ready', runtime_state='Running', version=version+1, updated_at=NOW() WHERE tenant_id=%s AND service_id=%s AND status IN ('Pending','Provisioning')",
                    (tenant_id, mid),
                )
            cur.execute("UPDATE platform_tenant SET status='Active', updated_at=NOW() WHERE tenant_id=%s AND status='Provisioning'", (tenant_id,))
            cur.execute(
                "INSERT INTO tenant_lifecycle_event (tenant_id, stage, step_name, from_state, to_state, detail) VALUES (%s,'阶段一·底座完成','双表Schema+必选服务','Provisioning','Active',%s)",
                (tenant_id, f"已创建真实 PostgreSQL Schema {schema}（work_orders 与 equipment_assets 强制 RLS）及必选服务 {mandatory_ids}"),
            )

        for sid in optional_ids:
            item = cmap[sid]
            mode = resolved_modes[sid]
            deps = item["dependencies"]

            # 事务 A：仅将 Pending 推进为 Provisioning 并提交，不在数据库事务内等待
            prov_ver: int | None = None
            with admin_conn() as conn, conn.cursor() as cur:
                cur.execute("SELECT status FROM platform_tenant WHERE tenant_id=%s FOR UPDATE", (tenant_id,))
                trow = cur.fetchone()
                if not trow or trow["status"] != "Active":
                    return
                cur.execute(
                    "SELECT status, version FROM tenant_subscription WHERE tenant_id=%s AND service_id=%s FOR UPDATE",
                    (tenant_id, sid),
                )
                srow = cur.fetchone()
                if not srow or srow["status"] != "Pending":
                    continue
                cur.execute(
                    "UPDATE tenant_subscription SET status='Provisioning', runtime_state='Starting', version=version+1, updated_at=NOW() WHERE tenant_id=%s AND service_id=%s AND status='Pending' AND version=%s RETURNING version",
                    (tenant_id, sid, srow["version"]),
                )
                upd = cur.fetchone()
                if not upd:
                    continue
                prov_ver = int(upd["version"])
                cur.execute(
                    "INSERT INTO tenant_lifecycle_event (tenant_id, stage, step_name, from_state, to_state, detail) VALUES (%s,'阶段二·开始开通',%s,'Pending','Provisioning',%s)",
                    (tenant_id, f"{item['service_name']}（模式 {mode}）", "正在按依赖顺序初始化服务资源"),
                )

            # 事务外等待，避免占用数据库连接与行锁，同时让前端真实观测顺序推进
            await asyncio.sleep(0.75)

            # 事务 B：重新加锁并实时查库核验依赖状态后落定终态
            with admin_conn() as conn, conn.cursor() as cur:
                cur.execute("SELECT status FROM platform_tenant WHERE tenant_id=%s FOR UPDATE", (tenant_id,))
                trow = cur.fetchone()
                if not trow or trow["status"] != "Active":
                    return
                cur.execute(
                    "SELECT status, version FROM tenant_subscription WHERE tenant_id=%s AND service_id=%s FOR UPDATE",
                    (tenant_id, sid),
                )
                srow = cur.fetchone()
                if not srow or srow["status"] != "Provisioning" or int(srow["version"]) != prov_ver:
                    continue
                blocked_deps = _blocked_deps_from_db(cur, tenant_id, deps)
                if blocked_deps:
                    cur.execute(
                        "UPDATE tenant_subscription SET status='Failed', runtime_state='Error', last_error=%s, version=version+1, updated_at=NOW() WHERE tenant_id=%s AND service_id=%s AND status='Provisioning' AND version=%s RETURNING version",
                        (f"前置依赖 {blocked_deps} 未就绪，已暂停开通", tenant_id, sid, prov_ver),
                    )
                    if not cur.fetchone():
                        continue
                    cur.execute(
                        "INSERT INTO tenant_lifecycle_event (tenant_id, stage, step_name, from_state, to_state, detail) VALUES (%s,'阶段二·依赖阻塞',%s,'Provisioning','Failed',%s)",
                        (tenant_id, item["service_name"], f"前置依赖 {blocked_deps} 失败，待上游恢复后再重试"),
                    )
                elif fail_service_id and sid == fail_service_id:
                    cur.execute(
                        "UPDATE tenant_subscription SET status='Failed', runtime_state='Error', last_error='模拟回调超时（阶段二单项失败不影响底座 Active）', version=version+1, updated_at=NOW() WHERE tenant_id=%s AND service_id=%s AND status='Provisioning' AND version=%s RETURNING version",
                        (tenant_id, sid, prov_ver),
                    )
                    if not cur.fetchone():
                        continue
                    cur.execute(
                        "INSERT INTO tenant_lifecycle_event (tenant_id, stage, step_name, from_state, to_state, detail) VALUES (%s,'阶段二·服务分流',%s,'Provisioning','Failed','模拟首次开通超时失败；底座与无关服务保持 Active，支持单独重试')",
                        (tenant_id, f"{item['service_name']}（模式 {mode}）"),
                    )
                elif item["provision_class"] == "heavy_dedicated" or item["quota_footprint"].get("dedicated_db"):
                    ticket_no = f"OPS-{uuid.uuid4().hex[:6].upper()}"
                    req_id = f"CHG-{uuid.uuid4().hex[:8].upper()}"
                    cur.execute(
                        "UPDATE tenant_subscription SET status='PendingOps', runtime_state='WaitingOps', last_error=NULL, version=version+1, updated_at=NOW() WHERE tenant_id=%s AND service_id=%s AND status='Provisioning' AND version=%s RETURNING version",
                        (tenant_id, sid, prov_ver),
                    )
                    upd_row = cur.fetchone()
                    if not upd_row:
                        continue
                    sub_ver = int(upd_row["version"])
                    cur.execute(
                        """
                        INSERT INTO tenant_change_request
                        (request_id, tenant_id, action_type, decision_class, reason_codes, payload_json, status, ops_ticket_no, applicant_id, applicant_name)
                        VALUES (%s,%s,'subscribe','HEAVY',ARRAY['DEDICATED_INFRA_REQUIRED'],%s::jsonb,'PendingOps',%s,%s,%s)
                        """,
                        (req_id, tenant_id, json.dumps({"service_id": sid, "service_name": item["service_name"], "from_onboarding": True, "subscription_version": sub_ver}), ticket_no, actor_id, actor_name),
                    )
                    cur.execute(
                        "INSERT INTO tenant_lifecycle_event (tenant_id, stage, step_name, from_state, to_state, detail) VALUES (%s,'阶段二·运维协同',%s,'Provisioning','PendingOps',%s)",
                        (tenant_id, f"{item['service_name']}（重型独占）", f"已派发运维工单 {ticket_no} 准备独立数据库实例，回调完成后转为 Ready"),
                    )
                else:
                    rt = "Stopped" if (mode == "B" and item["lazy_provision_enabled"]) else ("External" if mode == "C" else "Running")
                    cur.execute(
                        "UPDATE tenant_subscription SET status='Ready', runtime_state=%s, last_error=NULL, version=version+1, updated_at=NOW() WHERE tenant_id=%s AND service_id=%s AND status='Provisioning' AND version=%s RETURNING version",
                        (rt, tenant_id, sid, prov_ver),
                    )
                    if not cur.fetchone():
                        continue
                    cur.execute(
                        "INSERT INTO tenant_lifecycle_event (tenant_id, stage, step_name, from_state, to_state, detail) VALUES (%s,'阶段二·服务分流',%s,'Provisioning','Ready',%s)",
                        (tenant_id, f"{item['service_name']}（模式 {mode}）", f"服务已就绪（运行态: {rt}）"),
                    )
    except asyncio.CancelledError:
        # 演示重置主动取消任务时静默退出，不向已清空的数据表写入异常记录
        raise
    except Exception as exc:
        try:
            with admin_conn() as conn, conn.cursor() as cur:
                cur.execute(
                    "UPDATE tenant_subscription SET status='Failed', runtime_state='Error', last_error=%s, version=version+1, updated_at=NOW() WHERE tenant_id=%s AND status IN ('Pending','Provisioning')",
                    (f"异步流水线异常: {str(exc)[:180]}", tenant_id),
                )
                cur.execute("SELECT 1 FROM platform_tenant WHERE tenant_id=%s", (tenant_id,))
                if cur.fetchone():
                    cur.execute(
                        "INSERT INTO tenant_lifecycle_event (tenant_id, stage, step_name, from_state, to_state, detail) VALUES (%s,'开通异常','异步流水线中断','Provisioning','Failed',%s)",
                        (tenant_id, str(exc)[:200]),
                    )
        except Exception:
            pass
    finally:
        if _ACTIVE_ONBOARDING_TASKS.get(tenant_id) is asyncio.current_task():
            _ACTIVE_ONBOARDING_TASKS.pop(tenant_id, None)


def get_onboarding_progress(tenant_id: str) -> dict[str, Any]:
    with admin_conn() as conn, conn.cursor() as cur:
        cur.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        cur.execute("SELECT tenant_id, tenant_name, status, isolation_tier FROM platform_tenant WHERE tenant_id=%s", (tenant_id,))
        tenant = cur.fetchone()
        if not tenant:
            raise HTTPException(status_code=404, detail="租户不存在")
        cur.execute(
            """
            SELECT s.service_id, s.delivery_mode, s.status, s.runtime_state, s.last_error, s.version, c.service_name, c.is_mandatory
            FROM tenant_subscription s
            JOIN service_catalog_item c ON c.service_id = s.service_id
            WHERE s.tenant_id=%s
            ORDER BY c.is_mandatory DESC, s.service_id
            """,
            (tenant_id,),
        )
        subs = cur.fetchall()
        cur.execute("SELECT * FROM tenant_lifecycle_event WHERE tenant_id=%s ORDER BY event_id ASC", (tenant_id,))
        events = cur.fetchall()
        for e in events:
            e["created_at"] = e["created_at"].isoformat()
        db_verification = inspect_tenant_db_metadata(cur, tenant_id)
    return {"tenant": tenant, "subscriptions": subs, "events": events, "db_verification": db_verification}


def retry_subscription(tenant_id: str, service_id: str, actor_id: str, actor_name: str, request_id: str) -> dict:
    with admin_conn() as conn, conn.cursor() as cur:
        cur.execute("SELECT status FROM platform_tenant WHERE tenant_id=%s FOR UPDATE", (tenant_id,))
        trow = cur.fetchone()
        if not trow:
            raise HTTPException(status_code=404, detail="租户不存在")
        if trow["status"] != "Active":
            raise HTTPException(status_code=400, detail=f"租户当前状态为 {trow['status']}，冻结或开通中禁止重试恢复订购项")
        cmap = load_catalog_map(cur)
        if service_id not in cmap:
            raise HTTPException(status_code=404, detail="未知服务")
        cur.execute(
            "SELECT delivery_mode, status, version FROM tenant_subscription WHERE tenant_id=%s AND service_id=%s FOR UPDATE",
            (tenant_id, service_id),
        )
        sub = cur.fetchone()
        if not sub:
            raise HTTPException(status_code=404, detail="未找到订购记录")
        if sub["status"] != "Failed":
            raise HTTPException(status_code=400, detail=f"仅 Failed 状态的订购项允许重试（当前: {sub['status']}）")
        # 校验前置依赖已就绪
        for dep in cmap[service_id]["dependencies"]:
            cur.execute("SELECT status FROM tenant_subscription WHERE tenant_id=%s AND service_id=%s", (tenant_id, dep))
            dr = cur.fetchone()
            if not dr or dr["status"] != "Ready":
                raise HTTPException(status_code=400, detail=f"前置依赖「{cmap[dep]['service_name']}」尚未就绪，请先恢复上游服务")
        item = cmap[service_id]
        mode = sub["delivery_mode"]
        heavy = item["provision_class"] == "heavy_dedicated" or bool(item["quota_footprint"].get("dedicated_db"))
        if heavy:
            ticket_no = f"OPS-{uuid.uuid4().hex[:6].upper()}"
            req_id = f"CHG-{uuid.uuid4().hex[:8].upper()}"
            cur.execute(
                "UPDATE tenant_subscription SET status='PendingOps', runtime_state='WaitingOps', last_error=NULL, version=version+1, updated_at=NOW() WHERE tenant_id=%s AND service_id=%s AND version=%s AND status='Failed' RETURNING version",
                (tenant_id, service_id, sub["version"]),
            )
            upd_row = cur.fetchone()
            if not upd_row:
                raise HTTPException(status_code=409, detail="订购项状态已并发变更，请刷新后重试")
            sub_ver = int(upd_row["version"])
            cur.execute(
                """
                INSERT INTO tenant_change_request
                (request_id, tenant_id, action_type, decision_class, reason_codes, payload_json, status, ops_ticket_no, applicant_id, applicant_name)
                VALUES (%s,%s,'subscribe','HEAVY',ARRAY['DEDICATED_INFRA_REQUIRED'],%s::jsonb,'PendingOps',%s,%s,%s)
                """,
                (req_id, tenant_id, json.dumps({"service_id": service_id, "service_name": item["service_name"], "from_retry": True, "subscription_version": sub_ver}), ticket_no, actor_id, actor_name),
            )
            cur.execute(
                "INSERT INTO tenant_lifecycle_event (tenant_id, stage, step_name, from_state, to_state, detail) VALUES (%s,'阶段二·重型重试转运维',%s,'Failed','PendingOps',%s)",
                (tenant_id, f"{item['service_name']}（模式 {mode}）", f"重型服务禁止直接置 Ready，已派发运维工单 {ticket_no} 待回调完成"),
            )
            ev = append_audit(
                tenant_id=tenant_id, actor_id=actor_id, actor_name=actor_name,
                action="SUBSCRIPTION_RETRY_PENDING_OPS", target=f"{tenant_id}/{service_id}", outcome="PENDING_OPS",
                detail=f"重型失败订购项 {service_id} 重试转入 PendingOps（工单 {ticket_no}）", request_id=request_id,
            )
            return {
                "ok": True, "tenant_id": tenant_id, "service_id": service_id,
                "status": "PendingOps", "runtime_state": "WaitingOps",
                "request_id": req_id, "ops_ticket_no": ticket_no, "audit_ref": f"#{ev['seq_no']}",
            }
        rt = "Stopped" if (mode == "B" and item["lazy_provision_enabled"]) else ("External" if mode == "C" else "Running")
        cur.execute(
            "UPDATE tenant_subscription SET status='Ready', runtime_state=%s, last_error=NULL, version=version+1, updated_at=NOW() WHERE tenant_id=%s AND service_id=%s AND status='Failed' AND version=%s",
            (rt, tenant_id, service_id, sub["version"]),
        )
        if cur.rowcount != 1:
            raise HTTPException(status_code=409, detail="订购项状态已并发变更，请刷新后重试")
        cur.execute(
            "INSERT INTO tenant_lifecycle_event (tenant_id, stage, step_name, from_state, to_state, detail) VALUES (%s,'阶段二·重试恢复',%s,'Failed','Ready','幂等重试成功，服务恢复就绪')",
            (tenant_id, f"{item['service_name']}（模式 {mode}）"),
        )
    ev = append_audit(
        tenant_id=tenant_id, actor_id=actor_id, actor_name=actor_name,
        action="SUBSCRIPTION_RETRY_OK", target=f"{tenant_id}/{service_id}", outcome="SUCCESS",
        detail=f"失败订购项 {service_id} 重试成功恢复 Ready", request_id=request_id,
    )
    return {"ok": True, "tenant_id": tenant_id, "service_id": service_id, "status": "Ready", "runtime_state": rt, "audit_ref": f"#{ev['seq_no']}"}
