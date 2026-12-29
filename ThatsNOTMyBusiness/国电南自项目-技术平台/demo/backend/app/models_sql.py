# -*- coding: utf-8 -*-
"""v2 数据库初始化与真实省份演示基线（严格限定于 tenant_platform_v2，绝不触碰旧版 v1 业务库）。"""
import json
import re
from datetime import datetime, timezone, timedelta
from typing import Any
from fastapi import HTTPException
from . import config
from .db import admin_conn

TENANT_ID_RE = re.compile(r"^[a-z0-9]{10}$")

BASELINE_TENANT_IDS = (
    "js01000000", "js01ne0001", "js01th0001", "js01ip0001",
    "sd02000000", "sd02ne0001", "sd02th0001",
    "sc03000000", "sc03hy0001", "sc03ne0001",
)
BASELINE_BIZ_TENANTS = (
    "js01ne0001", "js01th0001", "js01ip0001",
    "sd02ne0001", "sd02th0001",
    "sc03hy0001", "sc03ne0001",
)


def tenant_schema_name(tenant_id: str) -> str:
    if not TENANT_ID_RE.match(tenant_id):
        raise ValueError(f"非法租户编码: {tenant_id}")
    return f"t_{tenant_id}"


def assert_v2_database(cur) -> None:
    """在任何建表、初始化、同步或重置操作前强制核验目标库为 tenant_platform_v2。"""
    cur.execute("SELECT current_database() AS db")
    db = cur.fetchone()["db"]
    if db != config.EXPECTED_V2_DB:
        raise RuntimeError(f"拒绝写入非 v2 演示业务库：当前为 {db}，预期 {config.EXPECTED_V2_DB}")


def assert_audit_database(cur) -> None:
    """在任何审计库建表或授权变更前强制核验目标库为 tenant_audit。"""
    cur.execute("SELECT current_database() AS db")
    db = cur.fetchone()["db"]
    if db != config.EXPECTED_AUDIT_DB:
        raise RuntimeError(f"拒绝修改非审计库权限或结构：当前为 {db}，预期 {config.EXPECTED_AUDIT_DB}")


CONTROL_DDL = """
CREATE TABLE IF NOT EXISTS resource_pool (
    pool_id        TEXT PRIMARY KEY,
    pool_name      TEXT NOT NULL,
    region_code    TEXT NOT NULL,
    tier_scope     TEXT NOT NULL,
    safe_cpu_limit NUMERIC(8,2) NOT NULL,
    description    TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS platform_tenant (
    tenant_id            TEXT PRIMARY KEY,
    tenant_name          TEXT NOT NULL,
    parent_id            TEXT REFERENCES platform_tenant(tenant_id),
    level                SMALLINT NOT NULL CHECK (level IN (1, 2)),
    region_code          TEXT NOT NULL,
    industry_code        TEXT NOT NULL,
    cost_center          TEXT NOT NULL,
    pool_id              TEXT REFERENCES resource_pool(pool_id),
    trust_class          TEXT NOT NULL CHECK (trust_class IN ('A', 'B')),
    isolation_tier       TEXT NOT NULL CHECK (isolation_tier IN ('L0', 'L1', 'L2', 'L3')),
    self_managed_enabled BOOLEAN NOT NULL DEFAULT FALSE,
    status               TEXT NOT NULL CHECK (status IN ('Pending','Provisioning','Active','Updating','Frozen','Decommissioning','Archived')),
    version              INTEGER NOT NULL DEFAULT 1,
    created_at           TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at           TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS reserved_tenant_ids (
    tenant_id   TEXT PRIMARY KEY,
    note        TEXT NOT NULL DEFAULT '历史已分配编码永久保留',
    reserved_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS demo_orgs (
    org_id    TEXT PRIMARY KEY,
    tenant_id TEXT NOT NULL REFERENCES platform_tenant(tenant_id),
    org_name  TEXT NOT NULL,
    org_type  TEXT NOT NULL DEFAULT '场站'
);

CREATE TABLE IF NOT EXISTS tenant_score (
    score_id       BIGSERIAL PRIMARY KEY,
    tenant_id      TEXT NOT NULL REFERENCES platform_tenant(tenant_id),
    b_score        SMALLINT NOT NULL CHECK (b_score BETWEEN 1 AND 5),
    d_score        SMALLINT NOT NULL CHECK (d_score BETWEEN 1 AND 5),
    r_score        SMALLINT NOT NULL CHECK (r_score BETWEEN 1 AND 5),
    s_score        SMALLINT NOT NULL CHECK (s_score BETWEEN 1 AND 5),
    total_score    SMALLINT NOT NULL,
    veto_flags     TEXT[] NOT NULL DEFAULT '{}',
    resulting_tier TEXT NOT NULL,
    evaluated_at   TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS quota_template (
    template_id      TEXT PRIMARY KEY,
    template_name    TEXT NOT NULL,
    tier_ref         TEXT NOT NULL CHECK (tier_ref IN ('L0','L1','L2','L3')),
    industry_code    TEXT NOT NULL,
    cpu_limit        NUMERIC(8,2) NOT NULL,
    api_window_limit INTEGER NOT NULL,
    instance_limit   INTEGER NOT NULL,
    memory_gb        INTEGER NOT NULL,
    storage_gb       INTEGER NOT NULL,
    quota_items_json JSONB NOT NULL DEFAULT '{}'::jsonb
);

CREATE TABLE IF NOT EXISTS tenant_quota (
    quota_id         BIGSERIAL PRIMARY KEY,
    tenant_id        TEXT NOT NULL REFERENCES platform_tenant(tenant_id),
    template_id      TEXT,
    cpu_limit        NUMERIC(8,2) NOT NULL,
    cpu_request      NUMERIC(8,2) NOT NULL DEFAULT 2.0,
    cpu_usage_sample NUMERIC(8,2) NOT NULL DEFAULT 0.6,
    api_qps_limit    INTEGER NOT NULL,
    instance_limit   INTEGER NOT NULL DEFAULT 2,
    quota_items_json JSONB NOT NULL DEFAULT '{}'::jsonb,
    version          INTEGER NOT NULL DEFAULT 1,
    is_active        BOOLEAN NOT NULL DEFAULT TRUE,
    expire_at        TIMESTAMPTZ,
    effective_from   TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS schema_migrations (
    migration_id TEXT PRIMARY KEY,
    applied_at   TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS service_catalog_item (
    service_id               TEXT PRIMARY KEY,
    service_name             TEXT NOT NULL,
    category                 TEXT NOT NULL,
    service_kind             TEXT NOT NULL DEFAULT '业务应用',
    provider_platform        TEXT NOT NULL DEFAULT '技术平台',
    provision_class          TEXT NOT NULL DEFAULT 'shared',
    supported_delivery_modes TEXT[] NOT NULL,
    available_modes          TEXT[] NOT NULL,
    default_mode             TEXT NOT NULL CHECK (default_mode IN ('A','B','C')),
    min_isolation_tier       TEXT NOT NULL CHECK (min_isolation_tier IN ('L0','L1','L2','L3')),
    lazy_provision_enabled   BOOLEAN NOT NULL DEFAULT FALSE,
    is_mandatory             BOOLEAN NOT NULL DEFAULT FALSE,
    is_sensitive             BOOLEAN NOT NULL DEFAULT FALSE,
    cpu_footprint            NUMERIC(6,2) NOT NULL DEFAULT 0,
    dependencies_json        JSONB NOT NULL DEFAULT '[]'::jsonb,
    quota_footprint_json     JSONB NOT NULL DEFAULT '{}'::jsonb,
    mode_c_access            TEXT,
    implementation_type      TEXT NOT NULL DEFAULT 'REAL',
    description              TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS tenant_subscription (
    subscription_id TEXT PRIMARY KEY,
    tenant_id       TEXT NOT NULL REFERENCES platform_tenant(tenant_id),
    service_id      TEXT NOT NULL REFERENCES service_catalog_item(service_id),
    delivery_mode   TEXT NOT NULL CHECK (delivery_mode IN ('A','B','C')),
    status          TEXT NOT NULL CHECK (status IN ('Pending','Provisioning','PendingOps','Ready','Failed','Suspended','Unsubscribed')),
    runtime_state   TEXT NOT NULL DEFAULT 'NotApplicable',
    suspend_reason  TEXT,
    config_json     JSONB NOT NULL DEFAULT '{}'::jsonb,
    version         INTEGER NOT NULL DEFAULT 1,
    last_error      TEXT,
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (tenant_id, service_id)
);

CREATE TABLE IF NOT EXISTS tenant_change_request (
    request_id      TEXT PRIMARY KEY,
    tenant_id       TEXT NOT NULL REFERENCES platform_tenant(tenant_id),
    action_type     TEXT NOT NULL CHECK (action_type IN ('subscribe','unsubscribe','quota_change')),
    decision_class  TEXT NOT NULL CHECK (decision_class IN ('LIGHT','HEAVY')),
    reason_codes    TEXT[] NOT NULL DEFAULT '{}',
    payload_json    JSONB NOT NULL,
    status          TEXT NOT NULL CHECK (status IN ('PendingApproval','PendingOps','Approved','Completed','Rejected','Cancelled')),
    ops_ticket_no   TEXT,
    applicant_id    TEXT NOT NULL,
    applicant_name  TEXT NOT NULL,
    approver_id     TEXT,
    approver_name   TEXT,
    decision_note   TEXT,
    idempotency_key TEXT UNIQUE,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    completed_at    TIMESTAMPTZ
);

CREATE TABLE IF NOT EXISTS tenant_lifecycle_event (
    event_id   BIGSERIAL PRIMARY KEY,
    tenant_id  TEXT NOT NULL REFERENCES platform_tenant(tenant_id),
    stage      TEXT NOT NULL,
    step_name  TEXT NOT NULL,
    from_state TEXT,
    to_state   TEXT,
    detail     TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS demo_users (
    user_id            TEXT PRIMARY KEY,
    display_name       TEXT NOT NULL,
    title              TEXT NOT NULL,
    department         TEXT NOT NULL DEFAULT '',
    audience           TEXT NOT NULL CHECK (audience IN ('admin', 'portal')),
    role_code          TEXT NOT NULL,
    default_tenant     TEXT,
    can_view_sensitive BOOLEAN NOT NULL DEFAULT FALSE,
    is_demo_preset     BOOLEAN NOT NULL DEFAULT FALSE
);

CREATE TABLE IF NOT EXISTS demo_memberships (
    user_id            TEXT NOT NULL REFERENCES demo_users(user_id),
    tenant_id          TEXT NOT NULL REFERENCES platform_tenant(tenant_id),
    role_code          TEXT NOT NULL,
    org_ids            TEXT[] NOT NULL DEFAULT '{}',
    all_orgs           BOOLEAN NOT NULL DEFAULT FALSE,
    can_view_sensitive BOOLEAN NOT NULL DEFAULT FALSE,
    enabled            BOOLEAN NOT NULL DEFAULT TRUE,
    authz_version      INTEGER NOT NULL DEFAULT 1,
    PRIMARY KEY (user_id, tenant_id)
);

CREATE TABLE IF NOT EXISTS member_service_grant (
    tenant_id  TEXT NOT NULL REFERENCES platform_tenant(tenant_id),
    user_id    TEXT NOT NULL REFERENCES demo_users(user_id),
    service_id TEXT NOT NULL REFERENCES service_catalog_item(service_id),
    PRIMARY KEY (tenant_id, user_id, service_id)
);

CREATE TABLE IF NOT EXISTS metering_records (
    record_id      BIGSERIAL PRIMARY KEY,
    tenant_id      TEXT NOT NULL REFERENCES platform_tenant(tenant_id),
    service_id     TEXT NOT NULL,
    api_calls      INTEGER NOT NULL DEFAULT 0,
    mode_b_seconds NUMERIC(10,2) NOT NULL DEFAULT 0,
    recorded_at    TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
"""

AUDIT_DDL = """
CREATE TABLE IF NOT EXISTS audit_events (
    event_id   BIGSERIAL PRIMARY KEY,
    seq_no     BIGINT NOT NULL,
    tenant_id  TEXT NOT NULL,
    actor_id   TEXT NOT NULL,
    actor_name TEXT NOT NULL,
    action     TEXT NOT NULL,
    target     TEXT NOT NULL,
    outcome    TEXT NOT NULL,
    detail     TEXT NOT NULL,
    request_id TEXT NOT NULL,
    prev_hash  TEXT NOT NULL,
    event_hash TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (tenant_id, seq_no)
);
"""


def _apply_rls_policy(cur, schema: str, table: str) -> None:
    cur.execute(f'ALTER TABLE "{schema}".{table} ENABLE ROW LEVEL SECURITY')
    cur.execute(f'ALTER TABLE "{schema}".{table} FORCE ROW LEVEL SECURITY')
    cur.execute(f'DROP POLICY IF EXISTS p_tenant_org_iso ON "{schema}".{table}')
    cur.execute(
        f"""
        CREATE POLICY p_tenant_org_iso ON "{schema}".{table}
        FOR ALL
        USING (
            tenant_id = current_setting('app.tenant_id', true)
            AND (
                current_setting('app.org_ids', true) = '*'
                OR org_id = ANY(string_to_array(COALESCE(current_setting('app.org_ids', true), ''), ','))
            )
        )
        WITH CHECK (
            tenant_id = current_setting('app.tenant_id', true)
            AND (
                current_setting('app.org_ids', true) = '*'
                OR org_id = ANY(string_to_array(COALESCE(current_setting('app.org_ids', true), ''), ','))
            )
        )
        """
    )
    cur.execute(f'GRANT SELECT, INSERT, UPDATE ON "{schema}".{table} TO {config.PG_BIZ_USER}')


def ensure_tenant_business_schema(cur, tenant_id: str) -> str:
    """创建租户独立 Schema 与两张受 FORCE RLS 保护的真实业务表（work_orders 与 equipment_assets）。"""
    schema = tenant_schema_name(tenant_id)
    cur.execute(f'CREATE SCHEMA IF NOT EXISTS "{schema}"')
    cur.execute(f'GRANT USAGE ON SCHEMA "{schema}" TO {config.PG_BIZ_USER}')
    cur.execute(
        f"""
        CREATE TABLE IF NOT EXISTS "{schema}".work_orders (
            order_id      TEXT PRIMARY KEY,
            tenant_id     TEXT NOT NULL,
            org_id        TEXT NOT NULL,
            org_name      TEXT NOT NULL,
            asset_id      TEXT,
            title         TEXT NOT NULL,
            description   TEXT NOT NULL DEFAULT '',
            device_code   TEXT NOT NULL,
            status        TEXT NOT NULL DEFAULT '待处理',
            assignee      TEXT NOT NULL,
            contact_phone TEXT NOT NULL,
            quote_amount  NUMERIC(12,2) NOT NULL,
            version       INTEGER NOT NULL DEFAULT 1,
            created_at    TIMESTAMPTZ NOT NULL DEFAULT NOW()
        )
        """
    )
    cur.execute(f'ALTER TABLE "{schema}".work_orders ADD COLUMN IF NOT EXISTS description TEXT NOT NULL DEFAULT \'\'')
    cur.execute(
        f"""
        CREATE TABLE IF NOT EXISTS "{schema}".equipment_assets (
            asset_id           TEXT PRIMARY KEY,
            tenant_id          TEXT NOT NULL,
            org_id             TEXT NOT NULL,
            org_name           TEXT NOT NULL,
            device_code        TEXT NOT NULL,
            device_name        TEXT NOT NULL,
            device_type        TEXT NOT NULL,
            commissioned_at    TEXT NOT NULL,
            health_status      TEXT NOT NULL DEFAULT '正常',
            last_inspection_at TEXT NOT NULL,
            responsible_person TEXT NOT NULL,
            version            INTEGER NOT NULL DEFAULT 1,
            created_at         TIMESTAMPTZ NOT NULL DEFAULT NOW()
        )
        """
    )
    _apply_rls_policy(cur, schema, "work_orders")
    _apply_rls_policy(cur, schema, "equipment_assets")
    return schema


def migrate_existing_work_order_schemas(cur) -> list[str]:
    """遍历全部已有二级租户业务 Schema（含历史动态/冻结租户），幂等补齐 work_orders.description 列。"""
    cur.execute(
        """
        SELECT t.tenant_id
        FROM platform_tenant t
        JOIN pg_namespace n ON n.nspname = 't_' || t.tenant_id
        JOIN pg_class c ON c.relnamespace = n.oid AND c.relname = 'work_orders' AND c.relkind = 'r'
        WHERE t.level = 2
        ORDER BY t.tenant_id
        """
    )
    upgraded: list[str] = []
    for row in cur.fetchall():
        tid = row["tenant_id"]
        if not TENANT_ID_RE.match(tid):
            continue
        schema = tenant_schema_name(tid)
        cur.execute(f'ALTER TABLE "{schema}".work_orders ADD COLUMN IF NOT EXISTS description TEXT NOT NULL DEFAULT \'\'')
        upgraded.append(schema)
    return upgraded


# 兼容旧引用名
ensure_tenant_work_order_schema = ensure_tenant_business_schema


def init_platform_database_and_seed() -> None:
    """仅初始化并迁移 v2 业务库表结构、权限边界与真实省份基线（不连接审计库）。"""
    with admin_conn(config.PLATFORM_DB) as conn, conn.cursor() as cur:
        assert_v2_database(cur)
        cur.execute(CONTROL_DDL)
        # 幂等补齐 Cancelled 状态约束与 provider_platform 列（兼容已创建的 v2 库）
        cur.execute("ALTER TABLE tenant_change_request DROP CONSTRAINT IF EXISTS tenant_change_request_status_check")
        cur.execute("ALTER TABLE tenant_change_request ADD CONSTRAINT tenant_change_request_status_check CHECK (status IN ('PendingApproval','PendingOps','Approved','Completed','Rejected','Cancelled'))")
        cur.execute("ALTER TABLE service_catalog_item ADD COLUMN IF NOT EXISTS provider_platform TEXT NOT NULL DEFAULT '技术平台'")
        _seed_pools_and_templates(cur, force_reset=False)
        _seed_catalog(cur)
        _seed_tenants_and_users(cur, force_reset=False)
        cur.execute("SELECT COUNT(*) AS cnt FROM tenant_quota")
        if cur.fetchone()["cnt"] == 0:
            _seed_quotas(cur)
        cur.execute("SELECT COUNT(*) AS cnt FROM tenant_subscription")
        if cur.fetchone()["cnt"] == 0:
            _seed_subscriptions(cur)
        cur.execute("SELECT COUNT(*) AS cnt FROM demo_memberships")
        if cur.fetchone()["cnt"] == 0:
            _seed_memberships_and_grants(cur)
        _apply_three_platform_migration(cur)
        for tid in BASELINE_BIZ_TENANTS:
            ensure_tenant_business_schema(cur, tid)
        migrate_existing_work_order_schemas(cur)
        _seed_business_data_if_empty(cur)
        _backfill_preset_work_order_descriptions(cur)
        _apply_anonymize_names_migration(cur)
        cur.execute("SELECT COUNT(*) AS cnt FROM metering_records")
        if cur.fetchone()["cnt"] == 0:
            _seed_metering(cur)
        cur.execute(
            f"REVOKE ALL ON TABLE schema_migrations, resource_pool, platform_tenant, reserved_tenant_ids, tenant_score, quota_template, tenant_quota, service_catalog_item, tenant_subscription, tenant_change_request, tenant_lifecycle_event, demo_users, demo_memberships, member_service_grant, metering_records FROM {config.PG_BIZ_USER}"
        )


def init_audit_database() -> None:
    """初始化独立只增审计库表结构与受限账号权限。"""
    with admin_conn(config.AUDIT_DB) as conn, conn.cursor() as cur:
        assert_audit_database(cur)
        cur.execute(AUDIT_DDL)
        cur.execute("REVOKE ALL ON TABLE audit_events FROM PUBLIC")
        cur.execute(f"REVOKE ALL ON TABLE audit_events FROM {config.PG_AUDIT_USER}")
        cur.execute(f"GRANT SELECT, INSERT ON TABLE audit_events TO {config.PG_AUDIT_USER}")
        cur.execute(f"GRANT USAGE, SELECT ON SEQUENCE audit_events_event_id_seq TO {config.PG_AUDIT_USER}")


def init_databases_and_seed() -> None:
    """初始化 v2 业务库与独立审计库（严格拦截非 v2 库）。"""
    init_platform_database_and_seed()
    init_audit_database()


def reset_demo_business_data() -> None:
    """一键恢复 v2 真实省份基线数据（严格校验库名、永久保留动态编码，绝不触碰审计库与 v1 库）。"""
    with admin_conn(config.PLATFORM_DB) as conn, conn.cursor() as cur:
        assert_v2_database(cur)
        cur.execute("SELECT tenant_id FROM platform_tenant WHERE tenant_id <> ALL(%s)", (list(BASELINE_TENANT_IDS),))
        extras = [r["tenant_id"] for r in cur.fetchall()]
        for tid in extras:
            cur.execute(
                "INSERT INTO reserved_tenant_ids (tenant_id, note) VALUES (%s, '动态演示租户重置保留') ON CONFLICT (tenant_id) DO NOTHING",
                (tid,),
            )
            schema = tenant_schema_name(tid)
            cur.execute(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE')
            for tbl in (
                "metering_records",
                "tenant_change_request",
                "tenant_lifecycle_event",
                "member_service_grant",
                "demo_memberships",
                "tenant_subscription",
                "tenant_quota",
                "tenant_score",
                "demo_orgs",
            ):
                cur.execute(f"DELETE FROM {tbl} WHERE tenant_id = %s", (tid,))
            cur.execute("DELETE FROM platform_tenant WHERE tenant_id = %s", (tid,))

        # 清空并恢复基线租户全部变更单、配额、订购、授权与业务表
        cur.execute("DELETE FROM tenant_change_request")
        cur.execute("DELETE FROM tenant_lifecycle_event")
        cur.execute("DELETE FROM metering_records")
        cur.execute("DELETE FROM member_service_grant")
        cur.execute("DELETE FROM demo_memberships")
        cur.execute("DELETE FROM tenant_subscription")
        cur.execute("DELETE FROM tenant_quota")
        cur.execute("UPDATE platform_tenant SET status = 'Active', updated_at = NOW() WHERE tenant_id = ANY(%s)", (list(BASELINE_TENANT_IDS),))

        _seed_pools_and_templates(cur, force_reset=True)
        _seed_catalog(cur)
        _seed_tenants_and_users(cur, force_reset=True)
        _seed_quotas(cur)
        _seed_subscriptions(cur)
        _seed_memberships_and_grants(cur)
        for tid in BASELINE_BIZ_TENANTS:
            schema = tenant_schema_name(tid)
            cur.execute(f'ALTER TABLE "{schema}".work_orders ADD COLUMN IF NOT EXISTS description TEXT NOT NULL DEFAULT \'\'')
            cur.execute(f'TRUNCATE TABLE "{schema}".work_orders, "{schema}".equipment_assets')
        _seed_assets_and_work_orders(cur)
        _backfill_preset_work_order_descriptions(cur)
        _seed_metering(cur)
        cur.execute(
            "INSERT INTO schema_migrations (migration_id) VALUES ('v2_three_platform_v1'), ('v2_anonymize_names_v1') ON CONFLICT (migration_id) DO NOTHING"
        )


def _seed_pools_and_templates(cur, *, force_reset: bool = False) -> None:
    pools = [
        ("pool-js-l1", "江苏 L1 共享资源池", "JS", "L1", 34.0, "承载江苏新能源与煤电板块 L1 逻辑隔离负载（演示容量）"),
        ("pool-js-l2", "江苏靖江 L2 独占节点池", "JS", "L2", 16.0, "靖江独立电厂物理独占节点池（演示容量）"),
        ("pool-sd-l1", "山东 L1 共享资源池", "SD", "L1", 30.0, "承载山东新能源与煤电板块 L1 共享负载（演示容量）"),
        ("pool-sd-l2", "山东 L2 独占节点池", "SD", "L2", 16.0, "山东高隔离/独立节点独占池（演示容量）"),
        ("pool-sc-l1", "四川 L1 共享资源池", "SC", "L1", 36.0, "承载四川水电与新能源板块 L1 共享负载（演示容量）"),
        ("pool-sc-l2", "四川 L2 独占节点池", "SC", "L2", 16.0, "四川高隔离/独立节点独占池（演示容量）"),
    ]
    pool_conflict = (
        "ON CONFLICT (pool_id) DO UPDATE SET pool_name=EXCLUDED.pool_name, safe_cpu_limit=EXCLUDED.safe_cpu_limit, description=EXCLUDED.description"
        if force_reset
        else "ON CONFLICT (pool_id) DO NOTHING"
    )
    for p in pools:
        cur.execute(
            f"""
            INSERT INTO resource_pool (pool_id, pool_name, region_code, tier_scope, safe_cpu_limit, description)
            VALUES (%s,%s,%s,%s,%s,%s)
            {pool_conflict}
            """,
            p,
        )

    templates = []
    tier_specs = [
        ("L0", 4, 10, 1, 8, 50),
        ("L1", 12, 20, 2, 32, 200),
        ("L2", 16, 30, 4, 64, 500),
        ("L3", 32, 60, 8, 128, 1000),
    ]
    ind_specs = [("NE", "新能源"), ("TH", "煤电"), ("HY", "水电")]
    for tier, cpu, win, inst, mem, sto in tier_specs:
        for ic, iname in ind_specs:
            tid = f"tpl-{tier.lower()}-{ic.lower()}"
            items = {
                "cpu_limit": cpu, "memory_gb": mem, "storage_gb": sto,
                "api_window_limit": win, "instance_limit": inst,
                "max_namespaces": 1 if tier in ("L0", "L1") else 2,
                "token_daily_k": 50 if tier == "L1" else (20 if tier == "L0" else 200),
            }
            templates.append((tid, f"{tier} · {iname}标准模板", tier, ic, cpu, win, inst, mem, sto, json.dumps(items, ensure_ascii=False)))
    tpl_conflict = (
        """ON CONFLICT (template_id) DO UPDATE SET
                template_name=EXCLUDED.template_name, cpu_limit=EXCLUDED.cpu_limit,
                api_window_limit=EXCLUDED.api_window_limit, quota_items_json=EXCLUDED.quota_items_json"""
        if force_reset
        else "ON CONFLICT (template_id) DO NOTHING"
    )
    for t in templates:
        cur.execute(
            f"""
            INSERT INTO quota_template
            (template_id, template_name, tier_ref, industry_code, cpu_limit, api_window_limit, instance_limit, memory_gb, storage_gb, quota_items_json)
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s::jsonb)
            {tpl_conflict}
            """,
            t,
        )


def _seed_catalog(cur) -> None:
    # 13 项目录服务：技术平台 7 / 数据平台 3 / 人工智能平台 1 / 既有及外部系统 2
    items = [
        ("svc-portal", "业务门户", "默认必选", "平台共性", "技术平台", "mandatory", ["A"], ["A"], "A", "L0", False, True, False, 0.1, [], {}, None, "REAL", "进入本单位工作台，查看可用应用和待办事项。"),
        ("svc-todo", "待办事项", "默认必选", "平台共性", "技术平台", "mandatory", ["A"], ["A"], "A", "L0", False, True, False, 0.1, [], {}, None, "REAL", "汇总待处理的工单与服务变更申请。"),
        ("svc-flow", "流程与消息", "公共支撑", "公共支撑", "技术平台", "shared", ["A"], ["A"], "A", "L1", False, False, False, 0.2, [], {}, None, "HYBRID", "支撑检修工单流程流转，消息通知采用模拟方式。"),
        ("svc-asset", "设备档案", "生产管理", "业务应用", "技术平台", "shared", ["A"], ["A"], "A", "L1", False, False, False, 0.4, [], {}, None, "REAL", "登记和查询场站设备，查看设备状态、投运日期与责任人。"),
        ("svc-maint", "检修工单", "生产管理", "业务应用", "技术平台", "shared", ["A", "B"], ["A"], "A", "L1", False, False, False, 1.0, ["svc-asset", "svc-flow"], {}, None, "REAL", "创建检修工单，跟踪处理进度与验收结果，按角色脱敏敏感字段。"),
        ("svc-defects", "工单统计", "安全生产", "业务应用", "技术平台", "shared", ["A"], ["A"], "A", "L1", False, False, False, 0.5, ["svc-maint"], {}, None, "REAL", "按场站统计授权范围内的工单数量、已完成数与完成率。"),
        ("svc-legacy", "燃料管理", "存量系统", "业务应用", "技术平台", "regular_dedicated", ["B"], ["B"], "B", "L1", False, False, False, 2.0, [], {"dedicated_db": False}, None, "SIMULATED", "演示既有单体燃料系统按租户独立部署的托管方式。"),
        ("svc-recalc", "测点批量复算", "生产分析", "业务应用", "数据平台", "regular_dedicated", ["B"], ["B"], "B", "L1", True, False, False, 4.0, [], {"dedicated_db": False}, None, "REAL", "批量处理模拟测点数据，查看异常测点数量与计算耗时。"),
        ("svc-scenario", "发电出力情景推演", "重型分析", "业务应用", "数据平台", "heavy_dedicated", ["B"], ["B"], "B", "L2", True, False, False, 6.0, [], {"dedicated_db": True}, None, "HYBRID", "演示重型分析服务的开通审批流程，需由运维准备独立数据库。"),
        ("svc-data-query", "数据查询服务", "数据服务", "跨平台能力", "数据平台", "external", ["C"], ["C"], "C", "L1", False, False, False, 0.0, [], {}, "proxy", "HYBRID", "检查当前账号的数据访问权限并预览授权场站范围（未连接下游引擎）。"),
        ("svc-ai-assist", "智能推理与知识检索", "智能服务", "跨平台能力", "人工智能平台", "external", ["C"], ["C"], "C", "L1", False, False, False, 0.0, [], {}, "proxy", "HYBRID", "检查服务访问权限并预览知识库检索范围（未连接模型引擎）。"),
        ("svc-oa", "集团办公系统（OA）", "既有系统", "外部应用", "既有及外部系统", "external", ["C"], ["C"], "C", "L0", False, False, False, 0.0, [], {}, "redirect", "SIMULATED", "演示从业务门户单点跳转至集团既有办公系统的过程。"),
        ("svc-fin", "集团财务查询", "经营管理", "外部应用", "既有及外部系统", "external", ["C"], ["C"], "C", "L1", False, False, True, 0.0, [], {}, "proxy", "HYBRID", "查看预算执行与结算摘要（演示样例数据），金额按角色脱敏。"),
    ]
    for it in items:
        cur.execute(
            """
            INSERT INTO service_catalog_item
            (service_id, service_name, category, service_kind, provider_platform, provision_class,
             supported_delivery_modes, available_modes, default_mode, min_isolation_tier,
             lazy_provision_enabled, is_mandatory, is_sensitive, cpu_footprint,
             dependencies_json, quota_footprint_json, mode_c_access, implementation_type, description)
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s::jsonb,%s::jsonb,%s,%s,%s)
            ON CONFLICT (service_id) DO UPDATE SET
                service_name=EXCLUDED.service_name, category=EXCLUDED.category,
                service_kind=EXCLUDED.service_kind, provider_platform=EXCLUDED.provider_platform,
                provision_class=EXCLUDED.provision_class,
                supported_delivery_modes=EXCLUDED.supported_delivery_modes,
                available_modes=EXCLUDED.available_modes, default_mode=EXCLUDED.default_mode,
                min_isolation_tier=EXCLUDED.min_isolation_tier,
                lazy_provision_enabled=EXCLUDED.lazy_provision_enabled,
                is_mandatory=EXCLUDED.is_mandatory, is_sensitive=EXCLUDED.is_sensitive,
                cpu_footprint=EXCLUDED.cpu_footprint, dependencies_json=EXCLUDED.dependencies_json,
                quota_footprint_json=EXCLUDED.quota_footprint_json, mode_c_access=EXCLUDED.mode_c_access,
                implementation_type=EXCLUDED.implementation_type, description=EXCLUDED.description
            """,
            (
                it[0], it[1], it[2], it[3], it[4], it[5],
                it[6], it[7], it[8], it[9],
                it[10], it[11], it[12], it[13],
                json.dumps(it[14]), json.dumps(it[15]), it[16], it[17], it[18],
            ),
        )


def _apply_three_platform_migration(cur) -> None:
    """一次性增量迁移：为存量 v2 库平滑补齐跨平台服务订购与符合条件的基线成员授权，绝不覆盖后续主动退订或撤权。"""
    cur.execute("SELECT 1 FROM schema_migrations WHERE migration_id = 'v2_three_platform_v1'")
    if cur.fetchone():
        return
    cur.execute("SELECT 1 FROM platform_tenant WHERE tenant_id = 'js01ne0001'")
    if cur.fetchone():
        for sid in ("svc-data-query", "svc-ai-assist"):
            cur.execute(
                """
                INSERT INTO tenant_subscription (subscription_id, tenant_id, service_id, delivery_mode, status, runtime_state)
                VALUES (%s, 'js01ne0001', %s, 'C', 'Ready', 'External')
                ON CONFLICT (tenant_id, service_id) DO NOTHING
                """,
                (f"sub-js01ne0001-{sid.replace('svc-', '')}", sid),
            )
        cur.execute(
            """
            SELECT user_id FROM demo_memberships
            WHERE tenant_id = 'js01ne0001'
              AND user_id IN ('u-js-admin', 'u-expert')
              AND enabled = TRUE
              AND role_code IN ('l1_tenant_admin', 'l2_tenant_admin', 'group_expert')
            """
        )
        eligible_users = [r["user_id"] for r in cur.fetchall()]
        for uid in eligible_users:
            for sid in ("svc-data-query", "svc-ai-assist"):
                cur.execute(
                    "INSERT INTO member_service_grant (tenant_id, user_id, service_id) VALUES ('js01ne0001', %s, %s) ON CONFLICT DO NOTHING",
                    (uid, sid),
                )
    cur.execute(
        "INSERT INTO schema_migrations (migration_id) VALUES ('v2_three_platform_v1') ON CONFLICT (migration_id) DO NOTHING"
    )


def _apply_anonymize_names_migration(cur) -> None:
    """一次性增量迁移：将基线人物姓名统一替换为角色指代标识（保留真实地名与电厂名称）。"""
    cur.execute("SELECT 1 FROM schema_migrations WHERE migration_id = 'v2_anonymize_names_v1'")
    if cur.fetchone():
        return
    user_display_map = {
        "u-super": "管理员A",
        "u-auditor": "审计员A",
        "u-js-admin": "管理员B",
        "u-jj-admin": "管理员C",
        "u-rd-ops": "用户A",
        "u-expert": "用户B",
        "u-js-tech1": "用户C",
        "u-js-tech2": "用户D",
        "u-jj-ops1": "用户E",
    }
    for uid, new_name in user_display_map.items():
        cur.execute("UPDATE demo_users SET display_name = %s WHERE user_id = %s", (new_name, uid))

    old_to_new = [
        ("陈志远", "管理员A"),
        ("林若兰", "审计员A"),
        ("周明远", "管理员B"),
        ("李建国", "管理员C"),
        ("王海峰", "用户A"),
        ("张晓燕", "用户B"),
        ("赵敏", "用户C"),
        ("孙涛", "用户D"),
        ("吴强", "用户E"),
        ("李明", "用户F"),
        ("吴刚", "用户G"),
        ("钱伟", "用户H"),
        ("周勇", "用户I"),
        ("陈涛", "用户J"),
        ("杨磊", "用户K"),
    ]
    for tid in BASELINE_BIZ_TENANTS:
        schema = tenant_schema_name(tid)
        for old_name, new_name in old_to_new:
            cur.execute(
                f'UPDATE "{schema}".equipment_assets SET responsible_person = %s WHERE responsible_person = %s',
                (new_name, old_name),
            )
            cur.execute(
                f'UPDATE "{schema}".work_orders SET assignee = %s WHERE assignee = %s',
                (new_name, old_name),
            )
    for old_name, new_name in old_to_new:
        cur.execute(
            "UPDATE tenant_change_request SET applicant_name = %s WHERE applicant_name = %s",
            (new_name, old_name),
        )
        cur.execute(
            "UPDATE tenant_change_request SET approver_name = %s WHERE approver_name = %s",
            (new_name, old_name),
        )
    cur.execute(
        "INSERT INTO schema_migrations (migration_id) VALUES ('v2_anonymize_names_v1') ON CONFLICT (migration_id) DO NOTHING"
    )


def _seed_tenants_and_users(cur, *, force_reset: bool = False) -> None:
    tenants = [
        ("js01000000", "江苏省公司", None, 1, "JS", "ALL", "CC-JS01", None, "A", "L1", True, "Active"),
        ("js01ne0001", "江苏新能源板块", "js01000000", 2, "JS", "NE", "CC-JS01-NE", "pool-js-l1", "A", "L1", False, "Active"),
        ("js01th0001", "江苏煤电板块", "js01000000", 2, "JS", "TH", "CC-JS01-TH", "pool-js-l1", "A", "L1", False, "Active"),
        ("js01ip0001", "靖江独立电厂", "js01000000", 2, "JS", "TH", "CC-JS01-JJ", "pool-js-l2", "A", "L2", True, "Active"),
        ("sd02000000", "山东省公司", None, 1, "SD", "ALL", "CC-SD02", None, "A", "L1", True, "Active"),
        ("sd02ne0001", "山东新能源板块", "sd02000000", 2, "SD", "NE", "CC-SD02-NE", "pool-sd-l1", "A", "L1", False, "Active"),
        ("sd02th0001", "山东煤电板块", "sd02000000", 2, "SD", "TH", "CC-SD02-TH", "pool-sd-l1", "A", "L1", False, "Active"),
        ("sc03000000", "四川省公司", None, 1, "SC", "ALL", "CC-SC03", None, "A", "L1", True, "Active"),
        ("sc03hy0001", "四川水电板块", "sc03000000", 2, "SC", "HY", "CC-SC03-HY", "pool-sc-l1", "A", "L1", False, "Active"),
        ("sc03ne0001", "四川新能源板块", "sc03000000", 2, "SC", "NE", "CC-SC03-NE", "pool-sc-l1", "A", "L1", False, "Active"),
    ]
    tenant_conflict = (
        """ON CONFLICT (tenant_id) DO UPDATE SET
                tenant_name=EXCLUDED.tenant_name,
                parent_id=EXCLUDED.parent_id,
                level=EXCLUDED.level,
                region_code=EXCLUDED.region_code,
                industry_code=EXCLUDED.industry_code,
                cost_center=EXCLUDED.cost_center,
                pool_id=EXCLUDED.pool_id,
                trust_class=EXCLUDED.trust_class,
                isolation_tier=EXCLUDED.isolation_tier,
                self_managed_enabled=EXCLUDED.self_managed_enabled,
                status='Active',
                updated_at=NOW()"""
        if force_reset
        else "ON CONFLICT (tenant_id) DO NOTHING"
    )
    for t in tenants:
        cur.execute(
            f"""
            INSERT INTO platform_tenant
            (tenant_id, tenant_name, parent_id, level, region_code, industry_code,
             cost_center, pool_id, trust_class, isolation_tier, self_managed_enabled, status)
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
            {tenant_conflict}
            """,
            t,
        )

    orgs = [
        ("org-js01ne0001-01", "js01ne0001", "如东海上风电场", "风电场"),
        ("org-js01ne0001-02", "js01ne0001", "盐城大丰风电场", "风电场"),
        ("org-js01th0001-01", "js01th0001", "镇江句容电厂", "火电厂"),
        ("org-js01ip0001-01", "js01ip0001", "靖江电厂本部", "独立电厂"),
        ("org-sd02ne0001-01", "sd02ne0001", "青岛即墨风电场", "风电场"),
        ("org-sd02th0001-01", "sd02th0001", "邹县火电厂", "火电厂"),
        ("org-sc03hy0001-01", "sc03hy0001", "大渡河梯级电站", "水电站"),
        ("org-sc03ne0001-01", "sc03ne0001", "凉山风光互补电站", "新能源场站"),
    ]
    for o in orgs:
        cur.execute(
            "INSERT INTO demo_orgs (org_id, tenant_id, org_name, org_type) VALUES (%s,%s,%s,%s) ON CONFLICT (org_id) DO NOTHING",
            o,
        )

    # 6 个预设演示身份 + 3 个普通目录人员（禁止 login-as；采用角色指代标识，不含个人姓名）
    users = [
        ("u-super", "管理员A", "平台超级管理员", "集团数智底座中心", "admin", "platform_super_admin", None, False, True),
        ("u-auditor", "审计员A", "安全审计员", "集团安全合规部", "admin", "security_auditor", None, False, True),
        ("u-js-admin", "管理员B", "江苏管理员", "江苏省公司信息部", "portal", "l1_tenant_admin", "js01000000", True, True),
        ("u-jj-admin", "管理员C", "靖江电厂管理员", "靖江独立电厂", "portal", "l2_tenant_admin", "js01ip0001", True, True),
        ("u-rd-ops", "用户A", "如东运维员", "如东海上风电场", "portal", "field_operator", "js01ne0001", False, True),
        ("u-expert", "用户B", "跨省专家", "集团生产技术部", "portal", "group_expert", "js01ne0001", True, True),
        ("u-js-tech1", "用户C", "新能源检修专工", "盐城大丰风电场", "portal", "field_operator", "js01ne0001", False, False),
        ("u-js-tech2", "用户D", "生技部值班员", "江苏新能源板块", "portal", "field_operator", "js01ne0001", False, False),
        ("u-jj-ops1", "用户E", "靖江运行专工", "靖江电厂本部", "portal", "field_operator", "js01ip0001", False, False),
    ]
    user_conflict = (
        """ON CONFLICT (user_id) DO UPDATE SET
                display_name=EXCLUDED.display_name, title=EXCLUDED.title,
                department=EXCLUDED.department, is_demo_preset=EXCLUDED.is_demo_preset"""
        if force_reset
        else "ON CONFLICT (user_id) DO NOTHING"
    )
    for u in users:
        cur.execute(
            f"""
            INSERT INTO demo_users
            (user_id, display_name, title, department, audience, role_code, default_tenant, can_view_sensitive, is_demo_preset)
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)
            {user_conflict}
            """,
            u,
        )


def _seed_quotas(cur) -> None:
    quotas = [
        ("js01000000", "tpl-l1-ne", 48, 12.0, 4.2, 100, 6),
        ("js01ne0001", "tpl-l1-ne", 16, 5.8, 1.4, 20, 3),
        ("js01th0001", "tpl-l1-th", 10, 3.8, 0.9, 20, 2),
        ("js01ip0001", "tpl-l2-th", 12, 4.2, 1.8, 20, 2),
        ("sd02000000", "tpl-l1-ne", 30, 8.0, 2.4, 60, 4),
        ("sd02ne0001", "tpl-l1-ne", 12, 1.8, 0.6, 20, 2),
        ("sd02th0001", "tpl-l1-th", 10, 3.8, 1.1, 20, 2),
        ("sc03000000", "tpl-l1-hy", 36, 10.0, 2.9, 80, 5),
        ("sc03hy0001", "tpl-l1-hy", 14, 2.3, 0.8, 30, 2),
        ("sc03ne0001", "tpl-l1-ne", 12, 5.8, 1.2, 20, 2),
    ]
    for tid, tpl, cpu, req, use, win, inst in quotas:
        cur.execute(
            """
            INSERT INTO tenant_quota
            (tenant_id, template_id, cpu_limit, cpu_request, cpu_usage_sample, api_qps_limit, instance_limit, version, is_active)
            VALUES (%s,%s,%s,%s,%s,%s,%s,1,TRUE)
            """,
            (tid, tpl, cpu, req, use, win, inst),
        )


def _seed_subscriptions(cur) -> None:
    sub_map = {
        "js01000000": [("svc-portal", "A", "Running"), ("svc-todo", "A", "Running")],
        "js01ne0001": [
            ("svc-portal", "A", "Running"), ("svc-todo", "A", "Running"),
            ("svc-flow", "A", "Running"), ("svc-asset", "A", "Running"),
            ("svc-maint", "A", "Running"), ("svc-recalc", "B", "Stopped"),
            ("svc-data-query", "C", "External"), ("svc-ai-assist", "C", "External"),
            ("svc-oa", "C", "External"), ("svc-fin", "C", "External"),
        ],
        "js01th0001": [
            ("svc-portal", "A", "Running"), ("svc-todo", "A", "Running"),
            ("svc-flow", "A", "Running"), ("svc-asset", "A", "Running"),
            ("svc-maint", "A", "Running"), ("svc-legacy", "B", "Running"),
        ],
        "js01ip0001": [
            # L2 强隔离电厂：不含仅模式 A 的工单/设备/工单统计
            ("svc-portal", "A", "Running"), ("svc-todo", "A", "Running"),
            ("svc-recalc", "B", "Stopped"), ("svc-fin", "C", "External"),
        ],
        "sd02000000": [("svc-portal", "A", "Running"), ("svc-todo", "A", "Running")],
        "sd02ne0001": [
            ("svc-portal", "A", "Running"), ("svc-todo", "A", "Running"),
            ("svc-flow", "A", "Running"), ("svc-asset", "A", "Running"),
            ("svc-maint", "A", "Running"), ("svc-oa", "C", "External"),
        ],
        "sd02th0001": [
            ("svc-portal", "A", "Running"), ("svc-todo", "A", "Running"),
            ("svc-flow", "A", "Running"), ("svc-asset", "A", "Running"),
            ("svc-maint", "A", "Running"), ("svc-legacy", "B", "Running"),
        ],
        "sc03000000": [("svc-portal", "A", "Running"), ("svc-todo", "A", "Running")],
        "sc03hy0001": [
            ("svc-portal", "A", "Running"), ("svc-todo", "A", "Running"),
            ("svc-flow", "A", "Running"), ("svc-asset", "A", "Running"),
            ("svc-maint", "A", "Running"), ("svc-defects", "A", "Running"),
        ],
        "sc03ne0001": [
            ("svc-portal", "A", "Running"), ("svc-todo", "A", "Running"),
            ("svc-flow", "A", "Running"), ("svc-asset", "A", "Running"),
            ("svc-maint", "A", "Running"), ("svc-recalc", "B", "Stopped"),
        ],
    }
    for tid, entries in sub_map.items():
        for sid, mode, rt in entries:
            cur.execute(
                """
                INSERT INTO tenant_subscription (subscription_id, tenant_id, service_id, delivery_mode, status, runtime_state)
                VALUES (%s,%s,%s,%s,'Ready',%s)
                ON CONFLICT (tenant_id, service_id) DO NOTHING
                """,
                (f"sub-{tid}-{sid.replace('svc-', '')}", tid, sid, mode, rt),
            )


def _seed_memberships_and_grants(cur) -> None:
    memberships = [
        ("u-js-admin", "js01000000", "l1_tenant_admin", [], True, True, True),
        ("u-js-admin", "js01ne0001", "l1_tenant_admin", [], True, True, True),
        ("u-js-admin", "js01th0001", "l1_tenant_admin", [], True, True, True),
        ("u-jj-admin", "js01ip0001", "l2_tenant_admin", [], True, True, True),
        ("u-rd-ops", "js01ne0001", "field_operator", ["org-js01ne0001-01"], False, False, True),
        ("u-js-tech1", "js01ne0001", "field_operator", ["org-js01ne0001-02"], False, False, True),
        ("u-expert", "js01ne0001", "group_expert", [], True, True, True),
        ("u-expert", "sd02ne0001", "group_expert", [], True, True, True),
        ("u-expert", "sc03hy0001", "group_expert", [], True, True, True),
        ("u-jj-ops1", "js01ip0001", "field_operator", ["org-js01ip0001-01"], False, False, True),
    ]
    for m in memberships:
        cur.execute(
            """
            INSERT INTO demo_memberships
            (user_id, tenant_id, role_code, org_ids, all_orgs, can_view_sensitive, enabled)
            VALUES (%s,%s,%s,%s,%s,%s,%s)
            ON CONFLICT (user_id, tenant_id) DO NOTHING
            """,
            m,
        )

    grants = {
        ("js01000000", "u-js-admin"): ["svc-portal", "svc-todo"],
        ("js01ne0001", "u-js-admin"): ["svc-portal", "svc-todo", "svc-flow", "svc-asset", "svc-maint", "svc-recalc", "svc-data-query", "svc-ai-assist", "svc-oa", "svc-fin"],
        ("js01th0001", "u-js-admin"): ["svc-portal", "svc-todo", "svc-flow", "svc-asset", "svc-maint", "svc-legacy"],
        ("js01ip0001", "u-jj-admin"): ["svc-portal", "svc-todo", "svc-recalc", "svc-fin"],
        ("js01ne0001", "u-rd-ops"): ["svc-portal", "svc-todo", "svc-asset", "svc-maint"],
        ("js01ne0001", "u-js-tech1"): ["svc-portal", "svc-todo", "svc-asset", "svc-maint"],
        ("js01ne0001", "u-expert"): ["svc-portal", "svc-todo", "svc-asset", "svc-maint", "svc-recalc", "svc-data-query", "svc-ai-assist", "svc-oa", "svc-fin"],
        ("sd02ne0001", "u-expert"): ["svc-portal", "svc-todo", "svc-asset", "svc-maint", "svc-oa"],
        ("sc03hy0001", "u-expert"): ["svc-portal", "svc-todo", "svc-asset", "svc-maint", "svc-defects"],
        ("js01ip0001", "u-jj-ops1"): ["svc-portal", "svc-todo"],
    }
    for (tid, uid), sids in grants.items():
        for sid in sids:
            cur.execute(
                "INSERT INTO member_service_grant (tenant_id, user_id, service_id) VALUES (%s,%s,%s) ON CONFLICT DO NOTHING",
                (tid, uid, sid),
            )


def _seed_business_data_if_empty(cur) -> None:
    cur.execute('SELECT COUNT(*) AS cnt FROM "t_js01ne0001".work_orders')
    if cur.fetchone()["cnt"] == 0:
        _seed_assets_and_work_orders(cur)


PRESET_WO_DESCRIPTIONS: dict[str, tuple[str, str]] = {
    "WO-JS-0186": ("js01ne0001", "运行监测显示 #12 海上风机齿轮箱油温较同类机组偏高约 8℃，已安排出海窗口检查冷却器散热片结盐情况、油位与滤芯压差，并补充油样化验。"),
    "WO-JS-0187": ("js01ne0001", "按季度巡检计划对海上升压站主变高压套管及引流线接点开展红外测温，重点对比三相温差并记录环境风速与负荷水平。"),
    "WO-JS-0192": ("js01ne0001", "现场反馈 #05 风机偏航对风存在轻微偏差，已完成编码器零位标定与齿圈润滑检查，待运维主管复核偏航曲线后验收。"),
    "WO-JS-0195": ("js01ne0001", "集电线路避雷器预防性试验已完成绝缘电阻与泄漏电流测试，各项读数均在规程允许范围内，设备恢复正常运行。"),
    "WO-JT-0041": ("js01th0001", "锅炉引风机轴承箱水平方向振动值出现间歇抬升，正在逐项排查地脚螺栓紧固状态、叶轮积灰及联轴器对中偏差。"),
    "WO-SD-0312": ("sd02ne0001", "近期强对流天气后对 #09 风机叶尖接闪器与导雷通道开展专项巡检，使用望远镜与无人机核查叶片表层是否存在雷击烧灼点。"),
    "WO-ST-0018": ("sd02th0001", "3 号汽机调速油泵已完成密封件检查、滤网清洗及备用泵切换试验，油压波动平稳，等待运行值长核验曲线后确认完工。"),
    "WO-SC-0205": ("sc03hy0001", "按汛后检修计划对 2 号水轮机导叶上下端面及立面间隙进行复测，记录磨损点位并评估是否需要安排下次小修补焊。"),
    "WO-SN-0091": ("sc03ne0001", "已完成 4 号逆变器散热风道吹扫与防尘滤网更换，满载工况下模块温升明显下降，工单已核销归档。"),
}


def _backfill_preset_work_order_descriptions(cur) -> None:
    """仅为仍为空的 9 条预置工单补写中文检修说明，不覆盖用户已录入内容。"""
    for order_id, (tid, desc) in PRESET_WO_DESCRIPTIONS.items():
        schema = tenant_schema_name(tid)
        cur.execute(
            f'UPDATE "{schema}".work_orders SET description=%s WHERE order_id=%s AND COALESCE(description, \'\') = \'\'',
            (desc, order_id),
        )


def _seed_assets_and_work_orders(cur) -> None:
    assets = {
        "js01ne0001": [
            ("AST-JS-RD01", "js01ne0001", "org-js01ne0001-01", "如东海上风电场", "WF-RD-T12", "#12 海上风机齿轮箱", "风机", "2023-06-15", "关注", "2026-12-10", "用户A"),
            ("AST-JS-RD02", "js01ne0001", "org-js01ne0001-01", "如东海上风电场", "SS-RD-TR01", "海上升压站主变", "主变压器", "2023-05-01", "正常", "2026-12-18", "用户F"),
            ("AST-JS-RD03", "js01ne0001", "org-js01ne0001-01", "如东海上风电场", "LN-RD-C04", "35kV 海缆回线", "集电海缆", "2023-06-20", "正常", "2026-11-29", "用户A"),
            ("AST-JS-DF01", "js01ne0001", "org-js01ne0001-02", "盐城大丰风电场", "WF-DF-T05", "#05 风机偏航系统", "风机", "2022-09-10", "关注", "2026-12-08", "用户C"),
            ("AST-JS-DF02", "js01ne0001", "org-js01ne0001-02", "盐城大丰风电场", "LN-DF-B02", "集电线路避雷器", "避雷器", "2022-08-22", "正常", "2026-12-01", "用户D"),
            ("AST-JS-DF03", "js01ne0001", "org-js01ne0001-02", "盐城大丰风电场", "WF-DF-T09", "#09 风机变桨电池组", "储能电池", "2022-10-05", "正常", "2026-12-15", "用户C"),
        ],
        "js01th0001": [
            ("AST-JS-JR01", "js01th0001", "org-js01th0001-01", "镇江句容电厂", "BL-JR-F01", "#1 锅炉引风机", "锅炉辅机", "2021-04-12", "关注", "2026-12-12", "用户G"),
        ],
        "sd02ne0001": [
            ("AST-SD-JM01", "sd02ne0001", "org-sd02ne0001-01", "青岛即墨风电场", "WF-JM-T09", "#09 风机叶片防雷", "风机", "2022-11-08", "关注", "2026-12-14", "用户H"),
        ],
        "sd02th0001": [
            ("AST-SD-ZX01", "sd02th0001", "org-sd02th0001-01", "邹县火电厂", "TB-ZX-U03", "3 号汽机调速油泵", "汽轮机", "2020-07-01", "正常", "2026-12-05", "用户I"),
        ],
        "sc03hy0001": [
            ("AST-SC-DD01", "sc03hy0001", "org-sc03hy0001-01", "大渡河梯级电站", "HY-DD-G02", "2 号水轮发电机组", "水电机组", "2021-09-20", "正常", "2026-12-19", "用户J"),
        ],
        "sc03ne0001": [
            ("AST-SC-LS01", "sc03ne0001", "org-sc03ne0001-01", "凉山风光互补电站", "PV-LS-I04", "4 号逆变器单元", "逆变器", "2024-03-10", "正常", "2026-12-11", "用户K"),
        ],
    }
    for tid, rows in assets.items():
        schema = tenant_schema_name(tid)
        for row in rows:
            cur.execute(
                f"""
                INSERT INTO "{schema}".equipment_assets
                (asset_id, tenant_id, org_id, org_name, device_code, device_name, device_type,
                 commissioned_at, health_status, last_inspection_at, responsible_person)
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                ON CONFLICT (asset_id) DO NOTHING
                """,
                row,
            )

    wos = {
        "js01ne0001": [
            ("WO-JS-0186", "js01ne0001", "org-js01ne0001-01", "如东海上风电场", "AST-JS-RD01", "#12 风机齿轮箱油温偏高消缺", "WF-RD-T12", "待处理", "用户A", "13800001024", 48500.00),
            ("WO-JS-0187", "js01ne0001", "org-js01ne0001-01", "如东海上风电场", "AST-JS-RD02", "海上升压站主变套管红外测温", "SS-RD-TR01", "执行中", "用户F", "13800002088", 12600.00),
            ("WO-JS-0192", "js01ne0001", "org-js01ne0001-02", "盐城大丰风电场", "AST-JS-DF01", "#05 风机偏航传感器校准", "WF-DF-T05", "待验收", "用户C", "13900003316", 29800.00),
            ("WO-JS-0195", "js01ne0001", "org-js01ne0001-02", "盐城大丰风电场", "AST-JS-DF02", "集电线路避雷器预防性试验", "LN-DF-B02", "已完成", "用户D", "13900004421", 61200.00),
        ],
        "js01th0001": [
            ("WO-JT-0041", "js01th0001", "org-js01th0001-01", "镇江句容电厂", "AST-JS-JR01", "锅炉引风机振动异常排查", "BL-JR-F01", "执行中", "用户G", "13700005510", 83400.00),
        ],
        "sd02ne0001": [
            ("WO-SD-0312", "sd02ne0001", "org-sd02ne0001-01", "青岛即墨风电场", "AST-SD-JM01", "#09 风机叶片雷击隐患巡检", "WF-JM-T09", "待处理", "用户H", "13500007788", 35600.00),
        ],
        "sd02th0001": [
            ("WO-ST-0018", "sd02th0001", "org-sd02th0001-01", "邹县火电厂", "AST-SD-ZX01", "3 号汽机调速油泵定期检修", "TB-ZX-U03", "待验收", "用户I", "13600006620", 112000.00),
        ],
        "sc03hy0001": [
            ("WO-SC-0205", "sc03hy0001", "org-sc03hy0001-01", "大渡河梯级电站", "AST-SC-DD01", "2 号水轮机导叶间隙复核", "HY-DD-G02", "待处理", "用户J", "13400008812", 54000.00),
        ],
        "sc03ne0001": [
            ("WO-SN-0091", "sc03ne0001", "org-sc03ne0001-01", "凉山风光互补电站", "AST-SC-LS01", "4 号逆变器散热模组除尘", "PV-LS-I04", "已完成", "用户K", "13300009901", 14800.00),
        ],
    }
    for tid, items in wos.items():
        schema = tenant_schema_name(tid)
        for item in items:
            desc = PRESET_WO_DESCRIPTIONS.get(item[0], ("", ""))[1]
            cur.execute(
                f"""
                INSERT INTO "{schema}".work_orders
                (order_id, tenant_id, org_id, org_name, asset_id, title, description, device_code, status, assignee, contact_phone, quote_amount)
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                ON CONFLICT (order_id) DO NOTHING
                """,
                (item[0], item[1], item[2], item[3], item[4], item[5], desc, item[6], item[7], item[8], item[9], item[10]),
            )


def _seed_metering(cur) -> None:
    base = [
        ("js01ne0001", "svc-maint", 142, 0),
        ("js01ne0001", "svc-recalc", 18, 120),
        ("js01th0001", "svc-maint", 65, 0),
        ("js01ip0001", "svc-recalc", 44, 340),
        ("sd02ne0001", "svc-maint", 88, 0),
        ("sd02th0001", "svc-legacy", 32, 0),
        ("sc03hy0001", "svc-defects", 56, 0),
        ("sc03ne0001", "svc-recalc", 24, 90),
    ]
    for tid, sid, calls, secs in base:
        cur.execute(
            "INSERT INTO metering_records (tenant_id, service_id, api_calls, mode_b_seconds) VALUES (%s,%s,%s,%s)",
            (tid, sid, calls, secs),
        )


def inspect_tenant_db_metadata(cur, tenant_id: str) -> dict[str, Any]:
    """只读核验 PostgreSQL 系统目录（严禁读取业务表行数据或调用 run_rls_self_check）。"""
    if not TENANT_ID_RE.match(tenant_id):
        return {
            "tenant_id": tenant_id,
            "schema_name": None,
            "schema_exists": False,
            "expected_tables": 2,
            "existing_tables": 0,
            "force_rls_tables": 0,
            "policy_ok_tables": 0,
            "tables": [],
            "state": "error",
            "label": "暂无法核验",
            "evidence": "pg_catalog",
            "detail": "租户编码格式不符合规范",
        }
    expected_schema = f"t_{tenant_id}"
    try:
        cur.execute("SAVEPOINT sp_meta_inspect")
        cur.execute(
            """
            SELECT
                t.tenant_id,
                t.level,
                t.status,
                t.isolation_tier,
                n.nspname AS actual_schema,
                expected.table_name,
                c.oid IS NOT NULL AS table_exists,
                COALESCE(c.relrowsecurity, FALSE) AS rls_enabled,
                COALESCE(c.relforcerowsecurity, FALSE) AS force_rls,
                p.polname AS policy_name,
                (p.polqual IS NOT NULL) AS has_using,
                (p.polwithcheck IS NOT NULL) AS has_with_check
            FROM platform_tenant t
            CROSS JOIN (
                VALUES ('work_orders'), ('equipment_assets')
            ) AS expected(table_name)
            LEFT JOIN pg_catalog.pg_namespace n
                ON n.nspname = 't_' || t.tenant_id
            LEFT JOIN pg_catalog.pg_class c
                ON c.relnamespace = n.oid
               AND c.relname = expected.table_name
               AND c.relkind IN ('r', 'p')
            LEFT JOIN pg_catalog.pg_policy p
                ON p.polrelid = c.oid
               AND p.polname = 'p_tenant_org_iso'
            WHERE t.tenant_id = %s
            ORDER BY expected.table_name
            """,
            (tenant_id,),
        )
        rows = cur.fetchall()
        cur.execute("RELEASE SAVEPOINT sp_meta_inspect")
    except Exception as exc:
        try:
            cur.execute("ROLLBACK TO SAVEPOINT sp_meta_inspect")
            cur.execute("RELEASE SAVEPOINT sp_meta_inspect")
        except Exception:
            pass
        return {
            "tenant_id": tenant_id,
            "schema_name": None,
            "schema_exists": None,
            "expected_tables": 2,
            "existing_tables": None,
            "force_rls_tables": None,
            "policy_ok_tables": None,
            "tables": [],
            "state": "error",
            "label": "暂无法核验",
            "evidence": "pg_catalog",
            "detail": f"系统目录查询异常：{type(exc).__name__}",
        }

    if not rows:
        return {
            "tenant_id": tenant_id,
            "schema_name": None,
            "schema_exists": None,
            "expected_tables": 2,
            "existing_tables": None,
            "force_rls_tables": None,
            "policy_ok_tables": None,
            "tables": [],
            "state": "error",
            "label": "暂无法核验",
            "evidence": "pg_catalog",
            "detail": "未找到租户记录",
        }

    level = int(rows[0]["level"])
    status = str(rows[0]["status"])
    actual_schema = rows[0]["actual_schema"]
    schema_exists = actual_schema is not None
    existing_tables = sum(1 for r in rows if r["table_exists"])
    force_rls_tables = sum(1 for r in rows if r["table_exists"] and r["rls_enabled"] and r["force_rls"])
    policy_ok_tables = sum(
        1 for r in rows
        if r["table_exists"] and r["rls_enabled"] and r["force_rls"]
        and r["policy_name"] == "p_tenant_org_iso" and r["has_using"] and r["has_with_check"]
    )
    tables = [
        {
            "table_name": r["table_name"],
            "label": "检修工单" if r["table_name"] == "work_orders" else "设备档案",
            "table_exists": bool(r["table_exists"]),
            "rls_enabled": bool(r["rls_enabled"]),
            "force_rls": bool(r["force_rls"]),
            "policy_name": r["policy_name"] or None,
            "has_using": bool(r["has_using"]),
            "has_with_check": bool(r["has_with_check"]),
        }
        for r in rows
    ]

    if level == 1:
        if not schema_exists:
            state, label, detail = "not_applicable", "一级统筹管理，未配置业务 Schema", "一级省公司仅承担省内额度统筹与下属授权，原型不创建下属业务表。"
        else:
            state, label, detail = "unexpected_schema", "检测到额外业务资源，待核查", f"一级省公司意外存在 Schema {actual_schema}，请运维核查。"
    elif status == "Provisioning" and (not schema_exists or existing_tables < 2 or policy_ok_tables < 2):
        state, label, detail = "provisioning", "正在初始化", "两阶段开通执行中，尚未完成业务 Schema 与强制 RLS 策略创建。"
    elif not schema_exists or existing_tables < 2:
        state, label, detail = "incomplete", "初始化不完整，待核查", f"预期 Schema {expected_schema} 含 2 张业务表，当前检测到 {existing_tables} 张。"
    elif force_rls_tables < 2 or policy_ok_tables < 2:
        state, label, detail = "policy_abnormal", "隔离配置异常", f"已检测到 {existing_tables} 张表，但仅 {policy_ok_tables}/2 张表完整启用强制 RLS 与 USING/WITH CHECK 策略。"
    elif status == "Frozen":
        state, label, detail = "frozen_preserved", "已保留 · 租户已冻结", f"业务 Schema {actual_schema} 及双表强制 RLS 完整保留，在线请求已在网关层拦截。"
    else:
        state, label, detail = "initialized_force_rls", "已初始化 · 强制 RLS 已启用", f"系统目录已确认 {actual_schema} 含 2 张业务表，均启用 FORCE RLS 与 p_tenant_org_iso 策略。"

    return {
        "tenant_id": tenant_id,
        "schema_name": actual_schema or (None if level == 1 else expected_schema),
        "schema_exists": schema_exists,
        "expected_tables": 2,
        "existing_tables": existing_tables,
        "force_rls_tables": force_rls_tables,
        "policy_ok_tables": policy_ok_tables,
        "tables": tables,
        "state": state,
        "label": label,
        "evidence": "pg_catalog",
        "detail": detail,
    }


def _design_components_for_tier(
    tenant_id: str,
    tier: str,
    *,
    requires_physical_l3: bool = False,
) -> list[dict[str, Any]]:
    t = (tier or "L1").upper()
    if t == "L0":
        return [
            {
                "kind": "compute",
                "label": "容器与命名空间",
                "component": "Kubernetes",
                "isolation_mode": "共享命名空间、共享入口，无差异化网络策略",
                "naming_example": f"ns-shared-l0（标签 tenant={tenant_id}）",
                "evidence": "design",
                "badge_text": "方案映射",
                "note": "仅限低敏非核心或内部试点场景；当前原型未接入真实容器集群。",
            },
            {
                "kind": "database",
                "label": "关系型数据库（生产方案）",
                "component": "达梦 DM8 / 人大金仓 KingbaseES V9",
                "isolation_mode": "共享库共享表 + 应用层行过滤",
                "naming_example": f"shared_db（tenant_id={tenant_id}）",
                "evidence": "pg_substituted",
                "badge_text": "PG 替代验证",
                "note": "原型使用 PostgreSQL 16.4 验证 RLS 机制；生产国产数据库须在试点前完成上下文作用域实测。",
            },
            {
                "kind": "cache",
                "label": "缓存中间件",
                "component": "Redis 缓存 / 国产商业缓存",
                "isolation_mode": "同实例逻辑键前缀区分",
                "naming_example": f"{tenant_id}:*",
                "evidence": "design",
                "badge_text": "方案映射",
                "note": "未接入实际缓存实例；可结合厂商技术资料和试点运行情况，核实租户隔离、高峰处理及故障恢复表现。",
            },
            {
                "kind": "mq",
                "label": "消息中间件",
                "component": "国产消息中间件",
                "isolation_mode": "同实例主题前缀区分，消息头携带 tenant_id",
                "naming_example": f"{tenant_id}.*",
                "evidence": "design",
                "badge_text": "方案映射",
                "note": "未接入实际消息服务；可结合厂商技术资料和试点运行情况，核实租户隔离、高峰处理及故障恢复表现。",
            },
            {
                "kind": "storage",
                "label": "对象存储",
                "component": "Ceph RGW",
                "isolation_mode": "共享桶 + 租户目录前缀 + 短时预签名 URL",
                "naming_example": f"shared-bucket/{tenant_id}/",
                "evidence": "simulation",
                "badge_text": "模拟 / 方案",
                "note": "仅作建档编排步骤示意，未创建真实对象存储空间。",
            },
        ]
    if t == "L2":
        return [
            {
                "kind": "compute",
                "label": "容器与命名空间",
                "component": "Kubernetes + Capsule 0.15.2",
                "isolation_mode": "独占物理节点池（污点与亲和强制）、独立服务账号与独立子网段",
                "naming_example": f"tenant-{tenant_id}",
                "evidence": "simulation",
                "badge_text": "模拟 / 方案",
                "note": "核心业务应用须独占部署；若退回降级方案可采用纯 Namespace + PSA + Kyverno。",
            },
            {
                "kind": "database",
                "label": "关系型数据库（生产方案）",
                "component": "达梦 DM8 / 人大金仓 KingbaseES V9",
                "isolation_mode": "独立数据库实例或独占 Schema + 独占连接池、独立加密密钥",
                "naming_example": f"db_or_schema_{tenant_id}",
                "evidence": "pg_substituted",
                "badge_text": "PG 替代验证",
                "note": "原型未部署独立数据库实例，所有二级租户共用 tenant_platform_v2（各自独立 Schema）。",
            },
            {
                "kind": "cache",
                "label": "缓存中间件",
                "component": "Redis 缓存 / 国产商业缓存",
                "isolation_mode": "独立缓存实例 + 访问口令与 ACL 白名单",
                "naming_example": f"cache-{tenant_id}",
                "evidence": "design",
                "badge_text": "方案映射",
                "note": "未接入实际缓存实例；可结合厂商技术资料和试点运行情况，核实租户隔离、高峰处理及故障恢复表现。",
            },
            {
                "kind": "mq",
                "label": "消息中间件",
                "component": "国产消息中间件",
                "isolation_mode": "独立消息实例 + ACL 白名单，消费端恢复租户上下文",
                "naming_example": f"mq-{tenant_id}",
                "evidence": "design",
                "badge_text": "方案映射",
                "note": "未接入实际消息服务；可结合厂商技术资料和试点运行情况，核实租户隔离、高峰处理及故障恢复表现。",
            },
            {
                "kind": "storage",
                "label": "对象存储",
                "component": "Ceph RGW",
                "isolation_mode": "独立存储桶 + 独立加密策略与配额，仅后端持有读写 AK/SK",
                "naming_example": f"bucket-{tenant_id}",
                "evidence": "simulation",
                "badge_text": "模拟 / 方案",
                "note": "仅作建档编排步骤示意，未创建真实对象存储桶。",
            },
        ]
    if t == "L3":
        compute_comp = (
            "独立 Kubernetes 物理集群（禁用 vCluster）"
            if requires_physical_l3
            else "独立 Kubernetes 集群 / vCluster 0.37 LTS"
        )
        compute_note = (
            "命中独立物理集群或涉密数据强约束，仅允许独立物理部署，禁止采用 vCluster 共享宿主机内核；当前原型未接入强隔离集群。"
            if requires_physical_l3
            else "涉及法规物理隔离或涉密硬性要求的场景仅限独立物理部署，禁用 vCluster；当前原型未接入强隔离集群。"
        )
        return [
            {
                "kind": "compute",
                "label": "容器与集群",
                "component": compute_comp,
                "isolation_mode": "独立控制面、独立网络平面与防火墙策略",
                "naming_example": f"cluster-{tenant_id}",
                "evidence": "design",
                "badge_text": "待建强隔离集群",
                "note": compute_note,
            },
            {
                "kind": "database",
                "label": "关系型数据库集群（生产方案）",
                "component": "达梦 DM8 / 人大金仓 KingbaseES V9",
                "isolation_mode": "独立数据库集群、独立备份域与恢复策略",
                "naming_example": f"db-cluster-{tenant_id}",
                "evidence": "design",
                "badge_text": "方案要求",
                "note": "原型未部署独立数据库集群，试点前须经专项安全评审确认。",
            },
            {
                "kind": "cache",
                "label": "缓存中间件集群",
                "component": "Redis 缓存 / 国产商业缓存",
                "isolation_mode": "独立缓存集群与专属访问平面",
                "naming_example": f"cache-cluster-{tenant_id}",
                "evidence": "design",
                "badge_text": "方案要求",
                "note": "未接入实际缓存集群；可结合厂商技术资料和试点运行情况，核实租户隔离、高峰处理及故障恢复表现。",
            },
            {
                "kind": "mq",
                "label": "消息中间件集群",
                "component": "国产消息中间件",
                "isolation_mode": "独立消息集群与专属备份域",
                "naming_example": f"mq-cluster-{tenant_id}",
                "evidence": "design",
                "badge_text": "方案要求",
                "note": "未接入实际消息集群；可结合厂商技术资料和试点运行情况，核实租户隔离、高峰处理及故障恢复表现。",
            },
            {
                "kind": "storage",
                "label": "对象存储",
                "component": "Ceph RGW",
                "isolation_mode": "独立存储桶与独立备份恢复策略",
                "naming_example": f"bucket-{tenant_id}",
                "evidence": "simulation",
                "badge_text": "模拟 / 方案",
                "note": "仅作建档编排步骤示意，未创建真实存储空间。",
            },
        ]
    # L1 (default)
    return [
        {
            "kind": "compute",
            "label": "容器与命名空间",
            "component": "Kubernetes + Capsule 0.15.2",
            "isolation_mode": "独立命名空间、ResourceQuota、PSA restricted 与默认拒绝网络策略",
            "naming_example": f"tenant-{tenant_id}",
            "evidence": "simulation",
            "badge_text": "模拟 / 方案",
            "note": "保留纯 Namespace + PSA + Kyverno 降级预案；当前原型未接入真实容器集群。",
        },
        {
            "kind": "database",
            "label": "关系型数据库（生产方案）",
            "component": "达梦 DM8 / 人大金仓 KingbaseES V9",
            "isolation_mode": "分板块独立库实例 + 租户独立 Schema + DAO 行过滤与数据库 RLS",
            "naming_example": f"t_{tenant_id}",
            "evidence": "pg_substituted",
            "badge_text": "PG 替代验证",
            "note": "原型使用 PostgreSQL 16.4 验证独立 Schema 与双表 FORCE RLS；生产国产库须实测上下文作用域。",
        },
        {
            "kind": "cache",
            "label": "缓存中间件",
            "component": "Redis 缓存 / 国产商业缓存",
            "isolation_mode": "独立逻辑库或键前缀 + 账户 ACL 白名单",
            "naming_example": f"{tenant_id}:*",
            "evidence": "design",
            "badge_text": "方案映射",
            "note": "未接入实际缓存实例；可结合厂商技术资料和试点运行情况，核实租户隔离、高峰处理及故障恢复表现。",
        },
        {
            "kind": "mq",
            "label": "消息中间件",
            "component": "国产消息中间件",
            "isolation_mode": "独立 Vhost/Topic + ACL，消费侧按消息头恢复租户上下文",
            "naming_example": f"{tenant_id}.*",
            "evidence": "design",
            "badge_text": "方案映射",
            "note": "未接入实际消息服务；可结合厂商技术资料和试点运行情况，核实租户隔离、高峰处理及故障恢复表现。",
        },
        {
            "kind": "storage",
            "label": "对象存储",
            "component": "Ceph RGW",
            "isolation_mode": "独立存储桶或前缀 + 配额与短时预签名 URL",
            "naming_example": f"tenant-{tenant_id}",
            "evidence": "simulation",
            "badge_text": "模拟 / 方案",
            "note": "仅作建档编排步骤示意，未创建真实对象存储桶。",
        },
    ]


def build_tenant_resource_bindings(cur, tenant_id: str) -> dict[str, Any]:
    """构建管理端与只读审计员可见的租户基础资源与隔离白名单视图（零业务数据、零凭据）。"""
    cur.execute(
        """
        SELECT t.tenant_id, t.tenant_name, t.level, t.status, t.isolation_tier,
               t.parent_id, t.pool_id, t.self_managed_enabled,
               q.cpu_limit, q.api_qps_limit
        FROM platform_tenant t
        LEFT JOIN LATERAL (
            SELECT cpu_limit, api_qps_limit
            FROM tenant_quota
            WHERE tenant_id = t.tenant_id AND is_active = TRUE
            ORDER BY quota_id DESC LIMIT 1
        ) q ON TRUE
        WHERE t.tenant_id = %s
        """,
        (tenant_id,),
    )
    t = cur.fetchone()
    if not t:
        raise HTTPException(status_code=404, detail="租户不存在")

    db_meta = inspect_tenant_db_metadata(cur, tenant_id)
    now_iso = datetime.now(timezone(timedelta(hours=8))).isoformat(timespec="seconds")
    level = int(t["level"])
    tier = str(t["isolation_tier"])

    if level == 1:
        cur.execute(
            """
            SELECT c.tenant_id, c.pool_id, COALESCE(p.tier_scope, '') AS tier_scope,
                   COALESCE(q.cpu_limit, 0) AS cpu_limit
            FROM platform_tenant c
            LEFT JOIN resource_pool p ON p.pool_id = c.pool_id
            LEFT JOIN LATERAL (
                SELECT cpu_limit FROM tenant_quota
                WHERE tenant_id = c.tenant_id AND is_active = TRUE
                ORDER BY quota_id DESC LIMIT 1
            ) q ON TRUE
            WHERE c.parent_id = %s AND c.level = 2 AND c.status != 'Archived'
            """,
            (tenant_id,),
        )
        children = cur.fetchall()
        total_cpu = round(float(t["cpu_limit"] or 0), 2)
        allocated = round(sum(float(ch["cpu_limit"] or 0) for ch in children), 2)
        shared_cpu = round(sum(float(ch["cpu_limit"] or 0) for ch in children if ch["tier_scope"] == "L1"), 2)
        dedicated_cpu = round(sum(float(ch["cpu_limit"] or 0) for ch in children if ch["tier_scope"] == "L2"), 2)
        return {
            "tenant_id": tenant_id,
            "tenant_name": t["tenant_name"],
            "level": level,
            "status": t["status"],
            "isolation_tier": tier,
            "self_managed_enabled": bool(t["self_managed_enabled"]),
            "checked_at": now_iso,
            "provincial_allocation": {
                "total_cpu_limit": total_cpu,
                "children_allocated_cpu": allocated,
                "remaining_cpu": round(max(0.0, total_cpu - allocated), 2),
                "shared_pool_cpu": shared_cpu,
                "dedicated_pool_cpu": dedicated_cpu,
                "child_count": len(children),
            },
            "database": {
                **db_meta,
                "engine": "PostgreSQL 16.4",
            },
            "pool": None,
            "design_components": [],
            "naming_disclaimer": "一级省公司负责省内额度统筹与下属授权，不直接配置下属业务库与中间件绑定。",
        }

    pool_info = None
    if t["pool_id"]:
        cur.execute(
            "SELECT pool_id, pool_name, tier_scope, safe_cpu_limit FROM resource_pool WHERE pool_id = %s",
            (t["pool_id"],),
        )
        pr = cur.fetchone()
        if pr:
            scope = str(pr["tier_scope"])
            pool_info = {
                "pool_id": pr["pool_id"],
                "pool_name": pr["pool_name"],
                "tier_scope": scope,
                "safe_cpu_limit": round(float(pr["safe_cpu_limit"]), 2),
                "compute_note": (
                    "共享集群命名空间与配额隔离（演示容量）"
                    if scope == "L1"
                    else "独占物理节点池，核心应用独立部署（演示容量）"
                ),
            }

    cur.execute(
        """
        SELECT veto_flags
        FROM tenant_score
        WHERE tenant_id = %s
        ORDER BY evaluated_at DESC, score_id DESC
        LIMIT 1
        """,
        (tenant_id,),
    )
    sc_row = cur.fetchone()
    veto_flags = list((sc_row or {}).get("veto_flags") or [])
    requires_physical_l3 = any(f in ("reg_independent_cluster", "secret_data") for f in veto_flags)

    cur.execute(
        """
        SELECT service_id, status
        FROM tenant_subscription
        WHERE tenant_id = %s AND service_id IN ('svc-maint', 'svc-asset')
        """,
        (tenant_id,),
    )
    sub_status = {r["service_id"]: r["status"] for r in cur.fetchall()}

    def _sub_label(prefix: str, st: str | None) -> str:
        if st == "Ready":
            return f"{prefix}已就绪"
        if st == "Suspended":
            return f"{prefix}已暂停（租户冻结）"
        if st in ("Pending", "Provisioning"):
            return f"{prefix}开通中"
        if st == "Failed":
            return f"{prefix}开通失败"
        if st == "PendingOps":
            return f"{prefix}待运维处理"
        return f"未订购{prefix}"

    wo_st = sub_status.get("svc-maint")
    ast_st = sub_status.get("svc-asset")
    sub_wo = wo_st not in (None, "Unsubscribed")
    sub_ast = ast_st not in (None, "Unsubscribed")

    if str(t["status"]) == "Frozen":
        sample_note = "租户已冻结，已订购服务处于暂停状态，原有业务数据与表结构完整保留；解冻后可继续访问或执行受限账号自检。"
    elif not sub_wo and not sub_ast:
        sample_note = "当前未订购工单与设备档案服务（本接口仅核验治理表与系统目录，不统计业务表行数），仅确认底层 Schema 与强制 RLS 初始化状态。"
    elif wo_st == "Ready" or ast_st == "Ready":
        sample_note = "本接口仅核验治理表与系统目录（不读取业务行）；如需验证行级过滤与空上下文清零，请以业务身份在演示工具中执行受限账号自检。"
    else:
        sample_note = "工单或设备档案服务尚未就绪（本接口不读取业务行），待服务就绪后可通过演示工具执行受限账号自检。"

    if tier == "L3":
        l3_disclosure = (
            "当前租户命中独立物理集群/涉密强约束，生产仅允许独立物理集群部署（禁用 vCluster）；当前演示环境尚未接入强隔离集群，容量预检暂复用区域 L2 资源池。"
            if requires_physical_l3
            else "当前演示环境尚未接入独立物理集群或 vCluster 0.37 LTS，容量预检暂复用区域 L2 资源池；生产须经专项安全评审后独立部署。"
        )
    else:
        l3_disclosure = None

    return {
        "tenant_id": tenant_id,
        "tenant_name": t["tenant_name"],
        "level": level,
        "status": t["status"],
        "isolation_tier": tier,
        "self_managed_enabled": bool(t["self_managed_enabled"]),
        "requires_physical_l3": requires_physical_l3,
        "cpu_limit": round(float(t["cpu_limit"] or 0), 2),
        "api_qps_limit": int(t["api_qps_limit"] or 20),
        "checked_at": now_iso,
        "provincial_allocation": None,
        "database": {
            **db_meta,
            "engine": "PostgreSQL 16.4",
            "subscribed_work_orders": sub_wo,
            "subscribed_assets": sub_ast,
            "work_orders_sub_status": wo_st or "NotSubscribed",
            "assets_sub_status": ast_st or "NotSubscribed",
            "work_orders_sub_label": _sub_label("工单", wo_st),
            "assets_sub_label": _sub_label("设备档案", ast_st),
            "sample_note": sample_note,
        },
        "pool": pool_info,
        "l3_disclosure": l3_disclosure,
        "design_components": _design_components_for_tier(
            tenant_id,
            tier,
            requires_physical_l3=requires_physical_l3,
        ),
        "naming_disclaimer": "PostgreSQL 业务 Schema 名（t_<tenant_id>）由后端实时核验；其余容器、缓存、消息与对象存储命名均为按 10 位 tenant_id 统一派生的方案示例，尚未接入实际中间件实例。",
    }
