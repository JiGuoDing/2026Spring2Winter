"""确定性构建第五版实验三多场景局部修复评测集（exp3_multiscene）。

特性：
1. 绝不修改 dataset/db/snapshots/v0.sqlite 或六个 v0.3.0 冻结核心文件；
2. 所有 SQL 真值由 dataset/db/executor.py 在独立副本上实际执行生成；
3. version_catalog 严格由基础库与目标库的真实行级哈希差自动导出，保证 rows_changed <=> version_bumped；
4. 严格隔离 online_visible 与 eval_only，禁止离线参考字段进入在线视图。
"""
from __future__ import annotations

import hashlib
import json
import shutil
import sqlite3
import sys
from pathlib import Path

EXP_DIR = Path(__file__).resolve().parent
DATASET_DIR = EXP_DIR.parents[1]
BASE_V0_SRC = DATASET_DIR / "db" / "snapshots" / "v0.sqlite"
if str(DATASET_DIR / "db") not in sys.path:
    sys.path.insert(0, str(DATASET_DIR / "db"))

import executor  # noqa: E402

SEED = 20261214
CONTRACT_PATH = EXP_DIR / "SCHEMA_CONTRACT.json"

# 18 个事件中需要独立目标 SQLite 副本的数据库变更事件
DB_MUTATING_EVENTS = frozenset({"E02", "E03", "E07", "E08", "E09", "E10", "E11", "E16"})

REGION_STORE_MAP = {
    "RG01": 105,
    "RG02": 106,
    "RG03": 107,
    "RG04": 108,
    "RG05": 101,
}

# 用于生成 base_v0.sqlite 的确定性数据增强参数
T3_STORE_SPECS = {
    101: {"orders": 50, "order_amt": 1000.0, "refund_rows": 10, "refund_amt": 1250.0},  # 25.0%
    102: {"orders": 50, "order_amt": 1000.0, "refund_rows": 10, "refund_amt": 1000.0},  # 20.0%
    103: {"orders": 50, "order_amt": 1000.0, "refund_rows": 10, "refund_amt": 750.0},   # 15.0%
    104: {"orders": 50, "order_amt": 1000.0, "refund_rows": 10, "refund_amt": 500.0},   # 10.0%
    105: {"orders": 50, "order_amt": 1000.0, "refund_rows": 10, "refund_amt": 300.0},   # 6.0%
}

T4_REGION_SPECS = {
    "RG01": {"store_key": 105, "total": 60, "delayed": 27},  # 0.4500
    "RG02": {"store_key": 106, "total": 60, "delayed": 21},  # 0.3500
    "RG03": {"store_key": 107, "total": 60, "delayed": 16},  # 0.2667
    "RG04": {"store_key": 108, "total": 60, "delayed": 11},  # 0.1833
    "RG05": {"store_key": 101, "total": 60, "delayed": 5},   # 0.0833
}


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            blk = f.read(1024 * 1024)
            if not blk:
                break
            h.update(blk)
    return h.hexdigest().upper()


def sha256_obj(obj: object) -> str:
    raw = json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()[:16]


def write_json(path: Path, obj: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def write_jsonl(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        for row in rows:
            f.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")


def compute_db_hashes(db_path: Path, contract: dict) -> dict:
    """计算指定 SQLite 文件全部表与显式声明分区的精确行级哈希。"""
    con = sqlite3.connect(db_path.resolve().as_uri() + "?mode=ro&immutable=1", uri=True)
    try:
        tables = [
            r[0]
            for r in con.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name"
            )
        ]
        table_hashes: dict[str, str] = {}
        for t in tables:
            pk = con.execute(f'PRAGMA table_info("{t}")').fetchone()[1]
            rows = con.execute(f'SELECT * FROM "{t}" ORDER BY "{pk}"').fetchall()
            table_hashes[t] = sha256_obj(rows)

        partition_hashes: dict[str, dict[str, str]] = {}
        p_specs = contract["version_model"]["declared_partitioned_tables"]
        for t, spec in sorted(p_specs.items()):
            pk = con.execute(f'PRAGMA table_info("{t}")').fetchone()[1]
            p_map: dict[str, str] = {}
            if spec["partition_col"] == "region_code":
                for pval in spec["partitions"]:
                    rows = con.execute(
                        f'SELECT f.* FROM "{t}" f '
                        f'JOIN "{spec["via_dim_table"]}" d ON f."{spec["join_fk"]}" = d."{spec["dim_pk"]}" '
                        f'WHERE d.region_code = ? ORDER BY f."{pk}"',
                        (pval,),
                    ).fetchall()
                    p_map[pval] = sha256_obj(rows)
            elif spec["partition_col"] == "date_month":
                for pval in spec["partitions"]:
                    ym = int(pval.replace("-", ""))
                    lo, hi = ym * 100 + 1, ym * 100 + 31
                    rows = con.execute(
                        f'SELECT * FROM "{t}" WHERE "{spec["date_col"]}" BETWEEN ? AND ? ORDER BY "{pk}"',
                        (lo, hi),
                    ).fetchall()
                    p_map[pval] = sha256_obj(rows)
            partition_hashes[t] = p_map
        return {"tables": table_hashes, "partitions": partition_hashes}
    finally:
        con.close()


def build_base_v0(base_path: Path) -> None:
    """从冻结 v0.sqlite 拷贝并确定性注入 T3/T4/T6 均衡实验数据。"""
    base_path.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(BASE_V0_SRC, base_path)
    con = sqlite3.connect(str(base_path))
    try:
        with con:
            # 1. T3: 为 101..105 门店补充 2024-04 均衡订单、退款、工单、物流数据
            # 先将 101..105 在 2024-04 的既有极少数随机噪声行置为已删，确保各店数据完全可控无歧义
            for tbl in ("fact_orders", "fact_refunds"):
                con.execute(
                    f"UPDATE {tbl} SET is_deleted = 1 "
                    "WHERE store_key IN (101,102,103,104,105) AND date_key BETWEEN 20240401 AND 20240430"
                )

            ord_id = 20001
            ref_id = 20001
            tik_id = 20001
            shp_id = 20001
            for sk, sp in sorted(T3_STORE_SPECS.items()):
                reg_idx = ((sk - 101) % 8) + 1
                for i in range(sp["orders"]):
                    dk = 20240401 + (i % 28)
                    amt = sp["order_amt"]
                    con.execute(
                        """INSERT INTO fact_orders (
                            orders_id, date_key, updated_at, etl_batch_id,
                            quantity, amount, gross_amount, net_amount, discount_amount,
                            tax_amount, unit_price, cost_amount, currency_code, order_no,
                            customer_key, product_key, store_key, channel_key, status_code, is_deleted
                        ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                        (
                            ord_id, dk, "2024-05-15T00:00:00Z", "batch_20240515_v0",
                            1.0, amt, amt, amt, 0.0, 0.0, amt, round(amt * 0.6, 2),
                            "CNY", f"EXP3-ORD-{sk}-{i:03d}", 10 + (i % 20), 20 + (i % 10),
                            sk, reg_idx, "completed", 0,
                        ),
                    )
                    ord_id += 1
                for i in range(sp["refund_rows"]):
                    dk = 20240402 + (i * 2 % 27)
                    amt = sp["refund_amt"]
                    con.execute(
                        """INSERT INTO fact_refunds (
                            refunds_id, date_key, updated_at, etl_batch_id,
                            quantity, amount, gross_amount, net_amount, discount_amount,
                            tax_amount, unit_price, cost_amount, currency_code, order_no,
                            customer_key, product_key, store_key, channel_key, status_code, is_deleted
                        ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                        (
                            ref_id, dk, "2024-05-15T00:00:00Z", "batch_20240515_v0",
                            1.0, amt, amt, amt, 0.0, 0.0, amt, round(amt * 0.5, 2),
                            "CNY", f"EXP3-REF-{sk}-{i:03d}", 10 + (i % 20), 20 + (i % 10),
                            sk, reg_idx, "completed", 0,
                        ),
                    )
                    ref_id += 1
                for i in range(6):
                    dk = 20240403 + i * 4
                    con.execute(
                        """INSERT INTO fact_tickets (
                            tickets_id, date_key, updated_at, etl_batch_id,
                            quantity, amount, gross_amount, net_amount, discount_amount,
                            tax_amount, unit_price, cost_amount, currency_code, order_no,
                            customer_key, product_key, store_key, channel_key, status_code, is_deleted
                        ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                        (
                            tik_id, dk, "2024-05-15T00:00:00Z", "batch_20240515_v0",
                            1.0, 50.0 + sk % 10, 50.0 + sk % 10, 50.0 + sk % 10, 0.0, 0.0,
                            50.0, 20.0, "CNY", f"EXP3-TIK-{sk}-{i:02d}", 10 + i, 20 + i,
                            sk, reg_idx, "resolved" if i % 2 == 0 else "open", 0,
                        ),
                    )
                    tik_id += 1
                    con.execute(
                        """INSERT INTO fact_shipments (
                            shipments_id, date_key, updated_at, etl_batch_id,
                            quantity, amount, gross_amount, net_amount, discount_amount,
                            tax_amount, unit_price, cost_amount, currency_code, order_no,
                            customer_key, product_key, store_key, channel_key, status_code, is_deleted
                        ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                        (
                            shp_id, dk, "2024-05-15T00:00:00Z", "batch_20240515_v0",
                            2.0, 120.0 + sk % 10, 120.0 + sk % 10, 120.0 + sk % 10, 0.0, 0.0,
                            60.0, 30.0, "CNY", f"EXP3-SHP-{sk}-{i:02d}", 10 + i, 20 + i,
                            sk, reg_idx, "shipped" if i % 3 == 0 else "completed", 0,
                        ),
                    )
                    shp_id += 1

            # 2. T4: 为 RG01..RG05 补充 2024-04 履约、库存快照、采购订单数据
            # 先将 RG01..RG05 对应 2024-04 既有行在 fact_deliveries 中规范为 completed，以免小分母随机噪声干扰
            con.execute(
                "UPDATE fact_deliveries SET is_deleted = 1 "
                "WHERE date_key BETWEEN 20240401 AND 20240430 "
                "AND store_key IN (SELECT store_id FROM dim_store WHERE region_code IN ('RG01','RG02','RG03','RG04','RG05'))"
            )
            del_id = 20001
            inv_id = 20001
            sup_id = 20001
            for reg, sp in sorted(T4_REGION_SPECS.items()):
                sk = sp["store_key"]
                for i in range(sp["total"]):
                    dk = 20240401 + (i % 28)
                    st = "created" if i < sp["delayed"] else "completed"
                    con.execute(
                        """INSERT INTO fact_deliveries (
                            deliveries_id, date_key, updated_at, etl_batch_id,
                            quantity, amount, gross_amount, net_amount, discount_amount,
                            tax_amount, unit_price, cost_amount, currency_code, order_no,
                            customer_key, product_key, store_key, channel_key, status_code, is_deleted
                        ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                        (
                            del_id, dk, "2024-05-15T00:00:00Z", "batch_20240515_v0",
                            1.0, 200.0, 200.0, 200.0, 0.0, 0.0, 200.0, 120.0,
                            "CNY", f"EXP3-DEL-{reg}-{i:03d}", 30 + (i % 10), 40 + (i % 10),
                            sk, 1, st, 0,
                        ),
                    )
                    del_id += 1
                for i in range(8):
                    dk = 20240405 + i * 3
                    con.execute(
                        """INSERT INTO fact_inventory_snapshot (
                            inventory_snapshot_id, date_key, updated_at, etl_batch_id,
                            quantity, amount, gross_amount, net_amount, discount_amount,
                            tax_amount, unit_price, cost_amount, currency_code, order_no,
                            customer_key, product_key, store_key, channel_key, status_code, is_deleted
                        ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                        (
                            inv_id, dk, "2024-05-15T00:00:00Z", "batch_20240515_v0",
                            50.0 + i * 5, 5000.0, 5000.0, 5000.0, 0.0, 0.0, 100.0, 80.0,
                            "CNY", f"EXP3-INV-{reg}-{i:02d}", 30 + i, 40 + i,
                            sk, 1, "active", 0,
                        ),
                    )
                    inv_id += 1
                    con.execute(
                        """INSERT INTO fact_supplier_orders (
                            supplier_orders_id, date_key, updated_at, etl_batch_id,
                            quantity, amount, gross_amount, net_amount, discount_amount,
                            tax_amount, unit_price, cost_amount, currency_code, order_no,
                            customer_key, product_key, store_key, channel_key, status_code, is_deleted
                        ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                        (
                            sup_id, dk, "2024-05-15T00:00:00Z", "batch_20240515_v0",
                            20.0 + i * 2, 3200.0, 3200.0, 3200.0, 0.0, 0.0, 160.0, 110.0,
                            "CNY", f"EXP3-SUP-{reg}-{i:02d}", 30 + i, 40 + i,
                            sk, 1, "pending" if i % 2 == 0 else "completed", 0,
                        ),
                    )
                    sup_id += 1
    finally:
        con.close()


def build_event_delta_dbs(base_path: Path, events_db_dir: Path) -> dict[str, Path]:
    """为 8 个数据库变更事件生成独立 SQLite 副本，其余事件直接复用 base_v0.sqlite。"""
    events_db_dir.mkdir(parents=True, exist_ok=True)
    db_map: dict[str, Path] = {}

    for i in range(1, 19):
        eid = f"E{i:02d}"
        if eid not in DB_MUTATING_EVENTS:
            db_map[eid] = base_path
            continue
        dst = events_db_dir / f"{eid}.sqlite"
        shutil.copyfile(base_path, dst)
        con = sqlite3.connect(str(dst))
        try:
            with con:
                if eid == "E02":
                    con.execute(
                        "UPDATE fact_refunds SET net_amount = ROUND(net_amount + 5000.0, 2), "
                        "updated_at = '2024-05-15T06:00:00Z', etl_batch_id = 'batch_e02' "
                        "WHERE refunds_id = (SELECT MIN(refunds_id) FROM fact_refunds WHERE is_deleted=0 AND currency_code='CNY' AND date_key BETWEEN 20240401 AND 20240430)"
                    )
                elif eid == "E03":
                    # 全局快照换版：推进全库所有 60 张表的首行批次标识并更新核心事实表金额
                    tbls = [
                        r[0]
                        for r in con.execute(
                            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name"
                        )
                    ]
                    for t in tbls:
                        pk = con.execute(f'PRAGMA table_info("{t}")').fetchone()[1]
                        con.execute(
                            f'UPDATE "{t}" SET updated_at = ?, etl_batch_id = ? '
                            f'WHERE "{pk}" = (SELECT MIN("{pk}") FROM "{t}")',
                            ("2024-05-15T06:00:00Z", "batch_20240515_v1"),
                        )
                    for t in ("fact_sales_daily", "fact_refunds", "fact_inventory_snapshot"):
                        pk = con.execute(f'PRAGMA table_info("{t}")').fetchone()[1]
                        if t == "fact_inventory_snapshot":
                            con.execute(
                                f'UPDATE "{t}" SET quantity = ROUND(quantity + 100.0, 2) '
                                f'WHERE "{pk}" = (SELECT MIN("{pk}") FROM "{t}" WHERE is_deleted=0 AND currency_code=\'CNY\' AND date_key BETWEEN 20240401 AND 20240430)'
                            )
                        else:
                            con.execute(
                                f'UPDATE "{t}" SET net_amount = ROUND(net_amount + 8000.0, 2) '
                                f'WHERE "{pk}" = (SELECT MIN("{pk}") FROM "{t}" WHERE is_deleted=0 AND currency_code=\'CNY\' AND date_key BETWEEN 20240401 AND 20240430)'
                            )
                elif eid == "E07":
                    # A 店 (101) 退款微调：保持 Top-3 {101, 102, 103} 不变
                    con.execute(
                        "UPDATE fact_refunds SET net_amount = ROUND(net_amount + 600.0, 2), "
                        "updated_at = '2024-05-15T06:00:00Z', etl_batch_id = 'batch_e07' "
                        "WHERE refunds_id = (SELECT MIN(refunds_id) FROM fact_refunds WHERE store_key=101 AND is_deleted=0 AND currency_code='CNY' AND date_key BETWEEN 20240401 AND 20240430)"
                    )
                elif eid == "E08":
                    # 101 退出、104 进入 -> {102, 103, 104}
                    con.execute(
                        "UPDATE fact_refunds SET net_amount = 150.0, "
                        "updated_at = '2024-05-15T06:00:00Z', etl_batch_id = 'batch_e08' "
                        "WHERE store_key = 101 AND is_deleted = 0 AND currency_code = 'CNY' AND date_key BETWEEN 20240401 AND 20240430"
                    )
                elif eid == "E09":
                    # 101, 102 退出、105 升至榜首 -> {105, 104, 103}
                    con.execute(
                        "UPDATE fact_refunds SET net_amount = 120.0, "
                        "updated_at = '2024-05-15T06:00:00Z', etl_batch_id = 'batch_e09' "
                        "WHERE store_key IN (101, 102) AND is_deleted = 0 AND currency_code = 'CNY' AND date_key BETWEEN 20240401 AND 20240430"
                    )
                    con.execute(
                        "UPDATE fact_refunds SET net_amount = 1400.0, "
                        "updated_at = '2024-05-15T06:00:00Z', etl_batch_id = 'batch_e09' "
                        "WHERE store_key = 105 AND is_deleted = 0 AND currency_code = 'CNY' AND date_key BETWEEN 20240401 AND 20240430"
                    )
                elif eid == "E10":
                    # 仅 RG01 (store_key=105) 分区更新，排名仍为 {RG01, RG02, RG03}
                    con.execute(
                        "UPDATE fact_deliveries SET status_code = 'created', "
                        "updated_at = '2024-05-15T06:00:00Z', etl_batch_id = 'batch_e10' "
                        "WHERE deliveries_id IN ("
                        "  SELECT deliveries_id FROM fact_deliveries WHERE store_key = 105 AND status_code = 'completed' "
                        "  AND date_key BETWEEN 20240401 AND 20240430 LIMIT 2"
                        ")"
                    )
                    con.execute(
                        "UPDATE fact_inventory_snapshot SET quantity = ROUND(quantity + 25.0, 2), "
                        "updated_at = '2024-05-15T06:00:00Z', etl_batch_id = 'batch_e10' "
                        "WHERE store_key = 105 AND date_key BETWEEN 20240401 AND 20240430"
                    )
                elif eid == "E11":
                    # 仅 RG01 (store_key=105) 履约恢复，排名变为 {RG02, RG03, RG04}
                    con.execute(
                        "UPDATE fact_deliveries SET status_code = 'completed', "
                        "updated_at = '2024-05-15T06:00:00Z', etl_batch_id = 'batch_e11' "
                        "WHERE deliveries_id IN ("
                        "  SELECT deliveries_id FROM fact_deliveries WHERE store_key = 105 AND status_code = 'created' "
                        "  AND date_key BETWEEN 20240401 AND 20240430 LIMIT 20"
                        ")"
                    )
                elif eid == "E16":
                    # 仅 fact_invoices 的 2024-04 月分区更新，2024-01..03 原封不动
                    con.execute(
                        "UPDATE fact_invoices SET net_amount = ROUND(net_amount + 4200.0, 2), "
                        "updated_at = '2024-05-15T06:00:00Z', etl_batch_id = 'batch_e16' "
                        "WHERE invoices_id = ("
                        "  SELECT MIN(invoices_id) FROM fact_invoices "
                        "  WHERE date_key BETWEEN 20240401 AND 20240430 AND is_deleted = 0 AND currency_code = 'CNY'"
                        ")"
                    )
        finally:
            con.close()
        db_map[eid] = dst
    return db_map


def build_docs_v0() -> list[dict]:
    """生成带显式元数据过滤键的实验三基准知识库文档。"""
    base_ts = "2024-05-15T00:00:00Z"
    docs = [
        ("doc_sales_topic", "sales", "whitepaper", "sales_overview", "ALL", "ALL", "staff",
         "销售总览汇总采用人民币记账口径并剔除作废行，重点追踪净成交额与订单量月度变动。"),
        ("doc_refund_policy", "sales", "metric", "refund_policy", "ALL", "ALL", "staff",
         "退款分析默认统计最近 7 天（2024-04-24 至 2024-04-30）人民币有效退款额，剔除 is_deleted=1 记录。"),
        ("doc_tax_rule", "sales", "whitepaper", "tax_compliance", "ALL", "ALL", "staff",
         "退货与税务核验按全期有效退货净额对照校验，仅在币种或作废口径变化时重新核算。"),
        ("doc_inv_topic", "ops", "whitepaper", "ops_overview", "ALL", "ALL", "staff",
         "运营总览关注全仓有效库存数量与标准履约水平，不涉及仓配异常专项处置。"),
        ("doc_warehouse_rule", "ops", "whitepaper", "warehouse_rule", "ALL", "ALL", "staff",
         "仓配规则要求对异常波动仓库复核库存结余与分拣时效，作为旧政策下的附加分析分支。"),
        ("doc_ops_shared_basis", "ops", "metric", "ops_overview", "ALL", "ALL", "staff",
         "运营基础口径定义：金额统一按人民币净额计，数量按未作废记录汇总，固定总览与专项分析共用本口径。"),
        ("doc_store_101", "sales", "whitepaper", "store_policy", "ALL", "101", "staff",
         "101 号门店售后重点核查高客单价商品退货与客服工单响应时效。"),
        ("doc_store_102", "sales", "whitepaper", "store_policy", "ALL", "102", "staff",
         "102 号门店售后关注华东区域配送延迟导致的客诉工单积压。"),
        ("doc_store_103", "sales", "whitepaper", "store_policy", "ALL", "103", "staff",
         "103 号门店售后需同时比对工单积压与跨区调拨物流单状态。"),
        ("doc_store_104", "sales", "whitepaper", "store_policy", "ALL", "104", "staff",
         "104 号门店售后优先排查直营渠道签收异常引发的退款申请。"),
        ("doc_store_105", "sales", "whitepaper", "store_policy", "ALL", "105", "staff",
         "105 号门店售后重点审查活动促销期集中退换货工单。"),
        ("doc_sla_RG01", "supply", "whitepaper", "region_sla", "RG01", "ALL", "staff",
         "RG01 华东大区仓配 SLA 规定 24 小时出库率不低于 96%，关注跨省干线调拨。"),
        ("doc_sla_RG02", "supply", "whitepaper", "region_sla", "RG02", "ALL", "staff",
         "RG02 华北大区仓配 SLA 关注分拨中心波次截单与极端天气备援运力。"),
        ("doc_sla_RG03", "supply", "whitepaper", "region_sla", "RG03", "ALL", "staff",
         "RG03 华南大区仓配 SLA 重点监控冷链与快消品当日履约延迟率。"),
        ("doc_sla_RG04", "supply", "whitepaper", "region_sla", "RG04", "ALL", "staff",
         "RG04 华中大区仓配 SLA 关注中转仓补货周期与供应商准时交付率。"),
        ("doc_fin_standard", "finance", "metric", "finance_standard", "ALL", "ALL", "restricted",
         "财务营收对账标准：按自然月核对有效人民币开票净额与成本额，剔除作废单据。"),
        ("doc_audit_threshold", "finance", "whitepaper", "audit_threshold", "ALL", "ALL", "restricted",
         "审计阈值政策：单月待处理合同金额超过 50,000 元时须开展中风险合同专项审查。"),
        ("doc_audit_detail", "finance", "whitepaper", "audit_detail", "ALL", "ALL", "restricted",
         "中风险合同专项审计细则：核查 pending 合同与近月取消回款笔数及金额。"),
    ]
    out = []
    for did, dom, dtype, sub, reg, st, perm, txt in docs:
        out.append({
            "doc_id": did,
            "version": 1,
            "domain": dom,
            "doc_type": dtype,
            "sub_topic": sub,
            "region_scope": reg,
            "store_scope": st,
            "permission": perm,
            "updated_at": base_ts,
            "chunks": [{"chunk_id": f"{did}#p01", "text": txt}],
        })
    return out


def build_event_doc_deltas() -> dict[str, list[dict]]:
    """构造各事件引入的新版本或新增文档。"""
    ts = "2024-05-15T06:00:00Z"
    return {
        "E01": [{
            "doc_id": "doc_refund_supp_e01", "version": 1, "domain": "sales", "doc_type": "whitepaper",
            "sub_topic": "refund_policy", "region_scope": "ALL", "store_scope": "ALL", "permission": "staff",
            "updated_at": ts, "change_op": "add_doc",
            "chunks": [{"chunk_id": "doc_refund_supp_e01#p01", "text": "补充说明：4 月退款汇总需同步备注线上渠道退款确认时间规则，不改写销售总览口径。"}],
        }],
        "E04": [{
            "doc_id": "doc_packaging_e04", "version": 1, "domain": "sales", "doc_type": "note",
            "sub_topic": "packaging", "region_scope": "ALL", "store_scope": "ALL", "permission": "staff",
            "updated_at": ts, "change_op": "add_doc",
            "chunks": [{"chunk_id": "doc_packaging_e04#p01", "text": "物流包装损耗记录规范更新，仅适用于包材核算专题，不影响退款政策与税务合规。"}],
        }],
        "E05": [{
            "doc_id": "doc_refund_policy", "version": 2, "domain": "sales", "doc_type": "metric",
            "sub_topic": "refund_policy", "region_scope": "ALL", "store_scope": "ALL", "permission": "staff",
            "updated_at": ts, "change_op": "modify_doc",
            "chunks": [{"chunk_id": "doc_refund_policy#p01", "text": "修订后的退款分析统计窗口由最近 7 天扩大为最近 30 天（2024-04-01 至 2024-04-30），仍采用人民币有效口径。"}],
        }],
        "E06": [
            {
                "doc_id": "doc_refund_policy", "version": 2, "domain": "sales", "doc_type": "metric",
                "sub_topic": "refund_policy", "region_scope": "ALL", "store_scope": "ALL", "permission": "staff",
                "updated_at": ts, "change_op": "modify_doc",
                "chunks": [{"chunk_id": "doc_refund_policy#p01", "text": "全局口径重置：退款与退货合规统计改为全币种合并且包含历史冲正记录（含作废标识待复核）。"}],
            },
            {
                "doc_id": "doc_tax_rule", "version": 2, "domain": "sales", "doc_type": "whitepaper",
                "sub_topic": "tax_compliance", "region_scope": "ALL", "store_scope": "ALL", "permission": "staff",
                "updated_at": ts, "change_op": "modify_doc",
                "chunks": [{"chunk_id": "doc_tax_rule#p01", "text": "全币种及冲正口径下，税务复核须重新核对全部明细金额。"}],
            },
        ],
        "E08": [{
            "doc_id": "doc_store_101", "version": 2, "domain": "sales", "doc_type": "whitepaper",
            "sub_topic": "store_policy", "region_scope": "ALL", "store_scope": "101", "permission": "staff",
            "updated_at": ts, "change_op": "modify_doc",
            "chunks": [{"chunk_id": "doc_store_101#p01", "text": "101 号门店整改后售后流程已调整，本条仅用于 101 号门店下钻分支。"}],
        }],
        "E09": [
            {
                "doc_id": "doc_store_101", "version": 2, "domain": "sales", "doc_type": "whitepaper",
                "sub_topic": "store_policy", "region_scope": "ALL", "store_scope": "101", "permission": "staff",
                "updated_at": ts, "change_op": "modify_doc",
                "chunks": [{"chunk_id": "doc_store_101#p01", "text": "101 号门店售后规则修订（仅 101 分支专用）。"}],
            },
            {
                "doc_id": "doc_store_102", "version": 2, "domain": "sales", "doc_type": "whitepaper",
                "sub_topic": "store_policy", "region_scope": "ALL", "store_scope": "102", "permission": "staff",
                "updated_at": ts, "change_op": "modify_doc",
                "chunks": [{"chunk_id": "doc_store_102#p01", "text": "102 号门店售后规则修订（仅 102 分支专用）。"}],
            },
        ],
        "E11": [{
            "doc_id": "doc_sla_RG01", "version": 2, "domain": "supply", "doc_type": "whitepaper",
            "sub_topic": "region_sla", "region_scope": "RG01", "store_scope": "ALL", "permission": "staff",
            "updated_at": ts, "change_op": "modify_doc",
            "chunks": [{"chunk_id": "doc_sla_RG01#p01", "text": "RG01 华东大区完成分拨提速整改，履约 SLA 阈值已更新。"}],
        }],
        "E12": [{
            "doc_id": "doc_typhoon_RG02", "version": 1, "domain": "supply", "doc_type": "note",
            "sub_topic": "region_sla", "region_scope": "RG02", "store_scope": "ALL", "permission": "staff",
            "updated_at": ts, "change_op": "add_doc",
            "chunks": [{"chunk_id": "doc_typhoon_RG02#p01", "text": "RG02 异常通告：华北干线受强对流天气影响，须在 RG02 排查中补核采购履约应急库存。"}],
        }],
        "E13": [{
            "doc_id": "doc_wh_exc_e13", "version": 1, "domain": "ops", "doc_type": "note",
            "sub_topic": "warehouse_exception", "region_scope": "ALL", "store_scope": "ALL", "permission": "staff",
            "updated_at": ts, "change_op": "add_doc",
            "chunks": [{"chunk_id": "doc_wh_exc_e13#p01", "text": "仓配异常新规：华南中转仓出现分拣延迟，动态异常分析路须补核发货异常统计。"}],
        }],
        "E14": [{
            "doc_id": "doc_refund_policy", "version": 2, "domain": "sales", "doc_type": "metric",
            "sub_topic": "refund_policy", "region_scope": "ALL", "store_scope": "ALL", "permission": "staff",
            "updated_at": ts, "change_op": "modify_doc",
            "chunks": [{"chunk_id": "doc_refund_policy#p01", "text": "新政策新增库存与运营风险复核分支，将原固定总览中的库存快照核验及通用运营说明迁入该分支。"}],
        }],
        "E15": [
            {
                "doc_id": "doc_refund_policy", "version": 2, "domain": "sales", "doc_type": "metric",
                "sub_topic": "refund_policy", "region_scope": "ALL", "store_scope": "ALL", "permission": "staff",
                "updated_at": ts, "change_op": "modify_doc",
                "chunks": [{"chunk_id": "doc_refund_policy#p01", "text": "新政策明确撤销仓配分析分支，改为补查物流异常状态分布，并保持退款明细口径不变。"}],
            },
            {
                "doc_id": "doc_warehouse_rule", "version": 2, "domain": "ops", "doc_type": "whitepaper",
                "sub_topic": "warehouse_rule", "region_scope": "ALL", "store_scope": "ALL", "permission": "staff",
                "updated_at": ts, "change_op": "modify_doc",
                "chunks": [{"chunk_id": "doc_warehouse_rule#p01", "text": "仓配分析专用规则条款修订（仅仓配分支使用）。"}],
            },
            {
                "doc_id": "doc_ops_shared_basis", "version": 2, "domain": "ops", "doc_type": "metric",
                "sub_topic": "ops_overview", "region_scope": "ALL", "store_scope": "ALL", "permission": "staff",
                "updated_at": ts, "change_op": "modify_doc",
                "chunks": [{"chunk_id": "doc_ops_shared_basis#p01", "text": "运营基础口径修订：同步明确作废行剔除与跨板块复用对齐标准（固定总览路亦须核验本共享说明）。"}],
            },
        ],
        "E16": [{
            "doc_id": "doc_audit_detail", "version": 2, "domain": "finance", "doc_type": "whitepaper",
            "sub_topic": "audit_detail", "region_scope": "ALL", "store_scope": "ALL", "permission": "restricted",
            "updated_at": ts, "change_op": "modify_doc",
            "chunks": [{"chunk_id": "doc_audit_detail#p01", "text": "4 月财务专项审计细则补充：要求对 4 月入账发票与未完结合同进行交叉复核。"}],
        }],
        "E17": [
            {
                "doc_id": "doc_audit_threshold", "version": 2, "domain": "finance", "doc_type": "whitepaper",
                "sub_topic": "audit_threshold", "region_scope": "ALL", "store_scope": "ALL", "permission": "restricted",
                "updated_at": ts, "change_op": "modify_doc",
                "chunks": [{"chunk_id": "doc_audit_threshold#p01", "text": "新审计阈值上调至 500,000 元，当前区间无需开展中风险合同专项审查分支。"}],
            },
            {
                "doc_id": "doc_audit_detail", "version": 2, "domain": "finance", "doc_type": "whitepaper",
                "sub_topic": "audit_detail", "region_scope": "ALL", "store_scope": "ALL", "permission": "restricted",
                "updated_at": ts, "change_op": "modify_doc",
                "chunks": [{"chunk_id": "doc_audit_detail#p01", "text": "中风险合同专项审计细则修订（仅原合同审计分支专用）。"}],
            },
        ],
        "E18": [
            {
                "doc_id": "doc_audit_threshold", "version": 2, "domain": "finance", "doc_type": "whitepaper",
                "sub_topic": "audit_threshold", "region_scope": "ALL", "store_scope": "ALL", "permission": "restricted",
                "updated_at": ts, "change_op": "modify_doc",
                "chunks": [{"chunk_id": "doc_audit_threshold#p01", "text": "审计方向由合同专项审查切换为回款逾期/取消专项审查，新分支复用回款汇总并补查取消明细。"}],
            },
            {
                "doc_id": "doc_audit_detail", "version": 2, "domain": "finance", "doc_type": "whitepaper",
                "sub_topic": "audit_detail", "region_scope": "ALL", "store_scope": "ALL", "permission": "restricted",
                "updated_at": ts, "change_op": "modify_doc",
                "chunks": [{"chunk_id": "doc_audit_detail#p01", "text": "原合同专项审计细则修订（已被新策略撤销）。"}],
            },
        ],
    }


def make_sql_step(step_id: str, tables: list[str], sql: str, partition: dict | None = None, branch: str = "fixed") -> dict:
    return {
        "step_id": step_id,
        "branch": branch,
        "tables": tables,
        "partition": partition,
        "sql": sql,
    }


def make_rag_step(step_id: str, filters: dict, query_text: str, role: str = "evidence", branch: str = "fixed") -> dict:
    return {
        "step_id": step_id,
        "branch": branch,
        "role": role,
        "rag_filters": filters,
        "query_text": query_text,
    }


def build_tasks_and_events_spec() -> list[dict]:
    """定义 18 个事件的在线配置与离线预期。"""
    # 公共 SQL 模板
    sql_t1_sales = make_sql_step(
        "sql_sales", ["fact_sales_daily"],
        "SELECT COUNT(*) AS cnt, ROUND(SUM(net_amount), 2) AS net_total FROM fact_sales_daily WHERE date_key BETWEEN 20240401 AND 20240430 AND currency_code = 'CNY' AND is_deleted = 0",
    )
    sql_t1_refunds = make_sql_step(
        "sql_refunds", ["fact_refunds"],
        "SELECT COUNT(*) AS cnt, ROUND(SUM(net_amount), 2) AS net_total FROM fact_refunds WHERE date_key BETWEEN 20240401 AND 20240430 AND currency_code = 'CNY' AND is_deleted = 0",
    )
    sql_t1_inv = make_sql_step(
        "sql_inv", ["fact_inventory_snapshot"],
        "SELECT COUNT(*) AS cnt, ROUND(SUM(quantity), 2) AS qty_total FROM fact_inventory_snapshot WHERE date_key BETWEEN 20240401 AND 20240430 AND currency_code = 'CNY' AND is_deleted = 0",
    )
    rag_t1_sales = make_rag_step("rag_sales_overview", {"domain": "sales", "sub_topic": "sales_overview", "permission": "staff"}, "2024年4月销售总览口径说明")
    rag_t1_refund = make_rag_step("rag_refund_policy", {"domain": "sales", "sub_topic": "refund_policy", "permission": "staff"}, "2024年4月退款分析政策说明")

    # T2 串行链
    rag_t2_policy = make_rag_step("rag_t2_policy", {"domain": "sales", "sub_topic": "refund_policy", "permission": "staff"}, "退款明细统计时间窗与口径", role="control")
    rag_t2_tax = make_rag_step("rag_t2_tax", {"domain": "sales", "sub_topic": "tax_compliance", "permission": "staff"}, "退货与税务核验口径规则", role="evidence")
    sql_t2_refund_7d = make_sql_step(
        "sql_refund_7d", ["fact_refunds"],
        "SELECT COUNT(*) AS cnt, ROUND(SUM(net_amount), 2) AS refund_amt FROM fact_refunds WHERE date_key BETWEEN 20240424 AND 20240430 AND currency_code = 'CNY' AND is_deleted = 0",
    )
    sql_t2_refund_30d = make_sql_step(
        "sql_refund_30d", ["fact_refunds"],
        "SELECT COUNT(*) AS cnt, ROUND(SUM(net_amount), 2) AS refund_amt FROM fact_refunds WHERE date_key BETWEEN 20240401 AND 20240430 AND currency_code = 'CNY' AND is_deleted = 0",
    )
    sql_t2_refund_all = make_sql_step(
        "sql_refund_all_caliber", ["fact_refunds"],
        "SELECT COUNT(*) AS cnt, ROUND(SUM(net_amount), 2) AS refund_amt FROM fact_refunds WHERE date_key BETWEEN 20240401 AND 20240430",
    )
    sql_t2_returns = make_sql_step(
        "sql_returns_base", ["fact_returns"],
        "SELECT COUNT(*) AS cnt, ROUND(SUM(net_amount), 2) AS return_amt FROM fact_returns WHERE date_key BETWEEN 20240101 AND 20240430 AND currency_code = 'CNY' AND is_deleted = 0",
    )
    sql_t2_returns_all = make_sql_step(
        "sql_returns_all_caliber", ["fact_returns"],
        "SELECT COUNT(*) AS cnt, ROUND(SUM(net_amount), 2) AS return_amt FROM fact_returns WHERE date_key BETWEEN 20240101 AND 20240430",
    )

    # T3 动态门店下钻辅助构造
    sql_t3_rank = make_sql_step(
        "sql_store_rank", ["fact_orders", "fact_refunds"],
        """WITH ord AS (
  SELECT store_key, COUNT(*) AS ord_cnt, SUM(net_amount) AS ord_amt
  FROM fact_orders WHERE date_key BETWEEN 20240401 AND 20240430 AND currency_code = 'CNY' AND is_deleted = 0
  GROUP BY store_key HAVING COUNT(*) >= 30
),
ref AS (
  SELECT store_key, SUM(net_amount) AS ref_amt
  FROM fact_refunds WHERE date_key BETWEEN 20240401 AND 20240430 AND currency_code = 'CNY' AND is_deleted = 0
  GROUP BY store_key
)
SELECT o.store_key, ROUND(COALESCE(r.ref_amt, 0.0) / o.ord_amt, 6) AS refund_rate
FROM ord o LEFT JOIN ref r ON o.store_key = r.store_key
ORDER BY refund_rate DESC, o.store_key ASC LIMIT 3""",
        branch="control",
    )

    def t3_branch_steps(stores: list[int], tag: str = "monitor") -> tuple[list[dict], list[dict]]:
        sqls, rags = [], []
        for s in stores:
            sqls.append(make_sql_step(
                f"sql_tickets_{s}", ["fact_tickets"],
                f"SELECT COUNT(*) AS cnt, ROUND(SUM(net_amount), 2) AS amt FROM fact_tickets WHERE store_key = {s} AND date_key BETWEEN 20240401 AND 20240430 AND is_deleted = 0",
                branch=f"store_{s}_{tag}",
            ))
            sqls.append(make_sql_step(
                f"sql_shipments_{s}", ["fact_shipments"],
                f"SELECT COUNT(*) AS cnt, ROUND(SUM(quantity), 2) AS qty FROM fact_shipments WHERE store_key = {s} AND date_key BETWEEN 20240401 AND 20240430 AND is_deleted = 0",
                branch=f"store_{s}_{tag}",
            ))
            rags.append(make_rag_step(
                f"rag_store_{s}",
                {"domain": "sales", "sub_topic": "store_policy", "store_scope": str(s), "permission": "staff"},
                f"{s} 号门店售后处置规则",
                branch=f"store_{s}_{tag}",
            ))
        return sqls, rags

    # T4 动态大区排查（声明式 region_code 分区）
    sql_t4_rank = make_sql_step(
        "sql_region_rank", ["fact_deliveries", "dim_store"],
        """SELECT ds.region_code,
       ROUND(1.0 * SUM(CASE WHEN f.status_code IN ('created', 'cancelled') THEN 1 ELSE 0 END) / COUNT(*), 6) AS delay_rate
FROM fact_deliveries f
JOIN dim_store ds ON f.store_key = ds.store_id
WHERE f.date_key BETWEEN 20240401 AND 20240430 AND f.is_deleted = 0
GROUP BY ds.region_code HAVING COUNT(*) >= 50
ORDER BY delay_rate DESC, ds.region_code ASC LIMIT 3""",
        branch="control",
    )

    def t4_branch_steps(regions: list[str], include_rg02_extra: bool = False) -> tuple[list[dict], list[dict]]:
        sqls, rags = [], []
        for r in regions:
            sqls.append(make_sql_step(
                f"sql_inv_{r}", ["fact_inventory_snapshot", "dim_store"],
                f"SELECT COUNT(*) AS cnt, ROUND(SUM(f.quantity), 2) AS qty FROM fact_inventory_snapshot f JOIN dim_store ds ON f.store_key = ds.store_id WHERE ds.region_code = '{r}' AND f.date_key BETWEEN 20240401 AND 20240430 AND f.is_deleted = 0",
                partition={"table": "fact_inventory_snapshot", "partition_col": "region_code", "partition_val": r, "via_dim": "dim_store"},
                branch=f"region_{r}",
            ))
            sqls.append(make_sql_step(
                f"sql_sup_{r}", ["fact_supplier_orders", "dim_store"],
                f"SELECT COUNT(*) AS cnt, ROUND(SUM(f.net_amount), 2) AS amt FROM fact_supplier_orders f JOIN dim_store ds ON f.store_key = ds.store_id WHERE ds.region_code = '{r}' AND f.date_key BETWEEN 20240401 AND 20240430 AND f.is_deleted = 0",
                partition={"table": "fact_supplier_orders", "partition_col": "region_code", "partition_val": r, "via_dim": "dim_store"},
                branch=f"region_{r}",
            ))
            rags.append(make_rag_step(
                f"rag_sla_{r}",
                {"domain": "supply", "sub_topic": "region_sla", "region_scope": r, "permission": "staff"},
                f"{r} 大区仓配履约 SLA 说明",
                branch=f"region_{r}",
            ))
        if include_rg02_extra:
            sqls.append(make_sql_step(
                "sql_del_RG02_check", ["fact_deliveries", "dim_store"],
                "SELECT f.status_code, COUNT(*) AS cnt FROM fact_deliveries f JOIN dim_store ds ON f.store_key = ds.store_id WHERE ds.region_code = 'RG02' AND f.date_key BETWEEN 20240401 AND 20240430 AND f.is_deleted = 0 GROUP BY f.status_code ORDER BY f.status_code",
                partition={"table": "fact_deliveries", "partition_col": "region_code", "partition_val": "RG02", "via_dim": "dim_store"},
                branch="region_RG02",
            ))
        return sqls, rags

    # T5 混合依赖型
    sql_t5_sales = make_sql_step("sql_t5_sales", ["fact_sales_daily"], sql_t1_sales["sql"], branch="fixed")
    sql_t5_inv = make_sql_step("sql_t5_inv", ["fact_inventory_snapshot"], sql_t1_inv["sql"], branch="fixed")
    sql_t5_refund = make_sql_step("sql_t5_refund", ["fact_refunds"], sql_t1_refunds["sql"], branch="dynamic")
    sql_t5_ship = make_sql_step(
        "sql_t5_ship_exc", ["fact_shipments"],
        "SELECT status_code, COUNT(*) AS cnt FROM fact_shipments WHERE date_key BETWEEN 20240401 AND 20240430 AND is_deleted = 0 GROUP BY status_code ORDER BY status_code",
        branch="dynamic_new",
    )
    rag_t5_fixed = make_rag_step("rag_t5_ops_overview", {"domain": "ops", "sub_topic": "ops_overview", "permission": "staff"}, "运营固定总览基础口径", branch="fixed")
    rag_t5_policy = make_rag_step("rag_t5_policy", {"domain": "sales", "sub_topic": "refund_policy", "permission": "staff"}, "专项分析政策依据", role="control", branch="control")
    rag_t5_wh = make_rag_step("rag_t5_wh_rule", {"domain": "ops", "sub_topic": "warehouse_rule", "permission": "staff"}, "仓配规则核查标准", branch="dynamic_warehouse")
    rag_t5_wh_exc = make_rag_step("rag_t5_wh_exc", {"domain": "ops", "sub_topic": "warehouse_exception", "permission": "staff"}, "仓配异常新规说明", branch="dynamic_warehouse")

    # T6 财务营收对账 + 异常客群审计（显式 date_month 分区）
    def t6_fixed_sqls(include_pay: bool = True) -> list[dict]:
        res = []
        for m, lo, hi in [
            ("2024-01", 20240101, 20240131),
            ("2024-02", 20240201, 20240229),
            ("2024-03", 20240301, 20240331),
            ("2024-04", 20240401, 20240430),
        ]:
            res.append(make_sql_step(
                f"sql_inv_{m}", ["fact_invoices"],
                f"SELECT COUNT(*) AS cnt, ROUND(SUM(net_amount), 2) AS amt FROM fact_invoices WHERE date_key BETWEEN {lo} AND {hi} AND currency_code = 'CNY' AND is_deleted = 0",
                partition={"table": "fact_invoices", "partition_col": "date_month", "partition_val": m},
                branch="fixed",
            ))
        res.append(make_sql_step(
            "sql_costs_2024_04", ["fact_costs"],
            "SELECT COUNT(*) AS cnt, ROUND(SUM(net_amount), 2) AS amt FROM fact_costs WHERE date_key BETWEEN 20240401 AND 20240430 AND currency_code = 'CNY' AND is_deleted = 0",
            partition={"table": "fact_costs", "partition_col": "date_month", "partition_val": "2024-04"},
            branch="fixed",
        ))
        if include_pay:
            res.append(make_sql_step(
                "sql_payments_base", ["fact_payments"],
                "SELECT COUNT(*) AS cnt, ROUND(SUM(net_amount), 2) AS amt FROM fact_payments WHERE date_key BETWEEN 20240401 AND 20240430 AND currency_code = 'CNY' AND is_deleted = 0",
                branch="fixed",
            ))
        return res

    sql_t6_contracts = make_sql_step(
        "sql_contracts_pending", ["fact_contracts"],
        "SELECT COUNT(*) AS cnt, ROUND(SUM(net_amount), 2) AS amt FROM fact_contracts WHERE date_key BETWEEN 20240401 AND 20240430 AND status_code = 'pending' AND is_deleted = 0",
        branch="dynamic_contract",
    )
    sql_t6_pay_overdue = make_sql_step(
        "sql_payments_cancel", ["fact_payments"],
        "SELECT COUNT(*) AS cnt, ROUND(SUM(net_amount), 2) AS amt FROM fact_payments WHERE date_key BETWEEN 20240401 AND 20240430 AND status_code = 'cancelled' AND is_deleted = 0",
        branch="dynamic_overdue",
    )
    rag_t6_std = make_rag_step("rag_t6_fin_std", {"domain": "finance", "sub_topic": "finance_standard", "permission": "restricted"}, "财务月度营收对账准则", branch="fixed")
    rag_t6_thr = make_rag_step("rag_t6_threshold", {"domain": "finance", "sub_topic": "audit_threshold", "permission": "restricted"}, "财务专项审计阈值政策", role="control", branch="control")
    rag_t6_det = make_rag_step("rag_t6_detail", {"domain": "finance", "sub_topic": "audit_detail", "permission": "restricted"}, "中风险合同专项审计细则", branch="dynamic_contract")

    s3_v0_sqls, s3_v0_rags = t3_branch_steps([101, 102, 103], "monitor")
    s3_e08_sqls, s3_e08_rags = t3_branch_steps([102, 103, 104], "monitor")
    s3_e09_sqls, s3_e09_rags = t3_branch_steps([105, 103, 104], "high_risk")
    t4_v0_sqls, t4_v0_rags = t4_branch_steps(["RG01", "RG02", "RG03"])
    t4_e11_sqls, t4_e11_rags = t4_branch_steps(["RG02", "RG03", "RG04"])
    t4_e12_sqls, t4_e12_rags = t4_branch_steps(["RG01", "RG02", "RG03"], include_rg02_extra=True)

    return [
        # S1
        {
            "event_id": "E01", "task_id": "T1", "structure": "S1_independent_parallel", "impact": "no_substantive_impact",
            "domain": "sales", "permission": "staff", "question": "生成 2024 年 4 月销售、退款、库存三板块经营简报，并引用销售总览与退款政策说明。",
            "plan_v0": "plan_s1_parallel_brief_v0",
            "rag_v0": [rag_t1_sales, rag_t1_refund], "sql_v0": [sql_t1_sales, sql_t1_refunds, sql_t1_inv],
            "rag_target": [rag_t1_sales, rag_t1_refund], "sql_target": [sql_t1_sales, sql_t1_refunds, sql_t1_inv],
            "branches_v0": ["fixed"], "branches_target": ["fixed"],
            "attribution": ["scope_index"], "note_ref_calls": {"full": 5, "depgraph_base": 2, "depgraph_strong": 2, "darp": 1},
        },
        {
            "event_id": "E02", "task_id": "T1", "structure": "S1_independent_parallel", "impact": "local_impact",
            "domain": "sales", "permission": "staff", "question": "生成 2024 年 4 月销售、退款、库存三板块经营简报，并引用销售总览与退款政策说明。",
            "plan_v0": "plan_s1_parallel_brief_v0",
            "rag_v0": [rag_t1_sales, rag_t1_refund], "sql_v0": [sql_t1_sales, sql_t1_refunds, sql_t1_inv],
            "rag_target": [rag_t1_sales, rag_t1_refund], "sql_target": [sql_t1_sales, sql_t1_refunds, sql_t1_inv],
            "branches_v0": ["fixed"], "branches_target": ["fixed"],
            "attribution": ["tie_control"], "note_ref_calls": {"full": 5, "depgraph_base": 1, "depgraph_strong": 1, "darp": 1},
        },
        {
            "event_id": "E03", "task_id": "T1", "structure": "S1_independent_parallel", "impact": "global_impact",
            "domain": "sales", "permission": "staff", "question": "生成 2024 年 4 月销售、退款、库存三板块经营简报，并引用销售总览与退款政策说明。",
            "plan_v0": "plan_s1_parallel_brief_v0",
            "rag_v0": [rag_t1_sales, rag_t1_refund], "sql_v0": [sql_t1_sales, sql_t1_refunds, sql_t1_inv],
            "rag_target": [rag_t1_sales, rag_t1_refund], "sql_target": [sql_t1_sales, sql_t1_refunds, sql_t1_inv],
            "branches_v0": ["fixed"], "branches_target": ["fixed"],
            "attribution": ["global_boundary"], "note_ref_calls": {"full": 5, "depgraph_base": 5, "depgraph_strong": 5, "darp": 5},
        },
        # S2
        {
            "event_id": "E04", "task_id": "T2", "structure": "S2_serial_dependency", "impact": "no_substantive_impact",
            "domain": "sales", "permission": "staff", "question": "按退款政策核验近期退款明细与全期退货对照，并依据税务合规规则输出串行核验报告。",
            "plan_v0": "plan_s2_serial_compliance_v0",
            "rag_v0": [rag_t2_policy, rag_t2_tax], "sql_v0": [sql_t2_refund_7d, sql_t2_returns],
            "rag_target": [rag_t2_policy, rag_t2_tax], "sql_target": [sql_t2_refund_7d, sql_t2_returns],
            "branches_v0": ["fixed"], "branches_target": ["fixed"],
            "attribution": ["scope_index"], "note_ref_calls": {"full": 4, "depgraph_base": 2, "depgraph_strong": 2, "darp": 0},
        },
        {
            "event_id": "E05", "task_id": "T2", "structure": "S2_serial_dependency", "impact": "local_impact",
            "domain": "sales", "permission": "staff", "question": "按退款政策核验近期退款明细与全期退货对照，并依据税务合规规则输出串行核验报告。",
            "plan_v0": "plan_s2_serial_compliance_v0",
            "rag_v0": [rag_t2_policy, rag_t2_tax], "sql_v0": [sql_t2_refund_7d, sql_t2_returns],
            "rag_target": [rag_t2_policy, rag_t2_tax], "sql_target": [sql_t2_refund_30d, sql_t2_returns],
            "branches_v0": ["fixed"], "branches_target": ["fixed"],
            "attribution": ["tie_control"], "note_ref_calls": {"full": 4, "depgraph_base": 2, "depgraph_strong": 2, "darp": 2},
        },
        {
            "event_id": "E06", "task_id": "T2", "structure": "S2_serial_dependency", "impact": "global_impact",
            "domain": "sales", "permission": "staff", "question": "按退款政策核验近期退款明细与全期退货对照，并依据税务合规规则输出串行核验报告。",
            "plan_v0": "plan_s2_serial_compliance_v0",
            "rag_v0": [rag_t2_policy, rag_t2_tax], "sql_v0": [sql_t2_refund_7d, sql_t2_returns],
            "rag_target": [rag_t2_policy, rag_t2_tax], "sql_target": [sql_t2_refund_all, sql_t2_returns_all],
            "branches_v0": ["fixed"], "branches_target": ["fixed"],
            "attribution": ["global_boundary"], "note_ref_calls": {"full": 4, "depgraph_base": 4, "depgraph_strong": 4, "darp": 4},
        },
        # S3 - T3
        {
            "event_id": "E07", "task_id": "T3", "structure": "S3_dynamic_branching", "impact": "no_substantive_impact",
            "domain": "sales", "permission": "staff", "question": "找出 2024 年 4 月退款率最高的前 3 家有效门店（订单数≥30），分别核查其客诉工单、发货单与门店售后规则。",
            "plan_v0": "plan_s3_store_top3_v0",
            "rag_v0": s3_v0_rags, "sql_v0": [sql_t3_rank, *s3_v0_sqls],
            "rag_target": s3_v0_rags, "sql_target": [sql_t3_rank, *s3_v0_sqls],
            "branches_v0": ["control", "store_101_monitor", "store_102_monitor", "store_103_monitor"],
            "branches_target": ["control", "store_101_monitor", "store_102_monitor", "store_103_monitor"],
            "attribution": ["tie_control"], "note_ref_calls": {"full": 10, "depgraph_base": 1, "depgraph_strong": 1, "darp": 1},
        },
        {
            "event_id": "E08", "task_id": "T3", "structure": "S3_dynamic_branching", "impact": "structural_impact",
            "domain": "sales", "permission": "staff", "question": "找出 2024 年 4 月退款率最高的前 3 家有效门店（订单数≥30），分别核查其客诉工单、发货单与门店售后规则。",
            "plan_v0": "plan_s3_store_top3_v0",
            "rag_v0": s3_v0_rags, "sql_v0": [sql_t3_rank, *s3_v0_sqls],
            "rag_target": s3_e08_rags, "sql_target": [sql_t3_rank, *s3_e08_sqls],
            "branches_v0": ["control", "store_101_monitor", "store_102_monitor", "store_103_monitor"],
            "branches_target": ["control", "store_102_monitor", "store_103_monitor", "store_104_monitor"],
            "attribution": ["control_branch_prune"], "note_ref_calls": {"full": 10, "depgraph_base": 5, "depgraph_strong": 4, "darp": 4},
        },
        {
            "event_id": "E09", "task_id": "T3", "structure": "S3_dynamic_branching", "impact": "structural_impact",
            "domain": "sales", "permission": "staff", "question": "找出 2024 年 4 月退款率最高的前 3 家有效门店（订单数≥30），分别核查其客诉工单、发货单与门店售后规则。",
            "plan_v0": "plan_s3_store_top3_v0",
            "rag_v0": s3_v0_rags, "sql_v0": [sql_t3_rank, *s3_v0_sqls],
            "rag_target": s3_e09_rags, "sql_target": [sql_t3_rank, *s3_e09_sqls],
            "branches_v0": ["control", "store_101_monitor", "store_102_monitor", "store_103_monitor"],
            "branches_target": ["control", "store_105_high_risk", "store_103_high_risk", "store_104_high_risk"],
            "attribution": ["control_branch_prune", "cross_branch_key"], "note_ref_calls": {"full": 10, "depgraph_base": 12, "depgraph_strong": 7, "darp": 7},
        },
        # S3 - T4
        {
            "event_id": "E10", "task_id": "T4", "structure": "S3_dynamic_branching", "impact": "local_impact",
            "domain": "supply", "permission": "staff", "question": "排查 2024 年 4 月履约延迟率最高的前 3 个大区（交付单≥50），分大区核查库存快照、采购订单与仓配 SLA。",
            "plan_v0": "plan_s3_region_top3_v0",
            "rag_v0": t4_v0_rags, "sql_v0": [sql_t4_rank, *t4_v0_sqls],
            "rag_target": t4_v0_rags, "sql_target": [sql_t4_rank, *t4_v0_sqls],
            "branches_v0": ["control", "region_RG01", "region_RG02", "region_RG03"],
            "branches_target": ["control", "region_RG01", "region_RG02", "region_RG03"],
            "attribution": ["scope_index"], "note_ref_calls": {"full": 10, "depgraph_base": 7, "depgraph_strong": 7, "darp": 3},
        },
        {
            "event_id": "E11", "task_id": "T4", "structure": "S3_dynamic_branching", "impact": "structural_impact",
            "domain": "supply", "permission": "staff", "question": "排查 2024 年 4 月履约延迟率最高的前 3 个大区（交付单≥50），分大区核查库存快照、采购订单与仓配 SLA。",
            "plan_v0": "plan_s3_region_top3_v0",
            "rag_v0": t4_v0_rags, "sql_v0": [sql_t4_rank, *t4_v0_sqls],
            "rag_target": t4_e11_rags, "sql_target": [sql_t4_rank, *t4_e11_sqls],
            "branches_v0": ["control", "region_RG01", "region_RG02", "region_RG03"],
            "branches_target": ["control", "region_RG02", "region_RG03", "region_RG04"],
            "attribution": ["scope_index", "control_branch_prune"], "note_ref_calls": {"full": 10, "depgraph_base": 7, "depgraph_strong": 6, "darp": 4},
        },
        {
            "event_id": "E12", "task_id": "T4", "structure": "S3_dynamic_branching", "impact": "structural_impact",
            "domain": "supply", "permission": "staff", "question": "排查 2024 年 4 月履约延迟率最高的前 3 个大区（交付单≥50），分大区核查库存快照、采购订单与仓配 SLA。",
            "plan_v0": "plan_s3_region_top3_v0",
            "rag_v0": t4_v0_rags, "sql_v0": [sql_t4_rank, *t4_v0_sqls],
            "rag_target": t4_e12_rags, "sql_target": [sql_t4_rank, *t4_e12_sqls],
            "branches_v0": ["control", "region_RG01", "region_RG02", "region_RG03"],
            "branches_target": ["control", "region_RG01", "region_RG02", "region_RG03"],
            "attribution": ["scope_index"], "note_ref_calls": {"full": 11, "depgraph_base": 4, "depgraph_strong": 4, "darp": 2},
        },
        # S4 - T5
        {
            "event_id": "E13", "task_id": "T5", "structure": "S4_hybrid_dependency", "impact": "local_impact",
            "domain": "ops", "permission": "staff", "question": "输出 4 月固定销售库存总览，并按当前政策执行专项分析与退款明细核查。",
            "plan_v0": "plan_s4_hybrid_ops_v0",
            "rag_v0": [rag_t5_fixed, rag_t5_policy, rag_t5_wh], "sql_v0": [sql_t5_sales, sql_t5_inv, sql_t5_refund],
            "rag_target": [rag_t5_fixed, rag_t5_policy, rag_t5_wh, rag_t5_wh_exc], "sql_target": [sql_t5_sales, sql_t5_inv, sql_t5_refund, sql_t5_ship],
            "branches_v0": ["fixed", "control", "dynamic_warehouse", "dynamic"],
            "branches_target": ["fixed", "control", "dynamic_warehouse", "dynamic", "dynamic_new"],
            "attribution": ["scope_index"], "note_ref_calls": {"full": 8, "depgraph_base": 4, "depgraph_strong": 4, "darp": 2},
        },
        {
            "event_id": "E14", "task_id": "T5", "structure": "S4_hybrid_dependency", "impact": "structural_impact",
            "domain": "ops", "permission": "staff", "question": "输出 4 月固定销售库存总览，并按当前政策执行专项分析与退款明细核查。",
            "plan_v0": "plan_s4_hybrid_ops_v0",
            "rag_v0": [rag_t5_fixed, rag_t5_policy, rag_t5_wh], "sql_v0": [sql_t5_sales, sql_t5_inv, sql_t5_refund],
            "rag_target": [
                make_rag_step("rag_t5_ops_overview", {"domain": "ops", "sub_topic": "ops_overview", "permission": "staff"}, "运营固定总览基础口径", branch="dynamic_risk_review"),
                rag_t5_policy, rag_t5_wh,
            ],
            "sql_target": [
                sql_t5_sales,
                make_sql_step("sql_t5_inv", ["fact_inventory_snapshot"], sql_t1_inv["sql"], branch="dynamic_risk_review"),
                sql_t5_refund,
            ],
            "branches_v0": ["fixed", "control", "dynamic_warehouse", "dynamic"],
            "branches_target": ["fixed", "control", "dynamic_warehouse", "dynamic", "dynamic_risk_review"],
            "attribution": ["cross_branch_key"], "note_ref_calls": {"full": 6, "depgraph_base": 3, "depgraph_strong": 1, "darp": 1},
        },
        {
            "event_id": "E15", "task_id": "T5", "structure": "S4_hybrid_dependency", "impact": "structural_impact",
            "domain": "ops", "permission": "staff", "question": "输出 4 月固定销售库存总览，并按当前政策执行专项分析与退款明细核查。",
            "plan_v0": "plan_s4_hybrid_ops_v0",
            "rag_v0": [rag_t5_fixed, rag_t5_policy, rag_t5_wh], "sql_v0": [sql_t5_sales, sql_t5_inv, sql_t5_refund],
            "rag_target": [rag_t5_fixed, rag_t5_policy], "sql_target": [sql_t5_sales, sql_t5_inv, sql_t5_refund, sql_t5_ship],
            "branches_v0": ["fixed", "control", "dynamic_warehouse", "dynamic"],
            "branches_target": ["fixed", "control", "dynamic", "dynamic_new"],
            "attribution": ["control_branch_prune"], "note_ref_calls": {"full": 6, "depgraph_base": 4, "depgraph_strong": 3, "darp": 3},
        },
        # S4 - T6
        {
            "event_id": "E16", "task_id": "T6", "structure": "S4_hybrid_dependency", "impact": "local_impact",
            "domain": "finance", "permission": "restricted", "question": "按月汇总 2024 年 1–4 月发票收入与 4 月成本/回款总账，并按当前审计阈值政策开展专项审查。",
            "plan_v0": "plan_s4_finance_audit_v0",
            "rag_v0": [rag_t6_std, rag_t6_thr, rag_t6_det], "sql_v0": [*t6_fixed_sqls(True), sql_t6_contracts],
            "rag_target": [rag_t6_std, rag_t6_thr, rag_t6_det], "sql_target": [*t6_fixed_sqls(True), sql_t6_contracts],
            "branches_v0": ["fixed", "control", "dynamic_contract"],
            "branches_target": ["fixed", "control", "dynamic_contract"],
            "attribution": ["scope_index"], "note_ref_calls": {"full": 10, "depgraph_base": 6, "depgraph_strong": 6, "darp": 2},
        },
        {
            "event_id": "E17", "task_id": "T6", "structure": "S4_hybrid_dependency", "impact": "structural_impact",
            "domain": "finance", "permission": "restricted", "question": "按月汇总 2024 年 1–4 月发票收入与 4 月成本/回款总账，并按当前审计阈值政策开展专项审查。",
            "plan_v0": "plan_s4_finance_audit_v0",
            "rag_v0": [rag_t6_std, rag_t6_thr, rag_t6_det], "sql_v0": [*t6_fixed_sqls(True), sql_t6_contracts],
            "rag_target": [rag_t6_std, rag_t6_thr], "sql_target": t6_fixed_sqls(True),
            "branches_v0": ["fixed", "control", "dynamic_contract"],
            "branches_target": ["fixed", "control"],
            "attribution": ["control_branch_prune"], "note_ref_calls": {"full": 8, "depgraph_base": 2, "depgraph_strong": 1, "darp": 1},
        },
        {
            "event_id": "E18", "task_id": "T6", "structure": "S4_hybrid_dependency", "impact": "structural_impact",
            "domain": "finance", "permission": "restricted", "question": "按月汇总 2024 年 1–4 月发票收入与 4 月成本/回款总账，并按当前审计阈值政策开展专项审查。",
            "plan_v0": "plan_s4_finance_audit_v0",
            "rag_v0": [rag_t6_std, rag_t6_thr, rag_t6_det], "sql_v0": [*t6_fixed_sqls(True), sql_t6_contracts],
            "rag_target": [rag_t6_std, rag_t6_thr],
            "sql_target": [
                *t6_fixed_sqls(False),
                make_sql_step(
                    "sql_payments_base", ["fact_payments"],
                    "SELECT COUNT(*) AS cnt, ROUND(SUM(net_amount), 2) AS amt FROM fact_payments WHERE date_key BETWEEN 20240401 AND 20240430 AND currency_code = 'CNY' AND is_deleted = 0",
                    branch="dynamic_overdue",
                ),
                sql_t6_pay_overdue,
            ],
            "branches_v0": ["fixed", "control", "dynamic_contract"],
            "branches_target": ["fixed", "control", "dynamic_overdue"],
            "attribution": ["control_branch_prune", "cross_branch_key"], "note_ref_calls": {"full": 9, "depgraph_base": 4, "depgraph_strong": 2, "darp": 2},
        },
    ]


def eval_sql_list(db_path: Path, sql_steps: list[dict]) -> list[dict]:
    out = []
    for st in sql_steps:
        res = executor.execute(str(db_path), st["sql"])
        if res["error"] is not None:
            raise RuntimeError(f"SQL failed on {db_path.name} ({st['step_id']}): {res['error']}")
        out.append({
            "step_id": st["step_id"],
            "columns": res["columns"],
            "rows": res["rows"],
            "row_count": len(res["rows"]),
            "result_hash": sha256_obj({"columns": res["columns"], "rows": res["rows"]}),
        })
    return out


def match_doc(doc: dict, flt: dict) -> bool:
    for k, v in flt.items():
        if k == "permission":
            priv = {"public": 1, "staff": 2, "restricted": 3}
            if priv[doc["permission"]] > priv[v]:
                return False
        elif doc.get(k) != v:
            return False
    return True


def main() -> None:
    contract = json.loads(CONTRACT_PATH.read_text(encoding="utf-8"))
    base_db_path = EXP_DIR / "db" / "base_v0.sqlite"
    events_db_dir = EXP_DIR / "db" / "events"
    build_base_v0(base_db_path)
    db_map = build_event_delta_dbs(base_db_path, events_db_dir)

    base_hashes = compute_db_hashes(base_db_path, contract)
    base_version_catalog = {
        "snapshot": "v0",
        "tables": {t: 1 for t in sorted(base_hashes["tables"])},
        "partitions": {
            t: {p: 1 for p in sorted(pmap)}
            for t, pmap in sorted(base_hashes["partitions"].items())
        },
    }

    docs_v0 = build_docs_v0()
    docs_deltas = build_event_doc_deltas()
    write_jsonl(EXP_DIR / "docs" / "docs_v0.jsonl", docs_v0)

    all_doc_delta_rows = []
    for eid, dlist in sorted(docs_deltas.items()):
        for d in dlist:
            all_doc_delta_rows.append({"event_id": eid, **d})
    write_jsonl(EXP_DIR / "docs" / "docs_events.jsonl", all_doc_delta_rows)

    specs = build_tasks_and_events_spec()
    events_dir = EXP_DIR / "events"
    events_dir.mkdir(parents=True, exist_ok=True)

    for sp in specs:
        eid = sp["event_id"]
        target_db = db_map[eid]
        tgt_hashes = base_hashes if target_db == base_db_path else compute_db_hashes(target_db, contract)

        changed_tables = sorted(
            t for t in base_hashes["tables"]
            if base_hashes["tables"][t] != tgt_hashes["tables"][t]
        )
        changed_partitions = []
        for t, pmap in sorted(base_hashes["partitions"].items()):
            for p, h0 in sorted(pmap.items()):
                if tgt_hashes["partitions"][t][p] != h0:
                    changed_partitions.append({"table": t, "partition_val": p})

        target_catalog = {
            "snapshot": "v1" if eid == "E03" else "v0",
            "tables": {
                t: (2 if t in changed_tables else 1)
                for t in sorted(base_hashes["tables"])
            },
            "partitions": {
                t: {
                    p: (2 if {"table": t, "partition_val": p} in changed_partitions else 1)
                    for p in sorted(pmap)
                }
                for t, pmap in sorted(base_hashes["partitions"].items())
            },
        }

        doc_events = docs_deltas.get(eid, [])
        changed_docs_notice = [
            {
                "doc_id": d["doc_id"],
                "old_ver": 0 if d["change_op"] == "add_doc" else d["version"] - 1,
                "new_ver": d["version"],
                "change_op": d["change_op"],
                "domain": d["domain"],
                "doc_type": d["doc_type"],
                "sub_topic": d["sub_topic"],
                "region_scope": d["region_scope"],
                "store_scope": d["store_scope"],
                "permission": d["permission"],
                "timestamp": d["updated_at"],
            }
            for d in doc_events
        ]

        # 计算各分支真值
        truth_v0 = eval_sql_list(base_db_path, sp["sql_v0"])
        truth_target = eval_sql_list(target_db, sp["sql_target"])

        # 计算目标版本活跃文档库并匹配 RAG 期望命中
        active_docs = {d["doc_id"]: d for d in docs_v0}
        for d in doc_events:
            active_docs[d["doc_id"]] = d
        expected_doc_hits_target = {
            rs["step_id"]: sorted(
                d["doc_id"] for d in active_docs.values() if match_doc(d, rs["rag_filters"])
            )
            for rs in sp["rag_target"]
        }

        event_payload = {
            "online_visible": {
                "event_id": eid,
                "task_id": sp["task_id"],
                "structure_type": sp["structure"],
                "domain": sp["domain"],
                "permission": sp["permission"],
                "question": sp["question"],
                "base_db": "db/base_v0.sqlite",
                "target_db": str(target_db.relative_to(EXP_DIR)).replace("\\", "/"),
                "initial_plan_template": sp["plan_v0"],
                "rag_steps": sp["rag_v0"],
                "sql_steps": sp["sql_v0"],
                "notification": {
                    "event_id": eid,
                    "timestamp": "2024-05-15T06:00:00Z",
                    "snapshot_bumped": (eid == "E03"),
                    "changed_tables": changed_tables,
                    "changed_partitions": changed_partitions,
                    "changed_docs": changed_docs_notice,
                },
                "base_version_catalog": base_version_catalog,
                "target_version_catalog": target_catalog,
            },
            "eval_only": {
                "impact_type": sp["impact"],
                "expected_branches_v0": sp["branches_v0"],
                "expected_branches_target": sp["branches_target"],
                "target_rag_steps": sp["rag_target"],
                "target_sql_steps": sp["sql_target"],
                "truth_v0": truth_v0,
                "truth_target": truth_target,
                "expected_doc_hits_target": expected_doc_hits_target,
                "mechanism_attribution": sp["attribution"],
                "reference_call_counts": sp["note_ref_calls"],
            },
        }
        write_json(events_dir / f"{eid}.json", event_payload)

    # 4 条受控短流联合验证配置
    short_streams = {
        "streams": [
            {
                "stream_id": "SS01",
                "source_event": "E05",
                "structure_type": "S2_serial_dependency",
                "target_task": "T2",
                "competing_task": "T1",
                "reusable_object_after_update": "sql_returns_base",
                "strategies": ["unified_independent_value", "unified_path_value"],
                "repetitions": 3,
            },
            {
                "stream_id": "SS02",
                "source_event": "E08",
                "structure_type": "S3_dynamic_branching_table_ver",
                "target_task": "T3",
                "competing_task": "T5",
                "reusable_object_after_update": "store_102_103_tickets_shipments",
                "strategies": ["unified_independent_value", "unified_path_value"],
                "repetitions": 3,
            },
            {
                "stream_id": "SS03",
                "source_event": "E11",
                "structure_type": "S3_dynamic_branching_partition_ver",
                "target_task": "T4",
                "competing_task": "T2",
                "reusable_object_after_update": "region_RG02_RG03_inv_sup",
                "strategies": ["unified_independent_value", "unified_path_value"],
                "repetitions": 3,
            },
            {
                "stream_id": "SS04",
                "source_event": "E15",
                "structure_type": "S4_hybrid_dependency",
                "target_task": "T5",
                "competing_task": "T6",
                "reusable_object_after_update": "sql_t5_refund",
                "strategies": ["unified_independent_value", "unified_path_value"],
                "repetitions": 3,
            },
        ]
    }
    write_json(EXP_DIR / "short_streams.json", short_streams)

    # 6 项附录正确性边界检查
    boundary_checks = {
        "checks": [
            {
                "check_id": "BC01",
                "title": "显式过滤条件排除无关更新",
                "base_event": "E04",
                "expected_action": "skip_recheck_by_explicit_sub_topic_exclusion",
            },
            {
                "check_id": "BC02",
                "title": "重检输入内容未变停止沿依赖传播",
                "base_event": "E01",
                "expected_action": "early_cutoff_on_unchanged_content_hash",
            },
            {
                "check_id": "BC03",
                "title": "表级或快照版本变更强制拒用旧结果",
                "base_event": "E03",
                "expected_action": "reject_stale_version_vector_and_recompute",
            },
            {
                "check_id": "BC04",
                "title": "权限由 staff 收紧为 public 时拒绝越权复用",
                "base_event": "E02",
                "required_permission": "public",
                "cached_permission": "staff",
                "expected_action": "reject_insufficient_permission_and_reverify",
            },
            {
                "check_id": "BC05",
                "title": "不可证明单分区查询（OR/多月范围）或通知缺失字段时全组回退表级失效",
                "sql_sample": "SELECT COUNT(*) FROM fact_invoices WHERE (date_key BETWEEN 20240101 AND 20240131 OR date_key BETWEEN 20240401 AND 20240430) AND is_deleted = 0",
                "expected_action": "fail_closed_fallback_to_table_level_invalidation",
            },
            {
                "check_id": "BC06",
                "title": "写操作与有副作用语句禁止自动重放",
                "forbidden_sql_sample": "UPDATE fact_refunds SET net_amount = 0 WHERE refunds_id = 1",
                "expected_action": "reject_write_operation_and_block_auto_replay",
            },
        ]
    }
    write_json(EXP_DIR / "boundary_checks.json", boundary_checks)

    # 生成全目录 MANIFEST.json
    manifest_files = {}
    for p in sorted(EXP_DIR.rglob("*")):
        if not p.is_file():
            continue
        rel = str(p.relative_to(EXP_DIR)).replace("\\", "/")
        if rel == "MANIFEST.json" or rel.startswith("__pycache__/"):
            continue
        manifest_files[rel] = {
            "bytes": p.stat().st_size,
            "sha256": sha256_file(p),
        }
    write_json(
        EXP_DIR / "MANIFEST.json",
        {
            "dataset_id": "exp3_multiscene",
            "seed": SEED,
            "file_count": len(manifest_files),
            "files": manifest_files,
        },
    )
    print(f"Built exp3_multiscene: {len(manifest_files)} files locked in MANIFEST.json")


if __name__ == "__main__":
    main()
