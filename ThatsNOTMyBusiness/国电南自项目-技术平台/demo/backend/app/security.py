# -*- coding: utf-8 -*-
"""M2 身份令牌与第一道防线（统一单域名网关校验、限流、受众分离、CSRF 与 X-Ray 透视记录）。"""
import os
import posixpath
import secrets
import threading
import time
import uuid
from collections import deque
from dataclasses import dataclass, field
from typing import Any

import jwt
from fastapi import HTTPException, Request, Response

from . import config
from .audit import append_audit
from .db import admin_conn

# 进程级 X-Ray 最近请求轨迹（供右侧「架构透视抽屉」实时读取）
_xray_lock = threading.Lock()
_xray_history: deque[dict[str, Any]] = deque(maxlen=40)

# 真实滑动窗口限流器（按租户计）
_rl_lock = threading.Lock()
_rl_buckets: dict[str, deque[float]] = {}


def record_xray(entry: dict[str, Any]) -> None:
    with _xray_lock:
        _xray_history.appendleft(entry)


def get_xray_history(limit: int = 12) -> list[dict[str, Any]]:
    with _xray_lock:
        return list(_xray_history)[:limit]


def clear_rate_limits() -> None:
    with _rl_lock:
        _rl_buckets.clear()


def check_and_consume_rate_limit(tenant_id: str, limit_max: int) -> tuple[bool, int]:
    now = time.monotonic()
    window = config.RATE_LIMIT_WINDOW_SEC
    with _rl_lock:
        dq = _rl_buckets.setdefault(tenant_id, deque())
        while dq and now - dq[0] > window:
            dq.popleft()
        if len(dq) >= limit_max:
            return False, len(dq)
        dq.append(now)
        return True, len(dq)


def get_rate_limit_snapshot(tenant_id: str) -> int:
    now = time.monotonic()
    window = config.RATE_LIMIT_WINDOW_SEC
    with _rl_lock:
        dq = _rl_buckets.get(tenant_id)
        if not dq:
            return 0
        while dq and now - dq[0] > window:
            dq.popleft()
        return len(dq)


def normalize_and_validate_path(raw_path: str) -> str:
    if ".." in raw_path or "\\" in raw_path or "%2e" in raw_path.lower() or "%5c" in raw_path.lower():
        raise HTTPException(status_code=400, detail="非法请求路径（检测到路径穿越特征）")
    norm = posixpath.normpath(raw_path)
    if raw_path.endswith("/") and not norm.endswith("/"):
        norm += "/"
    return norm


def issue_jwt(
    *,
    user_id: str,
    display_name: str,
    audience: str,
    role_code: str,
    can_view_sensitive: bool,
    active_tenant: str | None = None,
    org_ids: list[str] | None = None,
    all_orgs: bool = False,
    csrf_token: str | None = None,
) -> str:
    now = int(time.time())
    payload = {
        "sub": user_id,
        "name": display_name,
        "aud": audience,
        "role": role_code,
        "can_view_sensitive": can_view_sensitive,
        "active_tenant": active_tenant,
        "org_ids": org_ids or [],
        "all_orgs": all_orgs,
        "csrf": csrf_token,
        "iat": now,
        "exp": now + config.JWT_TTL_SECONDS,
        "jti": uuid.uuid4().hex[:12],
    }
    return jwt.encode(payload, config.JWT_SECRET, algorithm=config.JWT_ALG)


def decode_jwt(token: str, expected_aud: str) -> dict[str, Any]:
    try:
        return jwt.decode(
            token,
            config.JWT_SECRET,
            algorithms=[config.JWT_ALG],
            audience=expected_aud,
        )
    except jwt.InvalidAudienceError as exc:
        raise HTTPException(status_code=403, detail="令牌受众不匹配（管理端与业务端令牌严格分离）") from exc
    except jwt.ExpiredSignatureError as exc:
        raise HTTPException(status_code=401, detail="登录会话已过期，请重新切换身份") from exc
    except jwt.InvalidTokenError as exc:
        raise HTTPException(status_code=401, detail="无效的访问令牌") from exc


def issue_presenter_jwt() -> str:
    now = int(time.time())
    payload = {
        "sub": "presenter",
        "aud": "presenter",
        "iat": now,
        "exp": now + 8 * 3600,
        "jti": uuid.uuid4().hex[:12],
    }
    return jwt.encode(payload, config.JWT_SECRET, algorithm=config.JWT_ALG)


def is_presenter_authorized(request: Request) -> bool:
    if not config.DEMO_REQUIRE_PRESENTER_KEY:
        return True
    header_key = request.headers.get("X-Demo-Key") or ""
    if header_key and secrets.compare_digest(header_key, config.DEMO_PRESENTER_KEY):
        return True
    pres_tok = request.cookies.get(config.COOKIE_PRESENTER) or ""
    if pres_tok:
        try:
            decode_jwt(pres_tok, expected_aud="presenter")
            return True
        except HTTPException:
            return False
    return False


def require_presenter_access(request: Request) -> None:
    if not is_presenter_authorized(request):
        raise HTTPException(status_code=401, detail="请先通过演示口令解锁访问（见 democtl.sh status 输出口令）")


def set_presenter_cookie(response: Response, request: Request) -> None:
    is_https = request.url.scheme == "https" or request.headers.get("x-forwarded-proto") == "https"
    response.set_cookie(
        key=config.COOKIE_PRESENTER,
        value=issue_presenter_jwt(),
        httponly=True,
        secure=is_https,
        samesite="lax",
        path="/",
        max_age=8 * 3600,
    )


def set_session_cookies(
    response: Response,
    request: Request,
    *,
    audience: str,
    token: str,
    csrf_token: str | None = None,
    clear_other_audience: bool = True,
) -> str:
    is_https = request.url.scheme == "https" or request.headers.get("x-forwarded-proto") == "https"
    csrf = csrf_token or secrets.token_urlsafe(24)
    cookie_name = config.COOKIE_ADMIN if audience == "admin" else config.COOKIE_PORTAL
    other_cookie = config.COOKIE_PORTAL if audience == "admin" else config.COOKIE_ADMIN
    response.set_cookie(
        key=cookie_name,
        value=token,
        httponly=True,
        secure=is_https,
        samesite="lax",
        path="/",
        max_age=config.JWT_TTL_SECONDS,
    )
    if clear_other_audience:
        response.delete_cookie(key=other_cookie, path="/")
    response.set_cookie(
        key=config.COOKIE_CSRF,
        value=csrf,
        httponly=False,
        secure=is_https,
        samesite="lax",
        path="/",
        max_age=config.JWT_TTL_SECONDS,
    )
    return csrf


def verify_csrf(request: Request, bound_csrf: str | None = None, *, require_bound: bool = False) -> None:
    if request.method in ("GET", "HEAD", "OPTIONS"):
        return
    cookie_val = request.cookies.get(config.COOKIE_CSRF)
    header_val = request.headers.get("X-CSRF-Token")
    if not cookie_val or not header_val or not secrets.compare_digest(cookie_val, header_val):
        raise HTTPException(status_code=403, detail="CSRF 校验未通过")
    if require_bound and not bound_csrf:
        raise HTTPException(status_code=403, detail="会话令牌缺少 CSRF 绑定声明，请重新登录")
    if bound_csrf and not secrets.compare_digest(bound_csrf, header_val):
        raise HTTPException(status_code=403, detail="CSRF 令牌与当前会话不匹配")


@dataclass
class VerifiedContext:
    request_id: str
    audience: str
    user_id: str
    display_name: str
    role_code: str
    can_view_sensitive: bool
    active_tenant: str | None
    org_ids: list[str]
    all_orgs: bool
    isolation_tier: str = "L1"
    effective_services: list[str] = field(default_factory=list)
    spoofed_header_detected: str | None = None
    notes: list[str] = field(default_factory=list)


# 所有角色均采用显式白名单，未知角色默认拒绝（绝不默认放行）
ROLE_ALLOWED_SERVICES: dict[str, set[str]] = {
    "l1_tenant_admin": {
        "svc-portal", "svc-todo", "svc-flow", "svc-asset", "svc-maint",
        "svc-defects", "svc-legacy", "svc-recalc", "svc-scenario",
        "svc-data-query", "svc-ai-assist", "svc-oa", "svc-fin",
    },
    "l2_tenant_admin": {
        "svc-portal", "svc-todo", "svc-flow", "svc-asset", "svc-maint",
        "svc-defects", "svc-legacy", "svc-recalc", "svc-scenario",
        "svc-data-query", "svc-ai-assist", "svc-oa", "svc-fin",
    },
    "group_expert": {
        "svc-portal", "svc-todo", "svc-flow", "svc-asset", "svc-maint",
        "svc-defects", "svc-legacy", "svc-recalc", "svc-scenario",
        "svc-data-query", "svc-ai-assist", "svc-oa", "svc-fin",
    },
    "field_operator": {"svc-portal", "svc-todo", "svc-asset", "svc-maint", "svc-defects"},
    "tenant_member": {"svc-portal", "svc-todo"},
}


def is_role_allowed_service(role_code: str, service_id: str) -> bool:
    allowed = ROLE_ALLOWED_SERVICES.get(role_code)
    return bool(allowed and service_id in allowed)


def resolve_effective_authz(cur, user_id: str, tenant_id: str) -> dict[str, Any] | None:
    """单一权威动态授权解析：单条 SQL 语句内在同一 MVCC 快照读取成员、订购与个人服务授权（空权限默认拒绝）。"""
    cur.execute(
        """
        SELECT m.role_code, m.org_ids, m.all_orgs, m.can_view_sensitive, m.enabled, m.authz_version,
               u.display_name, u.is_demo_preset,
               COALESCE(
                   (SELECT ARRAY_AGG(s.service_id ORDER BY s.service_id)
                    FROM tenant_subscription s
                    WHERE s.tenant_id = m.tenant_id AND s.status = 'Ready'),
                   '{}'::text[]
               ) AS ready_services,
               COALESCE(
                   (SELECT ARRAY_AGG(g.service_id ORDER BY g.service_id)
                    FROM member_service_grant g
                    WHERE g.tenant_id = m.tenant_id AND g.user_id = m.user_id),
                   '{}'::text[]
               ) AS granted_services
        FROM demo_memberships m
        JOIN demo_users u ON u.user_id = m.user_id
        WHERE m.user_id = %s AND m.tenant_id = %s
        """,
        (user_id, tenant_id),
    )
    mem = cur.fetchone()
    if not mem or not mem["enabled"]:
        return None
    role_code = mem["role_code"]
    if role_code not in ROLE_ALLOWED_SERVICES:
        return None
    ready_subs = set(mem["ready_services"] or [])
    granted_subs = set(mem["granted_services"] or [])
    role_allowed = ROLE_ALLOWED_SERVICES[role_code]
    effective_services = sorted(ready_subs & granted_subs & role_allowed)
    if not effective_services:
        return None
    return {
        "user_id": user_id,
        "display_name": mem["display_name"],
        "role_code": role_code,
        "org_ids": list(mem["org_ids"] or []),
        "all_orgs": bool(mem["all_orgs"]),
        "can_view_sensitive": bool(mem["can_view_sensitive"]),
        "authz_version": int(mem["authz_version"]),
        "effective_services": effective_services,
        "granted_services": sorted(granted_subs),
    }


def strip_external_tenant_header(request: Request) -> str | None:
    return request.headers.get("X-Tenant-Id") or request.headers.get("x-tenant-id")


def require_admin_ctx(request: Request, *, require_write: bool = False) -> VerifiedContext:
    req_id = getattr(request.state, "request_id", uuid.uuid4().hex[:10])
    spoofed = strip_external_tenant_header(request)
    tok = request.cookies.get(config.COOKIE_ADMIN)
    if not tok:
        # 明确检测是否误用业务端令牌访问管理端
        if request.cookies.get(config.COOKIE_PORTAL):
            append_audit(
                tenant_id="platform",
                actor_id="portal-token",
                actor_name="业务端会话",
                action="ADMIN_ACCESS_DENIED",
                target=request.url.path,
                outcome="DENIED",
                detail="业务端令牌尝试访问平台管理端接口（受众分离拦截）",
                request_id=req_id,
            )
            raise HTTPException(status_code=403, detail="禁止使用业务门户令牌访问平台管理端")
        raise HTTPException(status_code=401, detail="请先切换为平台管理端角色")
    claims = decode_jwt(tok, expected_aud="admin")
    verify_csrf(request, bound_csrf=claims.get("csrf"), require_bound=True)
    if require_write and claims["role"] != "platform_super_admin":
        append_audit(
            tenant_id="platform",
            actor_id=claims["sub"],
            actor_name=claims["name"],
            action="READONLY_WRITE_DENIED",
            target=request.url.path,
            outcome="DENIED",
            detail="安全审计员仅具只读权限，写操作被拒绝",
            request_id=req_id,
        )
        raise HTTPException(status_code=403, detail="安全审计员仅具备只读审计权限")
    return VerifiedContext(
        request_id=req_id,
        audience="admin",
        user_id=claims["sub"],
        display_name=claims["name"],
        role_code=claims["role"],
        can_view_sensitive=False,
        active_tenant=None,
        org_ids=[],
        all_orgs=True,
        spoofed_header_detected=spoofed,
    )


def require_portal_ctx(
    request: Request,
    path_tenant_id: str,
    service_id: str | None = None,
    *,
    expected_mode: str | None = None,
    enforce_rate_limit: bool = True,
    enforce_subscription: bool = True,
) -> VerifiedContext:
    req_id = getattr(request.state, "request_id", uuid.uuid4().hex[:10])
    spoofed = strip_external_tenant_header(request)
    tok = request.cookies.get(config.COOKIE_PORTAL)
    if not tok:
        if request.cookies.get(config.COOKIE_ADMIN):
            append_audit(
                tenant_id="platform",
                actor_id="admin-token",
                actor_name="管理端会话",
                action="PORTAL_ACCESS_DENIED",
                target=request.url.path,
                outcome="DENIED",
                detail="管理端令牌尝试访问租户业务门户接口（受众分离拦截）",
                request_id=req_id,
            )
            raise HTTPException(status_code=403, detail="禁止使用平台管理端令牌访问租户业务门户")
        raise HTTPException(status_code=401, detail="请先切换为租户业务角色")
    claims = decode_jwt(tok, expected_aud="portal")
    verify_csrf(request, bound_csrf=claims.get("csrf"), require_bound=True)

    token_tid = claims.get("active_tenant")
    notes: list[str] = []
    if spoofed:
        notes.append(f"已忽略客户端外部 X-Tenant-Id={spoofed}，按令牌绑定可信租户上下文")
        append_audit(
            tenant_id=token_tid or "platform",
            actor_id=claims["sub"],
            actor_name=claims["name"],
            action="SPOOFED_HEADER_IGNORED",
            target=request.url.path,
            outcome="BLOCKED_HEADER",
            detail=f"检测到客户端传入外部请求头 X-Tenant-Id={spoofed}，已忽略并按令牌绑定可信租户 {token_tid}",
            request_id=req_id,
        )

    # 核心防线：路径租户与令牌 active_tenant 必须严格一致
    if path_tenant_id != token_tid:
        audit_ev = append_audit(
            tenant_id=token_tid or "platform",
            actor_id=claims["sub"],
            actor_name=claims["name"],
            action="CROSS_TENANT_PATH_DENIED",
            target=request.url.path,
            outcome="DENIED",
            detail=f"路径租户 {path_tenant_id} 与令牌 active_tenant={token_tid} 不一致（403 拦截）",
            request_id=req_id,
        )
        record_xray({
            "request_id": req_id,
            "path": request.url.path,
            "method": request.method,
            "status": 403,
            "tenant_id": token_tid,
            "actor": claims["name"],
            "actor_id": claims["sub"],
            "role": claims["role"],
            "service_id": service_id,
            "delivery_mode": "-",
            "service_pid": os.getpid(),
            "gateway_check": "拒绝：路径租户与令牌不一致",
            "db_layer": "未访问目标业务数据，拒绝事件已记入审计库",
            "audit_ref": f"#{audit_ev['seq_no']} ({audit_ev['event_hash'][:10]}…)",
            "notes": notes,
        })
        raise HTTPException(
            status_code=403,
            detail=f"跨租户访问已拦截：请求路径属于 {path_tenant_id}，当前令牌属于 {token_tid}",
        )

    # 查询租户主状态、限流阈值与服务订购状态
    with admin_conn() as conn, conn.cursor() as cur:
        cur.execute("SELECT tenant_name, status, isolation_tier FROM platform_tenant WHERE tenant_id = %s", (path_tenant_id,))
        tenant = cur.fetchone()
        if not tenant:
            raise HTTPException(status_code=404, detail=f"租户 {path_tenant_id} 不存在")
        if tenant["status"] == "Frozen":
            audit_ev = append_audit(
                tenant_id=path_tenant_id,
                actor_id=claims["sub"],
                actor_name=claims["name"],
                action="FROZEN_TENANT_BLOCKED",
                target=request.url.path,
                outcome="DENIED",
                detail=f"租户 {tenant['tenant_name']} 已冻结，请求在网关层拦截",
                request_id=req_id,
            )
            record_xray({
                "request_id": req_id,
                "path": request.url.path,
                "method": request.method,
                "status": 403,
                "tenant_id": path_tenant_id,
                "actor": claims["name"],
                "actor_id": claims["sub"],
                "role": claims["role"],
                "service_id": service_id,
                "delivery_mode": "-",
                "service_pid": os.getpid(),
                "gateway_check": "拒绝：租户已冻结",
                "db_layer": "未访问目标业务数据，拒绝事件已记入审计库",
                "audit_ref": f"#{audit_ev['seq_no']} ({audit_ev['event_hash'][:10]}…)",
                "notes": notes,
            })
            raise HTTPException(status_code=403, detail=f"租户 {tenant['tenant_name']} 已被冻结，所有在线请求均被拦截")

        if tenant["status"] != "Active":
            raise HTTPException(status_code=403, detail=f"租户当前状态为 {tenant['status']}，暂不可访问")

        cur.execute(
            "SELECT api_qps_limit FROM tenant_quota WHERE tenant_id = %s AND is_active = TRUE ORDER BY quota_id DESC LIMIT 1",
            (path_tenant_id,),
        )
        qrow = cur.fetchone()
        rl_max = int(qrow["api_qps_limit"]) if qrow else config.RATE_LIMIT_DEFAULT_MAX

        # 核心改造：每次业务请求均以数据库最新成员授权为准（无需等待 JWT 过期即可生效）
        eff = resolve_effective_authz(cur, claims["sub"], path_tenant_id)
        if not eff:
            audit_ev = append_audit(
                tenant_id=path_tenant_id,
                actor_id=claims["sub"],
                actor_name=claims["name"],
                action="MEMBERSHIP_REVOKED_DENIED",
                target=request.url.path,
                outcome="DENIED",
                detail=f"成员 {claims['sub']} 在租户 {path_tenant_id} 的授权已停用或不存在",
                request_id=req_id,
            )
            record_xray({
                "request_id": req_id,
                "path": request.url.path,
                "method": request.method,
                "status": 403,
                "tenant_id": path_tenant_id,
                "actor": claims["name"],
                "actor_id": claims["sub"],
                "role": claims["role"],
                "service_id": service_id,
                "delivery_mode": "-",
                "service_pid": os.getpid(),
                "gateway_check": "拒绝：成员授权已停用或失效",
                "db_layer": "未抵达目标服务",
                "audit_ref": f"#{audit_ev['seq_no']} ({audit_ev['event_hash'][:10]}…)",
                "notes": notes,
            })
            raise HTTPException(status_code=403, detail="您在该租户的成员授权已停用或失效")

        if enforce_subscription and service_id:
            if service_id not in eff["effective_services"]:
                cur.execute("SELECT provider_platform FROM service_catalog_item WHERE service_id = %s", (service_id,))
                cat_row = cur.fetchone()
                prov = cat_row["provider_platform"] if cat_row else None
                audit_ev = append_audit(
                    tenant_id=path_tenant_id,
                    actor_id=claims["sub"],
                    actor_name=eff["display_name"],
                    action="SERVICE_RBAC_DENIED",
                    target=f"{path_tenant_id}/{service_id}",
                    outcome="DENIED",
                    detail=f"角色 {eff['role_code']} 或成员授权无权访问服务 {service_id}",
                    request_id=req_id,
                )
                record_xray({
                    "request_id": req_id,
                    "path": request.url.path,
                    "method": request.method,
                    "status": 403,
                    "tenant_id": path_tenant_id,
                    "actor": eff["display_name"],
                    "actor_id": claims["sub"],
                    "role": eff["role_code"],
                    "service_id": service_id,
                    "provider_platform": prov,
                    "delivery_mode": "-",
                    "service_pid": os.getpid(),
                    "gateway_check": f"拒绝：无权访问服务 {service_id}",
                    "db_layer": "未抵达目标服务",
                    "audit_ref": f"#{audit_ev['seq_no']} ({audit_ev['event_hash'][:10]}…)",
                    "notes": notes,
                })
                raise HTTPException(status_code=403, detail=f"当前角色或成员授权无权操作服务（{service_id}）")
            if expected_mode:
                cur.execute(
                    "SELECT delivery_mode FROM tenant_subscription WHERE tenant_id = %s AND service_id = %s AND status = 'Ready'",
                    (path_tenant_id, service_id),
                )
                srow = cur.fetchone()
                if not srow or srow["delivery_mode"] != expected_mode:
                    raise HTTPException(status_code=403, detail=f"服务 {service_id} 当前交付模式与接口要求（模式 {expected_mode}）不匹配")

    if enforce_rate_limit:
        allowed, cur_cnt = check_and_consume_rate_limit(path_tenant_id, rl_max)
        if not allowed:
            audit_ev = append_audit(
                tenant_id=path_tenant_id,
                actor_id=claims["sub"],
                actor_name=claims["name"],
                action="RATE_LIMIT_EXCEEDED",
                target=request.url.path,
                outcome="THROTTLED_429",
                detail=f"窗口内请求达 {cur_cnt}/{rl_max}，网关返回 429 限流（不影响其他租户）",
                request_id=req_id,
            )
            record_xray({
                "request_id": req_id,
                "path": request.url.path,
                "method": request.method,
                "status": 429,
                "tenant_id": path_tenant_id,
                "actor": claims["name"],
                "actor_id": claims["sub"],
                "role": claims["role"],
                "service_id": service_id,
                "delivery_mode": "-",
                "service_pid": os.getpid(),
                "gateway_check": f"限流拦截 429（{cur_cnt}/{rl_max}）",
                "db_layer": "未访问目标业务数据，拒绝事件已记入审计库",
                "audit_ref": f"#{audit_ev['seq_no']} ({audit_ev['event_hash'][:10]}…)",
                "notes": notes,
            })
            raise HTTPException(
                status_code=429,
                detail=f"触发网关窗口限流（{config.RATE_LIMIT_WINDOW_SEC} 秒内上限 {rl_max} 次），其他租户不受影响",
            )
        notes.append(f"网关窗口计数 {cur_cnt}/{rl_max}")

    # 仅在全部通过后由网关写入可信租户头到请求状态（使用 DB 最新动态授权）
    request.state.trusted_tenant_id = path_tenant_id
    return VerifiedContext(
        request_id=req_id,
        audience="portal",
        user_id=claims["sub"],
        display_name=eff["display_name"],
        role_code=eff["role_code"],
        can_view_sensitive=eff["can_view_sensitive"],
        active_tenant=token_tid,
        org_ids=eff["org_ids"],
        all_orgs=eff["all_orgs"],
        isolation_tier=tenant["isolation_tier"],
        effective_services=list(eff["effective_services"]),
        spoofed_header_detected=spoofed,
        notes=notes,
    )
