# -*- coding: utf-8 -*-
"""模式 A（共享激活）：工单、设备档案、工单统计与待办事项（全部经受限账号 + PostgreSQL FORCE RLS）。"""
import os
import uuid
from typing import Any

from fastapi import HTTPException

from .db import admin_conn, biz_rls_conn
from .models_sql import tenant_schema_name

ALLOWED_WO_TRANSITIONS: dict[str, set[str]] = {
    "待处理": {"执行中"},
    "执行中": {"待验收", "待处理"},
    "待验收": {"已完成", "执行中"},
    "已完成": set(),
}


def _mask_phone(val: str) -> str:
    s = (val or "").strip()
    if len(s) >= 11:
        return s[:3] + "****" + s[-4:]
    if len(s) >= 8:
        return s[:2] + "****" + s[-2:]
    return "****"


def _apply_column_masking(row: dict[str, Any], can_view_sensitive: bool) -> dict[str, Any]:
    out = dict(row)
    out["quote_amount"] = float(out["quote_amount"]) if can_view_sensitive else "******"
    out["contact_phone"] = out["contact_phone"] if can_view_sensitive else _mask_phone(str(out["contact_phone"]))
    out["created_at"] = out["created_at"].isoformat() if hasattr(out["created_at"], "isoformat") else str(out["created_at"])
    out["masked"] = not can_view_sensitive
    return out


def list_work_orders(
    *,
    tenant_id: str,
    org_ids: list[str],
    all_orgs: bool,
    can_view_sensitive: bool,
) -> dict[str, Any]:
    schema = tenant_schema_name(tenant_id)
    with biz_rls_conn(tenant_id, org_ids=org_ids, all_orgs=all_orgs) as conn, conn.cursor() as cur:
        cur.execute(
            f"""
            SELECT order_id, tenant_id, org_id, org_name, asset_id, title, description, device_code,
                   status, assignee, contact_phone, quote_amount, version, created_at
            FROM "{schema}".work_orders
            ORDER BY created_at DESC, order_id ASC
            """
        )
        rows = [_apply_column_masking(r, can_view_sensitive) for r in cur.fetchall()]
    return {
        "service_id": "svc-maint",
        "delivery_mode": "A",
        "mode_label": "模式 A（共享激活）",
        "process_pid": os.getpid(),
        "pg_schema": schema,
        "rls_enforced": True,
        "items": rows,
    }


def create_work_order(
    *,
    tenant_id: str,
    org_id: str,
    org_name: str,
    title: str,
    description: str = "",
    device_code: str,
    assignee: str,
    contact_phone: str,
    quote_amount: float,
    allowed_org_ids: list[str],
    all_orgs: bool,
    can_view_sensitive: bool,
    asset_id: str | None = None,
) -> dict[str, Any]:
    clean_desc = (description or "").strip()
    if len(clean_desc) > 500:
        raise HTTPException(status_code=400, detail="检修说明长度不能超过 500 字")
    schema = tenant_schema_name(tenant_id)
    order_id = f"WO-{tenant_id[:2].upper()}-{uuid.uuid4().hex[:4].upper()}"
    with biz_rls_conn(tenant_id, org_ids=allowed_org_ids, all_orgs=all_orgs) as conn, conn.cursor() as cur:
        if asset_id:
            cur.execute(f'SELECT org_id, device_code FROM "{schema}".equipment_assets WHERE asset_id=%s', (asset_id,))
            arow = cur.fetchone()
            if not arow or arow["org_id"] != org_id:
                raise HTTPException(status_code=403, detail="关联设备不属于目标场站或超出授权范围")
            device_code = arow["device_code"]
        cur.execute(
            f"""
            INSERT INTO "{schema}".work_orders
            (order_id, tenant_id, org_id, org_name, asset_id, title, description, device_code, status, assignee, contact_phone, quote_amount)
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s,'待处理',%s,%s,%s)
            RETURNING order_id, tenant_id, org_id, org_name, asset_id, title, description, device_code, status, assignee, contact_phone, quote_amount, version, created_at
            """,
            (order_id, tenant_id, org_id, org_name, asset_id, title, clean_desc, device_code, assignee, contact_phone, quote_amount),
        )
        row = _apply_column_masking(cur.fetchone(), can_view_sensitive)
    return {"item": row, "process_pid": os.getpid(), "pg_schema": schema}


def update_work_order_status(
    *,
    tenant_id: str,
    order_id: str,
    target_status: str,
    expected_version: int | None = None,
    org_ids: list[str],
    all_orgs: bool,
    can_view_sensitive: bool,
) -> dict[str, Any]:
    schema = tenant_schema_name(tenant_id)
    with biz_rls_conn(tenant_id, org_ids=org_ids, all_orgs=all_orgs) as conn, conn.cursor() as cur:
        cur.execute(f'SELECT status, version FROM "{schema}".work_orders WHERE order_id=%s FOR UPDATE', (order_id,))
        row = cur.fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="未找到可操作的工单或超出当前场站授权范围")
        cur_status = row["status"]
        cur_ver = int(row["version"])
        if expected_version is not None and int(expected_version) != cur_ver:
            raise HTTPException(status_code=409, detail="工单版本已更新，请刷新后确认最新状态再操作")
        if target_status not in ALLOWED_WO_TRANSITIONS.get(cur_status, set()):
            raise HTTPException(status_code=400, detail=f"工单状态不允许由「{cur_status}」直接流转至「{target_status}」")
        cur.execute(
            f"""
            UPDATE "{schema}".work_orders
            SET status=%s, version=version+1
            WHERE order_id=%s AND version=%s
            RETURNING order_id, tenant_id, org_id, org_name, asset_id, title, description, device_code, status, assignee, contact_phone, quote_amount, version, created_at
            """,
            (target_status, order_id, cur_ver),
        )
        updated_row = cur.fetchone()
        if not updated_row:
            raise HTTPException(status_code=409, detail="工单已被其他请求并发更新，请刷新后重试")
        updated = _apply_column_masking(updated_row, can_view_sensitive)
    return {"item": updated, "from_status": cur_status, "to_status": target_status}


def list_assets(*, tenant_id: str, org_ids: list[str], all_orgs: bool) -> dict[str, Any]:
    schema = tenant_schema_name(tenant_id)
    with biz_rls_conn(tenant_id, org_ids=org_ids, all_orgs=all_orgs) as conn, conn.cursor() as cur:
        cur.execute(
            f"""
            SELECT asset_id, tenant_id, org_id, org_name, device_code, device_name, device_type,
                   commissioned_at, health_status, last_inspection_at, responsible_person, version, created_at
            FROM "{schema}".equipment_assets
            ORDER BY org_id, asset_id
            """
        )
        rows = cur.fetchall()
        for r in rows:
            r["created_at"] = r["created_at"].isoformat() if hasattr(r["created_at"], "isoformat") else str(r["created_at"])
    return {"service_id": "svc-asset", "pg_schema": schema, "process_pid": os.getpid(), "items": rows}


def create_asset(
    *,
    tenant_id: str,
    org_id: str,
    org_name: str,
    device_code: str,
    device_name: str,
    device_type: str,
    commissioned_at: str,
    responsible_person: str,
    allowed_org_ids: list[str],
    all_orgs: bool,
) -> dict[str, Any]:
    schema = tenant_schema_name(tenant_id)
    asset_id = f"AST-{tenant_id[:2].upper()}-{uuid.uuid4().hex[:4].upper()}"
    with biz_rls_conn(tenant_id, org_ids=allowed_org_ids, all_orgs=all_orgs) as conn, conn.cursor() as cur:
        cur.execute(
            f"""
            INSERT INTO "{schema}".equipment_assets
            (asset_id, tenant_id, org_id, org_name, device_code, device_name, device_type,
             commissioned_at, health_status, last_inspection_at, responsible_person)
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s,'正常',%s,%s)
            RETURNING asset_id, tenant_id, org_id, org_name, device_code, device_name, device_type,
                      commissioned_at, health_status, last_inspection_at, responsible_person, version, created_at
            """,
            (asset_id, tenant_id, org_id, org_name, device_code, device_name, device_type, commissioned_at, commissioned_at, responsible_person),
        )
        row = cur.fetchone()
        row["created_at"] = row["created_at"].isoformat() if hasattr(row["created_at"], "isoformat") else str(row["created_at"])
    return {"item": row, "pg_schema": schema}


def get_defects_summary(*, tenant_id: str, org_ids: list[str], all_orgs: bool) -> dict[str, Any]:
    schema = tenant_schema_name(tenant_id)
    with biz_rls_conn(tenant_id, org_ids=org_ids, all_orgs=all_orgs) as conn, conn.cursor() as cur:
        cur.execute(
            f"""
            SELECT status, COUNT(*) AS cnt
            FROM "{schema}".work_orders
            GROUP BY status
            """
        )
        by_status = {r["status"]: int(r["cnt"]) for r in cur.fetchall()}
        cur.execute(
            f"""
            SELECT org_name, COUNT(*) AS total,
                   SUM(CASE WHEN status='已完成' THEN 1 ELSE 0 END) AS done
            FROM "{schema}".work_orders
            GROUP BY org_name ORDER BY org_name
            """
        )
        by_org = [{"org_name": r["org_name"], "total": int(r["total"]), "done": int(r["done"])} for r in cur.fetchall()]
        cur.execute(f'SELECT health_status, COUNT(*) AS cnt FROM "{schema}".equipment_assets GROUP BY health_status')
        asset_health = {r["health_status"]: int(r["cnt"]) for r in cur.fetchall()}
    total = sum(by_status.values())
    done = by_status.get("已完成", 0)
    return {
        "total_orders": total,
        "completed_orders": done,
        "closure_rate_pct": round((done / total) * 100.0, 1) if total > 0 else 0.0,
        "by_status": by_status,
        "by_org": by_org,
        "asset_health": asset_health,
        "pg_schema": schema,
        "rls_enforced": True,
    }


def get_tenant_todos(*, tenant_id: str, org_ids: list[str], all_orgs: bool, is_admin: bool, has_maint: bool) -> dict[str, Any]:
    items = []
    if has_maint:
        schema = tenant_schema_name(tenant_id)
        with biz_rls_conn(tenant_id, org_ids=org_ids, all_orgs=all_orgs) as conn, conn.cursor() as cur:
            cur.execute(
                f"""
                SELECT order_id, title, org_name, status, device_code
                FROM "{schema}".work_orders
                WHERE status IN ('待处理', '执行中', '待验收')
                ORDER BY created_at DESC LIMIT 8
                """
            )
            for r in cur.fetchall():
                items.append({
                    "kind": "工单",
                    "ref_id": r["order_id"],
                    "title": r["title"],
                    "sub": f"{r['org_name']} · {r['device_code']}",
                    "status": r["status"],
                    "target_route": f"/t/{tenant_id}/work-orders",
                })
    if is_admin:
        with admin_conn() as conn, conn.cursor() as cur:
            cur.execute(
                """
                SELECT request_id, action_type, decision_class, status, applicant_name
                FROM tenant_change_request
                WHERE tenant_id=%s AND status IN ('PendingApproval', 'PendingOps')
                ORDER BY created_at DESC LIMIT 6
                """,
                (tenant_id,),
            )
            action_titles = {
                "subscribe": "服务增购申请",
                "unsubscribe": "服务退订申请",
                "quota_change": "配额调整申请",
            }
            for r in cur.fetchall():
                items.append({
                    "kind": "变更审批",
                    "ref_id": r["request_id"],
                    "title": action_titles.get(r["action_type"], "服务变更申请"),
                    "sub": f"申请人：{r['applicant_name']}",
                    "status": r["status"],
                    "target_route": f"/t/{tenant_id}/quotas" if r["action_type"] == "quota_change" else f"/t/{tenant_id}/subscriptions",
                })
    return {"items": items, "count": len(items)}


def run_rls_self_check(tenant_id: str, org_ids: list[str], all_orgs: bool) -> dict[str, Any]:
    """核验真实角色、FORCE RLS 元数据、预期授权行数（work_orders 与 equipment_assets）及无上下文默认返回 0 行。"""
    schema = tenant_schema_name(tenant_id)
    with admin_conn() as ac, ac.cursor() as acur:
        acur.execute(
            """
            SELECT c.relname, c.relrowsecurity, c.relforcerowsecurity
            FROM pg_class c
            JOIN pg_namespace n ON n.oid = c.relnamespace
            WHERE n.nspname = %s AND c.relname IN ('work_orders', 'equipment_assets')
            """,
            (schema,),
        )
        meta = {r["relname"]: r for r in acur.fetchall()}
        acur.execute(f'SELECT COUNT(*) AS cnt FROM "{schema}".work_orders')
        total_rows = int(acur.fetchone()["cnt"])
        if all_orgs:
            expected_wo = total_rows
        else:
            acur.execute(f'SELECT COUNT(*) AS cnt FROM "{schema}".work_orders WHERE org_id = ANY(%s)', (org_ids,))
            expected_wo = int(acur.fetchone()["cnt"])
        acur.execute(f'SELECT COUNT(*) AS cnt FROM "{schema}".equipment_assets')
        total_assets = int(acur.fetchone()["cnt"])
        if all_orgs:
            expected_ast = total_assets
        else:
            acur.execute(f'SELECT COUNT(*) AS cnt FROM "{schema}".equipment_assets WHERE org_id = ANY(%s)', (org_ids,))
            expected_ast = int(acur.fetchone()["cnt"])

    with biz_rls_conn(tenant_id, org_ids=org_ids, all_orgs=all_orgs) as c1, c1.cursor() as cur1:
        cur1.execute("SELECT current_user AS usr, rolsuper, rolbypassrls FROM pg_roles WHERE rolname = current_user")
        role_meta = cur1.fetchone()
        cur1.execute(f'SELECT org_id FROM "{schema}".work_orders')
        wo_rows_org = [r["org_id"] for r in cur1.fetchall()]
        visible_wo = len(wo_rows_org)
        cur1.execute(f'SELECT org_id FROM "{schema}".equipment_assets')
        ast_rows_org = [r["org_id"] for r in cur1.fetchall()]
        visible_ast = len(ast_rows_org)
    with biz_rls_conn("", org_ids=[], all_orgs=False) as c2, c2.cursor() as cur2:
        cur2.execute(f'SELECT COUNT(*) AS cnt FROM "{schema}".work_orders')
        wo_without_ctx = int(cur2.fetchone()["cnt"])
        cur2.execute(f'SELECT COUNT(*) AS cnt FROM "{schema}".equipment_assets')
        ast_without_ctx = int(cur2.fetchone()["cnt"])

    allowed_org_set = set(org_ids)
    wo_org_match = all_orgs or all(oid in allowed_org_set for oid in wo_rows_org)
    ast_org_match = all_orgs or all(oid in allowed_org_set for oid in ast_rows_org)

    wo_meta = meta.get("work_orders")
    ast_meta = meta.get("equipment_assets")
    wo_rls = bool(wo_meta and wo_meta["relrowsecurity"])
    wo_force = bool(wo_meta and wo_meta["relforcerowsecurity"])
    ast_rls = bool(ast_meta and ast_meta["relrowsecurity"])
    ast_force = bool(ast_meta and ast_meta["relforcerowsecurity"])
    rls_ok = wo_rls and ast_rls
    force_ok = wo_force and ast_force
    role_ok = bool(role_meta and (not role_meta["rolsuper"]) and (not role_meta["rolbypassrls"]))
    has_positive_sample = (expected_wo > 0) and (expected_ast > 0)
    passed = (
        rls_ok
        and force_ok
        and role_ok
        and has_positive_sample
        and wo_org_match
        and ast_org_match
        and visible_wo == expected_wo
        and wo_without_ctx == 0
        and visible_ast == expected_ast
        and ast_without_ctx == 0
    )
    if not has_positive_sample:
        conclusion = "证据不足：当前授权范围内工单或设备为 0 行，无法完成正向隔离证明"
    elif passed:
        conclusion = "PostgreSQL FORCE RLS 双表实测通过：有授权上下文时行数与场站归属均一致，空上下文均返回 0 行"
    else:
        conclusion = "RLS 元数据、场站归属或预期行数校验未通过"
    role_name = role_meta["usr"] if role_meta else "unknown"
    role_super = bool(role_meta["rolsuper"]) if role_meta else None
    role_bypass = bool(role_meta["rolbypassrls"]) if role_meta else None
    return {
        "schema": schema,
        "db_role": f"{role_name} (rolsuper={role_super}, rolbypassrls={role_bypass})",
        "role_info": {
            "name": role_name,
            "is_superuser": role_super,
            "bypass_rls": role_bypass,
        },
        "sql_executed": f'SELECT org_id FROM "{schema}".work_orders / equipment_assets  -- 不带 WHERE',
        "empty_context_mode": "explicit_empty_string",
        "sample_status": "sufficient" if has_positive_sample else "insufficient",
        "relrowsecurity": rls_ok,
        "relforcerowsecurity": force_ok,
        "total_rows_admin": total_rows if all_orgs else None,
        "expected_with_context": expected_wo,
        "visible_with_valid_context": visible_wo,
        "visible_without_context": wo_without_ctx,
        "assets_total_admin": total_assets if all_orgs else None,
        "assets_expected_with_context": expected_ast,
        "assets_visible_with_context": visible_ast,
        "assets_visible_without_context": ast_without_ctx,
        "tables": [
            {
                "table": "work_orders",
                "label": "检修工单",
                "rls_enabled": wo_rls,
                "force_rls": wo_force,
                "expected": expected_wo,
                "visible_with_context": visible_wo,
                "visible_without_context": wo_without_ctx,
                "org_scope_match": wo_org_match,
            },
            {
                "table": "equipment_assets",
                "label": "设备档案",
                "rls_enabled": ast_rls,
                "force_rls": ast_force,
                "expected": expected_ast,
                "visible_with_context": visible_ast,
                "visible_without_context": ast_without_ctx,
                "org_scope_match": ast_org_match,
            },
        ],
        "passed": passed,
        "conclusion": conclusion,
    }
