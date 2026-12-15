"""自动化校验 exp3_multiscene 评测集的 7 组硬不变量。"""
from __future__ import annotations

import json
import re
import sqlite3
import sys
from pathlib import Path

EXP_DIR = Path(__file__).resolve().parent
DATASET_DIR = EXP_DIR.parents[1]
if str(DATASET_DIR / "db") not in sys.path:
    sys.path.insert(0, str(DATASET_DIR / "db"))
if str(EXP_DIR) not in sys.path:
    sys.path.insert(0, str(EXP_DIR))

import build_exp3_multiscene as builder  # noqa: E402
import executor  # noqa: E402


def check_forbidden_keys(obj: object, forbidden: set[str], path: str = "") -> list[str]:
    hits = []
    if isinstance(obj, dict):
        for k, v in obj.items():
            cur = f"{path}.{k}" if path else k
            if k in forbidden:
                hits.append(cur)
            hits.extend(check_forbidden_keys(v, forbidden, cur))
    elif isinstance(obj, list):
        for idx, item in enumerate(obj):
            hits.extend(check_forbidden_keys(item, forbidden, f"{path}[{idx}]"))
    return hits


def match_doc(doc: dict, flt: dict) -> bool:
    priv = {"public": 1, "staff": 2, "restricted": 3}
    for k, v in flt.items():
        if k == "permission":
            if priv[doc["permission"]] > priv[v]:
                return False
        elif doc.get(k) != v:
            return False
    return True


def statically_provable_single_partition(
    sql: str,
    part_spec: dict | None,
    contract: dict,
    base_cat: dict | None = None,
    tgt_cat: dict | None = None,
    notification: dict | None = None,
) -> bool:
    """保守静态分区判定器：核验目录声明、维表未变、单分区谓词及通知字段；任一不满足回退表级失效。"""
    if part_spec is None:
        return False
    declared = contract["version_model"]["declared_partitioned_tables"]
    tbl = part_spec.get("table")
    if tbl not in declared:
        return False
    tbl_cfg = declared[tbl]
    if tbl_cfg["partition_col"] != part_spec.get("partition_col"):
        return False
    pval = part_spec.get("partition_val")
    if not pval or pval not in tbl_cfg.get("partitions", []):
        return False
    via_dim = tbl_cfg.get("via_dim_table")
    if via_dim and base_cat and tgt_cat:
        if tgt_cat["tables"].get(via_dim, 0) != base_cat["tables"].get(via_dim, 0):
            return False
    if notification is not None:
        if not notification or "changed_tables" not in notification or "changed_partitions" not in notification:
            return False
        if tbl in notification["changed_tables"]:
            part_notices = [p for p in notification["changed_partitions"] if p.get("table") == tbl]
            if not part_notices or any(p.get("partition_val") not in tbl_cfg.get("partitions", []) for p in part_notices):
                return False

    up = re.sub(r"\s+", " ", sql.upper())
    if re.search(r"\bOR\b|\bIN\s*\(", up):
        return False
    if part_spec["partition_col"] == "region_code":
        m = re.findall(r"REGION_CODE\s*=\s*'([A-Z0-9]+)'", up)
        return len(m) == 1 and m[0] == part_spec["partition_val"].upper()
    if part_spec["partition_col"] == "date_month":
        m = re.findall(r"DATE_KEY\s+BETWEEN\s+(\d{8})\s+AND\s+(\d{8})", up)
        if len(m) != 1:
            return False
        lo, hi = m[0]
        return lo[:6] == hi[:6] == part_spec["partition_val"].replace("-", "")
    return False


def main() -> None:
    contract = json.loads((EXP_DIR / "SCHEMA_CONTRACT.json").read_text(encoding="utf-8"))
    manifest = json.loads((EXP_DIR / "MANIFEST.json").read_text(encoding="utf-8"))

    # 1. MANIFEST 全文件校验
    for rel, meta in manifest["files"].items():
        p = EXP_DIR / rel
        assert p.is_file(), f"缺失文件: {rel}"
        assert p.stat().st_size == meta["bytes"], f"字节数不匹配: {rel}"
        assert builder.sha256_file(p) == meta["sha256"], f"SHA-256 不匹配: {rel}"
    print(f"[PASS 1/7] MANIFEST 校验通过: {len(manifest['files'])} 个文件")

    # 读取事件与文档
    docs_v0 = [json.loads(line) for line in (EXP_DIR / "docs" / "docs_v0.jsonl").read_text(encoding="utf-8").splitlines() if line.strip()]
    docs_events_rows = [json.loads(line) for line in (EXP_DIR / "docs" / "docs_events.jsonl").read_text(encoding="utf-8").splitlines() if line.strip()]
    docs_by_eid: dict[str, list[dict]] = {}
    for row in docs_events_rows:
        docs_by_eid.setdefault(row["event_id"], []).append(row)

    base_db = EXP_DIR / "db" / "base_v0.sqlite"
    base_hashes = builder.compute_db_hashes(base_db, contract)
    forbidden = set(contract["forbidden_online_keys"])
    req_online = set(contract["online_visible_required_keys"])
    req_eval = set(contract["eval_only_required_keys"])

    events: dict[str, dict] = {}
    for i in range(1, 19):
        eid = f"E{i:02d}"
        ev = json.loads((EXP_DIR / "events" / f"{eid}.json").read_text(encoding="utf-8"))
        events[eid] = ev

        # 2. online_visible / eval_only 硬隔离与必填字段检查
        ov = ev["online_visible"]
        eo = ev["eval_only"]
        assert req_online.issubset(ov.keys()), f"{eid} 缺少 online_visible 字段"
        assert req_eval.issubset(eo.keys()), f"{eid} 缺少 eval_only 字段"
        leaks = check_forbidden_keys(ov, forbidden)
        assert not leaks, f"{eid} online_visible 泄漏离线字段: {leaks}"
    print("[PASS 2/7] online_visible / eval_only 隔离检查通过: 18/18 事件零泄漏")

    # 3. T3 与 T4 样本分布、独立订单/交付门槛与 Top-3 切换校验
    con = sqlite3.connect(base_db.resolve().as_uri() + "?mode=ro&immutable=1", uri=True)
    try:
        store_cnts = dict(con.execute(
            "SELECT store_key, COUNT(*) FROM fact_orders "
            "WHERE date_key BETWEEN 20240401 AND 20240430 AND currency_code='CNY' AND is_deleted=0 "
            "GROUP BY store_key"
        ).fetchall())
        for sk in (101, 102, 103, 104, 105):
            assert store_cnts.get(sk, 0) >= 30, f"T3 门店 {sk} 订单数不足 30: {store_cnts.get(sk, 0)}"
        assert all(cnt < 30 for sk, cnt in store_cnts.items() if sk not in (101, 102, 103, 104, 105)), "存在非目标门店达到 30 订单门槛"

        reg_cnts = dict(con.execute(
            "SELECT ds.region_code, COUNT(*) FROM fact_deliveries f "
            "JOIN dim_store ds ON f.store_key = ds.store_id "
            "WHERE f.date_key BETWEEN 20240401 AND 20240430 AND f.is_deleted=0 "
            "GROUP BY ds.region_code"
        ).fetchall())
        for rg in ("RG01", "RG02", "RG03", "RG04", "RG05"):
            assert reg_cnts.get(rg, 0) >= 50, f"T4 大区 {rg} 交付数不足 50: {reg_cnts.get(rg, 0)}"
        assert all(cnt < 50 for rg, cnt in reg_cnts.items() if rg not in ("RG01", "RG02", "RG03", "RG04", "RG05")), "存在非目标大区达到 50 交付门槛"
    finally:
        con.close()

    t3_rank_v0 = events["E07"]["eval_only"]["truth_v0"][0]["rows"]
    assert [r[0] for r in t3_rank_v0] == [101, 102, 103], f"T3 v0 Top-3 异常: {t3_rank_v0}"
    assert all(0.0 < r[1] < 1.0 for r in t3_rank_v0), f"T3 v0 退款率越界: {t3_rank_v0}"
    assert [r[0] for r in events["E07"]["eval_only"]["truth_target"][0]["rows"]] == [101, 102, 103]
    assert [r[0] for r in events["E08"]["eval_only"]["truth_target"][0]["rows"]] == [102, 103, 104]
    assert [r[0] for r in events["E09"]["eval_only"]["truth_target"][0]["rows"]] == [105, 103, 104]

    # 检查 T4 RG01..RG05 排名切换
    t4_rank_v0 = events["E10"]["eval_only"]["truth_v0"][0]["rows"]
    assert [r[0] for r in t4_rank_v0] == ["RG01", "RG02", "RG03"], f"T4 v0 Top-3 异常: {t4_rank_v0}"
    assert [r[0] for r in events["E10"]["eval_only"]["truth_target"][0]["rows"]] == ["RG01", "RG02", "RG03"]
    assert [r[0] for r in events["E11"]["eval_only"]["truth_target"][0]["rows"]] == ["RG02", "RG03", "RG04"]
    print("[PASS 3/7] T3 门店退款率与 T4 大区延迟率 Top-3 切换及分母校验通过")

    # 4. 重跑全部 18 事件 SQL、核验真值非空与单分区静态证明及参考调用单调性
    for eid, ev in events.items():
        ov = ev["online_visible"]
        eo = ev["eval_only"]
        tgt_db = EXP_DIR / ov["target_db"]
        re_v0 = builder.eval_sql_list(base_db, ov["sql_steps"])
        re_tgt = builder.eval_sql_list(tgt_db, eo["target_sql_steps"])
        assert [x["result_hash"] for x in re_v0] == [x["result_hash"] for x in eo["truth_v0"]], f"{eid} truth_v0 哈希不匹配"
        assert [x["result_hash"] for x in re_tgt] == [x["result_hash"] for x in eo["truth_target"]], f"{eid} truth_target 哈希不匹配"
        assert all(x["row_count"] > 0 and x["rows"] == eo["truth_target"][idx]["rows"] for idx, x in enumerate(re_tgt)), f"{eid} 存在空结果或行内容失配"
        for st in eo["target_sql_steps"]:
            if st["partition"] is not None:
                assert statically_provable_single_partition(
                    st["sql"], st["partition"], contract,
                    ov["base_version_catalog"], ov["target_version_catalog"], ov["notification"],
                ), f"{eid} {st['step_id']} 未通过单分区静态证明"
        rc = eo["reference_call_counts"]
        assert rc["darp"] <= rc["depgraph_strong"] <= rc["depgraph_base"], f"{eid} 调用单调性异常: {rc}"
    print("[PASS 4/7] 18/18 事件参考 SQL 只读重跑、非空行真值、单分区静态证明与调用归因单调性校验通过")

    # 5. 版本目录一致性核查：rows_changed <=> version_bumped
    for eid, ev in events.items():
        ov = ev["online_visible"]
        tgt_db = EXP_DIR / ov["target_db"]
        tgt_hashes = base_hashes if tgt_db == base_db else builder.compute_db_hashes(tgt_db, contract)
        base_cat = ov["base_version_catalog"]
        tgt_cat = ov["target_version_catalog"]

        for t, h0 in base_hashes["tables"].items():
            changed = tgt_hashes["tables"][t] != h0
            bumped = tgt_cat["tables"][t] > base_cat["tables"][t]
            assert changed == bumped, f"{eid} 表 {t} 版本目录失真: changed={changed}, bumped={bumped}"
            if changed:
                assert t in ov["notification"]["changed_tables"], f"{eid} 通知遗漏变更表 {t}"
        for t, pmap in base_hashes["partitions"].items():
            for p, h0 in pmap.items():
                changed = tgt_hashes["partitions"][t][p] != h0
                bumped = tgt_cat["partitions"][t][p] > base_cat["partitions"][t][p]
                assert changed == bumped, f"{eid} 分区 {t}:{p} 版本目录失真: changed={changed}, bumped={bumped}"
    print("[PASS 5/7] 18/18 事件物理行哈希与 version_catalog 严格等价 (rows_changed <=> version_bumped)")

    # 6. RAG 作用域互斥与预期命中核查
    for eid, ev in events.items():
        eo = ev["eval_only"]
        active_docs = {d["doc_id"]: d for d in docs_v0}
        for d in docs_by_eid.get(eid, []):
            active_docs[d["doc_id"]] = d
        for rs in eo["target_rag_steps"]:
            hits = sorted(d["doc_id"] for d in active_docs.values() if match_doc(d, rs["rag_filters"]))
            assert hits == eo["expected_doc_hits_target"][rs["step_id"]], f"{eid} {rs['step_id']} 文档命中不一致"
            assert len(hits) >= 1, f"{eid} {rs['step_id']} 文档命中为空"
    # 核查 E01, E04, E12, E13 互斥路确实未被新增文档污染
    assert "doc_refund_supp_e01" not in events["E01"]["eval_only"]["expected_doc_hits_target"]["rag_sales_overview"]
    assert "doc_packaging_e04" not in events["E04"]["eval_only"]["expected_doc_hits_target"]["rag_t2_policy"]
    assert "doc_typhoon_RG02" not in events["E12"]["eval_only"]["expected_doc_hits_target"]["rag_sla_RG01"]
    assert "doc_wh_exc_e13" not in events["E13"]["eval_only"]["expected_doc_hits_target"]["rag_t5_ops_overview"]
    print("[PASS 6/7] RAG 元数据显式过滤与互斥路径隔离校验通过")

    # 7. 短流、arm_capabilities 契约与 BC01-BC06 行为边界检查
    caps = contract.get("arm_capabilities", {})
    assert set(caps.keys()) == {"Full-Reexec", "DepGraph-Base", "DepGraph-Strong", "DARP"}
    assert not caps["DepGraph-Base"]["scope_index"] and not caps["DepGraph-Base"]["control_branch_pruning"] and not caps["DepGraph-Base"]["cross_branch_canonical_key"]
    assert not caps["DepGraph-Strong"]["scope_index"] and caps["DepGraph-Strong"]["control_branch_pruning"] and caps["DepGraph-Strong"]["cross_branch_canonical_key"]
    assert caps["DARP"]["scope_index"] and caps["DARP"]["control_branch_pruning"] and caps["DARP"]["cross_branch_canonical_key"]

    ss = json.loads((EXP_DIR / "short_streams.json").read_text(encoding="utf-8"))
    assert len(ss["streams"]) == 4
    bc = json.loads((EXP_DIR / "boundary_checks.json").read_text(encoding="utf-8"))
    assert len(bc["checks"]) == 6
    # BC01: 显式过滤互斥排除
    e04_notice = events["E04"]["online_visible"]["notification"]["changed_docs"][0]
    assert not match_doc(e04_notice, events["E04"]["online_visible"]["rag_steps"][0]["rag_filters"])
    # BC02: 内容哈希未变触发早停（验证重检后输入哈希相等时无需重执行下游步骤）
    def should_early_cutoff(old_hash: str, new_hash: str) -> bool:
        return old_hash == new_hash
    assert should_early_cutoff(events["E01"]["eval_only"]["truth_v0"][0]["result_hash"], events["E01"]["eval_only"]["truth_target"][0]["result_hash"])
    # BC03: 全局快照/表版本矢量变化时规范键匹配必须拒用旧缓存
    def canonical_key_compatible(tables: list[str], old_cat: dict, tgt_cat: dict) -> bool:
        return all(old_cat["tables"][t] == tgt_cat["tables"][t] for t in tables)
    e03_ov = events["E03"]["online_visible"]
    assert e03_ov["notification"]["snapshot_bumped"] is True
    assert not canonical_key_compatible(["fact_sales_daily"], e03_ov["base_version_catalog"], e03_ov["target_version_catalog"])
    # BC04: 权限收紧时拒绝复用更高权限缓存条目
    bc04 = next(c for c in bc["checks"] if c["check_id"] == "BC04")
    assert not match_doc({"permission": bc04["cached_permission"]}, {"permission": bc04["required_permission"]})
    # BC05: 不可证 OR 分区、空通知/缺分区、非法分区名、维表升版四类情况均必须回退表级失效
    bc05 = next(c for c in bc["checks"] if c["check_id"] == "BC05")
    inv_spec = {"table": "fact_invoices", "partition_col": "date_month", "partition_val": "2024-04"}
    assert not statically_provable_single_partition(bc05["sql_sample"], inv_spec, contract)
    assert not statically_provable_single_partition(
        "SELECT COUNT(*) FROM fact_invoices WHERE date_key BETWEEN 20240401 AND 20240430",
        inv_spec, contract, notification={},
    )
    assert not statically_provable_single_partition(
        "SELECT COUNT(*) FROM fact_invoices WHERE date_key BETWEEN 20240401 AND 20240430",
        inv_spec, contract, notification={"changed_tables": ["fact_invoices"], "changed_partitions": []},
    )
    assert not statically_provable_single_partition(
        "SELECT COUNT(*) FROM fact_invoices WHERE date_key BETWEEN 20240401 AND 20240430",
        {"table": "fact_invoices", "partition_col": "date_month", "partition_val": "2099-99"}, contract,
    )
    del_spec = {"table": "fact_deliveries", "partition_col": "region_code", "partition_val": "RG01"}
    assert not statically_provable_single_partition(
        "SELECT COUNT(*) FROM fact_deliveries f JOIN dim_store d ON f.store_key=d.store_id WHERE d.region_code='RG01'",
        del_spec, contract,
        base_cat={"tables": {"dim_store": 1}}, tgt_cat={"tables": {"dim_store": 2}},
    )
    # BC06: 写操作拦截
    bc06 = next(c for c in bc["checks"] if c["check_id"] == "BC06")
    _, err = executor.analyze(bc06["forbidden_sql_sample"])
    assert err is not None, "BC06 写操作未被只读执行器拦截"
    print("[PASS 7/7] arm_capabilities 契约、4 条短流与 BC01-BC06 行为边界检查（含四类分区回退与写操作拦截）全部通过")


if __name__ == "__main__":
    main()
