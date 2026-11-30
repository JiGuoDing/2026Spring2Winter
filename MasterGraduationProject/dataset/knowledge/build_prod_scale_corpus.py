"""构建生产级 20,000 篇文档 / ~100,000 证据块 RAG 扩容语料库（dataset-v0.9.0）。

设计原则（与 v0.6.0 444.5 万行数据库 sidecar 完全同构）：
  - 零破坏冻结主干：完整保留 events/docs_versioned.jsonl 全部 6,000 行（2,000 核心文档 × 3 版本 = 13,770 块），
    确保所有 200 题的 gold_doc_ids / gold_fact_spans 与 40 条更新事件 100% 有效；
  - 确定性扩容：新增 18,000 篇近域困难干扰文档（覆盖 5 大业务域、6 类文档、3 档权限），
    每篇 4–5 个证据块（约 86,400 块），统一 version=1、updated_at=2024-05-15T00:00:00Z（全时段活跃）；
  - 干扰文档刻意包含历史财年（2021–2023）、已停用编码、相近指标口径与辅助日志表术语，
    真实考验大规模语料下 BM25 粗召回与 bge-reranker-v2-m3 交叉重排的区分能力；
  - 产物落盘至 dataset/knowledge/scale/docs_scale_100k.jsonl（不入 Git，一键确定性重建），
    元数据落盘至 dataset/knowledge/scale/meta.json（入 Git 与 MANIFEST.json）。
"""
from __future__ import annotations

import hashlib
import json
import sys
import time
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from common import io, seeds  # noqa: E402

CORE_DOCS = ROOT / "events" / "docs_versioned.jsonl"
SCALE_DIR = ROOT / "knowledge" / "scale"
OUT_JSONL = SCALE_DIR / "docs_scale_100k.jsonl"
OUT_META = SCALE_DIR / "meta.json"

N_EXTRA_DOCS = 18_000

DOMAINS = ["sales", "supply", "finance", "ops", "meta"]
DOMAIN_CN = {
    "sales": "销售域",
    "supply": "供应链域",
    "finance": "财务域",
    "ops": "运营域",
    "meta": "公共维域",
}
DOC_TYPES = [
    ("field", 0.55, "arc_fld"),
    ("note", 0.16, "arc_note"),
    ("whitepaper", 0.11, "arc_wp"),
    ("metric", 0.08, "arc_metric"),
    ("tool", 0.06, "arc_tool"),
    ("plan", 0.04, "arc_plan"),
]
PERMS = ["public", "staff", "restricted"]
PERM_WEIGHTS = [0.45, 0.35, 0.20]

FISCAL_YEARS = ["2021", "2022", "2023"]
QUARTERS = ["Q1", "Q2", "Q3", "Q4"]
REGIONS = ["RG01", "RG02", "RG03", "RG04", "RG05", "RG06", "RG07", "RG08", "RG09(已停用)", "RG10(历史归档)"]
CHANNELS = ["线上直营", "线下门店", "大客户分销", "跨境自营(已并表)", "联营渠道(历史)"]
METRICS_POOL = [
    "净金额(net_amount)", "毛金额(gross_amount)", "税额(tax_amount)", "发货数量(quantity)",
    "退货率(return_rate)", "毛利率(gross_margin)", "履约时长(fulfill_hours)", "库存周转天数(dio)",
    "应收账款周转(ar_turnover)", "客单价(aov)", "核销金额(settled_amount)", "采购单价(unit_cost)",
]
TABLES_POOL = [
    "fact_orders_arc", "fact_shipments_arc", "fact_invoices_arc", "fact_payments_arc",
    "fact_returns_arc", "fact_inventory_snap", "agg_monthly_sales_his", "agg_region_kpi_his",
    "dim_store_his", "dim_customer_his", "dim_sku_his", "log_etl_audit_arc",
]
RULES_POOL = [
    "含作废行口径（仅用于历史对账，不适用于 2024 现行经营报表）",
    "美元折算口径（按期末中间价折算，与现行人民币记账口径不同）",
    "按写入时间 updated_at 切分分区（非现行 date_key 业务日期口径）",
    "未按主键去重的原始流水快照（用于审计追溯，禁止直接聚合）",
    "跨区合并前旧组织架构映射口径（2023 年底已冻结归档）",
    "试算口径（含内部调拨单与测试门店，正式财报须剔除）",
]
CAVEATS_POOL = [
    "该文档对应历史归档分区，查询 2024 年现行指标时请以现行正式指标卡与白皮书为准。",
    "跨表关联时需先校验历史维表主键基数，避免一对多发散导致金额重复累计。",
    "若与下游汇总表对账存在尾差，优先核对币种汇率快照与作废状态码映射版本。",
    "本说明仅覆盖归档批次的只读校验流程，不触发主干业务表的实时更新通知。",
    "字段允许为空时不得使用 COALESCE 补零，以免掩盖历史批次缺失问题。",
]


def _pick_weighted(r, items, weights):
    x = r.random() * sum(weights)
    acc = 0.0
    for item, w in zip(items, weights):
        acc += w
        if x <= acc:
            return item
    return items[-1]


def _chunk_hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def build_extra_doc(idx: int, r) -> dict:
    # 按类型分布确定性采样
    dtype, _, prefix = _pick_weighted(r, DOC_TYPES, [x[1] for x in DOC_TYPES])
    domain = DOMAINS[idx % len(DOMAINS)]
    perm = _pick_weighted(r, PERMS, PERM_WEIGHTS)
    doc_id = f"{prefix}_{idx:05d}"

    fy = FISCAL_YEARS[r.randrange(len(FISCAL_YEARS))]
    qt = QUARTERS[r.randrange(len(QUARTERS))]
    reg = REGIONS[r.randrange(len(REGIONS))]
    ch = CHANNELS[r.randrange(len(CHANNELS))]
    m1 = METRICS_POOL[r.randrange(len(METRICS_POOL))]
    m2 = METRICS_POOL[r.randrange(len(METRICS_POOL))]
    tb = TABLES_POOL[r.randrange(len(TABLES_POOL))]
    rule = RULES_POOL[r.randrange(len(RULES_POOL))]
    cav1 = CAVEATS_POOL[r.randrange(len(CAVEATS_POOL))]
    cav2 = CAVEATS_POOL[(idx + 2) % len(CAVEATS_POOL)]

    # 4 或 5 个块（平均 4.8 块 → 18,000 × 4.8 ≈ 86,400 块，加核心 13,770 块 ≈ 100,170 块）
    n_chunks = 5 if (idx % 5 != 0) else 4
    texts = [
        f"[{fy} {qt} 历史归档] {doc_id} 属于{DOMAIN_CN[domain]}（{dtype}），记录归档表 {tb} 在 {reg} / {ch} 下的 {m1} 统计定义。{rule}。",
        f"计算与关联规范：读取 {tb} 时按历史批次键与维度键对齐，关联 {m2} 进行交叉核验；抽样复核比例 {10 + (idx % 5) * 5}%，保留 4 位小数。",
        f"边界与数据质量提示：{cav1} 历史分区保留窗口为 {90 + (idx % 4) * 90} 天，过期后转入冷存储。",
        f"权限与合规说明：本归档文档访问级别为 {perm}，仅限{DOMAIN_CN[domain]}历史回溯与审计核对使用。{cav2}",
    ]
    if n_chunks == 5:
        texts.append(
            f"版本与血缘备注：{doc_id} 冻结于 {fy}-12-31，不参与 2024 年现行主干链路（{tb} → agg_archive_{domain}），检索时注意与现行版本区分。"
        )

    chunks = [
        {"chunk_id": f"{doc_id}#p{j:02d}", "hash": _chunk_hash(t), "text": t}
        for j, t in enumerate(texts, start=1)
    ]
    return {
        "chunks": chunks,
        "doc_id": doc_id,
        "doc_type": dtype,
        "domain": domain,
        "permission": perm,
        "updated_at": "2024-05-15T00:00:00Z",
        "version": 1,
    }


def main() -> int:
    t0 = time.perf_counter()
    SCALE_DIR.mkdir(parents=True, exist_ok=True)
    r = seeds.rng("knowledge_scale", "distractors_18k")

    core_rows = list(io.read_jsonl(CORE_DOCS))
    core_docs = len({d["doc_id"] for d in core_rows})
    core_chunks = sum(len(d["chunks"]) for d in core_rows)
    core_active_v0 = sum(len(d["chunks"]) for d in core_rows if int(d["version"]) == 1)

    extra_chunks = 0
    by_type: Counter[str] = Counter()
    by_domain: Counter[str] = Counter()

    with OUT_JSONL.open("w", encoding="utf-8", newline="\n") as f:
        for row in core_rows:
            f.write(json.dumps(row, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n")
        for i in range(1, N_EXTRA_DOCS + 1):
            doc = build_extra_doc(i, r)
            extra_chunks += len(doc["chunks"])
            by_type[doc["doc_type"]] += 1
            by_domain[doc["domain"]] += 1
            f.write(json.dumps(doc, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n")

    total_rows = len(core_rows) + N_EXTRA_DOCS
    total_docs = core_docs + N_EXTRA_DOCS
    total_chunks = core_chunks + extra_chunks
    active_chunks_per_snap = core_active_v0 + extra_chunks
    elapsed = time.perf_counter() - t0
    size_mb = OUT_JSONL.stat().st_size / (1024 * 1024)

    meta = {
        "dataset_version": "0.9.0",
        "source_core": "events/docs_versioned.jsonl",
        "output_file": "knowledge/scale/docs_scale_100k.jsonl",
        "core_docs": core_docs,
        "core_versioned_rows": len(core_rows),
        "core_chunks": core_chunks,
        "extra_distractor_docs": N_EXTRA_DOCS,
        "extra_chunks": extra_chunks,
        "total_unique_docs": total_docs,
        "total_versioned_rows": total_rows,
        "total_chunks": total_chunks,
        "active_chunks_per_snapshot_v0": active_chunks_per_snap,
        "active_chunk_scale_factor": round(active_chunks_per_snap / core_active_v0, 2),
        "extra_by_type": dict(sorted(by_type.items())),
        "extra_by_domain": dict(sorted(by_domain.items())),
        "size_mb": round(size_mb, 2),
        "build_seconds": round(elapsed, 2),
        "sha256": io.sha256_file(OUT_JSONL),
    }
    io.write_json(OUT_META, meta)
    print(
        f"完成 100k 块扩容语料：{total_docs:,} 篇文档 / {total_chunks:,} 总块 "
        f"(单快照活跃 {active_chunks_per_snap:,} 块, {meta['active_chunk_scale_factor']}×) | "
        f"{size_mb:.1f} MB | {elapsed:.2f}s"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
