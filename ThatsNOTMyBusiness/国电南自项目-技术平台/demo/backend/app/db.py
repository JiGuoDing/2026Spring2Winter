# -*- coding: utf-8 -*-
"""PostgreSQL 连接工厂：区分控制面管理员连接、受限业务连接（强制 RLS）与只增审计连接。"""
from contextlib import contextmanager
from typing import Iterator

import psycopg
from psycopg.rows import dict_row

from . import config


def _conninfo(dbname: str, user: str, password: str) -> str:
    return (
        f"host={config.PG_SOCKET_DIR} port={config.PG_PORT} "
        f"dbname={dbname} user={user} password={password} "
        f"connect_timeout=5"
    )


@contextmanager
def admin_conn(dbname: str | None = None) -> Iterator[psycopg.Connection]:
    conn = psycopg.connect(
        _conninfo(dbname or config.PLATFORM_DB, config.PG_ADMIN_USER, config.PG_ADMIN_PASSWORD),
        row_factory=dict_row,
        autocommit=False,
    )
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


@contextmanager
def biz_rls_conn(tenant_id: str, org_ids: list[str] | None = None, all_orgs: bool = False) -> Iterator[psycopg.Connection]:
    """使用非表所有者、无 BYPASSRLS 的受限账号建立事务，并注入 RLS 会话上下文。

    事务提交或异常回滚时 PostgreSQL SET LOCAL 自动失效，杜绝上下文残留。
    """
    conn = psycopg.connect(
        _conninfo(config.PLATFORM_DB, config.PG_BIZ_USER, config.PG_BIZ_PASSWORD),
        row_factory=dict_row,
        autocommit=False,
    )
    try:
        org_csv = "*" if all_orgs else ",".join(sorted(set(org_ids or [])))
        with conn.cursor() as cur:
            cur.execute("SELECT set_config('app.tenant_id', %s, true)", (tenant_id,))
            cur.execute("SELECT set_config('app.org_ids', %s, true)", (org_csv,))
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


@contextmanager
def audit_conn() -> Iterator[psycopg.Connection]:
    """独立审计库连接：audit_writer 仅具 INSERT/SELECT 权限，无 UPDATE/DELETE/TRUNCATE。"""
    conn = psycopg.connect(
        _conninfo(config.AUDIT_DB, config.PG_AUDIT_USER, config.PG_AUDIT_PASSWORD),
        row_factory=dict_row,
        autocommit=False,
    )
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def check_pg_health() -> dict:
    with admin_conn() as c1, c1.cursor() as cur1:
        cur1.execute("SELECT version() AS ver, current_database() AS db")
        info = cur1.fetchone()
    with admin_conn() as c2, c2.cursor() as cur2:
        cur2.execute(
            "SELECT rolsuper, rolbypassrls FROM pg_roles WHERE rolname = %s",
            (config.PG_BIZ_USER,),
        )
        biz_role = cur2.fetchone()
    with audit_conn() as c3, c3.cursor() as cur3:
        cur3.execute("SELECT COUNT(*) AS cnt FROM audit_events")
        audit_cnt = cur3.fetchone()["cnt"]
    return {
        "ok": True,
        "database": info["db"],
        "pg_version": info["ver"].split(",")[0],
        "biz_role_super": bool(biz_role["rolsuper"]) if biz_role else None,
        "biz_role_bypassrls": bool(biz_role["rolbypassrls"]) if biz_role else None,
        "audit_events_count": audit_cnt,
    }
