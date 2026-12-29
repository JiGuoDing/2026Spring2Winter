# -*- coding: utf-8 -*-
"""睿思数智底座 v2 多租户企业控制台主应用：统一承接 /admin/...、/t/{tenant_id}/... 与全量业务治理 API。"""
import hashlib
import json
import os
import secrets
import threading
import uuid
from contextlib import asynccontextmanager
from decimal import Decimal, localcontext
from typing import Any

from fastapi import Body, FastAPI, HTTPException, Request, Response
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, ValidationError

from . import config
from .audit import append_audit, list_audit_events, probe_append_only_permission, verify_audit_chain
from .db import admin_conn, check_pg_health
from .governance import (
    complete_ops_ticket,
    decide_change_request,
    disable_tenant_member,
    list_tenant_members,
    preview_quota_change,
    preview_subscription_change,
    submit_change_request,
    upsert_tenant_member,
)
from .metering import get_showback_report, record_usage
from .mode_a import (
    create_asset,
    create_work_order,
    get_defects_summary,
    get_tenant_todos,
    list_assets,
    list_work_orders,
    run_rls_self_check,
    update_work_order_status,
)
from .mode_b_manager import mode_b_manager
from .mode_c import simulate_cross_platform_proxy, simulate_finance_proxy, simulate_oa_redirect
from .models_sql import build_tenant_resource_bindings, init_databases_and_seed, reset_demo_business_data
from .onboarding import (
    OnboardingPreviewError,
    calc_reserved_cpu,
    cancel_all_onboarding_tasks,
    create_tenant_and_provision,
    evaluate_bdrs,
    get_onboarding_progress,
    load_catalog_map,
    preview_tenant_onboarding,
    retry_subscription,
)
from .security import (
    clear_rate_limits,
    decode_jwt,
    get_rate_limit_snapshot,
    get_xray_history,
    is_presenter_authorized,
    issue_jwt,
    normalize_and_validate_path,
    record_xray,
    require_admin_ctx,
    require_portal_ctx,
    require_presenter_access,
    resolve_effective_authz,
    set_presenter_cookie,
    set_session_cookies,
    verify_csrf,
)


@asynccontextmanager
async def lifespan(_: FastAPI):
    init_databases_and_seed()
    # 迁移标记：首次在 v2 库启动时写入独立平台事件（保留全部 v1 历史审计链）
    platform_events = list_audit_events(tenant_id="platform", scope="platform", limit=20)
    if not any(e["action"] == "DEMO_V2_BOOT" for e in platform_events):
        append_audit(
            tenant_id="platform",
            actor_id="system",
            actor_name="平台控制面",
            action="DEMO_V2_BOOT",
            target=config.PLATFORM_DB,
            outcome="READY",
            detail="v2 真实省份基线（江苏/山东/四川）已就绪，旁路库 tenant_platform_v2 与历史审计链共存",
            request_id="v2-boot",
        )
    try:
        yield
    finally:
        await mode_b_manager.stop(force_platform=True)


app = FastAPI(title="睿思数智底座 · 多租户平台企业控制台 v2", docs_url=None, redoc_url=None, lifespan=lifespan)


@app.middleware("http")
async def gateway_envelope(request: Request, call_next):
    request.state.request_id = uuid.uuid4().hex[:10]
    try:
        normalize_and_validate_path(request.url.path)
    except HTTPException as exc:
        return JSONResponse(status_code=exc.status_code, content={"detail": exc.detail})
    response = await call_next(request)
    response.headers["X-Request-Id"] = request.state.request_id
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "SAMEORIGIN"
    return response


# ==================== 请求模型 ====================
class DemoUnlockReq(BaseModel):
    key: str


class LoginAsReq(BaseModel):
    user_id: str


class SwitchTenantReq(BaseModel):
    target_tenant_id: str


# 正式建档幂等缓存（防止网络超时重试导致重复创建租户；重置基线时清空）
_create_idem_lock = threading.Lock()
_create_idem_cache: dict[str, tuple[str, dict[str, Any]]] = {}


def _clear_create_idem_cache() -> None:
    with _create_idem_lock:
        _create_idem_cache.clear()


class CreateTenantReq(BaseModel):
    tenant_name: str = Field(..., min_length=2, max_length=40)
    parent_id: str
    industry_code: str = Field(..., pattern=r"^[A-Za-z0-9]{2,4}$")
    cpu_limit: float = Field(..., gt=0, le=100)
    api_qps_limit: int = Field(default=20, ge=5, le=200)
    b_score: int = Field(default=2, ge=1, le=5)
    d_score: int = Field(default=2, ge=1, le=5)
    r_score: int = Field(default=3, ge=1, le=5)
    s_score: int = Field(default=2, ge=1, le=5)
    trust_class: str = Field(default="A", pattern="^(A|B)$")
    veto_flags: list[str] = Field(default_factory=list)
    service_ids: list[str] = Field(default_factory=list)
    simulate_stage2_failure_service: str | None = None
    template_id: str | None = None
    self_managed_enabled: bool = False
    idempotency_key: str | None = Field(default=None, max_length=64)


class StatusToggleReq(BaseModel):
    status: str = Field(..., pattern="^(Active|Frozen)$")


class SubChangeReq(BaseModel):
    action: str = Field(..., pattern="^(subscribe|unsubscribe)$")
    service_id: str


class QuotaChangeReq(BaseModel):
    target_cpu_limit: Decimal = Field(..., gt=Decimal("0"), le=Decimal("200"))
    target_window_limit: int = Field(..., ge=5, le=300)
    target_tier: str | None = None
    network_change_required: bool = False
    dedicated_db_requested: bool = False


async def _parse_quota_change_req(request: Request) -> QuotaChangeReq:
    """使用 Decimal 解析原始 JSON，避免 float 截断导致超过两位小数的输入绕过校验。"""
    raw = await request.body()
    try:
        data = json.loads(raw.decode("utf-8"), parse_float=Decimal)
    except Exception:
        raise HTTPException(status_code=400, detail="配额变更请求体 JSON 格式无效")
    if not isinstance(data, dict):
        raise HTTPException(status_code=400, detail="配额变更请求体须为 JSON 对象")
    try:
        req = QuotaChangeReq.model_validate(data)
    except ValidationError as exc:
        raise HTTPException(status_code=422, detail=str(exc.errors()[0].get("msg", "参数校验失败")))
    if not req.target_cpu_limit.is_finite():
        raise HTTPException(status_code=400, detail="CPU 配额须为有限数值")
    exp = req.target_cpu_limit.as_tuple().exponent
    if not isinstance(exp, int) or abs(exp) > 1000:
        raise HTTPException(status_code=400, detail="CPU 配额最多支持两位小数")
    with localcontext() as ctx:
        ctx.prec = max(32, len(req.target_cpu_limit.as_tuple().digits) + abs(exp) + 8)
        scaled = req.target_cpu_limit * Decimal("100")
        if scaled != scaled.to_integral_value():
            raise HTTPException(status_code=400, detail="CPU 配额最多支持两位小数")
    return req


class ApprovalDecisionReq(BaseModel):
    approved: bool
    note: str = Field(default="", max_length=200)


class MemberUpsertReq(BaseModel):
    user_id: str | None = None
    role_code: str
    org_ids: list[str] = Field(default_factory=list)
    service_ids: list[str] = Field(default_factory=list)


class CreateWorkOrderReq(BaseModel):
    org_id: str
    asset_id: str | None = None
    title: str = Field(..., min_length=2, max_length=80)
    description: str = Field(default="")
    device_code: str = Field(default="", max_length=40)
    assignee: str = Field(default="值班人员", max_length=20)
    contact_phone: str = Field(default="13800009999", max_length=20)
    quote_amount: float = Field(default=15000.0, ge=0)


class UpdateWorkOrderStatusReq(BaseModel):
    status: str
    expected_version: int | None = None


class CreateAssetReq(BaseModel):
    org_id: str
    device_code: str = Field(..., min_length=2, max_length=40)
    device_name: str = Field(..., min_length=2, max_length=60)
    device_type: str = Field(default="风机", max_length=30)
    commissioned_at: str = Field(default="2026-01-01", max_length=20)
    responsible_person: str = Field(default="值班专工", max_length=20)


class RecalcReq(BaseModel):
    points: int = Field(default=18000, ge=100, le=50000)


class ModeBStartReq(BaseModel):
    simulate_fail: bool = False


class ModeBStopReq(BaseModel):
    expected_tenant_id: str | None = None
    expected_pid: int | None = None


# ==================== 公共与认证 ====================
@app.get("/api/health")
def health():
    pg = check_pg_health()
    return {
        "ok": True,
        "version": "v2",
        "main_pid": os.getpid(),
        "gpu_disabled": os.environ.get("CUDA_VISIBLE_DEVICES") == "",
        "pg": {
            "ok": pg["ok"],
            "pg_version": pg["pg_version"],
            "biz_role_super": pg["biz_role_super"],
            "biz_role_bypassrls": pg["biz_role_bypassrls"],
        },
        "mode_b_running": mode_b_manager.status()["running"],
    }


@app.post("/api/demo/unlock")
def demo_unlock(req: DemoUnlockReq, request: Request, response: Response):
    if not config.DEMO_REQUIRE_PRESENTER_KEY:
        return {"ok": True}
    if not secrets.compare_digest(req.key.strip().encode("utf-8"), config.DEMO_PRESENTER_KEY.encode("utf-8")):
        raise HTTPException(status_code=403, detail="演示口令不正确")
    set_presenter_cookie(response, request)
    return {"ok": True}


@app.get("/api/demo/users")
def list_demo_users(request: Request):
    require_presenter_access(request)
    with admin_conn() as conn, conn.cursor() as cur:
        cur.execute(
            """
            SELECT user_id, display_name, title, department, audience, role_code, default_tenant, can_view_sensitive
            FROM demo_users WHERE is_demo_preset = TRUE
            ORDER BY CASE audience WHEN 'admin' THEN 0 ELSE 1 END,
                     CASE role_code WHEN 'platform_super_admin' THEN 0 WHEN 'security_auditor' THEN 1
                          WHEN 'l1_tenant_admin' THEN 2 WHEN 'l2_tenant_admin' THEN 3
                          WHEN 'group_expert' THEN 4 ELSE 5 END
            """
        )
        users = cur.fetchall()
        cur.execute("SELECT user_id, tenant_id, role_code, org_ids, all_orgs FROM demo_memberships WHERE enabled=TRUE")
        mems = cur.fetchall()
    by_u: dict[str, list[dict]] = {}
    for m in mems:
        by_u.setdefault(m["user_id"], []).append(m)
    for u in users:
        u["memberships"] = by_u.get(u["user_id"], [])
    return {"users": users}


@app.get("/api/auth/me")
def auth_me(request: Request):
    res: dict[str, Any] = {
        "presenter_authorized": is_presenter_authorized(request),
        "admin": None,
        "portal": None,
        "csrf_token": request.cookies.get(config.COOKIE_CSRF),
    }
    adm_tok = request.cookies.get(config.COOKIE_ADMIN)
    if adm_tok:
        try:
            res["admin"] = decode_jwt(adm_tok, "admin")
        except HTTPException:
            pass
    prt_tok = request.cookies.get(config.COOKIE_PORTAL)
    if prt_tok:
        try:
            claims = decode_jwt(prt_tok, "portal")
            # 使用最新数据库授权覆盖 JWT 快照，避免授权变更后 /me 显示旧范围
            with admin_conn() as conn, conn.cursor() as cur:
                eff = resolve_effective_authz(cur, claims["sub"], claims.get("active_tenant") or "")
            if eff:
                claims.update({
                    "role": eff["role_code"],
                    "org_ids": eff["org_ids"],
                    "all_orgs": eff["all_orgs"],
                    "can_view_sensitive": eff["can_view_sensitive"],
                    "effective_services": eff["effective_services"],
                })
                res["portal"] = claims
        except HTTPException:
            pass
    return res


@app.post("/api/auth/login-as")
def login_as(req: LoginAsReq, request: Request, response: Response):
    require_presenter_access(request)
    with admin_conn() as conn, conn.cursor() as cur:
        cur.execute("SELECT * FROM demo_users WHERE user_id = %s AND is_demo_preset = TRUE", (req.user_id,))
        user = cur.fetchone()
        if not user:
            raise HTTPException(status_code=403, detail="仅允许切换为预设演示身份（普通目录人员不可模拟登录）")
        org_ids: list[str] = []
        all_orgs = False
        active_tid = user["default_tenant"]
        role_code = user["role_code"]
        can_sens = bool(user["can_view_sensitive"])
        if user["audience"] == "portal":
            eff = resolve_effective_authz(cur, user["user_id"], active_tid or "")
            if not eff:
                raise HTTPException(status_code=403, detail="该预设身份暂无默认租户访问授权")
            role_code = eff["role_code"]
            org_ids = eff["org_ids"]
            all_orgs = eff["all_orgs"]
            can_sens = eff["can_view_sensitive"]

    csrf = secrets.token_urlsafe(24)
    token = issue_jwt(
        user_id=user["user_id"], display_name=user["display_name"],
        audience=user["audience"], role_code=role_code,
        can_view_sensitive=can_sens, active_tenant=active_tid,
        org_ids=org_ids, all_orgs=all_orgs, csrf_token=csrf,
    )
    set_session_cookies(response, request, audience=user["audience"], token=token, csrf_token=csrf, clear_other_audience=True)
    ev = append_audit(
        tenant_id=active_tid or "platform", actor_id=user["user_id"], actor_name=user["display_name"],
        action="ROLE_SWITCH_LOGIN", target=f"{user['audience']}:{active_tid or 'platform'}", outcome="SUCCESS",
        detail=f"服务端签发 {user['audience']} 受众短周期 JWT（角色: {role_code}）",
        request_id=request.state.request_id,
    )
    target_path = "/admin/" if user["audience"] == "admin" else f"/t/{active_tid}/"
    record_xray({
        "request_id": request.state.request_id, "path": "/api/auth/login-as", "method": "POST", "status": 200,
        "tenant_id": active_tid or "platform", "actor": user["display_name"], "role": role_code,
        "delivery_mode": "-", "service_pid": os.getpid(),
        "gateway_check": f"签发 aud={user['audience']} JWT 并清除另一受众会话",
        "db_layer": "预设身份白名单校验通过", "audit_ref": f"#{ev['seq_no']} ({ev['event_hash'][:10]}…)",
        "notes": [f"目标入口 {target_path}"],
    })
    return {
        "user_id": user["user_id"], "display_name": user["display_name"], "title": user["title"],
        "audience": user["audience"], "role_code": role_code, "active_tenant": active_tid,
        "target_path": target_path, "csrf_token": csrf,
    }


@app.post("/api/auth/switch-tenant")
def switch_tenant(req: SwitchTenantReq, request: Request, response: Response):
    tok = request.cookies.get(config.COOKIE_PORTAL)
    if not tok:
        raise HTTPException(status_code=401, detail="请先登录业务门户身份")
    claims = decode_jwt(tok, "portal")
    verify_csrf(request, bound_csrf=claims.get("csrf"), require_bound=True)
    with admin_conn() as conn, conn.cursor() as cur:
        cur.execute("SELECT tenant_name, status FROM platform_tenant WHERE tenant_id=%s", (req.target_tenant_id,))
        trow = cur.fetchone()
        if not trow:
            raise HTTPException(status_code=404, detail="目标租户不存在")
        eff = resolve_effective_authz(cur, claims["sub"], req.target_tenant_id)
        if not eff:
            append_audit(
                tenant_id=claims.get("active_tenant") or "platform", actor_id=claims["sub"], actor_name=claims["name"],
                action="TENANT_SWITCH_DENIED", target=req.target_tenant_id, outcome="DENIED",
                detail=f"尝试切换至未授权或已停用租户 {req.target_tenant_id}，服务端拒绝换签",
                request_id=request.state.request_id,
            )
            raise HTTPException(status_code=403, detail=f"您暂无权访问租户 {req.target_tenant_id}")
        if trow["status"] != "Active":
            append_audit(
                tenant_id=claims.get("active_tenant") or "platform", actor_id=claims["sub"], actor_name=eff["display_name"],
                action="TENANT_SWITCH_DENIED", target=req.target_tenant_id, outcome="DENIED",
                detail=f"目标租户状态为 {trow['status']}，拒绝换签",
                request_id=request.state.request_id,
            )
            raise HTTPException(status_code=403, detail=f"目标租户「{trow['tenant_name']}」当前状态为 {trow['status']}，暂不可进入")

    csrf = secrets.token_urlsafe(24)
    new_tok = issue_jwt(
        user_id=claims["sub"], display_name=eff["display_name"], audience="portal",
        role_code=eff["role_code"], can_view_sensitive=eff["can_view_sensitive"],
        active_tenant=req.target_tenant_id, org_ids=eff["org_ids"], all_orgs=eff["all_orgs"], csrf_token=csrf,
    )
    set_session_cookies(response, request, audience="portal", token=new_tok, csrf_token=csrf, clear_other_audience=True)
    ev = append_audit(
        tenant_id=req.target_tenant_id, actor_id=claims["sub"], actor_name=eff["display_name"],
        action="TENANT_TOKEN_REISSUED", target=f"/t/{req.target_tenant_id}/", outcome="SUCCESS",
        detail=f"受控切换核权后由 {claims.get('active_tenant')} 换签至 {req.target_tenant_id}（{trow['tenant_name']}）",
        request_id=request.state.request_id,
    )
    record_xray({
        "request_id": request.state.request_id, "path": "/api/auth/switch-tenant", "method": "POST", "status": 200,
        "tenant_id": req.target_tenant_id, "actor": eff["display_name"], "role": eff["role_code"],
        "delivery_mode": "-", "service_pid": os.getpid(),
        "gateway_check": f"先换签再跳转：{claims.get('active_tenant')} → {req.target_tenant_id}",
        "db_layer": "动态成员授权核验通过", "audit_ref": f"#{ev['seq_no']} ({ev['event_hash'][:10]}…)",
        "notes": [f"新路径 /t/{req.target_tenant_id}/"],
    })
    return {"active_tenant": req.target_tenant_id, "tenant_name": trow["tenant_name"], "target_path": f"/t/{req.target_tenant_id}/", "csrf_token": csrf}


@app.get("/api/xray")
def xray_feed(request: Request, audience: str | None = None):
    require_presenter_access(request)
    # 防止单窗口双 Cookie（同时存有 rs_admin_session 与 rs_portal_session）时在租户视角误走管理端全量透视
    ref = request.headers.get("referer") or ""
    prefer_portal = (audience == "portal") or (audience is None and "/t/" in ref)
    adm_tok = request.cookies.get(config.COOKIE_ADMIN)
    if not prefer_portal and adm_tok:
        try:
            decode_jwt(adm_tok, "admin")
            return {"items": get_xray_history(14), "main_pid": os.getpid(), "mode_b": mode_b_manager.status()}
        except HTTPException:
            pass
    prt_tok = request.cookies.get(config.COOKIE_PORTAL)
    if prt_tok:
        claims = decode_jwt(prt_tok, "portal")
        tid = claims.get("active_tenant") or ""
        with admin_conn() as conn, conn.cursor() as cur:
            eff = resolve_effective_authz(cur, claims["sub"], tid)
        if not eff:
            raise HTTPException(status_code=403, detail="当前租户授权已失效，无法查看透视轨迹")
        allowed_set = set(eff["effective_services"])
        items = []
        for it in get_xray_history(60):
            if it.get("tenant_id") != tid:
                continue
            sid = it.get("service_id")
            actor_id = it.get("actor_id")
            # P0-2 / P1-03 防旁路：服务轨迹须当前仍具备全部所需服务授权，且不得超出当前场站范围
            path_s = it.get("path") or ""
            is_service_trace = bool(sid) or ("/api/mode-" in path_s)
            if is_service_trace and (not sid or sid not in allowed_set):
                continue
            req_svcs = it.get("required_services")
            if req_svcs and not all(rs in allowed_set for rs in req_svcs):
                continue
            if ("scope_all_orgs" in it or "scope_org_ids" in it) and not eff["all_orgs"]:
                if it.get("scope_all_orgs"):
                    continue
                if not set(it.get("scope_org_ids") or []).issubset(set(eff["org_ids"])):
                    continue
            items.append(it)
            if len(items) >= 14:
                break
        return {"items": items, "main_pid": os.getpid(), "mode_b": mode_b_manager.status(tid, include_result=("svc-recalc" in allowed_set))}
    if prefer_portal:
        raise HTTPException(status_code=401, detail="当前租户会话未登录，无法查看透视轨迹")
    if adm_tok:
        decode_jwt(adm_tok, "admin")
        return {"items": get_xray_history(14), "main_pid": os.getpid(), "mode_b": mode_b_manager.status()}
    raise HTTPException(status_code=401, detail="请先登录身份后再查看架构透视轨迹")


@app.post("/api/demo/reset")
async def reset_demo(request: Request):
    require_presenter_access(request)
    ctx = require_admin_ctx(request, require_write=True)
    await cancel_all_onboarding_tasks()
    await mode_b_manager.stop(force_platform=True)
    clear_rate_limits()
    _clear_create_idem_cache()
    reset_demo_business_data()
    ev = append_audit(
        tenant_id="platform", actor_id=ctx.user_id, actor_name=ctx.display_name,
        action="DEMO_DATA_RESET", target=config.PLATFORM_DB, outcome="SUCCESS",
        detail="已恢复 v2 真实省份基线数据（独立审计库历史完整保留，动态编码永久登记）",
        request_id=request.state.request_id,
    )
    return {"ok": True, "audit_ref": f"#{ev['seq_no']}"}


# ==================== 平台管理门户 API (/admin/api/...) ====================
@app.get("/admin/api/overview")
def admin_overview(request: Request):
    ctx = require_admin_ctx(request, require_write=False)
    with admin_conn() as conn, conn.cursor() as cur:
        cur.execute(
            """
            SELECT t.*,
                   q.template_id, q.cpu_limit, q.cpu_request, q.cpu_usage_sample, q.api_qps_limit, q.instance_limit, q.version AS quota_version
            FROM platform_tenant t
            LEFT JOIN LATERAL (
                SELECT template_id, cpu_limit, cpu_request, cpu_usage_sample, api_qps_limit, instance_limit, version
                FROM tenant_quota WHERE tenant_id = t.tenant_id AND is_active = TRUE ORDER BY quota_id DESC LIMIT 1
            ) q ON TRUE
            ORDER BY t.level ASC, t.parent_id NULLS FIRST, t.tenant_id ASC
            """
        )
        tenants = cur.fetchall()
        cur.execute("SELECT * FROM tenant_subscription ORDER BY tenant_id, service_id")
        subs = cur.fetchall()
        cmap = load_catalog_map(cur)
        catalog = list(cmap.values())
        cur.execute("SELECT * FROM resource_pool ORDER BY pool_id")
        pools = cur.fetchall()
        cur.execute("SELECT * FROM quota_template ORDER BY tier_ref, industry_code")
        templates = cur.fetchall()
        cur.execute(
            """
            SELECT r.*, t.tenant_name
            FROM tenant_change_request r
            JOIN platform_tenant t ON t.tenant_id = r.tenant_id
            ORDER BY r.created_at DESC LIMIT 40
            """
        )
        change_reqs = cur.fetchall()
        cur.execute("SELECT * FROM tenant_lifecycle_event ORDER BY event_id DESC LIMIT 50")
        events = cur.fetchall()
        cur.execute("SELECT tenant_id, COUNT(*) AS cnt FROM demo_memberships WHERE enabled=TRUE GROUP BY tenant_id")
        mem_counts = {r["tenant_id"]: int(r["cnt"]) for r in cur.fetchall()}

    sub_map: dict[str, list[dict]] = {}
    for s in subs:
        s["updated_at"] = s["updated_at"].isoformat()
        sub_map.setdefault(s["tenant_id"], []).append(s)

    pool_used: dict[str, float] = {}
    for t in tenants:
        t["created_at"] = t["created_at"].isoformat()
        t["updated_at"] = t["updated_at"].isoformat()
        t["cpu_limit"] = float(t["cpu_limit"] or 0)
        t["cpu_request"] = float(t["cpu_request"] or 0)
        t["cpu_usage_sample"] = float(t["cpu_usage_sample"] or 0)
        t_subs = sub_map.get(t["tenant_id"], [])
        t["subscriptions"] = t_subs
        active_sids = [s["service_id"] for s in t_subs if s["status"] not in ("Unsubscribed",)]
        t["reserved_cpu"] = calc_reserved_cpu(cmap, active_sids)
        t["member_count"] = mem_counts.get(t["tenant_id"], 0)
        t["window_used"] = get_rate_limit_snapshot(t["tenant_id"])
        if t["pool_id"] and t["status"] != "Archived":
            pool_used[t["pool_id"]] = round(pool_used.get(t["pool_id"], 0.0) + t["cpu_limit"], 2)

    for p in pools:
        p["safe_cpu_limit"] = float(p["safe_cpu_limit"])
        p["allocated_cpu"] = pool_used.get(p["pool_id"], 0.0)
        p["remaining_cpu"] = round(max(0.0, p["safe_cpu_limit"] - p["allocated_cpu"]), 2)
    for tpl in templates:
        tpl["cpu_limit"] = float(tpl["cpu_limit"])
    for r in change_reqs:
        r["created_at"] = r["created_at"].isoformat()
        r["updated_at"] = r["updated_at"].isoformat()
        if r["completed_at"]:
            r["completed_at"] = r["completed_at"].isoformat()
    for e in events:
        e["created_at"] = e["created_at"].isoformat()

    return {
        "actor": ctx.display_name, "role": ctx.role_code,
        "tenants": tenants, "catalog": catalog, "pools": pools, "templates": templates,
        "change_requests": change_reqs, "lifecycle_events": events,
        "mode_b": mode_b_manager.status(),
    }


@app.get("/admin/api/catalog")
def admin_catalog(request: Request):
    require_admin_ctx(request, require_write=False)
    with admin_conn() as conn, conn.cursor() as cur:
        return {"items": list(load_catalog_map(cur).values())}


@app.get("/admin/api/quota-templates")
def admin_quota_templates(request: Request):
    require_admin_ctx(request, require_write=False)
    with admin_conn() as conn, conn.cursor() as cur:
        cur.execute("SELECT * FROM quota_template ORDER BY tier_ref, industry_code")
        rows = cur.fetchall()
        for r in rows:
            r["cpu_limit"] = float(r["cpu_limit"])
        return {"items": rows}


@app.post("/admin/api/bdrs/preview")
def admin_bdrs_preview(req: dict, request: Request):
    require_admin_ctx(request, require_write=False)
    return evaluate_bdrs(
        int(req.get("b_score", 2)), int(req.get("d_score", 2)),
        int(req.get("r_score", 3)), int(req.get("s_score", 2)),
        list(req.get("veto_flags") or []), str(req.get("trust_class", "A")),
    )


@app.post("/admin/api/tenants/preview")
def admin_preview_tenant(req: CreateTenantReq, request: Request):
    require_admin_ctx(request, require_write=False)
    try:
        return preview_tenant_onboarding(
            parent_id=req.parent_id, industry_code=req.industry_code,
            cpu_limit=req.cpu_limit, api_qps_limit=req.api_qps_limit,
            b_score=req.b_score, d_score=req.d_score, r_score=req.r_score, s_score=req.s_score,
            trust_class=req.trust_class, veto_flags=req.veto_flags, service_ids=req.service_ids,
        )
    except OnboardingPreviewError as exc:
        return JSONResponse(status_code=exc.status_code, content={"detail": exc.detail, "diagnostics": exc.diagnostics})


@app.post("/admin/api/tenants")
async def admin_create_tenant(req: CreateTenantReq, request: Request):
    ctx = require_admin_ctx(request, require_write=True)
    idem_key = req.idempotency_key.strip() if req.idempotency_key and req.idempotency_key.strip() else None
    req_fp = hashlib.sha256(
        json.dumps(req.model_dump(exclude={"idempotency_key"}), sort_keys=True, ensure_ascii=False).encode("utf-8")
    ).hexdigest()
    if idem_key:
        with _create_idem_lock:
            cached = _create_idem_cache.get(idem_key)
            if cached:
                old_fp, old_res = cached
                if old_fp != req_fp:
                    raise HTTPException(status_code=409, detail="幂等键已绑定其他建档参数，请重新发起预检")
                return {**old_res, "idempotent_replay": True}
    res = create_tenant_and_provision(
        tenant_name=req.tenant_name, parent_id=req.parent_id, industry_code=req.industry_code,
        cpu_limit=req.cpu_limit, api_qps_limit=req.api_qps_limit,
        b_score=req.b_score, d_score=req.d_score, r_score=req.r_score, s_score=req.s_score,
        trust_class=req.trust_class, veto_flags=req.veto_flags, service_ids=req.service_ids,
        simulate_stage2_failure_service=req.simulate_stage2_failure_service,
        template_id=req.template_id, self_managed_enabled=req.self_managed_enabled,
        actor_id=ctx.user_id, actor_name=ctx.display_name, request_id=ctx.request_id,
    )
    if idem_key:
        with _create_idem_lock:
            _create_idem_cache[idem_key] = (req_fp, res)
    record_xray({
        "request_id": ctx.request_id, "path": request.url.path, "method": "POST", "status": 200,
        "tenant_id": res["tenant_id"], "actor": ctx.display_name, "role": ctx.role_code,
        "delivery_mode": "-", "service_pid": os.getpid(),
        "gateway_check": "管理端 aud=admin 校验通过",
        "db_layer": f"单事务建档 + 异步创建 Schema t_{res['tenant_id']}（双表 FORCE RLS）",
        "audit_ref": res["audit_ref"], "notes": [f"定档 {res['score']['resulting_tier']}，预占 {res['reserved_cpu']} 核"],
    })
    return res


@app.get("/admin/api/tenants/{tenant_id}/progress")
def admin_tenant_progress(tenant_id: str, request: Request):
    require_admin_ctx(request, require_write=False)
    return get_onboarding_progress(tenant_id)


@app.get("/admin/api/tenants/{tenant_id}/resource-bindings")
def admin_tenant_resource_bindings(tenant_id: str, request: Request):
    require_admin_ctx(request, require_write=False)
    with admin_conn() as conn, conn.cursor() as cur:
        return build_tenant_resource_bindings(cur, tenant_id)


@app.post("/admin/api/tenants/{tenant_id}/status")
async def admin_toggle_status(tenant_id: str, req: StatusToggleReq, request: Request):
    ctx = require_admin_ctx(request, require_write=True)
    with admin_conn() as conn, conn.cursor() as cur:
        cur.execute("SELECT status, tenant_name FROM platform_tenant WHERE tenant_id=%s FOR UPDATE", (tenant_id,))
        t = cur.fetchone()
        if not t:
            raise HTTPException(status_code=404, detail="租户不存在")
        if t["status"] not in ("Active", "Frozen"):
            raise HTTPException(status_code=400, detail=f"租户当前状态为 {t['status']}，仅运行中或已冻结租户可执行冻结/解冻操作")
        if req.status == t["status"]:
            return {"ok": True, "tenant_id": tenant_id, "status": req.status, "idempotent": True}
        if req.status == "Frozen":
            cur.execute(
                "SELECT COUNT(*) AS cnt FROM tenant_subscription WHERE tenant_id=%s AND status IN ('Pending','Provisioning')",
                (tenant_id,),
            )
            if cur.fetchone()["cnt"] > 0:
                raise HTTPException(status_code=400, detail="租户仍有正在开通中的服务订购项，请待开通结束后再冻结")
        cur.execute("UPDATE platform_tenant SET status=%s, updated_at=NOW() WHERE tenant_id=%s", (req.status, tenant_id))
        if req.status == "Frozen":
            cur.execute("UPDATE tenant_subscription SET status='Suspended', suspend_reason='tenant_frozen', updated_at=NOW() WHERE tenant_id=%s AND status='Ready'", (tenant_id,))
        elif req.status == "Active" and t["status"] == "Frozen":
            cur.execute("UPDATE tenant_subscription SET status='Ready', suspend_reason=NULL, updated_at=NOW() WHERE tenant_id=%s AND status='Suspended' AND suspend_reason='tenant_frozen'", (tenant_id,))
        cur.execute(
            "INSERT INTO tenant_lifecycle_event (tenant_id, stage, step_name, from_state, to_state, detail) VALUES (%s,'生命周期',%s,%s,%s,%s)",
            (tenant_id, "冻结/解冻", t["status"], req.status, "已冻结并暂停就绪订购项（保留业务数据与 Failed 状态）" if req.status == "Frozen" else "已解冻并恢复因冻结暂停的订购项"),
        )
    if req.status == "Frozen":
        await mode_b_manager.stop_if_owner(tenant_id)
    ev = append_audit(
        tenant_id=tenant_id, actor_id=ctx.user_id, actor_name=ctx.display_name,
        action=f"TENANT_{req.status.upper()}", target=f"tenant:{tenant_id}", outcome="SUCCESS",
        detail=f"租户 {t['tenant_name']} 状态由 {t['status']} 变更为 {req.status}（业务数据完整保留）",
        request_id=ctx.request_id,
    )
    return {"ok": True, "tenant_id": tenant_id, "status": req.status, "audit_ref": f"#{ev['seq_no']}"}


@app.post("/admin/api/tenants/{tenant_id}/subscriptions/{service_id}/retry")
def admin_retry_sub(tenant_id: str, service_id: str, request: Request):
    ctx = require_admin_ctx(request, require_write=True)
    return retry_subscription(tenant_id, service_id, ctx.user_id, ctx.display_name, ctx.request_id)


@app.post("/admin/api/tenants/{tenant_id}/quota")
async def admin_direct_quota_change(tenant_id: str, request: Request):
    ctx = require_admin_ctx(request, require_write=True)
    req = await _parse_quota_change_req(request)
    return submit_change_request(
        tenant_id=tenant_id, action_type="quota_change",
        payload=req.model_dump(), actor_id=ctx.user_id, actor_name=ctx.display_name,
        auto_approve=True, request_id=ctx.request_id,
    )


@app.get("/admin/api/approvals")
def admin_list_approvals(request: Request):
    require_admin_ctx(request, require_write=False)
    with admin_conn() as conn, conn.cursor() as cur:
        cur.execute(
            """
            SELECT r.*, t.tenant_name
            FROM tenant_change_request r
            JOIN platform_tenant t ON t.tenant_id = r.tenant_id
            ORDER BY CASE r.status WHEN 'PendingApproval' THEN 0 WHEN 'PendingOps' THEN 1 ELSE 2 END, r.created_at DESC
            LIMIT 60
            """
        )
        rows = cur.fetchall()
        for r in rows:
            r["created_at"] = r["created_at"].isoformat()
            r["updated_at"] = r["updated_at"].isoformat()
            if r["completed_at"]:
                r["completed_at"] = r["completed_at"].isoformat()
        return {"items": rows}


@app.post("/admin/api/approvals/{chg_id}/decision")
async def admin_decide_approval(chg_id: str, req: ApprovalDecisionReq, request: Request):
    ctx = require_admin_ctx(request, require_write=True)
    res = decide_change_request(chg_id, approved=req.approved, note=req.note, actor_id=ctx.user_id, actor_name=ctx.display_name, request_id=ctx.request_id)
    if res.get("stop_mode_b_tenant"):
        await mode_b_manager.stop_if_owner(res["stop_mode_b_tenant"])
    return res


@app.get("/admin/api/ops-tickets")
def admin_ops_tickets(request: Request):
    require_admin_ctx(request, require_write=False)
    with admin_conn() as conn, conn.cursor() as cur:
        cur.execute(
            """
            SELECT r.*, t.tenant_name
            FROM tenant_change_request r
            JOIN platform_tenant t ON t.tenant_id = r.tenant_id
            WHERE r.decision_class = 'HEAVY' OR r.ops_ticket_no IS NOT NULL
            ORDER BY CASE r.status WHEN 'PendingOps' THEN 0 ELSE 1 END, r.created_at DESC
            """
        )
        rows = cur.fetchall()
        for r in rows:
            r["created_at"] = r["created_at"].isoformat()
            r["updated_at"] = r["updated_at"].isoformat()
            if r["completed_at"]:
                r["completed_at"] = r["completed_at"].isoformat()
        return {"items": rows}


@app.post("/admin/api/ops-tickets/{chg_id}/complete")
def admin_complete_ops_ticket(chg_id: str, request: Request):
    ctx = require_admin_ctx(request, require_write=True)
    return complete_ops_ticket(chg_id, ctx.user_id, ctx.display_name, ctx.request_id)


@app.post("/admin/api/mode-b/stop")
async def admin_stop_mode_b(request: Request, req: ModeBStopReq | None = Body(default=None)):
    ctx = require_admin_ctx(request, require_write=True)
    res = await mode_b_manager.stop(
        force_platform=True,
        expected_tenant_id=req.expected_tenant_id if req else None,
        expected_pid=req.expected_pid if req else None,
    )
    ev = append_audit(
        tenant_id=res["old_tenant_id"] or "platform", actor_id=ctx.user_id, actor_name=ctx.display_name,
        action="MODE_B_ADMIN_RECLAIM", target=f"{res['old_tenant_id'] or 'none'}/svc-recalc", outcome="SUCCESS",
        detail=f"平台管理员停止测点复算实例（原 PID={res['old_pid']}）", request_id=ctx.request_id,
    )
    res["audit_ref"] = f"#{ev['seq_no']}"
    return res


@app.get("/admin/api/metering")
def admin_metering(request: Request):
    require_admin_ctx(request, require_write=False)
    return get_showback_report()


@app.get("/admin/api/audit")
def admin_audit_list(request: Request, tenant_id: str | None = None, scope: str = "all", request_id: str | None = None, limit: int = 80):
    require_admin_ctx(request, require_write=False)
    with admin_conn() as conn, conn.cursor() as cur:
        cur.execute("SELECT tenant_id FROM platform_tenant")
        current_ids = [r["tenant_id"] for r in cur.fetchall()]
    req_id_clean = request_id.strip() if request_id and request_id.strip() else None
    items = list_audit_events(
        tenant_id=tenant_id or None,
        scope=scope,
        current_tenant_ids=current_ids,
        request_id=req_id_clean,
        limit=min(limit, 200),
    )
    out = {"items": items, "scope": scope}
    if req_id_clean:
        out["request_id"] = req_id_clean
    return out


@app.post("/admin/api/audit/verify")
def admin_audit_verify(request: Request, tenant_id: str | None = None, tamper_simulation: bool = False):
    require_admin_ctx(request, require_write=False)
    return verify_audit_chain(tenant_id=tenant_id or None, tamper_simulation=tamper_simulation)


@app.get("/admin/api/audit/permission-probe")
def admin_audit_perm_probe(request: Request):
    require_admin_ctx(request, require_write=False)
    return probe_append_only_permission()


# ==================== 租户业务门户 API (/t/{tenant_id}/api/...) ====================
@app.get("/t/{tenant_id}/api/workspace")
def portal_workspace(tenant_id: str, request: Request):
    ctx = require_portal_ctx(request, tenant_id, enforce_rate_limit=False, enforce_subscription=False)
    with admin_conn() as conn, conn.cursor() as cur:
        cur.execute("SELECT * FROM platform_tenant WHERE tenant_id = %s", (tenant_id,))
        tenant = cur.fetchone()
        cmap = load_catalog_map(cur)
        cur.execute(
            """
            SELECT s.service_id, s.delivery_mode, s.status, s.runtime_state, s.last_error, s.suspend_reason,
                   c.service_name, c.category, c.service_kind, c.provider_platform,
                   c.lazy_provision_enabled, c.is_mandatory, c.mode_c_access,
                   c.provision_class, c.implementation_type, c.description, c.cpu_footprint
            FROM tenant_subscription s
            JOIN service_catalog_item c ON c.service_id = s.service_id
            WHERE s.tenant_id = %s AND s.status <> 'Unsubscribed'
            ORDER BY c.is_mandatory DESC, s.delivery_mode, s.service_id
            """,
            (tenant_id,),
        )
        subs = cur.fetchall()
        for s in subs:
            s["cpu_footprint"] = float(s["cpu_footprint"] or 0)
        eff = resolve_effective_authz(cur, ctx.user_id, tenant_id)
        allowed_services = eff["effective_services"] if eff else []
        cur.execute("SELECT * FROM demo_orgs WHERE tenant_id = %s ORDER BY org_id", (tenant_id,))
        orgs = cur.fetchall()
        cur.execute("SELECT * FROM tenant_quota WHERE tenant_id = %s AND is_active = TRUE ORDER BY quota_id DESC LIMIT 1", (tenant_id,))
        quota = cur.fetchone()
        children = []
        if tenant["level"] == 1:
            cur.execute("SELECT tenant_id, tenant_name, isolation_tier, self_managed_enabled, status FROM platform_tenant WHERE parent_id=%s ORDER BY tenant_id", (tenant_id,))
            raw_children = cur.fetchall()
            cur.execute("SELECT tenant_id FROM demo_memberships WHERE user_id=%s AND enabled=TRUE", (ctx.user_id,))
            my_tids = {r["tenant_id"] for r in cur.fetchall()}
            for ch in raw_children:
                if ch["tenant_id"] in my_tids and ch["status"] == "Active":
                    ch["accessible"] = True
                    ch["access_note"] = ""
                elif ch["status"] != "Active":
                    ch["accessible"] = False
                    ch["access_note"] = f"状态 {ch['status']}·暂不可入"
                else:
                    ch["accessible"] = False
                    ch["access_note"] = "独立自管·当前一级账号无权直入" if ch["self_managed_enabled"] else "当前账号暂无授权"
                children.append(ch)
            children.sort(key=lambda x: (0 if x["accessible"] else 1, x["tenant_id"]))
        active_sids = [s["service_id"] for s in subs]
        reserved_cpu = calc_reserved_cpu(cmap, active_sids)
        cur.execute(
            """
            SELECT t.tenant_id, t.tenant_name, t.isolation_tier, t.level
            FROM demo_memberships m
            JOIN platform_tenant t ON t.tenant_id = m.tenant_id
            WHERE m.user_id = %s AND m.enabled = TRUE AND t.status = 'Active'
            ORDER BY t.level ASC, t.tenant_id ASC
            """,
            (ctx.user_id,),
        )
        my_tenants = cur.fetchall()

    tenant["created_at"] = tenant["created_at"].isoformat()
    tenant["updated_at"] = tenant["updated_at"].isoformat()
    if quota:
        quota["cpu_limit"] = float(quota["cpu_limit"])
        quota["cpu_request"] = float(quota["cpu_request"])
        quota["cpu_usage_sample"] = float(quota["cpu_usage_sample"])
        quota["reserved_cpu"] = reserved_cpu
        quota["effective_from"] = quota["effective_from"].isoformat()
        quota["window_used"] = get_rate_limit_snapshot(tenant_id)
    record_xray({
        "request_id": ctx.request_id, "path": request.url.path, "method": "GET", "status": 200,
        "tenant_id": tenant_id, "actor": ctx.display_name, "role": ctx.role_code,
        "delivery_mode": "-", "service_pid": os.getpid(),
        "gateway_check": "路径 tenant_id 与令牌 active_tenant 一致",
        "db_layer": "控制面动态授权与工作台配置读取", "audit_ref": "-", "notes": ctx.notes,
    })
    return {
        "tenant": tenant,
        "actor": {
            "user_id": ctx.user_id, "display_name": ctx.display_name, "role_code": ctx.role_code,
            "can_view_sensitive": ctx.can_view_sensitive, "org_ids": ctx.org_ids, "all_orgs": ctx.all_orgs,
            "is_tenant_admin": ctx.role_code in ("l1_tenant_admin", "l2_tenant_admin"),
        },
        "subscriptions": subs, "allowed_services": allowed_services,
        "orgs": orgs, "quota": quota, "children": children, "my_tenants": my_tenants,
        "mode_b": mode_b_manager.status(tenant_id, include_result=("svc-recalc" in allowed_services)),
    }


@app.get("/t/{tenant_id}/api/todos")
def portal_todos(tenant_id: str, request: Request):
    ctx = require_portal_ctx(request, tenant_id, service_id="svc-todo", enforce_rate_limit=False)
    has_maint = "svc-maint" in ctx.effective_services
    return get_tenant_todos(
        tenant_id=tenant_id, org_ids=ctx.org_ids, all_orgs=ctx.all_orgs,
        is_admin=ctx.role_code in ("l1_tenant_admin", "l2_tenant_admin"), has_maint=has_maint,
    )


@app.get("/t/{tenant_id}/api/mode-a/work-orders")
def mode_a_list(tenant_id: str, request: Request):
    ctx = require_portal_ctx(request, tenant_id, service_id="svc-maint", expected_mode="A")
    record_usage(tenant_id, "svc-maint", api_calls=1)
    data = list_work_orders(tenant_id=tenant_id, org_ids=ctx.org_ids, all_orgs=ctx.all_orgs, can_view_sensitive=ctx.can_view_sensitive)
    record_xray({
        "request_id": ctx.request_id, "path": request.url.path, "method": "GET", "status": 200,
        "tenant_id": tenant_id, "actor": ctx.display_name, "actor_id": ctx.user_id, "role": ctx.role_code,
        "service_id": "svc-maint", "provider_platform": "技术平台",
        "delivery_mode": "A · 共享激活", "service_pid": data["process_pid"],
        "gateway_check": "验签通过 + 绑定可信租户上下文",
        "db_layer": f"{data['pg_schema']}.work_orders（FORCE RLS + 脱敏={not ctx.can_view_sensitive}）",
        "audit_ref": "-", "notes": ctx.notes,
    })
    return data


@app.post("/t/{tenant_id}/api/mode-a/work-orders")
def mode_a_create(tenant_id: str, req: CreateWorkOrderReq, request: Request):
    ctx = require_portal_ctx(request, tenant_id, service_id="svc-maint", expected_mode="A")
    with admin_conn() as conn, conn.cursor() as cur:
        cur.execute("SELECT org_name FROM demo_orgs WHERE org_id=%s AND tenant_id=%s", (req.org_id, tenant_id))
        org = cur.fetchone()
        if not org:
            raise HTTPException(status_code=403, detail="目标场站不属于当前租户")
    if not ctx.all_orgs and req.org_id not in ctx.org_ids:
        raise HTTPException(status_code=403, detail="当前角色无权向其他场站创建工单")
    record_usage(tenant_id, "svc-maint", api_calls=1)
    res = create_work_order(
        tenant_id=tenant_id, org_id=req.org_id, org_name=org["org_name"],
        title=req.title, description=req.description, device_code=req.device_code or "DEV-01", assignee=req.assignee,
        contact_phone=req.contact_phone, quote_amount=req.quote_amount,
        allowed_org_ids=ctx.org_ids, all_orgs=ctx.all_orgs,
        can_view_sensitive=ctx.can_view_sensitive, asset_id=req.asset_id,
    )
    ev = append_audit(
        tenant_id=tenant_id, actor_id=ctx.user_id, actor_name=ctx.display_name,
        action="WORK_ORDER_CREATED", target=res["item"]["order_id"], outcome="SUCCESS",
        detail=f"模式 A 创建检修工单：{req.title}（场站: {org['org_name']}）", request_id=ctx.request_id,
    )
    res["audit_ref"] = f"#{ev['seq_no']}"
    return res


@app.patch("/t/{tenant_id}/api/mode-a/work-orders/{order_id}/status")
def mode_a_update_wo_status(tenant_id: str, order_id: str, req: UpdateWorkOrderStatusReq, request: Request):
    ctx = require_portal_ctx(request, tenant_id, service_id="svc-maint", expected_mode="A")
    record_usage(tenant_id, "svc-maint", api_calls=1)
    res = update_work_order_status(
        tenant_id=tenant_id, order_id=order_id, target_status=req.status,
        expected_version=req.expected_version,
        org_ids=ctx.org_ids, all_orgs=ctx.all_orgs, can_view_sensitive=ctx.can_view_sensitive,
    )
    ev = append_audit(
        tenant_id=tenant_id, actor_id=ctx.user_id, actor_name=ctx.display_name,
        action="WORK_ORDER_STATUS_UPDATED", target=order_id, outcome="SUCCESS",
        detail=f"工单状态流转：{res['from_status']} → {res['to_status']}", request_id=ctx.request_id,
    )
    res["audit_ref"] = f"#{ev['seq_no']}"
    return res


@app.get("/t/{tenant_id}/api/mode-a/assets")
def mode_a_assets(tenant_id: str, request: Request):
    ctx = require_portal_ctx(request, tenant_id, service_id="svc-asset", expected_mode="A")
    record_usage(tenant_id, "svc-asset", api_calls=1)
    return list_assets(tenant_id=tenant_id, org_ids=ctx.org_ids, all_orgs=ctx.all_orgs)


@app.post("/t/{tenant_id}/api/mode-a/assets")
def mode_a_create_asset(tenant_id: str, req: CreateAssetReq, request: Request):
    ctx = require_portal_ctx(request, tenant_id, service_id="svc-asset", expected_mode="A")
    with admin_conn() as conn, conn.cursor() as cur:
        cur.execute("SELECT org_name FROM demo_orgs WHERE org_id=%s AND tenant_id=%s", (req.org_id, tenant_id))
        org = cur.fetchone()
        if not org:
            raise HTTPException(status_code=403, detail="目标场站不属于当前租户")
    if not ctx.all_orgs and req.org_id not in ctx.org_ids:
        raise HTTPException(status_code=403, detail="当前角色无权向其他场站登记设备")
    record_usage(tenant_id, "svc-asset", api_calls=1)
    res = create_asset(
        tenant_id=tenant_id, org_id=req.org_id, org_name=org["org_name"],
        device_code=req.device_code, device_name=req.device_name, device_type=req.device_type,
        commissioned_at=req.commissioned_at, responsible_person=req.responsible_person,
        allowed_org_ids=ctx.org_ids, all_orgs=ctx.all_orgs,
    )
    ev = append_audit(
        tenant_id=tenant_id, actor_id=ctx.user_id, actor_name=ctx.display_name,
        action="ASSET_CREATED", target=res["item"]["asset_id"], outcome="SUCCESS",
        detail=f"新增设备档案：{req.device_name}（{org['org_name']}）", request_id=ctx.request_id,
    )
    res["audit_ref"] = f"#{ev['seq_no']}"
    return res


@app.get("/t/{tenant_id}/api/mode-a/defects/summary")
def mode_a_defects(tenant_id: str, request: Request):
    ctx = require_portal_ctx(request, tenant_id, service_id="svc-defects", expected_mode="A")
    record_usage(tenant_id, "svc-defects", api_calls=1)
    return get_defects_summary(tenant_id=tenant_id, org_ids=ctx.org_ids, all_orgs=ctx.all_orgs)


@app.get("/t/{tenant_id}/api/mode-a/rls-check")
def mode_a_rls_check(tenant_id: str, request: Request):
    ctx = require_portal_ctx(request, tenant_id, service_id="svc-maint", expected_mode="A", enforce_rate_limit=False)
    # P1-02：基于同一授权快照核验双表权限，避免两次读取组合出不存在的权限与场站范围
    if "svc-asset" not in ctx.effective_services:
        raise HTTPException(status_code=403, detail="当前角色或成员授权未同时包含「检修工单」与「设备档案」，无法执行双表 RLS 自检")
    res = run_rls_self_check(tenant_id, ctx.org_ids, ctx.all_orgs)
    record_xray({
        "request_id": ctx.request_id, "path": request.url.path, "method": "GET", "status": 200,
        "tenant_id": tenant_id, "actor": ctx.display_name, "actor_id": ctx.user_id, "role": ctx.role_code,
        "service_id": "svc-maint", "required_services": ["svc-maint", "svc-asset"],
        "scope_all_orgs": ctx.all_orgs, "scope_org_ids": list(ctx.org_ids),
        "provider_platform": "技术平台",
        "delivery_mode": "A · 共享激活", "service_pid": os.getpid(),
        "gateway_check": "双表 FORCE RLS 实测",
        "db_layer": f"工单 授权={res['visible_with_valid_context']}/空上下文={res['visible_without_context']}，设备 授权={res['assets_visible_with_context']}/空上下文={res['assets_visible_without_context']}",
        "audit_ref": "-", "notes": [res["conclusion"]],
    })
    return res


# 租户服务目录与增退订
@app.get("/t/{tenant_id}/api/catalog")
def portal_catalog(tenant_id: str, request: Request):
    ctx = require_portal_ctx(request, tenant_id, enforce_rate_limit=False, enforce_subscription=False)
    with admin_conn() as conn, conn.cursor() as cur:
        cmap = load_catalog_map(cur)
        cur.execute("SELECT service_id, status, delivery_mode, runtime_state FROM tenant_subscription WHERE tenant_id=%s AND status<>'Unsubscribed'", (tenant_id,))
        subs = {r["service_id"]: r for r in cur.fetchall()}
        cur.execute("SELECT request_id, action_type, decision_class, status, ops_ticket_no, payload_json, created_at FROM tenant_change_request WHERE tenant_id=%s ORDER BY created_at DESC LIMIT 20", (tenant_id,))
        reqs = cur.fetchall()
        eff = resolve_effective_authz(cur, ctx.user_id, tenant_id)
        allowed_set = set(eff["effective_services"]) if eff else set()
        for r in reqs:
            r["created_at"] = r["created_at"].isoformat()
    items = []
    for sid, it in cmap.items():
        d = dict(it)
        d["subscribed"] = sid in subs
        d["sub_status"] = subs[sid]["status"] if sid in subs else None
        d["runtime_state"] = subs[sid]["runtime_state"] if sid in subs else None
        d["can_launch"] = bool(d["sub_status"] == "Ready" and sid in allowed_set)
        items.append(d)
    return {"items": items, "requests": reqs, "is_admin": ctx.role_code in ("l1_tenant_admin", "l2_tenant_admin")}


@app.post("/t/{tenant_id}/api/subscriptions/preview")
def portal_sub_preview(tenant_id: str, req: SubChangeReq, request: Request):
    ctx = require_portal_ctx(request, tenant_id, enforce_rate_limit=False, enforce_subscription=False)
    if ctx.role_code not in ("l1_tenant_admin", "l2_tenant_admin"):
        raise HTTPException(status_code=403, detail="仅租户管理员可发起服务增购或退订")
    with admin_conn() as conn, conn.cursor() as cur:
        return preview_subscription_change(cur, tenant_id, req.action, req.service_id)


@app.post("/t/{tenant_id}/api/subscriptions/{service_id}/subscribe")
def portal_subscribe(tenant_id: str, service_id: str, request: Request):
    ctx = require_portal_ctx(request, tenant_id, enforce_rate_limit=False, enforce_subscription=False)
    if ctx.role_code not in ("l1_tenant_admin", "l2_tenant_admin"):
        raise HTTPException(status_code=403, detail="仅租户管理员可申请增购服务")
    return submit_change_request(
        tenant_id=tenant_id, action_type="subscribe", payload={"service_id": service_id},
        actor_id=ctx.user_id, actor_name=ctx.display_name, auto_approve=False, request_id=ctx.request_id,
    )


@app.post("/t/{tenant_id}/api/subscriptions/{service_id}/unsubscribe")
def portal_unsubscribe(tenant_id: str, service_id: str, request: Request):
    ctx = require_portal_ctx(request, tenant_id, enforce_rate_limit=False, enforce_subscription=False)
    if ctx.role_code not in ("l1_tenant_admin", "l2_tenant_admin"):
        raise HTTPException(status_code=403, detail="仅租户管理员可申请退订服务")
    return submit_change_request(
        tenant_id=tenant_id, action_type="unsubscribe", payload={"service_id": service_id},
        actor_id=ctx.user_id, actor_name=ctx.display_name, auto_approve=False, request_id=ctx.request_id,
    )


# 租户配额查看与申请调整
@app.get("/t/{tenant_id}/api/quota")
def portal_quota(tenant_id: str, request: Request):
    ctx = require_portal_ctx(request, tenant_id, enforce_rate_limit=False, enforce_subscription=False)
    with admin_conn() as conn, conn.cursor() as cur:
        cur.execute("SELECT tenant_id, tenant_name, parent_id, level, pool_id, isolation_tier FROM platform_tenant WHERE tenant_id=%s", (tenant_id,))
        t = cur.fetchone()
        cur.execute("SELECT * FROM tenant_quota WHERE tenant_id=%s AND is_active=TRUE ORDER BY quota_id DESC LIMIT 1", (tenant_id,))
        q = cur.fetchone()
        cur.execute("SELECT service_id FROM tenant_subscription WHERE tenant_id=%s AND status<>'Unsubscribed'", (tenant_id,))
        active_sids = [r["service_id"] for r in cur.fetchall()]
        cmap = load_catalog_map(cur)
        reserved = calc_reserved_cpu(cmap, active_sids)
        pool = None
        if t["pool_id"]:
            cur.execute("SELECT * FROM resource_pool WHERE pool_id=%s", (t["pool_id"],))
            pool = cur.fetchone()
            if pool:
                pool["safe_cpu_limit"] = float(pool["safe_cpu_limit"])
        cur.execute("SELECT request_id, action_type, decision_class, reason_codes, status, ops_ticket_no, payload_json, created_at FROM tenant_change_request WHERE tenant_id=%s AND action_type='quota_change' ORDER BY created_at DESC LIMIT 20", (tenant_id,))
        changes = cur.fetchall()
        for c in changes:
            c["created_at"] = c["created_at"].isoformat()
    q_out = None
    if q:
        q_out = {
            "cpu_limit": float(q["cpu_limit"]), "reserved_cpu": reserved,
            "cpu_request": float(q["cpu_request"]), "cpu_usage_sample": float(q["cpu_usage_sample"]),
            "api_qps_limit": int(q["api_qps_limit"]), "window_used": get_rate_limit_snapshot(tenant_id),
            "version": int(q["version"]), "template_id": q["template_id"],
        }
    return {"tenant": t, "quota": q_out, "pool": pool, "changes": changes, "is_admin": ctx.role_code in ("l1_tenant_admin", "l2_tenant_admin")}


@app.post("/t/{tenant_id}/api/quota/preview")
async def portal_quota_preview(tenant_id: str, request: Request):
    ctx = require_portal_ctx(request, tenant_id, enforce_rate_limit=False, enforce_subscription=False)
    if ctx.role_code not in ("l1_tenant_admin", "l2_tenant_admin"):
        raise HTTPException(status_code=403, detail="仅租户管理员可预检配额调整")
    req = await _parse_quota_change_req(request)
    return preview_quota_change(tenant_id, **req.model_dump())


@app.post("/t/{tenant_id}/api/quota/changes")
async def portal_quota_submit(tenant_id: str, request: Request):
    ctx = require_portal_ctx(request, tenant_id, enforce_rate_limit=False, enforce_subscription=False)
    if ctx.role_code not in ("l1_tenant_admin", "l2_tenant_admin"):
        raise HTTPException(status_code=403, detail="仅租户管理员可发起配额调整申请")
    req = await _parse_quota_change_req(request)
    return submit_change_request(
        tenant_id=tenant_id, action_type="quota_change", payload=req.model_dump(),
        actor_id=ctx.user_id, actor_name=ctx.display_name, auto_approve=False, request_id=ctx.request_id,
    )


# 租户组织与成员授权管理
@app.get("/t/{tenant_id}/api/members")
def portal_members(tenant_id: str, request: Request):
    ctx = require_portal_ctx(request, tenant_id, enforce_rate_limit=False, enforce_subscription=False)
    if ctx.role_code not in ("l1_tenant_admin", "l2_tenant_admin"):
        raise HTTPException(status_code=403, detail="仅租户管理员可管理本租户组织与成员")
    return list_tenant_members(tenant_id)


@app.get("/t/{tenant_id}/api/iam-directory")
def portal_iam_directory(tenant_id: str, request: Request):
    ctx = require_portal_ctx(request, tenant_id, enforce_rate_limit=False, enforce_subscription=False)
    if ctx.role_code not in ("l1_tenant_admin", "l2_tenant_admin"):
        raise HTTPException(status_code=403, detail="仅租户管理员可查看人员目录")
    with admin_conn() as conn, conn.cursor() as cur:
        cur.execute(
            """
            SELECT u.user_id, u.display_name, u.title, u.department
            FROM demo_users u
            WHERE u.audience = 'portal'
              AND NOT EXISTS (
                  SELECT 1 FROM demo_memberships m WHERE m.user_id = u.user_id AND m.tenant_id = %s AND m.enabled = TRUE
              )
            ORDER BY u.user_id
            """,
            (tenant_id,),
        )
        return {"items": cur.fetchall()}


@app.post("/t/{tenant_id}/api/members")
def portal_add_member(tenant_id: str, req: MemberUpsertReq, request: Request):
    ctx = require_portal_ctx(request, tenant_id, enforce_rate_limit=False, enforce_subscription=False)
    if not req.user_id:
        raise HTTPException(status_code=400, detail="请选择要添加的 IAM 人员")
    return upsert_tenant_member(
        tenant_id=tenant_id, target_user_id=req.user_id, role_code=req.role_code,
        org_ids=req.org_ids, service_ids=req.service_ids,
        actor_user_id=ctx.user_id, actor_name=ctx.display_name, actor_role=ctx.role_code,
        request_id=ctx.request_id, is_create=True,
    )


@app.patch("/t/{tenant_id}/api/members/{target_user_id}")
def portal_update_member(tenant_id: str, target_user_id: str, req: MemberUpsertReq, request: Request):
    ctx = require_portal_ctx(request, tenant_id, enforce_rate_limit=False, enforce_subscription=False)
    return upsert_tenant_member(
        tenant_id=tenant_id, target_user_id=target_user_id, role_code=req.role_code,
        org_ids=req.org_ids, service_ids=req.service_ids,
        actor_user_id=ctx.user_id, actor_name=ctx.display_name, actor_role=ctx.role_code,
        request_id=ctx.request_id, is_create=False,
    )


@app.post("/t/{tenant_id}/api/members/{target_user_id}/disable")
def portal_disable_member(tenant_id: str, target_user_id: str, request: Request):
    ctx = require_portal_ctx(request, tenant_id, enforce_rate_limit=False, enforce_subscription=False)
    return disable_tenant_member(tenant_id, target_user_id, ctx.user_id, ctx.display_name, ctx.role_code, ctx.request_id)


# 模式 B / C
@app.post("/t/{tenant_id}/api/mode-b/start")
async def mode_b_start(tenant_id: str, req: ModeBStartReq, request: Request):
    ctx = require_portal_ctx(request, tenant_id, service_id="svc-recalc", expected_mode="B")
    try:
        st = await mode_b_manager.start_and_verify(tenant_id, simulate_fail=req.simulate_fail)
    except HTTPException as exc:
        ev = append_audit(
            tenant_id=tenant_id, actor_id=ctx.user_id, actor_name=ctx.display_name,
            action="MODE_B_START_FAILED", target=f"{tenant_id}/svc-recalc",
            outcome=f"FAILED_{exc.status_code}", detail=exc.detail, request_id=ctx.request_id,
        )
        db_layer_note = (
            "模拟握手失败，独占子进程已确认退出回收（共享业务需独立复核）" if exc.status_code == 503
            else "复算实例正被其他单位使用，未启动新进程" if exc.status_code == 409
            else "启动或回收状态异常，请人工核查"
        )
        record_xray({
            "request_id": ctx.request_id, "path": request.url.path, "method": "POST", "status": exc.status_code,
            "tenant_id": tenant_id, "actor": ctx.display_name, "actor_id": ctx.user_id, "role": ctx.role_code,
            "service_id": "svc-recalc", "provider_platform": "数据平台",
            "delivery_mode": "B · 独占部署", "service_pid": os.getpid(),
            "gateway_check": "按需启动异常已隔离" if exc.status_code == 503 else "启动请求未通过",
            "db_layer": db_layer_note,
            "audit_ref": f"#{ev['seq_no']} ({ev['event_hash'][:10]}…)", "notes": [str(exc.detail)[:90]],
        })
        raise
    ev = append_audit(
        tenant_id=tenant_id, actor_id=ctx.user_id, actor_name=ctx.display_name,
        action="MODE_B_INSTANCE_STARTED", target=f"{tenant_id}/svc-recalc", outcome="SUCCESS",
        detail=f"按需拉起真实模式 B 独占子进程（PID={st['worker_pid']}，主进程 PID={st['main_pid']}）",
        request_id=ctx.request_id,
    )
    record_xray({
        "request_id": ctx.request_id, "path": request.url.path, "method": "POST", "status": 200,
        "tenant_id": tenant_id, "actor": ctx.display_name, "actor_id": ctx.user_id, "role": ctx.role_code,
        "service_id": "svc-recalc", "provider_platform": "数据平台",
        "delivery_mode": "B · 独占部署", "service_pid": st["worker_pid"],
        "gateway_check": "首次访问触发延迟启动", "db_layer": "独占子进程绑定单租户",
        "audit_ref": f"#{ev['seq_no']} ({ev['event_hash'][:10]}…)", "notes": [f"独立 PID={st['worker_pid']} != 主 PID={st['main_pid']}"],
    })
    return st


@app.post("/t/{tenant_id}/api/mode-b/recalc")
async def mode_b_recalc(tenant_id: str, req: RecalcReq, request: Request):
    ctx = require_portal_ctx(request, tenant_id, service_id="svc-recalc", expected_mode="B")
    res = await mode_b_manager.run_recalc(tenant_id, points=req.points)
    audit_ref = "-"
    if res.get("lazy_started"):
        ev = append_audit(
            tenant_id=tenant_id, actor_id=ctx.user_id, actor_name=ctx.display_name,
            action="MODE_B_INSTANCE_STARTED", target=f"{tenant_id}/svc-recalc", outcome="SUCCESS",
            detail=f"首次复算按需拉起真实模式 B 独占子进程（PID={res['worker_pid']}，主进程 PID={res['main_pid']}）",
            request_id=ctx.request_id,
        )
        audit_ref = f"#{ev['seq_no']} ({ev['event_hash'][:10]}…)"
    record_xray({
        "request_id": ctx.request_id, "path": request.url.path, "method": "POST", "status": 200,
        "tenant_id": tenant_id, "actor": ctx.display_name, "actor_id": ctx.user_id, "role": ctx.role_code,
        "service_id": "svc-recalc", "provider_platform": "数据平台",
        "delivery_mode": "B · 独占部署", "service_pid": res["worker_pid"],
        "gateway_check": "首次访问触发延迟启动并动态路由" if res.get("lazy_started") else "动态路由至独占子进程",
        "db_layer": "CPU 合成测点复算（零 GPU）", "audit_ref": audit_ref,
        "notes": [f"独立 PID={res['worker_pid']}，处理 {res['result']['points_processed']} 点"],
    })
    return res


@app.post("/t/{tenant_id}/api/mode-b/stop")
async def mode_b_stop(tenant_id: str, request: Request):
    ctx = require_portal_ctx(request, tenant_id, service_id="svc-recalc", expected_mode="B", enforce_rate_limit=False)
    res = await mode_b_manager.stop(tenant_id=tenant_id)
    ev = append_audit(
        tenant_id=tenant_id, actor_id=ctx.user_id, actor_name=ctx.display_name,
        action="MODE_B_INSTANCE_STOPPED", target=f"{tenant_id}/svc-recalc", outcome="SUCCESS",
        detail=f"已停止模式 B 独占子进程（原 PID={res['old_pid']}，保留订购权益）",
        request_id=ctx.request_id,
    )
    res["audit_ref"] = f"#{ev['seq_no']}"
    return res


@app.post("/t/{tenant_id}/api/mode-c/oa-redirect")
def mode_c_oa(tenant_id: str, request: Request):
    ctx = require_portal_ctx(request, tenant_id, service_id="svc-oa", expected_mode="C")
    record_usage(tenant_id, "svc-oa", api_calls=1)
    res = simulate_oa_redirect(tenant_id, ctx.user_id, ctx.display_name, ctx.request_id)
    record_xray({
        "request_id": ctx.request_id, "path": request.url.path, "method": "POST", "status": 200,
        "tenant_id": tenant_id, "actor": ctx.display_name, "actor_id": ctx.user_id, "role": ctx.role_code,
        "service_id": "svc-oa", "provider_platform": "既有及外部系统",
        "delivery_mode": "模式 C（外部接入 · 单点跳转）", "service_pid": os.getpid(),
        "gateway_check": "一次性票据交接（原型模拟）", "db_layer": "不占平台算力存储",
        "audit_ref": res["audit_ref"], "notes": ["后续流量绕过平台业务网关"],
    })
    return res


@app.get("/t/{tenant_id}/api/mode-c/finance-proxy")
def mode_c_fin(tenant_id: str, request: Request):
    ctx = require_portal_ctx(request, tenant_id, service_id="svc-fin", expected_mode="C")
    record_usage(tenant_id, "svc-fin", api_calls=1)
    res = simulate_finance_proxy(tenant_id, ctx.user_id, ctx.display_name, ctx.request_id, can_view_sensitive=ctx.can_view_sensitive)
    record_xray({
        "request_id": ctx.request_id, "path": request.url.path, "method": "GET", "status": 200,
        "tenant_id": tenant_id, "actor": ctx.display_name, "actor_id": ctx.user_id, "role": ctx.role_code,
        "service_id": "svc-fin", "provider_platform": "既有及外部系统",
        "delivery_mode": "模式 C（外部接入 · 受控代理）", "service_pid": os.getpid(),
        "gateway_check": "经平台网关核验与限流转发", "db_layer": "不占平台算力存储",
        "audit_ref": res["audit_ref"], "notes": ["调用与结果纳入平台审计"],
    })
    return res


def _handle_cross_platform_proxy(tenant_id: str, service_id: str, request: Request):
    ctx = require_portal_ctx(request, tenant_id, service_id=service_id, expected_mode="C")
    with admin_conn() as conn, conn.cursor() as cur:
        cur.execute(
            "SELECT service_name, provider_platform, mode_c_access FROM service_catalog_item WHERE service_id = %s",
            (service_id,),
        )
        cat = cur.fetchone()
        if not cat or cat["mode_c_access"] != "proxy":
            raise HTTPException(status_code=403, detail=f"服务 {service_id} 未配置为网关受控代理")
        org_names: list[str] = []
        if not ctx.all_orgs and ctx.org_ids:
            cur.execute("SELECT org_name FROM demo_orgs WHERE tenant_id = %s AND org_id = ANY(%s) ORDER BY org_id", (tenant_id, ctx.org_ids))
            org_names = [r["org_name"] for r in cur.fetchall()]
        cur.execute(
            "SELECT api_qps_limit FROM tenant_quota WHERE tenant_id = %s AND is_active = TRUE ORDER BY quota_id DESC LIMIT 1",
            (tenant_id,),
        )
        qrow = cur.fetchone()
        win_limit = int(qrow["api_qps_limit"]) if qrow else config.RATE_LIMIT_DEFAULT_MAX
    win_used = get_rate_limit_snapshot(tenant_id)
    api_recorded = record_usage(tenant_id, service_id, api_calls=1)
    res = simulate_cross_platform_proxy(
        tenant_id=tenant_id,
        service_id=service_id,
        service_name=cat["service_name"],
        provider_platform=cat["provider_platform"],
        actor_id=ctx.user_id,
        actor_name=ctx.display_name,
        role_code=ctx.role_code,
        isolation_tier=ctx.isolation_tier,
        all_orgs=ctx.all_orgs,
        org_ids=ctx.org_ids,
        org_names=org_names,
        request_id=ctx.request_id,
        window_used=win_used,
        window_limit=win_limit,
        api_usage_recorded=api_recorded,
    )
    # P0-2 防旁路：X-Ray 仅写最小治理摘要，不写授权场站清单、凭据或完整上下文载荷
    record_xray({
        "request_id": ctx.request_id, "path": request.url.path, "method": "GET", "status": 200,
        "tenant_id": tenant_id, "actor": ctx.display_name, "actor_id": ctx.user_id, "role": ctx.role_code,
        "service_id": service_id, "provider_platform": cat["provider_platform"],
        "delivery_mode": f"模式 C（{cat['provider_platform']} · 受控代理）", "service_pid": os.getpid(),
        "gateway_check": f"核验通过 · 未调用下游（窗口 {win_used}/{win_limit}）",
        "db_layer": "未连接下游引擎（仅输出契约预览）",
        "audit_ref": res["audit_and_metering"]["audit_ref"],
        "notes": [f"来源平台={cat['provider_platform']}", "不产生虚假 Token 消耗"],
    })
    return res


@app.get("/t/{tenant_id}/api/mode-c/data-platform")
def mode_c_data_platform(tenant_id: str, request: Request):
    return _handle_cross_platform_proxy(tenant_id, "svc-data-query", request)


@app.get("/t/{tenant_id}/api/mode-c/ai-platform")
def mode_c_ai_platform(tenant_id: str, request: Request):
    return _handle_cross_platform_proxy(tenant_id, "svc-ai-assist", request)


# ==================== 静态前端托管与单一域名 SPA 回退 ====================
if config.FRONTEND_DIST_DIR.exists():
    assets_dir = config.FRONTEND_DIST_DIR / "assets"
    if assets_dir.exists():
        app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")


def _serve_spa():
    index_file = config.FRONTEND_DIST_DIR / "index.html"
    if not index_file.exists():
        return JSONResponse(status_code=503, content={"detail": "前端静态产物尚未构建"})
    return FileResponse(str(index_file))


@app.get("/")
def spa_root():
    return _serve_spa()


@app.get("/admin")
@app.get("/admin/")
@app.get("/admin/{subpath:path}")
def spa_admin(subpath: str = ""):
    if subpath.startswith("api/"):
        raise HTTPException(status_code=404, detail="管理端接口不存在")
    return _serve_spa()


@app.get("/t/{tenant_id}")
@app.get("/t/{tenant_id}/")
@app.get("/t/{tenant_id}/{subpath:path}")
def spa_tenant(tenant_id: str, subpath: str = ""):
    if subpath.startswith("api/"):
        raise HTTPException(status_code=404, detail="业务端接口不存在")
    return _serve_spa()
