"""M3：文档级粗粒度失效 vs 主张级真实影响 + 局部修复真机耗时联动（dataset-v0.7.0）。

输入（exp_motivation/data/）：
  update_impact_summary.jsonl   40 条更新事件的逐事件文档级/主张级影响面
  gemma4_suite_summary.json     gemma-4-26b-a4b 的 repair_40 真机实测汇总

输出（exp_motivation/results/）：
  m3_update_impact_by_type.csv  按 5 类更新类型分组汇总
  m3_update_impact_events.csv   40 条事件明细表
  m3_summary.md                 可直接引用的数字与解读
"""
from __future__ import annotations

import csv
import json
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
OUT = ROOT / "results"
OUT.mkdir(parents=True, exist_ok=True)

TYPE_ORDER = [
    ("schema_change", "Schema 变更"),
    ("metric_revision", "指标口径修订"),
    ("lineage_switch", "血缘切换"),
    ("data_row_change", "数据行变更"),
    ("codebook_revision", "代码表变更(负对照)"),
]


def read_jsonl(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.open(encoding="utf-8") if line.strip()]


def main() -> int:
    events = read_jsonl(DATA / "update_impact_summary.jsonl")
    suite = json.loads((DATA / "gemma4_suite_summary.json").read_text(encoding="utf-8"))
    repair = suite["repair_40"]

    # 明细 CSV
    event_fields = [
        "event_id",
        "change_type",
        "domain",
        "doc_id",
        "answer_impact",
        "negative_control",
        "doc_affected_reqs",
        "claim_affected_reqs",
        "false_invalidation_reqs",
        "local_repair_cnt",
        "major_change_cnt",
        "notification_delay_s",
    ]
    with (OUT / "m3_update_impact_events.csv").open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=event_fields)
        w.writeheader()
        for ev in events:
            w.writerow({k: ev.get(k, "") for k in event_fields})

    # 按类型分组
    by_type: dict[str, list[dict]] = defaultdict(list)
    for ev in events:
        by_type[ev["change_type"]].append(ev)

    rows: list[dict] = []
    tot_doc = tot_claim = tot_false = tot_local = tot_major = 0
    for ctype, label in TYPE_ORDER:
        grp = by_type[ctype]
        d_cnt = sum(int(e["doc_affected_reqs"]) for e in grp)
        c_cnt = sum(int(e["claim_affected_reqs"]) for e in grp)
        f_cnt = sum(int(e["false_invalidation_reqs"]) for e in grp)
        l_cnt = sum(int(e["local_repair_cnt"]) for e in grp)
        m_cnt = sum(int(e["major_change_cnt"]) for e in grp)
        tot_doc += d_cnt
        tot_claim += c_cnt
        tot_false += f_cnt
        tot_local += l_cnt
        tot_major += m_cnt
        rows.append({
            "change_type": ctype,
            "label": label,
            "n_events": len(grp),
            "doc_affected_pairs": d_cnt,
            "claim_affected_pairs": c_cnt,
            "false_invalidation_pairs": f_cnt,
            "false_invalidation_pct": round(100.0 * f_cnt / d_cnt, 2) if d_cnt > 0 else 0.0,
            "local_repair_pairs": l_cnt,
            "major_change_pairs": m_cnt,
            "local_repair_share_pct": round(100.0 * l_cnt / c_cnt, 2) if c_cnt > 0 else 0.0,
        })

    # 校验硬数字自洽
    assert tot_doc == 2791, f"tot_doc={tot_doc}"
    assert tot_claim == 1102, f"tot_claim={tot_claim}"
    assert tot_local == 805, f"tot_local={tot_local}"
    assert tot_false == tot_doc - tot_claim, f"tot_false={tot_false}"
    neg_row = next(r for r in rows if r["change_type"] == "codebook_revision")
    assert neg_row["doc_affected_pairs"] == 0 and neg_row["claim_affected_pairs"] == 0

    rows.append({
        "change_type": "TOTAL",
        "label": "合计 (40 条更新)",
        "n_events": len(events),
        "doc_affected_pairs": tot_doc,
        "claim_affected_pairs": tot_claim,
        "false_invalidation_pairs": tot_false,
        "false_invalidation_pct": round(100.0 * tot_false / tot_doc, 2),
        "local_repair_pairs": tot_local,
        "major_change_pairs": tot_major,
        "local_repair_share_pct": round(100.0 * tot_local / tot_claim, 2),
    })

    with (OUT / "m3_update_impact_by_type.csv").open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)

    # 局部修复真机期望耗时对比
    c_local_mean = float(repair["local_rewrite_mean_ms"])
    c_verify_mean = float(repair["dual_verify_mean_ms"])
    c_full_mean = float(repair["full_regen_mean_ms"])
    p_fb = float(repair["fallback_rate_pct"]) / 100.0
    e_local_with_fb = c_local_mean + c_verify_mean + p_fb * (c_full_mean + c_verify_mean)
    e_full_with_v = c_full_mean + c_verify_mean

    lines = [
        "# M3 文档级粗粒度失效 vs 主张级真实影响（dataset-v0.7.0）",
        "",
        "## 1. 40 次更新事件的分类型波及规模对比（请求-更新对口径）",
        "",
        "| 更新类型 | 事件数 | 文档级波及(对) | 主张级真实影响(对) | 文档级误杀(对 / 占比) | 局部修复 ρ<0.5 (对 / 占真实影响) | 大改 ρ≥0.5 (对) |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ]
    for r in rows:
        lines.append(
            f"| {r['label']} | {r['n_events']} | {r['doc_affected_pairs']:,} | "
            f"{r['claim_affected_pairs']:,} | {r['false_invalidation_pairs']:,} ({r['false_invalidation_pct']:.1f}%) | "
            f"{r['local_repair_pairs']:,} ({r['local_repair_share_pct']:.1f}%) | {r['major_change_pairs']:,} |"
        )

    lines += [
        "",
        "- **去重请求口径**（来自 `dataset/REPORT.md`）：文档级受影响请求 **1,795 条**，主张级真实受影响请求 **874 条**（仅占文档级的 48.7%）。",
        "- **无关负对照验证**：6 条 `codebook_revision` 更新对文档级与主张级波及均为 **0**。",
        "",
        "## 2. 联动 `gemma-4-26b-a4b` 真机 `repair_40` 实测（n=40，30 条变更）",
        "",
        f"- 局部改写 `local_rewrite`：p50 = **{repair['local_rewrite_p50_ms']:.1f} ms**（mean {c_local_mean:.1f} ms）",
        f"- 双校验 `dual_verify`：p50 = **{repair['dual_verify_p50_ms']:.1f} ms**（mean {c_verify_mean:.1f} ms）",
        f"- 全量重生成 `full_regen`：p50 = **{repair['full_regen_p50_ms']:.1f} ms**（mean {c_full_mean:.1f} ms）",
        f"- 双校验通过率：**{repair['local_dual_pass_rate_pct']:.2f}%**，失败回退率：**{repair['fallback_rate_pct']:.2f}%**",
        f"- 含回退的期望耗时：$E[C_{{\\text{{local}}}}] = {e_local_with_fb:.1f}\\text{{ ms}}$ vs 全量+校验 ${e_full_with_v:.1f}\\text{{ ms}}$；"
        "局部修复在核验通过时显著省时（~4.69 s vs ~8.72 s），但一旦回退反增耗时，证明维护策略必须结合主张影响比例与核验门控决策。",
    ]

    (OUT / "m3_summary.md").write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    print(
        f"M3 完成：文档级={tot_doc} 对，主张级={tot_claim} 对，文档级误杀={tot_false} 对 ({100*tot_false/tot_doc:.1f}%)，"
        f"局部修复={tot_local} 对 ({100*tot_local/tot_claim:.2f}%)"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
