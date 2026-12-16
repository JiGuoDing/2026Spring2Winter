"""Generate Stage 3 figures (图 1-4 and 图 1-5) strictly from Exp 2 outputs.

Reads:
  - sim/results/v5_ch1/exp2_summary.csv
  - sim/results/v5_ch1/exp2_decision_audit.json

Writes (PDF + SVG + 300 DPI PNG):
  - thesis/ch1/figures/统一字节预算下五策略全流时延与质量对比.*
  - thesis/ch1/figures/统一字节预算下空间占用调用分解与决策审计.*
"""
from __future__ import annotations

import argparse
import csv
import json
from collections import defaultdict
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import matplotlib.pyplot as plt
import numpy as np

from exp_motivation.scripts.plot_style import COLORS, apply_nju_thesis_style, save_thesis_fig

POLICY_ORDER = [
    "fixed_quota_path_v5",
    "unified_lru_v5",
    "unified_independent_v5",
    "unified_path_no_pclean_v5",
    "unified_path_full_v5",
]

POLICY_LABELS = {
    "fixed_quota_path_v5": "固定分区配额",
    "unified_lru_v5": "统一池LRU",
    "unified_independent_v5": "统一池独立估值",
    "unified_path_no_pclean_v5": "无更新折扣调度",
    "unified_path_full_v5": "完整演进感知调度",
}

POLICY_SHORT = {
    "fixed_quota_path_v5": "固定配额",
    "unified_lru_v5": "统一LRU",
    "unified_independent_v5": "独立估值",
    "unified_path_no_pclean_v5": "无折扣",
    "unified_path_full_v5": "完整调度",
}

POLICY_COLORS = {
    "fixed_quota_path_v5": COLORS["gray"],
    "unified_lru_v5": COLORS["orange"],
    "unified_independent_v5": COLORS["purple"],
    "unified_path_no_pclean_v5": COLORS["teal"],
    "unified_path_full_v5": COLORS["blue"],
}

POLICY_HATCHES = {
    "fixed_quota_path_v5": "//",
    "unified_lru_v5": "..",
    "unified_independent_v5": "\\\\",
    "unified_path_no_pclean_v5": "xx",
    "unified_path_full_v5": "",
}

STREAM_ORDER = ["v1_test_4", "v1_test_5", "v1_test_6"]
STREAM_LABELS = {
    "v1_test_4": "测试流 4",
    "v1_test_5": "测试流 5",
    "v1_test_6": "测试流 6",
}


def _load_exp2_rows(csv_path: Path) -> list[dict[str, float | str]]:
    rows: list[dict[str, float | str]] = []
    with csv_path.open("r", encoding="utf-8") as f:
        for raw in csv.DictReader(f):
            parsed: dict[str, float | str] = {}
            for k, v in raw.items():
                if k in ("policy", "stream"):
                    parsed[k] = v
                else:
                    parsed[k] = float(v)
            rows.append(parsed)
    return rows


def plot_fig1_4(rows: list[dict[str, float | str]], out_dir: Path) -> None:
    """Plot 图 1-4: mean/P95 latency across 3 streams and 5 policies + accuracy summary."""
    by_ps = {(str(r["policy"]), str(r["stream"])): r for r in rows}

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(11.6, 4.2))
    x = np.arange(len(STREAM_ORDER))
    n_pol = len(POLICY_ORDER)
    width = 0.155
    offsets = (np.arange(n_pol) - (n_pol - 1) / 2.0) * width

    handles = []
    for idx, pol in enumerate(POLICY_ORDER):
        means = [float(by_ps[(pol, s)]["fg_mean_ms"]) for s in STREAM_ORDER]
        p95s = [float(by_ps[(pol, s)]["fg_p95_ms"]) for s in STREAM_ORDER]

        bars1 = ax1.bar(
            x + offsets[idx],
            means,
            width=width * 0.92,
            color=POLICY_COLORS[pol],
            edgecolor="#222222",
            linewidth=0.65,
            hatch=POLICY_HATCHES[pol],
            label=POLICY_LABELS[pol],
            zorder=3,
        )
        if idx == 0:
            pass
        handles.append(bars1)

        bars2 = ax2.bar(
            x + offsets[idx],
            p95s,
            width=width * 0.92,
            color=POLICY_COLORS[pol],
            edgecolor="#222222",
            linewidth=0.65,
            hatch=POLICY_HATCHES[pol],
            zorder=3,
        )

        for xi, val in zip(x + offsets[idx], means):
            ax1.text(
                xi,
                val + 35,
                f"{val:.0f}",
                ha="center",
                va="bottom",
                fontsize=6.5,
                rotation=90,
            )

        for xi, val, s in zip(x + offsets[idx], p95s, STREAM_ORDER):
            acc = float(by_ps[(pol, s)]["accuracy_pct"])
            ax2.text(
                xi,
                val + 110,
                f"{val:.0f}\n({acc:.1f}%)",
                ha="center",
                va="bottom",
                fontsize=6.0,
                rotation=90,
            )

    ax1.set_xticks(x)
    ax1.set_xticklabels([STREAM_LABELS[s] for s in STREAM_ORDER])
    ax1.set_ylabel("全流平均前台耗时 / ms")
    ax1.set_ylim(0, 3150)
    ax1.grid(axis="y", linestyle="--", linewidth=0.5, color="#DDDDDD", zorder=0)
    ax1.text(0.5, -0.18, "(a) 全流平均前台耗时对比", transform=ax1.transAxes, ha="center", va="top", fontsize=9.5)

    ax2.set_xticks(x)
    ax2.set_xticklabels([STREAM_LABELS[s] for s in STREAM_ORDER])
    ax2.set_ylabel("前台 P95 耗时 / ms（标注含规则准确率）")
    ax2.set_ylim(0, 9950)
    ax2.grid(axis="y", linestyle="--", linewidth=0.5, color="#DDDDDD", zorder=0)
    ax2.text(0.5, -0.18, "(b) P95 前台耗时与规则准确率", transform=ax2.transAxes, ha="center", va="top", fontsize=9.5)

    fig.legend(
        handles,
        [POLICY_LABELS[p] for p in POLICY_ORDER],
        loc="upper center",
        bbox_to_anchor=(0.5, 1.03),
        ncol=5,
        columnspacing=1.0,
        handletextpad=0.4,
    )
    fig.tight_layout(rect=(0.0, 0.05, 1.0, 0.92))
    save_thesis_fig(fig, out_dir, "统一字节预算下五策略全流时延与质量对比")
    plt.close(fig)


def plot_fig1_5(
    rows: list[dict[str, float | str]],
    audits: dict[str, dict[str, int]],
    out_dir: Path,
) -> None:
    """Plot 图 1-5: 3-stream mean space mix, backend calls decomposition, and eviction audit."""
    grouped: dict[str, list[dict[str, float | str]]] = defaultdict(list)
    for r in rows:
        grouped[str(r["policy"])].append(r)

    def _mean(pol: str, key: str) -> float:
        vals = [float(r[key]) for r in grouped[pol]]
        return sum(vals) / len(vals)

    fig, (ax1, ax2, ax3) = plt.subplots(1, 3, figsize=(12.8, 4.2))
    px = np.arange(len(POLICY_ORDER))

    # (a) Final pool bytes (KiB) stacked by pool
    pool_specs = [
        ("final_resp_bytes", "最终回答 (resp)", COLORS["blue"]),
        ("final_rag_bytes", "检索证据 (rag)", COLORS["teal"]),
        ("final_act_bytes", "工具结果 (act)", COLORS["orange"]),
        ("final_plan_bytes", "计划模板 (plan)", COLORS["green"]),
    ]
    bottom = np.zeros(len(POLICY_ORDER))
    for field, label, color in pool_specs:
        vals_kib = np.array([_mean(p, field) / 1024.0 for p in POLICY_ORDER])
        ax1.bar(
            px,
            vals_kib,
            bottom=bottom,
            width=0.56,
            color=color,
            edgecolor="#222222",
            linewidth=0.6,
            label=label,
            zorder=3,
        )
        bottom += vals_kib

    budget_kib = float(rows[0]["budget_bytes"]) / 1024.0
    ax1.axhline(budget_kib, color=COLORS["red"], linestyle="--", linewidth=1.0, zorder=4)
    ax1.text(0.05, budget_kib + 22, f"总预算 {budget_kib:.1f} KiB", color=COLORS["red"], fontsize=7.5)
    ax1.set_xticks(px)
    ax1.set_xticklabels([POLICY_SHORT[p] for p in POLICY_ORDER], rotation=18, ha="right")
    ax1.set_ylabel("期末各池占用 / KiB")
    ax1.set_ylim(0, budget_kib * 1.18)
    ax1.grid(axis="y", linestyle="--", linewidth=0.5, color="#DDDDDD", zorder=0)
    ax1.legend(loc="lower center", bbox_to_anchor=(0.5, 1.02), fontsize=7.2, ncol=2, columnspacing=0.8, handletextpad=0.4)
    ax1.text(0.5, -0.24, "(a) 三流均值期末字节分布", transform=ax1.transAxes, ha="center", va="top", fontsize=9.2)

    # (b) Backend execution calls decomposition (3-stream mean)
    call_specs = [
        ("plan_llm_calls", "规划调用", COLORS["green"]),
        ("rag_calls", "检索调用", COLORS["teal"]),
        ("act_calls", "工具调用", COLORS["orange"]),
        ("resp_llm_calls", "回答生成调用", COLORS["blue"]),
    ]
    cw = 0.19
    coff = (np.arange(len(call_specs)) - (len(call_specs) - 1) / 2.0) * cw
    for i, (field, label, color) in enumerate(call_specs):
        vals = [_mean(p, field) for p in POLICY_ORDER]
        ax2.bar(
            px + coff[i],
            vals,
            width=cw * 0.9,
            color=color,
            edgecolor="#222222",
            linewidth=0.55,
            label=label,
            zorder=3,
        )
    ax2.set_xticks(px)
    ax2.set_xticklabels([POLICY_SHORT[p] for p in POLICY_ORDER], rotation=18, ha="right")
    ax2.set_ylabel("三流均值后端调用次数")
    ax2.set_ylim(0, 7600)
    ax2.grid(axis="y", linestyle="--", linewidth=0.5, color="#DDDDDD", zorder=0)
    ax2.legend(loc="lower center", bbox_to_anchor=(0.5, 1.02), fontsize=7.2, ncol=2, columnspacing=0.8, handletextpad=0.4)
    ax2.text(0.5, -0.24, "(b) 各类后端调用次数对比", transform=ax2.transAxes, ha="center", va="top", fontsize=9.2)

    # (c) Shadow decision audit for unified_path_full_v5 (distinguishing trial vs committed evictions)
    sx = np.arange(len(STREAM_ORDER))
    aw = 0.195
    audit_specs = [
        ("resp_vs_intermediate_diff", "resp_vs_intermediate_opportunities", "试算路径差异", COLORS["blue"]),
        ("committed_resp_vs_intermediate_diff", "committed_resp_vs_intermediate_opportunities", "提交路径差异", COLORS["purple"]),
        ("shared_chunk_diff", "shared_chunk_opportunities", "共享块边际差异", COLORS["teal"]),
        ("committed_high_mu_reordered", "committed_high_mu_opportunities", "提交折扣重排", COLORS["red"]),
    ]
    offs = (np.arange(len(audit_specs)) - (len(audit_specs) - 1) / 2.0) * aw
    for j, (num_k, den_k, label, color) in enumerate(audit_specs):
        ratios = [100.0 * audits[s][num_k] / max(1, audits[s][den_k]) for s in STREAM_ORDER]
        ax3.bar(
            sx + offs[j],
            ratios,
            width=aw * 0.9,
            color=color,
            edgecolor="#222222",
            linewidth=0.6,
            label=label,
            zorder=3,
        )
        for xi, val in zip(sx + offs[j], ratios):
            ax3.text(xi, val + 2.0, f"{val:.1f}%", ha="center", va="bottom", fontsize=6.0, rotation=90)

    ax3.set_xticks(sx)
    ax3.set_xticklabels([STREAM_LABELS[s] for s in STREAM_ORDER])
    ax3.set_ylabel("相对对应淘汰决策步占比 / %")
    ax3.set_ylim(0, 128)
    ax3.grid(axis="y", linestyle="--", linewidth=0.5, color="#DDDDDD", zorder=0)
    ax3.legend(loc="lower center", bbox_to_anchor=(0.5, 1.02), fontsize=7.0, ncol=2, columnspacing=0.7, handletextpad=0.4)
    ax3.text(0.5, -0.24, "(c) 完整调度淘汰决策差异审计", transform=ax3.transAxes, ha="center", va="top", fontsize=9.2)

    fig.tight_layout(rect=(0.0, 0.05, 1.0, 0.96))
    save_thesis_fig(fig, out_dir, "统一字节预算下空间占用调用分解与决策审计")
    plt.close(fig)


def print_summary_table(rows: list[dict[str, float | str]], audits: dict[str, dict[str, int]]) -> None:
    grouped: dict[str, list[dict[str, float | str]]] = defaultdict(list)
    for r in rows:
        grouped[str(r["policy"])].append(r)

    print("=== Exp2 3-Stream Mean Summary ===")
    for p in POLICY_ORDER:
        rs = grouped[p]
        n = len(rs)
        fg_m = sum(float(r["fg_mean_ms"]) for r in rs) / n
        p95_m = sum(float(r["fg_p95_ms"]) for r in rs) / n
        acc_m = sum(float(r["accuracy_pct"]) for r in rs) / n
        act_q = sum(float(r["act_queue_wait_mean_ms"]) for r in rs) / n
        llm_q = sum(float(r["llm_queue_wait_mean_ms"]) for r in rs) / n
        resp_b = sum(float(r["final_resp_bytes"]) for r in rs) / n / 1024.0
        rag_b = sum(float(r["final_rag_bytes"]) for r in rs) / n / 1024.0
        act_b = sum(float(r["final_act_bytes"]) for r in rs) / n / 1024.0
        plan_b = sum(float(r["final_plan_bytes"]) for r in rs) / n / 1024.0
        plan_c = sum(float(r["plan_llm_calls"]) for r in rs) / n
        rag_c = sum(float(r["rag_calls"]) for r in rs) / n
        act_c = sum(float(r["act_calls"]) for r in rs) / n
        resp_c = sum(float(r["resp_llm_calls"]) for r in rs) / n
        mgmt = sum(float(r["mgmt_overhead_ms_total"]) for r in rs) / n
        print(
            f"{p:26s} | fg_mean={fg_m:.2f}ms p95={p95_m:.2f}ms acc={acc_m:.3f}% "
            f"q_act={act_q:.2f}ms q_llm={llm_q:.2f}ms | KiB(R/G/A/P)=({resp_b:.1f}/{rag_b:.1f}/{act_b:.1f}/{plan_b:.1f}) "
            f"| calls(P/G/A/R)=({plan_c:.1f}/{rag_c:.1f}/{act_c:.1f}/{resp_c:.1f}) mgmt={mgmt:.1f}ms"
        )
    print("=== Exp2 Decision Audit ===")
    for s in STREAM_ORDER:
        a = audits[s]
        print(s, a)


def main() -> None:
    parser = argparse.ArgumentParser(description="Plot Stage 3 figures (图 1-4 & 图 1-5).")
    parser.add_argument("--results-dir", type=Path, default=ROOT / "sim" / "results" / "v5_ch1")
    parser.add_argument("--out-dir", type=Path, default=ROOT / "thesis" / "ch1" / "figures")
    args = parser.parse_args()

    apply_nju_thesis_style()
    rows = _load_exp2_rows(args.results_dir / "exp2_summary.csv")
    audits = json.loads((args.results_dir / "exp2_decision_audit.json").read_text(encoding="utf-8"))

    plot_fig1_4(rows, args.out_dir)
    plot_fig1_5(rows, audits, args.out_dir)
    print_summary_table(rows, audits)


if __name__ == "__main__":
    main()
