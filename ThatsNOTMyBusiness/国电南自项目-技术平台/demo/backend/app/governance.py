# -*- coding: utf-8 -*-
"""v2 治理模块：服务增购/退订、四门槛轻重配额调整与审批/运维回调、组织树与成员授权管理。"""
import json
import uuid
from decimal import Decimal, InvalidOperation, localcontext
from typing import Any

from fastapi import HTTPException

from .audit import append_audit
from .db import admin_conn
from .mode_b_manager import mode_b_manager
from .onboarding import (
    TIER_RANK,
    calc_reserved_cpu,
    expand_services_with_deps,
    load_catalog_map,
    resolve_service_mode,
)
from .security import ROLE_ALLOWED_SERVICES

ASSIGNABLE_TENANT_ROLES = {
    "field_operator": "场站运维员（仅限授权场站、敏感列脱敏）",
    "tenant_member": "普通浏览成员（仅门户与待办）",
    "group_expert": "业务专家（支持多应用分析）",
}


BUSINESS_SCHEMA_SERVICES = {"svc-maint", "svc-asset", "svc-defects", "svc-recalc", "svc-scenario"}


def _active_sub_ids(cur, tenant_id: str) -> list[str]:
    cur.execute(
        "SELECT service_id FROM tenant_subscription WHERE tenant_id=%s AND status IN ('Pending','Provisioning','PendingOps','Ready','Failed','Suspended')",
        (tenant_id,),
    )
    return [r["service_id"] for r in cur.fetchall()]


def _parse_cpu_decimal(val: Any) -> Decimal:
    """严格按 Decimal 解析 CPU 配额，避免 28 位上下文精度舍入导致超长小数绕过校验。"""
    try:
        d = Decimal(str(val))
    except (InvalidOperation, ValueError, TypeError):
        raise HTTPException(status_code=400, detail="CPU 配额数值格式无效")
    if not d.is_finite() or d <= 0:
        raise HTTPException(status_code=400, detail="CPU 配额必须为大于 0 的有效数值")
    exp = d.as_tuple().exponent
    if not isinstance(exp, int) or abs(exp) > 1000:
        raise HTTPException(status_code=400, detail="CPU 配额最多支持两位小数")
    with localcontext() as ctx:
        ctx.prec = max(32, len(d.as_tuple().digits) + abs(exp) + 8)
        scaled = d * Decimal("100")
        if scaled != scaled.to_integral_value():
            raise HTTPException(status_code=400, detail="CPU 配额最多支持两位小数")
        return d.quantize(Decimal("0.01"))


def _lock_hierarchy(cur, tenant_id: str, lock_region_pools: bool = True) -> tuple[dict[str, Any], dict[str, Any] | None, dict[str, dict[str, Any]]]:
    """统一固定加锁顺序：L1 tenant -> region pools(按 pool_id 升序) -> [L2 child tenant]。

    无论操作对象是一级省公司还是二级单位，均先锁定所属一级租户再锁定区域资源池，彻底消除跨层级反向死锁。
    """
    cur.execute("SELECT parent_id, region_code FROM platform_tenant WHERE tenant_id=%s", (tenant_id,))
    meta = cur.fetchone()
    if not meta:
        raise HTTPException(status_code=404, detail="租户不存在")
    parent = None
    tenant = None
    if meta["parent_id"]:
        cur.execute("SELECT * FROM platform_tenant WHERE tenant_id=%s FOR UPDATE", (meta["parent_id"],))
        parent = cur.fetchone()
    else:
        cur.execute("SELECT * FROM platform_tenant WHERE tenant_id=%s FOR UPDATE", (tenant_id,))
        tenant = cur.fetchone()
        if not tenant:
            raise HTTPException(status_code=404, detail="租户不存在")
    pools_by_id: dict[str, dict[str, Any]] = {}
    if lock_region_pools and meta["region_code"]:
        cur.execute(
            "SELECT * FROM resource_pool WHERE region_code=%s ORDER BY pool_id ASC FOR UPDATE",
            (meta["region_code"],),
        )
        for prow in cur.fetchall():
            pools_by_id[prow["pool_id"]] = prow
    if tenant is None:
        cur.execute("SELECT * FROM platform_tenant WHERE tenant_id=%s FOR UPDATE", (tenant_id,))
        tenant = cur.fetchone()
        if not tenant:
            raise HTTPException(status_code=404, detail="租户不存在")
    return tenant, parent, pools_by_id


def preview_subscription_change(cur, tenant_id: str, action: str, service_id: str) -> dict[str, Any]:
    cur.execute("SELECT tenant_id, tenant_name, level, isolation_tier, status, pool_id FROM platform_tenant WHERE tenant_id=%s", (tenant_id,))
    tenant = cur.fetchone()
    if not tenant:
        raise HTTPException(status_code=404, detail="租户不存在")
    cmap = load_catalog_map(cur)
    if service_id not in cmap:
        raise HTTPException(status_code=400, detail=f"未知服务: {service_id}")
    item = cmap[service_id]
    current_subs = _active_sub_ids(cur, tenant_id)
    cur_reserved = calc_reserved_cpu(cmap, current_subs)
    cur.execute("SELECT cpu_limit FROM tenant_quota WHERE tenant_id=%s AND is_active=TRUE ORDER BY quota_id DESC LIMIT 1", (tenant_id,))
    cpu_limit = float(cur.fetchone()["cpu_limit"])

    if action == "subscribe":
        if tenant["level"] == 1 and service_id in BUSINESS_SCHEMA_SERVICES:
            raise HTTPException(status_code=400, detail="一级省公司租户仅承担汇总管理，不支持增购依赖二级业务 Schema 的服务")
        if service_id in current_subs:
            raise HTTPException(status_code=400, detail=f"租户已订购「{item['service_name']}」，无需重复增购")
        target_set = expand_services_with_deps(cmap, current_subs + [service_id], include_mandatory=True)
        # 校验已存在的依赖项必须处于 Ready 状态
        cur.execute("SELECT service_id, status FROM tenant_subscription WHERE tenant_id=%s", (tenant_id,))
        sub_status_map = {r["service_id"]: r["status"] for r in cur.fetchall()}
        for dep in expand_services_with_deps(cmap, [service_id], include_mandatory=False):
            if dep == service_id:
                continue
            if dep in current_subs and sub_status_map.get(dep) != "Ready":
                raise HTTPException(
                    status_code=400,
                    detail=f"前置依赖「{cmap[dep]['service_name']}」当前状态为 {sub_status_map.get(dep)}，请先恢复就绪后再增购下游服务",
                )
        added = [s for s in target_set if s not in current_subs]
        modes = {s: resolve_service_mode(cmap[s], tenant["isolation_tier"]) for s in added}
        after_reserved = calc_reserved_cpu(cmap, target_set)
        if after_reserved > cpu_limit:
            raise HTTPException(
                status_code=400,
                detail=f"配额预检未通过：当前预占 {cur_reserved} 核，增购后需 {after_reserved} 核，超出核定上限 {cpu_limit} 核（请先申请扩容）",
            )
        is_heavy = any(cmap[s]["provision_class"] == "heavy_dedicated" or cmap[s]["quota_footprint"].get("dedicated_db") for s in added)
        return {
            "allowed": True,
            "action": "subscribe",
            "service_id": service_id,
            "service_name": item["service_name"],
            "added_services": added,
            "auto_added_dependencies": [s for s in added if s != service_id],
            "resolved_modes": modes,
            "current_reserved_cpu": cur_reserved,
            "additional_cpu": round(after_reserved - cur_reserved, 2),
            "after_reserved_cpu": after_reserved,
            "cpu_limit": cpu_limit,
            "decision_class": "HEAVY" if is_heavy else "LIGHT",
            "reason_codes": ["DEDICATED_INFRA_REQUIRED"] if is_heavy else [],
        }

    # unsubscribe
    if service_id not in current_subs:
        raise HTTPException(status_code=400, detail=f"租户尚未订购「{item['service_name']}」")
    if item["is_mandatory"]:
        raise HTTPException(status_code=400, detail=f"「{item['service_name']}」属于默认必选共性服务，不可退订")
    rev_deps = [s for s in current_subs if service_id in cmap[s]["dependencies"]]
    if rev_deps:
        names = "、".join(cmap[s]["service_name"] for s in rev_deps)
        raise HTTPException(status_code=400, detail=f"无法退订：仍有已订购服务依赖「{item['service_name']}」（{names}），请先退订下游服务")
    remaining = [s for s in current_subs if s != service_id]
    after_reserved = calc_reserved_cpu(cmap, remaining)
    return {
        "allowed": True,
        "action": "unsubscribe",
        "service_id": service_id,
        "service_name": item["service_name"],
        "released_cpu": round(cur_reserved - after_reserved, 2),
        "current_reserved_cpu": cur_reserved,
        "after_reserved_cpu": after_reserved,
        "cpu_limit": cpu_limit,
        "decision_class": "LIGHT",
        "reason_codes": [],
    }


def _apply_subscribe_locked(cur, tenant_id: str, added_services: list[str], resolved_modes: dict[str, str], cmap: dict[str, dict[str, Any]], request_row_id: str, actor_id: str, actor_name: str) -> tuple[bool, str | None, int | None]:
    """应用增购（若含重型独占服务则置 PendingOps 并绑定订阅版本号）。"""
    needs_ops = False
    ticket_no = None
    heavy_sub_ver: int | None = None
    for sid in added_services:
        item = cmap[sid]
        mode = resolved_modes[sid]
        heavy = item["provision_class"] == "heavy_dedicated" or bool(item["quota_footprint"].get("dedicated_db"))
        if heavy:
            needs_ops = True
            ticket_no = ticket_no or f"OPS-{uuid.uuid4().hex[:6].upper()}"
            st = "PendingOps"
            rt = "WaitingOps"
        else:
            st = "Ready"
            rt = "Stopped" if (mode == "B" and item["lazy_provision_enabled"]) else ("External" if mode == "C" else "Running")
        cur.execute(
            """
            INSERT INTO tenant_subscription (subscription_id, tenant_id, service_id, delivery_mode, status, runtime_state, version, last_error)
            VALUES (%s,%s,%s,%s,%s,%s,1,NULL)
            ON CONFLICT (tenant_id, service_id) DO UPDATE SET
                delivery_mode=EXCLUDED.delivery_mode, status=EXCLUDED.status,
                runtime_state=EXCLUDED.runtime_state, version=tenant_subscription.version+1,
                last_error=NULL, updated_at=NOW()
            RETURNING version
            """,
            (f"sub-{tenant_id}-{sid.replace('svc-', '')}", tenant_id, sid, mode, st, rt),
        )
        ver = int(cur.fetchone()["version"])
        if heavy:
            heavy_sub_ver = ver
        # 为本租户管理员自动补授新增服务权限
        cur.execute("SELECT user_id FROM demo_memberships WHERE tenant_id=%s AND role_code IN ('l1_tenant_admin','l2_tenant_admin') AND enabled=TRUE", (tenant_id,))
        for mr in cur.fetchall():
            cur.execute("INSERT INTO member_service_grant (tenant_id, user_id, service_id) VALUES (%s,%s,%s) ON CONFLICT DO NOTHING", (tenant_id, mr["user_id"], sid))
        cur.execute(
            "INSERT INTO tenant_lifecycle_event (tenant_id, stage, step_name, from_state, to_state, detail) VALUES (%s,'日常增购',%s,'None',%s,%s)",
            (tenant_id, item["service_name"], st, f"变更单 {request_row_id}" + (f"，派发运维单 {ticket_no}（订阅版本 v{ver}）" if heavy else "，已就绪")),
        )
    return needs_ops, ticket_no, heavy_sub_ver


def _eval_quota_change_locked(
    cur,
    tenant_id: str,
    *,
    target_cpu_limit: Any,
    target_window_limit: int,
    target_tier: str | None = None,
    network_change_required: bool = False,
    dedicated_db_requested: bool = False,
    lock: bool = False,
    prelocked: tuple[dict[str, Any], dict[str, Any] | None, dict[str, dict[str, Any]]] | None = None,
) -> dict[str, Any]:
    target_cpu_dec = _parse_cpu_decimal(target_cpu_limit)
    if prelocked is not None:
        tenant, parent, pools_by_id = prelocked
    elif lock:
        tenant, parent, pools_by_id = _lock_hierarchy(cur, tenant_id, lock_region_pools=True)
    else:
        cur.execute("SELECT * FROM platform_tenant WHERE tenant_id=%s", (tenant_id,))
        tenant = cur.fetchone()
        if not tenant:
            raise HTTPException(status_code=404, detail="租户不存在")
        parent = None
        if tenant["parent_id"]:
            cur.execute("SELECT * FROM platform_tenant WHERE tenant_id=%s", (tenant["parent_id"],))
            parent = cur.fetchone()
        cur.execute("SELECT * FROM resource_pool WHERE region_code=%s ORDER BY pool_id ASC", (tenant["region_code"],))
        pools_by_id = {r["pool_id"]: r for r in cur.fetchall()}

    if (lock or prelocked is not None) and tenant["status"] != "Active":
        raise HTTPException(status_code=400, detail=f"租户当前状态为 {tenant['status']}，仅运行中租户允许变更配额或档位")
    if tenant["level"] != 2:
        raise HTTPException(status_code=400, detail="配额调整仅面向二级租户（一级省公司总额由集团统筹）")
    if not parent:
        raise HTTPException(status_code=400, detail="未找到所属一级省公司租户")

    # 严格从已加锁的最新 tenant 行读取当前档位与资源池，杜绝并发切换档位后的旧池误判
    cur_tier = tenant["isolation_tier"]
    cur_pool_id = tenant["pool_id"]
    new_tier = target_tier or cur_tier
    if new_tier not in TIER_RANK:
        raise HTTPException(status_code=400, detail=f"未知隔离档位: {new_tier}")
    if tenant["trust_class"] == "B" and TIER_RANK[new_tier] < TIER_RANK["L2"]:
        raise HTTPException(status_code=400, detail="B 类外部主体最低须为 L2 隔离档位")
    cur.execute("SELECT veto_flags FROM tenant_score WHERE tenant_id=%s ORDER BY score_id DESC LIMIT 1", (tenant_id,))
    sc_row = cur.fetchone()
    if sc_row and list(sc_row["veto_flags"] or []) and TIER_RANK[new_tier] < TIER_RANK["L3"]:
        raise HTTPException(status_code=400, detail="该租户命中强制升档一票否决条件，不允许降档低于 L3")

    target_scope = "L1" if new_tier in ("L0", "L1") else "L2"
    pool: dict[str, Any] | None = None
    if new_tier != cur_tier or not cur_pool_id:
        matching_pools = [p for p in pools_by_id.values() if p["tier_scope"] == target_scope]
        if not matching_pools:
            raise HTTPException(status_code=400, detail=f"区域 {tenant['region_code']} 暂无匹配的 {target_scope} 资源池")
        pool = matching_pools[0]
    else:
        pool = pools_by_id.get(cur_pool_id)

    parent_id = tenant["parent_id"]

    cur.execute("SELECT * FROM tenant_quota WHERE tenant_id=%s AND is_active=TRUE ORDER BY quota_id DESC LIMIT 1", (tenant_id,))
    cq = cur.fetchone()
    cur_cpu = Decimal(str(cq["cpu_limit"])).quantize(Decimal("0.01"))
    cur_win = int(cq["api_qps_limit"])

    cur.execute("SELECT cpu_limit, api_qps_limit FROM tenant_quota WHERE tenant_id=%s AND is_active=TRUE ORDER BY quota_id DESC LIMIT 1", (parent_id,))
    pq = cur.fetchone()
    parent_cpu = Decimal(str(pq["cpu_limit"])).quantize(Decimal("0.01"))
    parent_win = int(pq["api_qps_limit"])

    cur.execute(
        """
        SELECT COALESCE(SUM(q.cpu_limit), 0) AS used_cpu,
               COALESCE(SUM(q.api_qps_limit), 0) AS used_win
        FROM platform_tenant t
        JOIN LATERAL (
            SELECT cpu_limit, api_qps_limit FROM tenant_quota WHERE tenant_id=t.tenant_id AND is_active=TRUE ORDER BY quota_id DESC LIMIT 1
        ) q ON TRUE
        WHERE t.parent_id=%s AND t.tenant_id<>%s AND t.status<>'Archived'
        """,
        (parent_id, tenant_id),
    )
    others = cur.fetchone()
    parent_cpu_after = Decimal(str(others["used_cpu"])) + target_cpu_dec
    parent_win_after = int(others["used_win"]) + target_window_limit

    if parent_cpu_after > parent_cpu:
        raise HTTPException(status_code=400, detail=f"超出所属一级租户「{parent['tenant_name']}」CPU 总额（调整后 {float(parent_cpu_after)} > {float(parent_cpu)} 核）")
    if parent_win_after > parent_win:
        raise HTTPException(status_code=400, detail=f"超出所属一级租户「{parent['tenant_name']}」窗口请求总额（调整后 {parent_win_after} > {parent_win} 次/10秒）")

    cmap = load_catalog_map(cur)
    active_subs = _active_sub_ids(cur, tenant_id)
    reserved_cpu = calc_reserved_cpu(cmap, active_subs)
    reserved_dec = Decimal(str(reserved_cpu))
    if target_cpu_dec < reserved_dec:
        raise HTTPException(status_code=400, detail=f"目标 CPU（{float(target_cpu_dec)} 核）低于当前已订购服务预占（{reserved_cpu} 核），请先退订部分服务")

    if TIER_RANK[new_tier] < TIER_RANK[parent["isolation_tier"]]:
        raise HTTPException(status_code=400, detail=f"目标隔离档位（{new_tier}）不得低于父租户基线（{parent['isolation_tier']}）")
    if new_tier != cur_tier:
        incompatible = []
        for sid in active_subs:
            item = cmap[sid]
            if item["is_mandatory"]:
                continue
            if TIER_RANK[new_tier] < TIER_RANK[item["min_isolation_tier"]]:
                incompatible.append(f"{item['service_name']}(最低{item['min_isolation_tier']})")
            elif new_tier in ("L2", "L3") and item["default_mode"] == "A" and "B" not in (item.get("available_modes") or []):
                incompatible.append(item["service_name"])
            elif new_tier == "L3" and item["default_mode"] == "C" and item.get("mode_c_access") == "redirect":
                incompatible.append(item["service_name"])
            elif new_tier == "L0" and item["default_mode"] == "B":
                incompatible.append(item["service_name"])
        if incompatible:
            raise HTTPException(status_code=400, detail=f"调整档位为 {new_tier} 前须先退订不兼容服务：{'、'.join(incompatible)}")

    # 共享池物理余量校验（独立于父子行政总额，全部使用 Decimal 精确比较）
    pool_after_dec: Decimal | None = None
    pool_safe_dec: Decimal | None = None
    pool_insufficient = False
    if pool:
        pool_safe_dec = Decimal(str(pool["safe_cpu_limit"])).quantize(Decimal("0.01"))
        cur.execute(
            """
            SELECT COALESCE(SUM(q.cpu_limit), 0) AS pool_used
            FROM platform_tenant t
            JOIN LATERAL (
                SELECT cpu_limit FROM tenant_quota WHERE tenant_id=t.tenant_id AND is_active=TRUE ORDER BY quota_id DESC LIMIT 1
            ) q ON TRUE
            WHERE t.pool_id=%s AND t.tenant_id<>%s AND t.status<>'Archived'
            """,
            (pool["pool_id"], tenant_id),
        )
        pool_after_dec = Decimal(str(cur.fetchone()["pool_used"])) + target_cpu_dec
        pool_insufficient = pool_after_dec > pool_safe_dec

    gates = {
        "tier_changed": new_tier != cur_tier,
        "pool_capacity_insufficient": pool_insufficient,
        "dedicated_infrastructure_required": bool(dedicated_db_requested),
        "network_change_required": bool(network_change_required),
    }
    reason_codes = []
    if gates["tier_changed"]:
        reason_codes.append("TIER_CHANGED")
    if gates["pool_capacity_insufficient"]:
        reason_codes.append("POOL_CAPACITY_INSUFFICIENT")
    if gates["dedicated_infrastructure_required"]:
        reason_codes.append("DEDICATED_INFRA_REQUIRED")
    if gates["network_change_required"]:
        reason_codes.append("NETWORK_CHANGE_REQUIRED")

    decision = "HEAVY" if reason_codes else "LIGHT"
    return {
        "eligible": True,
        "tenant_id": tenant_id,
        "tenant_name": tenant["tenant_name"],
        "current_cpu_limit": float(cur_cpu),
        "target_cpu_limit": float(target_cpu_dec),
        "current_window_limit": cur_win,
        "target_window_limit": target_window_limit,
        "current_tier": cur_tier,
        "target_tier": new_tier,
        "reserved_cpu": reserved_cpu,
        "parent_cpu_limit": float(parent_cpu),
        "parent_cpu_after": float(parent_cpu_after),
        "parent_window_limit": parent_win,
        "parent_window_after": parent_win_after,
        "pool_id": pool["pool_id"] if pool else None,
        "pool_name": pool["pool_name"] if pool else None,
        "pool_cpu_safe_limit": float(pool_safe_dec) if pool_safe_dec is not None else None,
        "pool_cpu_after": float(pool_after_dec) if pool_after_dec is not None else None,
        "gates": gates,
        "reason_codes": reason_codes,
        "decision_class": decision,
        "requires_ops_ticket": decision == "HEAVY",
    }


def preview_quota_change(tenant_id: str, **kwargs) -> dict[str, Any]:
    with admin_conn() as conn, conn.cursor() as cur:
        return _eval_quota_change_locked(cur, tenant_id, lock=False, **kwargs)


def submit_change_request(
    *,
    tenant_id: str,
    action_type: str,
    payload: dict[str, Any],
    actor_id: str,
    actor_name: str,
    auto_approve: bool,
    request_id: str,
) -> dict[str, Any]:
    chg_id = f"CHG-{uuid.uuid4().hex[:8].upper()}"
    with admin_conn() as conn, conn.cursor() as cur:
        cur.execute("SELECT status, tenant_name FROM platform_tenant WHERE tenant_id=%s", (tenant_id,))
        t = cur.fetchone()
        if not t or t["status"] != "Active":
            raise HTTPException(status_code=400, detail="仅 Active 状态的租户允许提交变更申请")

        if action_type in ("subscribe", "unsubscribe"):
            pv = preview_subscription_change(cur, tenant_id, action_type, payload["service_id"])
            decision = pv["decision_class"]
            reasons = pv["reason_codes"]
            enriched = {**payload, "preview": pv}
        elif action_type == "quota_change":
            norm_cpu = _parse_cpu_decimal(payload["target_cpu_limit"])
            pv = _eval_quota_change_locked(
                cur, tenant_id, lock=False,
                target_cpu_limit=norm_cpu,
                target_window_limit=int(payload["target_window_limit"]),
                target_tier=payload.get("target_tier"),
                network_change_required=bool(payload.get("network_change_required", False)),
                dedicated_db_requested=bool(payload.get("dedicated_db_requested", False)),
            )
            decision = pv["decision_class"]
            reasons = pv["reason_codes"]
            enriched = {**payload, "target_cpu_limit": str(norm_cpu), "preview": pv}
        else:
            raise HTTPException(status_code=400, detail=f"不支持的变更类型: {action_type}")

        cur.execute(
            """
            INSERT INTO tenant_change_request
            (request_id, tenant_id, action_type, decision_class, reason_codes, payload_json, status, applicant_id, applicant_name)
            VALUES (%s,%s,%s,%s,%s,%s::jsonb,'PendingApproval',%s,%s)
            """,
            (chg_id, tenant_id, action_type, decision, reasons, json.dumps(enriched, ensure_ascii=False), actor_id, actor_name),
        )

    append_audit(
        tenant_id=tenant_id, actor_id=actor_id, actor_name=actor_name,
        action=f"CHANGE_REQUEST_{action_type.upper()}", target=chg_id, outcome="SUBMITTED",
        detail=f"提交 {action_type} 变更（判定={decision}，原因={reasons or ['轻量自动']}）", request_id=request_id,
    )
    if auto_approve:
        return decide_change_request(chg_id, approved=True, note="平台超级管理员发起直接审批", actor_id=actor_id, actor_name=actor_name, request_id=request_id)
    return {"request_id": chg_id, "status": "PendingApproval", "decision_class": decision, "reason_codes": reasons, "preview": pv}


def decide_change_request(chg_id: str, *, approved: bool, note: str, actor_id: str, actor_name: str, request_id: str) -> dict[str, Any]:
    stop_mode_b_tenant: str | None = None
    with admin_conn() as conn, conn.cursor() as cur:
        # 严格遵循统一锁顺序：先无锁定位 tenant_id，再按 parent -> region pools -> child -> change_request 加锁
        cur.execute("SELECT tenant_id FROM tenant_change_request WHERE request_id=%s", (chg_id,))
        meta_req = cur.fetchone()
        if not meta_req:
            raise HTTPException(status_code=404, detail="变更申请不存在")
        tid = meta_req["tenant_id"]
        prelocked = _lock_hierarchy(cur, tid, lock_region_pools=True)
        tenant_locked = prelocked[0]

        cur.execute("SELECT * FROM tenant_change_request WHERE request_id=%s FOR UPDATE", (chg_id,))
        req = cur.fetchone()
        if not req:
            raise HTTPException(status_code=404, detail="变更申请不存在")
        if req["status"] != "PendingApproval":
            return {"request_id": chg_id, "status": req["status"], "idempotent": True, "ops_ticket_no": req["ops_ticket_no"]}

        if not approved:
            cur.execute(
                "UPDATE tenant_change_request SET status='Rejected', approver_id=%s, approver_name=%s, decision_note=%s, updated_at=NOW(), completed_at=NOW() WHERE request_id=%s",
                (actor_id, actor_name, note, chg_id),
            )
            final_status = "Rejected"
            ticket_no = None
        else:
            if tenant_locked["status"] != "Active":
                raise HTTPException(status_code=400, detail=f"租户当前状态为 {tenant_locked['status']}，仅运行中租户允许审批生效")
            atype = req["action_type"]
            payload = dict(req["payload_json"] or {})
            cmap = load_catalog_map(cur)
            if atype == "subscribe":
                pv = preview_subscription_change(cur, tid, "subscribe", payload["service_id"])
                needs_ops, ticket_no, heavy_sub_ver = _apply_subscribe_locked(cur, tid, pv["added_services"], pv["resolved_modes"], cmap, chg_id, actor_id, actor_name)
                if heavy_sub_ver is not None:
                    payload["subscription_version"] = heavy_sub_ver
                final_status = "PendingOps" if needs_ops else "Completed"
            elif atype == "unsubscribe":
                sid = payload["service_id"]
                preview_subscription_change(cur, tid, "unsubscribe", sid)
                cur.execute(
                    "UPDATE tenant_subscription SET status='Unsubscribed', runtime_state='Stopped', version=version+1, updated_at=NOW() WHERE tenant_id=%s AND service_id=%s",
                    (tid, sid),
                )
                # 退订同步清理该服务已有成员授权，避免重新增购时历史权限隐式复活
                cur.execute(
                    "DELETE FROM member_service_grant WHERE tenant_id=%s AND service_id=%s",
                    (tid, sid),
                )
                # 退订同时作废该服务尚未完成的 PendingOps 运维单，防止旧单回调误激活后续重新增购
                cur.execute(
                    """
                    UPDATE tenant_change_request
                    SET status='Cancelled', decision_note='服务退订已作废关联运维单', updated_at=NOW(), completed_at=NOW()
                    WHERE tenant_id=%s AND action_type='subscribe' AND status='PendingOps'
                      AND payload_json->>'service_id'=%s
                    """,
                    (tid, sid),
                )
                cur.execute(
                    "INSERT INTO tenant_lifecycle_event (tenant_id, stage, step_name, from_state, to_state, detail) VALUES (%s,'日常退订',%s,'Ready','Unsubscribed',%s)",
                    (tid, cmap[sid]["service_name"], f"变更单 {chg_id} 审批通过，已停止路由并回收权益"),
                )
                if sid == "svc-recalc":
                    stop_mode_b_tenant = tid
                final_status = "Completed"
                ticket_no = None
            else:  # quota_change
                pv = _eval_quota_change_locked(
                    cur, tid, prelocked=prelocked,
                    target_cpu_limit=payload["target_cpu_limit"],
                    target_window_limit=int(payload["target_window_limit"]),
                    target_tier=payload.get("target_tier"),
                    network_change_required=bool(payload.get("network_change_required", False)),
                    dedicated_db_requested=bool(payload.get("dedicated_db_requested", False)),
                )
                if pv["decision_class"] == "HEAVY":
                    ticket_no = f"OPS-{uuid.uuid4().hex[:6].upper()}"
                    final_status = "PendingOps"
                    cur.execute(
                        "INSERT INTO tenant_lifecycle_event (tenant_id, stage, step_name, from_state, to_state, detail) VALUES (%s,'重量级配额调整','派发运维协同工单','Active','PendingOps',%s)",
                        (tid, f"工单 {ticket_no}，原因：{pv['reason_codes']}；运维完成前保持原额度 {pv['current_cpu_limit']} 核"),
                    )
                else:
                    _write_new_quota_version(cur, tid, pv["target_cpu_limit"], pv["target_window_limit"], pv["reserved_cpu"])
                    ticket_no = None
                    final_status = "Completed"
                    cur.execute(
                        "INSERT INTO tenant_lifecycle_event (tenant_id, stage, step_name, from_state, to_state, detail) VALUES (%s,'轻量级配额调整','自动下发生效','Active','Completed',%s)",
                        (tid, f"CPU {pv['current_cpu_limit']} → {pv['target_cpu_limit']} 核，窗口 {pv['current_window_limit']} → {pv['target_window_limit']} 次/10秒"),
                    )

            cur.execute(
                """
                UPDATE tenant_change_request
                SET status=%s, ops_ticket_no=%s, payload_json=%s::jsonb, approver_id=%s, approver_name=%s, decision_note=%s,
                    updated_at=NOW(), completed_at=CASE WHEN %s='Completed' THEN NOW() ELSE NULL END
                WHERE request_id=%s
                """,
                (final_status, ticket_no, json.dumps(payload, ensure_ascii=False), actor_id, actor_name, note, final_status, chg_id),
            )

    if stop_mode_b_tenant:
        # 注意：调用方主协程另行执行异步 stop_if_owner
        pass
    append_audit(
        tenant_id=req["tenant_id"], actor_id=actor_id, actor_name=actor_name,
        action="CHANGE_REQUEST_DECIDED", target=chg_id, outcome=final_status,
        detail=f"审批结论：{final_status}（运维单={ticket_no or '-'}）", request_id=request_id,
    )
    return {"request_id": chg_id, "status": final_status, "ops_ticket_no": ticket_no, "stop_mode_b_tenant": stop_mode_b_tenant}


def _write_new_quota_version(cur, tenant_id: str, new_cpu: Decimal | float, new_win: int, reserved_cpu: float) -> None:
    cpu_dec = Decimal(str(new_cpu)).quantize(Decimal("0.01"))
    cur.execute("SELECT template_id, cpu_request, cpu_usage_sample, instance_limit, version FROM tenant_quota WHERE tenant_id=%s AND is_active=TRUE ORDER BY quota_id DESC LIMIT 1", (tenant_id,))
    old = cur.fetchone()
    next_ver = int(old["version"]) + 1 if old else 1
    kept_request = Decimal(str(old["cpu_request"])).quantize(Decimal("0.01")) if old and old["cpu_request"] is not None else Decimal(str(reserved_cpu)).quantize(Decimal("0.01"))
    cur.execute("UPDATE tenant_quota SET is_active=FALSE WHERE tenant_id=%s AND is_active=TRUE", (tenant_id,))
    cur.execute(
        """
        INSERT INTO tenant_quota (tenant_id, template_id, cpu_limit, cpu_request, cpu_usage_sample, api_qps_limit, instance_limit, version, is_active)
        VALUES (%s,%s,%s,%s,%s,%s,%s,%s,TRUE)
        """,
        (tenant_id, old["template_id"] if old else None, cpu_dec, kept_request, old["cpu_usage_sample"] if old else 0.5, new_win, old["instance_limit"] if old else 2, next_ver),
    )


def complete_ops_ticket(chg_id: str, actor_id: str, actor_name: str, request_id: str) -> dict[str, Any]:
    with admin_conn() as conn, conn.cursor() as cur:
        # 严格遵循统一锁顺序：parent -> region pools -> child -> change_request
        cur.execute("SELECT tenant_id FROM tenant_change_request WHERE request_id=%s", (chg_id,))
        meta_req = cur.fetchone()
        if not meta_req:
            raise HTTPException(status_code=404, detail="运维工单关联变更单不存在")
        tid = meta_req["tenant_id"]
        prelocked = _lock_hierarchy(cur, tid, lock_region_pools=True)
        trow = prelocked[0]

        cur.execute("SELECT * FROM tenant_change_request WHERE request_id=%s FOR UPDATE", (chg_id,))
        req = cur.fetchone()
        if not req:
            raise HTTPException(status_code=404, detail="运维工单关联变更单不存在")
        if req["status"] == "Completed":
            return {"request_id": chg_id, "status": "Completed", "idempotent": True}
        if req["status"] != "PendingOps":
            raise HTTPException(status_code=400, detail=f"当前状态 {req['status']} 不可执行运维完成回调")
        if trow["status"] != "Active":
            raise HTTPException(status_code=400, detail=f"租户处于 {trow['status']} 状态，禁止完成运维回调，请恢复运行后再操作")
        atype = req["action_type"]
        payload = dict(req["payload_json"] or {})
        cmap = load_catalog_map(cur)
        if atype == "subscribe":
            sid = payload["service_id"]
            item = cmap[sid]
            rt = "Stopped" if item["lazy_provision_enabled"] else "Running"
            bound_ver = payload.get("subscription_version")
            if bound_ver is None:
                raise HTTPException(status_code=409, detail="运维单缺少订阅版本绑定，拒绝执行无版本旧单回调")
            cur.execute(
                "UPDATE tenant_subscription SET status='Ready', runtime_state=%s, last_error=NULL, version=version+1, updated_at=NOW() WHERE tenant_id=%s AND service_id=%s AND status='PendingOps' AND version=%s",
                (rt, tid, sid, int(bound_ver)),
            )
            if cur.rowcount != 1:
                raise HTTPException(status_code=409, detail="目标订购项已变更版本或不在 PendingOps 状态，拒绝执行过期完成回调")
            cur.execute(
                "INSERT INTO tenant_lifecycle_event (tenant_id, stage, step_name, from_state, to_state, detail) VALUES (%s,'运维回调完成',%s,'PendingOps','Ready',%s)",
                (tid, item["service_name"], f"模拟运维回调完成（工单 {req['ops_ticket_no']}），独立数据库准备流程已确认，订购状态转为已就绪"),
            )
        elif atype == "quota_change":
            pv = _eval_quota_change_locked(
                cur, tid, prelocked=prelocked,
                target_cpu_limit=payload["target_cpu_limit"],
                target_window_limit=int(payload["target_window_limit"]),
                target_tier=payload.get("target_tier"),
                network_change_required=False,
                dedicated_db_requested=False,
            )
            # 若运维回调时物理资源池容量仍不足，按已完成扩容更新资源池安全上限
            if pv["pool_id"] and pv["pool_cpu_safe_limit"] is not None and pv["pool_cpu_after"] is not None and pv["pool_cpu_after"] > pv["pool_cpu_safe_limit"]:
                cur.execute(
                    "UPDATE resource_pool SET safe_cpu_limit = GREATEST(safe_cpu_limit, %s) WHERE pool_id = %s",
                    (Decimal(str(pv["pool_cpu_after"])).quantize(Decimal("0.01")), pv["pool_id"]),
                )
            _write_new_quota_version(cur, tid, Decimal(str(pv["target_cpu_limit"])).quantize(Decimal("0.01")), pv["target_window_limit"], pv["reserved_cpu"])
            if pv["target_tier"] != pv["current_tier"] or pv["pool_id"]:
                cur.execute(
                    "UPDATE platform_tenant SET isolation_tier=%s, pool_id=COALESCE(%s, pool_id), updated_at=NOW() WHERE tenant_id=%s",
                    (pv["target_tier"], pv["pool_id"], tid),
                )
            cur.execute(
                "INSERT INTO tenant_lifecycle_event (tenant_id, stage, step_name, from_state, to_state, detail) VALUES (%s,'运维回调完成','重量级配额生效','PendingOps','Completed',%s)",
                (tid, f"工单 {req['ops_ticket_no']} 复核生效：CPU {pv['target_cpu_limit']} 核、窗口 {pv['target_window_limit']}、档位 {pv['target_tier']}、池 {pv['pool_id'] or '-'}"),
            )
        cur.execute(
            "UPDATE tenant_change_request SET status='Completed', updated_at=NOW(), completed_at=NOW() WHERE request_id=%s",
            (chg_id,),
        )

    ev = append_audit(
        tenant_id=req["tenant_id"], actor_id=actor_id, actor_name=actor_name,
        action="OPS_TICKET_COMPLETED", target=req["ops_ticket_no"] or chg_id, outcome="COMPLETED",
        detail=f"运维工单 {req['ops_ticket_no']} 回调通过并生效", request_id=request_id,
    )
    return {"request_id": chg_id, "status": "Completed", "ops_ticket_no": req["ops_ticket_no"], "audit_ref": f"#{ev['seq_no']}"}


def _assert_can_manage_members(cur, tenant_id: str, actor_role: str) -> None:
    if actor_role == "l1_tenant_admin":
        return
    if actor_role == "l2_tenant_admin":
        cur.execute("SELECT self_managed_enabled FROM platform_tenant WHERE tenant_id=%s", (tenant_id,))
        row = cur.fetchone()
        if row and row["self_managed_enabled"]:
            return
    raise HTTPException(status_code=403, detail="当前身份无权管理本租户组织与成员授权")


def list_tenant_members(tenant_id: str) -> dict[str, Any]:
    with admin_conn() as conn, conn.cursor() as cur:
        cur.execute("SELECT org_id, org_name, org_type FROM demo_orgs WHERE tenant_id=%s ORDER BY org_id", (tenant_id,))
        orgs = cur.fetchall()
        cur.execute(
            """
            SELECT m.user_id, u.display_name, u.title, u.department, u.is_demo_preset,
                   m.role_code, m.org_ids, m.all_orgs, m.can_view_sensitive, m.enabled, m.authz_version
            FROM demo_memberships m
            JOIN demo_users u ON u.user_id = m.user_id
            WHERE m.tenant_id=%s
            ORDER BY CASE m.role_code WHEN 'l1_tenant_admin' THEN 0 WHEN 'l2_tenant_admin' THEN 1 WHEN 'group_expert' THEN 2 ELSE 3 END, m.user_id
            """,
            (tenant_id,),
        )
        members = cur.fetchall()
        cur.execute("SELECT user_id, service_id FROM member_service_grant WHERE tenant_id=%s", (tenant_id,))
        gmap: dict[str, list[str]] = {}
        for r in cur.fetchall():
            gmap.setdefault(r["user_id"], []).append(r["service_id"])
        cur.execute(
            """
            SELECT s.service_id, c.service_name, c.provider_platform
            FROM tenant_subscription s
            JOIN service_catalog_item c ON c.service_id=s.service_id
            WHERE s.tenant_id=%s AND s.status='Ready'
            ORDER BY s.service_id
            """,
            (tenant_id,),
        )
        ready_services = cur.fetchall()
        ready_ids = {r["service_id"] for r in ready_services}
        for m in members:
            m["org_ids"] = list(m["org_ids"] or [])
            # 仅统计当前有效且就绪订购的交集，避免退订后仍虚报授权数
            m["service_ids"] = sorted(sid for sid in gmap.get(m["user_id"], []) if sid in ready_ids)
    role_allowed_map = {rc: sorted(sids) for rc, sids in ROLE_ALLOWED_SERVICES.items()}
    return {
        "orgs": orgs,
        "members": members,
        "role_options": ASSIGNABLE_TENANT_ROLES,
        "ready_services": ready_services,
        "role_allowed_services": role_allowed_map,
    }


def upsert_tenant_member(
    *,
    tenant_id: str,
    target_user_id: str,
    role_code: str,
    org_ids: list[str],
    service_ids: list[str],
    actor_user_id: str,
    actor_name: str,
    actor_role: str,
    request_id: str,
    is_create: bool,
) -> dict[str, Any]:
    if target_user_id == actor_user_id:
        raise HTTPException(status_code=403, detail="禁止通过成员接口修改本人权限")
    if role_code not in ASSIGNABLE_TENANT_ROLES:
        raise HTTPException(status_code=403, detail=f"禁止授予角色 {role_code}（仅允许普通租户业务角色）")

    with admin_conn() as conn, conn.cursor() as cur:
        _lock_hierarchy(cur, tenant_id)
        _assert_can_manage_members(cur, tenant_id, actor_role)
        cur.execute("SELECT user_id, display_name, audience FROM demo_users WHERE user_id=%s", (target_user_id,))
        target_u = cur.fetchone()
        if not target_u or target_u["audience"] != "portal":
            raise HTTPException(status_code=400, detail="目标人员不存在或属于平台管理端账号")
        cur.execute("SELECT role_code, enabled, all_orgs FROM demo_memberships WHERE tenant_id=%s AND user_id=%s", (tenant_id, target_user_id))
        existing = cur.fetchone()
        if existing and existing["role_code"] in ("l1_tenant_admin", "l2_tenant_admin"):
            raise HTTPException(status_code=403, detail="禁止通过普通成员接口修改租户管理员身份")
        if is_create and existing:
            raise HTTPException(status_code=400, detail="该人员已在本租户成员列表中")
        if not is_create:
            if not existing:
                raise HTTPException(status_code=404, detail="目标成员不存在，请使用新增成员接口")
            if not existing["enabled"]:
                raise HTTPException(status_code=400, detail="已停用成员不可直接通过编辑权限恢复启用")

        # 严检组织归属（拒绝外租户 org_id 与通配符）；仅同角色 group_expert 允许保留原有 all_orgs
        clean_orgs = sorted(set(org_ids or []))
        keep_all_orgs = bool(
            (not is_create)
            and existing
            and existing["all_orgs"]
            and existing["role_code"] == "group_expert"
            and role_code == "group_expert"
            and not clean_orgs
        )
        if not keep_all_orgs and role_code == "field_operator" and not clean_orgs:
            raise HTTPException(status_code=400, detail="场站运维员必须至少分配一个授权场站")
        if clean_orgs:
            cur.execute("SELECT org_id FROM demo_orgs WHERE tenant_id=%s AND org_id = ANY(%s)", (tenant_id, clean_orgs))
            valid_orgs = {r["org_id"] for r in cur.fetchall()}
            if set(clean_orgs) != valid_orgs:
                raise HTTPException(status_code=403, detail="所选场站包含非本租户组织或非法编码")

        clean_svcs = sorted(set(service_ids or []))
        role_allowed = ROLE_ALLOWED_SERVICES.get(role_code, set())
        invalid_svcs = [s for s in clean_svcs if s not in role_allowed]
        if invalid_svcs:
            raise HTTPException(status_code=400, detail=f"所选服务超出角色 {role_code} 允许范围: {invalid_svcs}")
        if clean_svcs:
            cur.execute("SELECT service_id FROM tenant_subscription WHERE tenant_id=%s AND status='Ready' AND service_id=ANY(%s)", (tenant_id, clean_svcs))
            ready_set = {r["service_id"] for r in cur.fetchall()}
            if set(clean_svcs) != ready_set:
                raise HTTPException(status_code=400, detail="所选服务包含本租户未就绪的订购项")

        # 敏感字段策略由角色决定，禁止前端自报提权
        can_sensitive = role_code == "group_expert"
        cur.execute(
            """
            INSERT INTO demo_memberships (user_id, tenant_id, role_code, org_ids, all_orgs, can_view_sensitive, enabled, authz_version)
            VALUES (%s,%s,%s,%s,%s,%s,TRUE,1)
            ON CONFLICT (user_id, tenant_id) DO UPDATE SET
                role_code=EXCLUDED.role_code, org_ids=EXCLUDED.org_ids,
                all_orgs=EXCLUDED.all_orgs, can_view_sensitive=EXCLUDED.can_view_sensitive,
                authz_version=demo_memberships.authz_version+1
            """,
            (target_user_id, tenant_id, role_code, [] if keep_all_orgs else clean_orgs, keep_all_orgs, can_sensitive),
        )
        cur.execute("DELETE FROM member_service_grant WHERE tenant_id=%s AND user_id=%s", (tenant_id, target_user_id))
        for sid in clean_svcs:
            cur.execute("INSERT INTO member_service_grant (tenant_id, user_id, service_id) VALUES (%s,%s,%s)", (tenant_id, target_user_id, sid))

    effective_org_desc = "全部授权场站" if keep_all_orgs else clean_orgs
    ev = append_audit(
        tenant_id=tenant_id, actor_id=actor_user_id, actor_name=actor_name,
        action="MEMBER_AUTHZ_ADDED" if is_create else "MEMBER_AUTHZ_UPDATED",
        target=f"{tenant_id}/{target_user_id}", outcome="SUCCESS",
        detail=f"调整成员「{target_u['display_name']}」角色={role_code}，场站={effective_org_desc}，服务={clean_svcs}（即时生效，免重登）",
        request_id=request_id,
    )
    return {"ok": True, "user_id": target_user_id, "all_orgs": keep_all_orgs, "org_ids": [] if keep_all_orgs else clean_orgs, "service_ids": clean_svcs, "audit_ref": f"#{ev['seq_no']}"}


def disable_tenant_member(tenant_id: str, target_user_id: str, actor_user_id: str, actor_name: str, actor_role: str, request_id: str) -> dict[str, Any]:
    if target_user_id == actor_user_id:
        raise HTTPException(status_code=403, detail="禁止停用本人成员关系")
    with admin_conn() as conn, conn.cursor() as cur:
        _lock_hierarchy(cur, tenant_id)
        _assert_can_manage_members(cur, tenant_id, actor_role)
        cur.execute("SELECT role_code FROM demo_memberships WHERE tenant_id=%s AND user_id=%s", (tenant_id, target_user_id))
        row = cur.fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="未找到该成员关系")
        if row["role_code"] in ("l1_tenant_admin", "l2_tenant_admin"):
            raise HTTPException(status_code=403, detail="禁止通过普通成员接口停用租户管理员")
        cur.execute(
            "UPDATE demo_memberships SET enabled=FALSE, authz_version=authz_version+1 WHERE tenant_id=%s AND user_id=%s",
            (tenant_id, target_user_id),
        )
    ev = append_audit(
        tenant_id=tenant_id, actor_id=actor_user_id, actor_name=actor_name,
        action="MEMBER_DISABLED", target=f"{tenant_id}/{target_user_id}", outcome="SUCCESS",
        detail="已停用成员关系（后续请求即时拦截 403）", request_id=request_id,
    )
    return {"ok": True, "audit_ref": f"#{ev['seq_no']}"}
