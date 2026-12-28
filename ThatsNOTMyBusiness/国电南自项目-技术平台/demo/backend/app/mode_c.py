# -*- coding: utf-8 -*-
"""模式 C（外部接入）原型模拟：直观对比“门户单点跳转”与“网关受控代理”的审计与流量边界。"""
import secrets
from datetime import datetime, timezone

from .audit import append_audit


def simulate_oa_redirect(tenant_id: str, actor_id: str, actor_name: str, request_id: str) -> dict:
    """门户单点跳转（原型模拟）：签发一次性票据，仅记录入口交接审计；后续业务流量不经平台网关。"""
    ticket = "otk_" + secrets.token_urlsafe(12)
    ev = append_audit(
        tenant_id=tenant_id,
        actor_id=actor_id,
        actor_name=actor_name,
        action="MODE_C_SSO_REDIRECT",
        target="svc-oa (门户单点跳转)",
        outcome="HANDOFF",
        detail="已签发一次性跳转票据交接至集团既有 OA；后续业务流量直连目标系统，不经过本平台网关限流与接口审计",
        request_id=request_id,
    )
    return {
        "service_id": "svc-oa",
        "delivery_mode": "C",
        "access_type": "门户单点跳转（原型模拟）",
        "one_time_ticket": ticket,
        "passes_platform_gateway": False,
        "platform_audit_scope": "仅记录入口跳转与身份交接，不记录目标系统内部业务请求",
        "target_url_preview": f"https://oa.group-internal.example/sso?ticket={ticket}",
        "audit_ref": f"#{ev['seq_no']} ({ev['event_hash'][:10]}…)",
        "issued_at": datetime.now(timezone.utc).isoformat(),
    }


def simulate_finance_proxy(tenant_id: str, actor_id: str, actor_name: str, request_id: str, *, can_view_sensitive: bool = True) -> dict:
    """网关受控代理（原型模拟）：流量经平台统一网关限流并记录完整调用审计，按敏感列权限决定金额展示。"""
    ev = append_audit(
        tenant_id=tenant_id,
        actor_id=actor_id,
        actor_name=actor_name,
        action="MODE_C_CONTROLLED_PROXY",
        target="svc-fin (网关受控代理)",
        outcome="PROXIED_OK",
        detail="出入站请求经统一 API 网关核验租户与限流后受控代理至集团财务接口，完整留痕审计",
        request_id=request_id,
    )
    return {
        "service_id": "svc-fin",
        "delivery_mode": "C",
        "access_type": "网关受控代理（原型模拟）",
        "passes_platform_gateway": True,
        "platform_audit_scope": "统一网关核验、限流、调用状态与审计全程留痕",
        "masked": not can_view_sensitive,
        "summary_data": [
            {"period": "2026-Q4", "item": "运维备件预算执行", "amount_wan": 186.4 if can_view_sensitive else "******", "note": "合成演示数据"},
            {"period": "2026-Q4", "item": "技改专项已结算", "amount_wan": 92.8 if can_view_sensitive else "******", "note": "合成演示数据"},
        ],
        "audit_ref": f"#{ev['seq_no']} ({ev['event_hash'][:10]}…)",
        "fetched_at": datetime.now(timezone.utc).isoformat(),
    }


def simulate_cross_platform_proxy(
    *,
    tenant_id: str,
    service_id: str,
    service_name: str,
    provider_platform: str,
    actor_id: str,
    actor_name: str,
    role_code: str,
    isolation_tier: str,
    all_orgs: bool,
    org_ids: list[str],
    org_names: list[str],
    request_id: str,
    window_used: int,
    window_limit: int,
    api_usage_recorded: bool = False,
) -> dict:
    """跨平台（数据平台 / 人工智能平台）多租户治理契约验证（原型不连接下游专业引擎）。"""
    is_ai = provider_platform == "人工智能平台"
    action = "MODE_C_AI_PLATFORM_PROXY" if is_ai else "MODE_C_DATA_PLATFORM_PROXY"
    ev = append_audit(
        tenant_id=tenant_id,
        actor_id=actor_id,
        actor_name=actor_name,
        action=action,
        target=f"{service_id} ({provider_platform})",
        outcome="VERIFIED_NO_DOWNSTREAM",
        detail=f"平台侧多租户治理核验通过（{provider_platform} · 窗口 {window_used}/{window_limit}），原型未实际调用下游专业引擎",
        request_id=request_id,
    )
    if all_orgs:
        org_scope_label = "本租户全部授权场站"
    elif org_names:
        org_scope_label = "、".join(org_names)
    elif org_ids:
        org_scope_label = "、".join(org_ids)
    else:
        org_scope_label = "未分配场站"

    if is_ai:
        engine_scope = "模型训练、推理加速、提示词与智能体编排由人工智能平台独立负责"
        data_boundary_contract = "正式接入后，知识库与向量检索须按 tenant_id 及获授权场站范围过滤，避免跨租户召回"
        token_contract = "生产环境按模型实际返回 Token 计数限流；当前演示未接入模型引擎，无 Token 消耗"
    else:
        engine_scope = "数据采集清洗、时序存储（如 IoTDB）、分析引擎（如 Doris）与指标计算由数据平台独立负责"
        data_boundary_contract = "正式接入后，时序与分析查询须依据 tenant_id 与获授权场站范围路由，禁止无上下文直查"
        token_contract = None

    return {
        "service_id": service_id,
        "service_name": service_name,
        "provider_platform": provider_platform,
        "delivery_mode": "C",
        "access_type": "受控代理（访问检查）",
        "boundary": {
            "provider_platform": provider_platform,
            "platform_role": "技术平台：负责统一租户与组织标识、入口鉴权、订购授权、限流与审计",
            "peer_platform_role": engine_scope,
            "downstream_called": False,
        },
        "verified_checks": [
            {"item": "网关令牌验签与受众校验", "status": "PASS", "detail": "业务门户凭证校验通过（本接口为 GET 只读查询，CSRF 校验仅对写操作执行）"},
            {"item": "路径租户与当前凭证一致", "status": "PASS", "detail": f"路径 {tenant_id} 与当前登录单位一致"},
            {"item": "租户状态与服务订购有效", "status": "PASS", "detail": f"{tenant_id} 运行中 · {service_id} 已就绪"},
            {"item": "成员授权与角色范围", "status": "PASS", "detail": f"角色 {role_code} 已获实时授权"},
            {"item": "近 10 秒请求数", "status": "PASS", "detail": f"当前 {window_used} / {window_limit} 次/10秒"},
        ],
        "context_preview": {
            "preview_only": True,
            "note": "仅作预览，尚未实现出站签名与下游服务接入",
            "tenant_id": tenant_id,
            "isolation_tier": isolation_tier,
            "role_code": role_code,
            "all_orgs": all_orgs,
            "org_scope_label": org_scope_label,
            "data_boundary_contract": data_boundary_contract,
            "token_metering_contract": token_contract,
        },
        "audit_and_metering": {
            "request_id": request_id,
            "audit_action": action,
            "audit_ref": f"#{ev['seq_no']} ({ev['event_hash'][:10]}…)",
            "audit_outcome": "平台检查通过，未调用下游",
            "api_usage_recorded": api_usage_recorded,
            "token_usage_simulated": False,
            "showback_note": (
                "本次接口调用已计入用量统计；未连接模型引擎，无 Token 消耗"
                if api_usage_recorded
                else "本次用量记录保存失败；未连接模型引擎，无 Token 消耗"
            ),
        },
        "checked_at": datetime.now(timezone.utc).isoformat(),
    }
