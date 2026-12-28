# -*- coding: utf-8 -*-
"""M7 运行观测与用量统计：累计接口调用与模式 B 运行时长，按申请量与样例用量中的较大值估算成本。"""
from .db import admin_conn

# 演示单价（仅用于展示成本分摊比例，非报价、不扣款）
CPU_CORE_UNIT_PRICE = 120.0
API_100_UNIT_PRICE = 1.5
MODE_B_MIN_UNIT_PRICE = 0.8


def record_usage(tenant_id: str, service_id: str, api_calls: int = 1, mode_b_seconds: float = 0.0) -> bool:
    if not tenant_id:
        return False
    try:
        with admin_conn() as conn, conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO metering_records (tenant_id, service_id, api_calls, mode_b_seconds)
                VALUES (%s, %s, %s, %s)
                """,
                (tenant_id, service_id, api_calls, mode_b_seconds),
            )
        return True
    except Exception:
        return False


def get_showback_report() -> dict:
    with admin_conn() as conn, conn.cursor() as cur:
        cur.execute(
            """
            SELECT t.tenant_id, t.tenant_name, t.level, t.cost_center, t.isolation_tier,
                   COALESCE(q.cpu_limit, 0) AS cpu_limit,
                   COALESCE(q.cpu_request, 0) AS cpu_request,
                   COALESCE(q.cpu_usage_sample, 0) AS cpu_usage_sample,
                   COALESCE(q.api_qps_limit, 20) AS api_qps_limit,
                   COALESCE(SUM(m.api_calls), 0) AS total_api_calls,
                   COALESCE(SUM(m.mode_b_seconds), 0) AS total_mode_b_seconds
            FROM platform_tenant t
            LEFT JOIN LATERAL (
                SELECT cpu_limit, cpu_request, cpu_usage_sample, api_qps_limit
                FROM tenant_quota WHERE tenant_id = t.tenant_id AND is_active = TRUE ORDER BY quota_id DESC LIMIT 1
            ) q ON TRUE
            LEFT JOIN metering_records m ON m.tenant_id = t.tenant_id
            WHERE t.level = 2
            GROUP BY t.tenant_id, t.tenant_name, t.level, t.cost_center, t.isolation_tier,
                     q.cpu_limit, q.cpu_request, q.cpu_usage_sample, q.api_qps_limit
            ORDER BY t.tenant_id
            """
        )
        rows = cur.fetchall()

    items = []
    grand_total = 0.0
    for r in rows:
        req = float(r["cpu_request"])
        usage = float(r["cpu_usage_sample"])
        billed_cpu = max(req, usage)
        calls = int(r["total_api_calls"])
        secs = float(r["total_mode_b_seconds"])
        cpu_cost = round(billed_cpu * CPU_CORE_UNIT_PRICE, 2)
        api_cost = round((calls / 100.0) * API_100_UNIT_PRICE, 2)
        mode_b_cost = round((secs / 60.0) * MODE_B_MIN_UNIT_PRICE, 2)
        subtotal = round(cpu_cost + api_cost + mode_b_cost, 2)
        grand_total += subtotal
        items.append({
            "tenant_id": r["tenant_id"],
            "tenant_name": r["tenant_name"],
            "cost_center": r["cost_center"],
            "isolation_tier": r["isolation_tier"],
            "cpu_limit": float(r["cpu_limit"]),
            "cpu_request": req,
            "cpu_usage_sample": usage,
            "billed_cpu_max": billed_cpu,
            "api_qps_limit": int(r["api_qps_limit"]),
            "total_api_calls": calls,
            "total_mode_b_seconds": round(secs, 2),
            "cpu_cost": cpu_cost,
            "api_cost": api_cost,
            "mode_b_cost": mode_b_cost,
            "showback_amount": subtotal,
        })

    for it in items:
        it["share_pct"] = round((it["showback_amount"] / grand_total * 100.0), 1) if grand_total > 0 else 0.0

    return {
        "mode": "统计结果包含预置样例与演示期间新增记录，按演示单价估算，仅供参考，不扣款、不冻结预算",
        "formula": "CPU 按申请量与样例用量中的较大值折算；接口调用按次数累计；独占复算实例按运行时长计入",
        "unit_prices": {
            "cpu_core": CPU_CORE_UNIT_PRICE,
            "api_per_100": API_100_UNIT_PRICE,
            "mode_b_per_minute": MODE_B_MIN_UNIT_PRICE,
        },
        "grand_total_demo": round(grand_total, 2),
        "items": items,
    }
