# -*- coding: utf-8 -*-
"""M9 不可篡改安全审计：独立审计库、只增不改角色权限、按租户分链 SHA-256 哈希链。"""
import hashlib
import json
import threading
from datetime import datetime, timezone

import psycopg
from .db import audit_conn

_GENESIS_HASH = "0" * 64
_append_lock = threading.Lock()


def _fmt_ts(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).isoformat(timespec="microseconds")


def _canonical_event(
    seq_no: int,
    tenant_id: str,
    actor_id: str,
    actor_name: str,
    action: str,
    target: str,
    outcome: str,
    detail: str,
    request_id: str,
    created_at_iso: str,
) -> str:
    payload = {
        "seq_no": seq_no,
        "tenant_id": tenant_id,
        "actor_id": actor_id,
        "actor_name": actor_name,
        "action": action,
        "target": target,
        "outcome": outcome,
        "detail": detail,
        "request_id": request_id,
        "created_at": created_at_iso,
    }
    return json.dumps(payload, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


def compute_event_hash(prev_hash: str, canonical: str) -> str:
    raw = (prev_hash + "|" + canonical).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def append_audit(
    *,
    tenant_id: str,
    actor_id: str,
    actor_name: str,
    action: str,
    target: str,
    outcome: str,
    detail: str,
    request_id: str,
) -> dict:
    """串行追加单条审计事件并链接前序哈希（演示库使用独立 audit_writer 账号，无 UPDATE/DELETE 权限）。"""
    tid = tenant_id or "platform"
    with _append_lock:
        with audit_conn() as conn, conn.cursor() as cur:
            cur.execute(
                "SELECT seq_no, event_hash FROM audit_events WHERE tenant_id = %s ORDER BY seq_no DESC LIMIT 1",
                (tid,),
            )
            last = cur.fetchone()
            next_seq = (int(last["seq_no"]) + 1) if last else 1
            prev_hash = last["event_hash"] if last else _GENESIS_HASH
            now_dt = datetime.now(timezone.utc)
            created_at_iso = _fmt_ts(now_dt)
            canonical = _canonical_event(
                next_seq, tid, actor_id, actor_name, action, target, outcome, detail, request_id, created_at_iso
            )
            ev_hash = compute_event_hash(prev_hash, canonical)
            cur.execute(
                """
                INSERT INTO audit_events
                (seq_no, tenant_id, actor_id, actor_name, action, target, outcome, detail, request_id, prev_hash, event_hash, created_at)
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                RETURNING event_id, seq_no, event_hash, created_at
                """,
                (next_seq, tid, actor_id, actor_name, action, target, outcome, detail, request_id, prev_hash, ev_hash, now_dt),
            )
            row = cur.fetchone()
            return {
                "event_id": row["event_id"],
                "seq_no": row["seq_no"],
                "tenant_id": tid,
                "event_hash": row["event_hash"],
                "created_at": _fmt_ts(row["created_at"]),
            }


def list_audit_events(
    tenant_id: str | None = None,
    *,
    scope: str = "all",
    current_tenant_ids: list[str] | None = None,
    request_id: str | None = None,
    limit: int = 80,
) -> list[dict]:
    """按 scope（all/current/historical/platform）与 request_id 先在 SQL 中过滤再 LIMIT，确保历史 v1 审计链与精准对账稳定可查。"""
    with audit_conn() as conn, conn.cursor() as cur:
        conds: list[str] = []
        params: list = []
        if tenant_id:
            conds.append("tenant_id = %s")
            params.append(tenant_id)
        if request_id and request_id.strip():
            conds.append("request_id = %s")
            params.append(request_id.strip())
        if scope == "platform":
            conds.append("tenant_id = 'platform'")
        elif scope == "current" and current_tenant_ids is not None:
            conds.append("tenant_id = ANY(%s)")
            params.append(list(current_tenant_ids))
        elif scope == "historical" and current_tenant_ids is not None:
            excl = list(current_tenant_ids) + ["platform"]
            conds.append("tenant_id <> ALL(%s)")
            params.append(excl)
        where = f"WHERE {' AND '.join(conds)}" if conds else ""
        params.append(limit)
        cur.execute(
            f"""
            SELECT event_id, seq_no, tenant_id, actor_id, actor_name, action, target,
                   outcome, detail, request_id, prev_hash, event_hash, created_at
            FROM audit_events {where}
            ORDER BY event_id DESC LIMIT %s
            """,
            params,
        )
        rows = cur.fetchall()
        for r in rows:
            r["created_at"] = r["created_at"].astimezone(timezone.utc).isoformat()
        return rows


def verify_audit_chain(tenant_id: str | None = None, tamper_simulation: bool = False) -> dict:
    """重新计算 SHA-256 哈希链；tamper_simulation=True 时仅在内存副本模拟篡改，不改动真实审计库。"""
    with audit_conn() as conn, conn.cursor() as cur:
        if tenant_id:
            cur.execute(
                """
                SELECT event_id, seq_no, tenant_id, actor_id, actor_name, action, target, outcome, detail,
                       request_id, prev_hash, event_hash, created_at
                FROM audit_events WHERE tenant_id = %s ORDER BY tenant_id, seq_no ASC
                """,
                (tenant_id,),
            )
        else:
            cur.execute(
                """
                SELECT event_id, seq_no, tenant_id, actor_id, actor_name, action, target, outcome, detail,
                       request_id, prev_hash, event_hash, created_at
                FROM audit_events ORDER BY tenant_id, seq_no ASC
                """
            )
        rows = [dict(r) for r in cur.fetchall()]

    if not rows:
        return {
            "valid": None,
            "status": "EMPTY",
            "message": "无可验证事件",
            "checked_events": 0,
            "chains": 0,
            "tamper_simulation": tamper_simulation,
            "tampered_target": None,
            "failures": [],
            "verified_at": datetime.now(timezone.utc).isoformat(),
        }

    tampered_target = None
    if tamper_simulation and rows:
        mid = len(rows) // 2
        rows[mid]["detail"] = rows[mid]["detail"] + " [模拟篡改]"
        tampered_target = {"tenant_id": rows[mid]["tenant_id"], "seq_no": rows[mid]["seq_no"], "event_id": rows[mid]["event_id"]}

    by_tenant: dict[str, list[dict]] = {}
    for r in rows:
        by_tenant.setdefault(r["tenant_id"], []).append(r)

    failures = []
    checked = 0
    for tid, evs in by_tenant.items():
        prev_hash = _GENESIS_HASH
        expected_seq = 1
        for ev in evs:
            checked += 1
            if ev["seq_no"] != expected_seq:
                failures.append({"tenant_id": tid, "seq_no": ev["seq_no"], "reason": "序号不连续"})
            if ev["prev_hash"] != prev_hash:
                failures.append({"tenant_id": tid, "seq_no": ev["seq_no"], "reason": "前序哈希不匹配"})
            created_iso = _fmt_ts(ev["created_at"]) if isinstance(ev["created_at"], datetime) else str(ev["created_at"])
            canonical = _canonical_event(
                ev["seq_no"], ev["tenant_id"], ev["actor_id"], ev["actor_name"], ev["action"],
                ev["target"], ev["outcome"], ev["detail"], ev["request_id"], created_iso,
            )
            recalc = compute_event_hash(ev["prev_hash"], canonical)
            if recalc != ev["event_hash"]:
                failures.append({
                    "tenant_id": tid,
                    "seq_no": ev["seq_no"],
                    "event_id": ev["event_id"],
                    "reason": "事件哈希校验失败，内容疑似被修改",
                    "stored_hash": ev["event_hash"][:16] + "…",
                    "recalc_hash": recalc[:16] + "…",
                })
            prev_hash = ev["event_hash"]
            expected_seq += 1

    return {
        "valid": len(failures) == 0,
        "checked_events": checked,
        "chains": len(by_tenant),
        "tamper_simulation": tamper_simulation,
        "tampered_target": tampered_target,
        "failures": failures,
        "verified_at": datetime.now(timezone.utc).isoformat(),
    }


def probe_append_only_permission() -> dict:
    """实际向 PostgreSQL 尝试 UPDATE 与 DELETE，并核验 SQLSTATE 42501 与 TRUNCATE 权限。"""
    results: dict[str, dict] = {}
    for op, sql in (
        ("update", "UPDATE audit_events SET detail = 'illegal' WHERE 1 = 0"),
        ("delete", "DELETE FROM audit_events WHERE 1 = 0"),
    ):
        try:
            with audit_conn() as conn, conn.cursor() as cur:
                cur.execute(sql)
            results[op] = {"blocked": False, "sqlstate": None, "error": None}
        except psycopg.errors.InsufficientPrivilege as exc:
            results[op] = {"blocked": True, "sqlstate": exc.sqlstate, "error": str(exc).splitlines()[0]}
        except Exception as exc:
            results[op] = {"blocked": False, "sqlstate": getattr(exc, "sqlstate", None), "error": str(exc).splitlines()[0]}

    try:
        with audit_conn() as conn, conn.cursor() as cur:
            cur.execute("SELECT has_table_privilege(current_user, 'audit_events', 'TRUNCATE') AS can_trunc, has_table_privilege(current_user, 'audit_events', 'UPDATE') AS can_upd, has_table_privilege(current_user, 'audit_events', 'DELETE') AS can_del")
            priv = cur.fetchone()
        results["truncate"] = {
            "blocked": not bool(priv["can_trunc"]),
            "sqlstate": "PRIV_CHECK",
            "error": None if priv["can_trunc"] else "has_table_privilege(..., 'TRUNCATE') = false",
        }
        results["privilege_matrix"] = {
            "update": bool(priv["can_upd"]),
            "delete": bool(priv["can_del"]),
            "truncate": bool(priv["can_trunc"]),
        }
    except Exception as exc:
        results["truncate"] = {"blocked": False, "sqlstate": getattr(exc, "sqlstate", None), "error": str(exc).splitlines()[0]}
    return results
