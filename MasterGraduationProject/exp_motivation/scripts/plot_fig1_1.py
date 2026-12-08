"""按路径 1（硬实测驱动）与师兄硕士毕业论文风格绘制第一章及第四章配图。

路径 1 学术定位（杜绝合成数据循环论证）：
  - 第一章动机硬实测图（100% 真实硬件/模型/网关测量，零合成假设）：
      fig1_1_hard_measured.{pdf,svg,png}  （1×2 并排，师兄图 3-6 风格）
        (a) 不同部署画像的端到端阶段耗时占比（P1 / P2 / P3）
        (b) 不同并发压力下模型推理与工具网关的 P95 尾延迟对比（c = 1 / 8 / 16）
  - 第四章实验基准特征与先导基线图（归位至 figures/ch4_benchmark/，不冒充第一章现实发现）：
      ch4_benchmark/fig4_1_static_baselines.{pdf,svg,png}
      ch4_benchmark/fig4_2_update_impact.{pdf,svg,png}
"""
from __future__ import annotations

import csv
import json
import sys
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np

SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))
from plot_style import COLORS, apply_nju_thesis_style, save_thesis_fig  # noqa: E402

ROOT = SCRIPTS_DIR.parent
DATA = ROOT / "data"
RES = ROOT / "results"
FIG = ROOT / "figures"
FIG_CH4 = FIG / "ch4_benchmark"


def read_csv(path: Path) -> list[dict]:
    with path.open(encoding="utf-8") as f:
        return list(csv.DictReader(f))


def style_grid(ax: plt.Axes) -> None:
    ax.grid(axis="y", linestyle="-", linewidth=0.45, color="#E2E2E2", zorder=0)
    ax.set_axisbelow(True)


def plot_fig1_1_real_reusability(m0_rows: list[dict]) -> None:
    """图 1-1（单图，公开真实基准 vCache / Spider / BIRD）：四类缓存对象的跨请求可复用率。"""
    rmap = {r["benchmark"]: r for r in m0_rows}
    vc = rmap["vCache-LMArena"]
    sp = rmap["Spider-Dev"]
    bd = rmap["BIRD-MiniDev"]

    labels = [
        "回答 (resp)\n[vCache]",
        "工具 (act)\n[Spider]",
        "计划 (plan)\n[Spider / BIRD]",
        "检索 (rag)\n[Spider / BIRD]",
    ]
    primary_v = [
        float(vc["resp_semantic_pct"]),       # 24.9% (vCache-LMArena 语义等价回答)
        float(sp["act_exact_sql_pct"]),       # 46.7% (Spider-Dev 精确取数 SQL)
        float(sp["plan_op_template_pct"]),    # 66.2% (Spider-Dev 算子计划模板)
        float(sp["rag_table_set_pct"]),       # 86.8% (Spider-Dev 表模式检索)
    ]
    # 对比柱：左侧为精确字面问句 (1.0%)，右侧为高复杂度独立考题 BIRD-MiniDev (28.4%, 50.2%)
    fig, ax = plt.subplots(figsize=(6.4, 2.85), dpi=300)
    x = np.arange(4)
    w = 0.34

    # 1) resp: 精确字面 1.0% vs 语义等价 24.9%
    ax.bar(
        [0 - w / 2], [float(vc["resp_exact_q_pct"])], width=w,
        color=COLORS["gray"], edgecolor="#4A5568", linewidth=0.65, hatch="...",
        label="精确字面匹配 (vCache)", zorder=3,
    )
    ax.bar(
        [0 + w / 2], [primary_v[0]], width=w,
        color=COLORS["red"], edgecolor="#7A2C2F", linewidth=0.65, hatch="\\\\\\",
        label="语义等价复用 (vCache-LMArena)", zorder=3,
    )
    ax.text(0 - w / 2, float(vc["resp_exact_q_pct"]) + 1.8, f"{float(vc['resp_exact_q_pct']):.1f}%", ha="center", va="bottom", fontsize=7.8)
    ax.text(0 + w / 2, primary_v[0] + 1.8, f"{primary_v[0]:.1f}%", ha="center", va="bottom", fontsize=8.0, fontweight="bold")

    # 2) act / plan / rag: Spider-Dev 主柱
    ax.bar(
        [1, 2 - w / 2, 3 - w / 2], [primary_v[1], primary_v[2], primary_v[3]], width=w,
        color=COLORS["blue"], edgecolor="#2B436B", linewidth=0.65, hatch="///",
        label="Spider-Dev (N=1,034)", zorder=3,
    )
    for xi, v in zip([1, 2 - w / 2, 3 - w / 2], [primary_v[1], primary_v[2], primary_v[3]]):
        ax.text(xi, v + 1.8, f"{v:.1f}%", ha="center", va="bottom", fontsize=8.0, fontweight="bold")

    # 3) plan / rag: BIRD-MiniDev 复杂企业库对比柱
    bd_plan = float(bd["plan_op_template_pct"])
    bd_rag = float(bd["rag_table_set_pct"])
    ax.bar(
        [2 + w / 2, 3 + w / 2], [bd_plan, bd_rag], width=w,
        color=COLORS["green"], edgecolor="#265934", linewidth=0.65, hatch="xxx",
        label="BIRD-MiniDev (N=500)", zorder=3,
    )
    ax.text(2 + w / 2, bd_plan + 1.8, f"{bd_plan:.1f}%", ha="center", va="bottom", fontsize=7.8)
    ax.text(3 + w / 2, bd_rag + 1.8, f"{bd_rag:.1f}%", ha="center", va="bottom", fontsize=7.8)

    ax.set_xticks(x)
    ax.set_xticklabels(labels)
    ax.set_ylim(0, 102)
    ax.set_yticks([0, 20, 40, 60, 80, 100])
    ax.set_ylabel("跨请求可复用率 (%)")
    style_grid(ax)
    ax.legend(
        loc="upper center", bbox_to_anchor=(0.5, 1.24),
        ncol=2, handlelength=1.4, columnspacing=1.0, handletextpad=0.4, fontsize=7.8,
    )

    save_thesis_fig(fig, FIG, "fig1_1_real_reusability")
    plt.close(fig)


def plot_fig1_2_hard_measured(
    prof_rows: list[dict],
    qwen_suite: dict,
    model_conc_rows: list[dict],
    act_prod_rows: list[dict],
) -> None:
    """图 1-2（1×2，100% 真机硬实测）：(a) 三部署双模型阶段耗时占比；(b) c=1/8/16 并发 P95 尾延迟对比。"""
    pmap = {r["profile_id"]: r for r in prof_rows}
    p2 = pmap["P2_slow_modern_rag_prod_act"]
    p3 = pmap["P3_fast_modern_rag_prod_act"]

    # 计算 Qwen3-27B (gpu02 TP=2) + 现代 RAG + 生产 ACT 的三段占比（100% measured）
    q_m = float(qwen_suite["main_300"]["total_mean_ms"])
    q_r = float(p2["rag_mean_ms"])
    q_a = float(p2["act_mean_ms"])
    q_tot = q_m + q_r + q_a

    m_p95 = {
        int(r["concurrency"]): float(r["p95_ms"]) / 1000.0
        for r in model_conc_rows
        if r["model_slot"] == "gemma-4-26b-a4b"
    }
    a_p95 = {
        int(r["concurrency"]): float(r["p95_ms"]) / 1000.0
        for r in act_prod_rows
        if r["difficulty"] == "all" and r["stage"] == "e2e_client"
    }

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(7.6, 2.85), dpi=300)
    fig.subplots_adjust(wspace=0.28)

    # --- (a) 三部署双模型阶段耗时占比（全部 100% measured，统一现代 RAG + 生产 ACT） ---
    labels1 = [
        f"Qwen3-27B\n单卡 ({float(p2['e2e_mean_ms'])/1000:.1f} s)",
        f"Qwen3-27B\nTP=2 ({q_tot/1000:.1f} s)",
        f"Gemma-4\nTP=2 ({float(p3['e2e_mean_ms'])/1000:.1f} s)",
    ]
    x1 = np.arange(3)
    m_v = np.array([float(p2["model_share_pct"]), 100.0 * q_m / q_tot, float(p3["model_share_pct"])])
    r_v = np.array([float(p2["rag_share_pct"]), 100.0 * q_r / q_tot, float(p3["rag_share_pct"])])
    a_v = np.array([float(p2["act_share_pct"]), 100.0 * q_a / q_tot, float(p3["act_share_pct"])])

    w1 = 0.48
    ax1.bar(x1, m_v, width=w1, color=COLORS["red"], edgecolor="#7A2C2F", linewidth=0.65, hatch="///", label="模型推理", zorder=3)
    ax1.bar(x1, r_v, width=w1, bottom=m_v, color=COLORS["green"], edgecolor="#2E633C", linewidth=0.65, hatch="\\\\\\", label="重排 RAG", zorder=3)
    ax1.bar(x1, a_v, width=w1, bottom=m_v + r_v, color=COLORS["orange"], edgecolor="#8F4F24", linewidth=0.65, hatch="xxx", label="工具网关 ACT", zorder=3)

    ax1.text(0, m_v[0] / 2, f"{m_v[0]:.1f}%", ha="center", va="center", color="white", fontsize=8.0, fontweight="bold", zorder=4)
    ax1.text(1, m_v[1] / 2, f"{m_v[1]:.1f}%", ha="center", va="center", color="white", fontsize=8.0, fontweight="bold", zorder=4)
    ax1.text(2, m_v[2] / 2, f"{m_v[2]:.1f}%", ha="center", va="center", color="white", fontsize=8.0, fontweight="bold", zorder=4)
    ax1.text(2, m_v[2] + r_v[2] / 2, f"{r_v[2]:.1f}%", ha="center", va="center", color="white", fontsize=7.6, fontweight="bold", zorder=4)
    ax1.text(2, m_v[2] + r_v[2] + a_v[2] / 2, f"{a_v[2]:.1f}%", ha="center", va="center", color="white", fontsize=8.0, fontweight="bold", zorder=4)

    ax1.set_xticks(x1)
    ax1.set_xticklabels(labels1, fontsize=7.8)
    ax1.set_ylim(0, 115)
    ax1.set_yticks([0, 25, 50, 75, 100])
    ax1.set_ylabel("端到端耗时占比 (%)")
    ax1.set_xlabel("(a) 三部署双模型的阶段耗时占比", labelpad=6, fontsize=9.0)
    style_grid(ax1)
    ax1.legend(
        loc="upper center", bbox_to_anchor=(0.5, 1.20),
        ncol=3, handlelength=1.25, columnspacing=0.75, handletextpad=0.35, fontsize=7.8,
    )

    # --- (b) 并发压力下模型推理 vs 工具网关 P95 尾延迟对比（c = 1 / 8 / 16） ---
    concs = [1, 8, 16]
    x2 = np.arange(len(concs))
    w2 = 0.34
    mv_95 = [m_p95[c] for c in concs]
    av_95 = [a_p95[c] for c in concs]

    b_m = ax2.bar(
        x2 - w2 / 2, mv_95, width=w2,
        color=COLORS["blue"], edgecolor="#2B436B", linewidth=0.65, hatch="///",
        label="模型推理 (Gemma-4)", zorder=3,
    )
    b_a = ax2.bar(
        x2 + w2 / 2, av_95, width=w2,
        color=COLORS["orange"], edgecolor="#8F4F24", linewidth=0.65, hatch="xxx",
        label="工具网关 (ACT)", zorder=3,
    )
    for b, v in zip(b_m, mv_95):
        ax2.text(b.get_x() + b.get_width() / 2, v + 0.7, f"{v:.1f} s", ha="center", va="bottom", fontsize=7.8)
    for b, v in zip(b_a, av_95):
        ax2.text(b.get_x() + b.get_width() / 2, v + 0.7, f"{v:.1f} s", ha="center", va="bottom", fontsize=7.8)

    ax2.set_xticks(x2)
    ax2.set_xticklabels(["c = 1", "c = 8", "c = 16"])
    ax2.set_ylim(0, 36)
    ax2.set_yticks([0, 10, 20, 30])
    ax2.set_ylabel("P95 尾延迟 (s)")
    ax2.set_xlabel("(b) 不同并发下的 P95 尾延迟对比", labelpad=6, fontsize=9.0)
    style_grid(ax2)
    ax2.legend(
        loc="upper center", bbox_to_anchor=(0.5, 1.20),
        ncol=2, handlelength=1.35, columnspacing=0.9, handletextpad=0.35, fontsize=7.8,
    )

    save_thesis_fig(fig, FIG, "fig1_1_hard_measured")
    plt.close(fig)


def plot_fig1_3_dual_model_gain(
    gemma_suite: dict,
    qwen_suite: dict,
    model_conc_rows: list[dict],
    act_prod_rows: list[dict],
) -> None:
    """图 1-3（1×2，100% 真机硬实测）：(a) 双模型 branch_120 缓存净省时；(b) 三类后端并发 P50 延迟放大倍数。"""
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(7.6, 2.85), dpi=300)
    fig.subplots_adjust(wspace=0.28)

    # --- (a) 双模型缓存命中相对全量执行耗时（branch_120, n=120） ---
    g_full = float(gemma_suite["branch_120"]["full_p50_ms"]) / 1000.0
    g_cache = float(gemma_suite["branch_120"]["cache_p50_ms"]) / 1000.0
    q_full = float(qwen_suite["branch_120"]["full_p50_ms"]) / 1000.0
    q_cache = float(qwen_suite["branch_120"]["cache_p50_ms"]) / 1000.0

    x1 = np.arange(2)
    w1 = 0.34
    full_rel = [100.0, 100.0]
    cache_rel = [100.0 * g_cache / g_full, 100.0 * q_cache / q_full]

    b1 = ax1.bar(
        x1 - w1 / 2, full_rel, width=w1,
        color=COLORS["gray"], edgecolor="#4A5568", linewidth=0.65, hatch="...",
        label="全量执行 (基准 100%)", zorder=3,
    )
    b2 = ax1.bar(
        x1 + w1 / 2, cache_rel, width=w1,
        color=COLORS["blue"], edgecolor="#2B436B", linewidth=0.65, hatch="///",
        label="命中缓存路径", zorder=3,
    )
    ax1.text(0 - w1 / 2, 102.0, f"{g_full:.1f} s", ha="center", va="bottom", fontsize=7.8)
    ax1.text(1 - w1 / 2, 102.0, f"{q_full:.1f} s", ha="center", va="bottom", fontsize=7.8)
    ax1.text(0 + w1 / 2, cache_rel[0] + 2.0, f"{g_cache:.1f} s\n(-67.6%)", ha="center", va="bottom", fontsize=7.6, color=COLORS["blue"], fontweight="bold")
    ax1.text(1 + w1 / 2, cache_rel[1] + 2.0, f"{q_cache:.1f} s\n(-79.6%)", ha="center", va="bottom", fontsize=7.6, color=COLORS["blue"], fontweight="bold")

    ax1.set_xticks(x1)
    ax1.set_xticklabels(["Gemma-4\n(MoE 26B-A4B)", "Qwen3-27B\n(Dense 27B)"])
    ax1.set_ylim(0, 118)
    ax1.set_yticks([0, 25, 50, 75, 100])
    ax1.set_ylabel("相对全量 P50 耗时 (%)")
    ax1.set_xlabel("(a) 双模型缓存命中净省时 (n=120)", labelpad=6, fontsize=9.0)
    style_grid(ax1)
    ax1.legend(
        loc="upper center", bbox_to_anchor=(0.5, 1.20),
        ncol=2, handlelength=1.35, columnspacing=0.8, handletextpad=0.35, fontsize=7.8,
    )

    # --- (b) 三类后端并发 P50 延迟放大倍数（相对 c=1） ---
    concs = [1, 8, 16]
    x2 = np.arange(len(concs))
    q_c = {int(r["concurrency"]): float(r["p50_ms"]) for r in model_conc_rows if r["model_slot"] == "qwen3.8-27b-gpu02"}
    g_c = {int(r["concurrency"]): float(r["p50_ms"]) for r in model_conc_rows if r["model_slot"] == "gemma-4-26b-a4b"}
    a_c = {int(r["concurrency"]): float(r["p50_ms"]) for r in act_prod_rows if r["difficulty"] == "all" and r["stage"] == "e2e_client"}

    q_ratio = [q_c[c] / q_c[1] for c in concs]
    g_ratio = [g_c[c] / g_c[1] for c in concs]
    a_ratio = [a_c[c] / a_c[1] for c in concs]

    ax2.plot(x2, q_ratio, color=COLORS["blue"], marker="o", linestyle="-", linewidth=1.4, markersize=5.2, markeredgecolor="#222222", markeredgewidth=0.55, label="Qwen3-27B (vLLM)", zorder=3)
    ax2.plot(x2, g_ratio, color=COLORS["green"], marker="s", linestyle="--", linewidth=1.4, markersize=5.0, markeredgecolor="#222222", markeredgewidth=0.55, label="Gemma-4 (vLLM)", zorder=3)
    ax2.plot(x2, a_ratio, color=COLORS["red"], marker="^", linestyle="-.", linewidth=1.5, markersize=5.5, markeredgecolor="#222222", markeredgewidth=0.55, label="工具网关 ACT", zorder=4)

    ax2.text(2.0, q_ratio[2] - 0.55, f"{q_ratio[2]:.2f}×", ha="center", va="top", fontsize=7.6, color=COLORS["blue"])
    ax2.text(2.0, g_ratio[2] + 0.30, f"{g_ratio[2]:.2f}×", ha="center", va="bottom", fontsize=7.6, color="#265934")
    ax2.text(2.0, a_ratio[2] + 0.30, f"{a_ratio[2]:.2f}×", ha="center", va="bottom", fontsize=7.8, color=COLORS["red"], fontweight="bold")

    ax2.set_xticks(x2)
    ax2.set_xticklabels(["c = 1", "c = 8", "c = 16"])
    ax2.set_xlim(-0.25, 2.28)
    ax2.set_ylim(0, 9.8)
    ax2.set_yticks([0, 2, 4, 6, 8])
    ax2.set_ylabel("P50 延迟放大倍数 (相对 c=1)")
    ax2.set_xlabel("(b) 并发压力下的延迟扩展对比", labelpad=6, fontsize=9.0)
    style_grid(ax2)
    ax2.legend(
        loc="upper center", bbox_to_anchor=(0.5, 1.24),
        ncol=2, handlelength=1.5, columnspacing=0.8, handletextpad=0.35, fontsize=7.6,
    )

    save_thesis_fig(fig, FIG, "fig1_3_dual_model_gain")
    plt.close(fig)


def plot_ch4_static_baselines(m2_rows: list[dict]) -> None:
    """第四章先导基线图（C=50 LRU，5 种子）：(a) 有效复用率；(b) 不安全命中率。"""
    c50 = {r["policy"]: r for r in m2_rows if r["capacity"] == "50" and r["view"] == "truth"}
    order = ["ttl_short", "ttl_mid", "ttl_long", "semantic_0.88", "version_aware_lru"]
    labels = ["短TTL", "中TTL", "长TTL", "纯语义", "版本感知"]
    x = np.arange(len(order))

    valid_m = np.array([float(c50[p]["valid_reuse_all_pct_mean"]) for p in order])
    valid_s = np.array([float(c50[p]["valid_reuse_all_pct_std"]) for p in order])
    ver_m = np.array([float(c50[p]["version_stale_among_hits_pct_mean"]) for p in order])
    oth_m = np.array([float(c50[p]["other_unsafe_among_hits_pct_mean"]) for p in order])
    uns_s = np.array([float(c50[p]["unsafe_among_hits_pct_std"]) for p in order])

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(7.6, 2.75), dpi=300)
    fig.subplots_adjust(wspace=0.28)
    err_kw = dict(elinewidth=0.8, capsize=2.2, capthick=0.75, ecolor="#222222")

    bar_colors = [COLORS["blue"], COLORS["blue"], COLORS["blue"], COLORS["purple"], COLORS["red"]]
    bar_hatches = ["///", "///", "///", "xxx", "\\\\\\"]
    bars1 = ax1.bar(
        x, valid_m, width=0.52, yerr=valid_s, error_kw=err_kw,
        color=bar_colors, edgecolor="#222222", linewidth=0.65, zorder=3,
    )
    for b, h in zip(bars1, bar_hatches):
        b.set_hatch(h)
    for xi, v, s in zip(x, valid_m, valid_s):
        ax1.text(xi, v + s + 1.8, f"{v:.1f}%", ha="center", va="bottom", fontsize=7.8)

    ax1.axhline(80.35, color=COLORS["teal"], linestyle="--", linewidth=1.1, label="Oracle 安全上界 (80.4%)", zorder=2)
    ax1.set_xticks(x)
    ax1.set_xticklabels(labels)
    ax1.set_ylim(0, 92)
    ax1.set_yticks([0, 20, 40, 60, 80])
    ax1.set_ylabel("有效复用率 (%)")
    ax1.set_xlabel("(a) 对有效复用率的影响", labelpad=6, fontsize=9.0)
    style_grid(ax1)
    ax1.legend(loc="upper center", bbox_to_anchor=(0.5, 1.20), fontsize=8.0, handlelength=1.6)

    ax2.bar(
        x, ver_m, width=0.52,
        color=COLORS["red"], edgecolor="#6E2020", linewidth=0.65, hatch="///",
        label="版本过期误用", zorder=3,
    )
    ax2.bar(
        x, oth_m, width=0.52, bottom=ver_m, yerr=uns_s, error_kw=err_kw,
        color=COLORS["orange"], edgecolor="#8A4B1A", linewidth=0.65, hatch="xxx",
        label="语义/权限错配", zorder=3,
    )
    tot_u = ver_m + oth_m
    for xi, v, s in zip(x, tot_u, uns_s):
        ax2.text(xi, v + s + 1.5, f"{v:.1f}%", ha="center", va="bottom", fontsize=7.8)

    ax2.set_xticks(x)
    ax2.set_xticklabels(labels)
    ax2.set_ylim(0, 62)
    ax2.set_yticks([0, 15, 30, 45, 60])
    ax2.set_ylabel("不安全命中率 (%)")
    ax2.set_xlabel("(b) 对不安全命中率的影响", labelpad=6, fontsize=9.0)
    style_grid(ax2)
    ax2.legend(loc="upper center", bbox_to_anchor=(0.5, 1.20), ncol=2, fontsize=8.0, handlelength=1.4, columnspacing=0.9, handletextpad=0.35)

    save_thesis_fig(fig, FIG_CH4, "fig4_1_static_baselines")
    plt.close(fig)


def plot_ch4_update_impact(m3_rows: list[dict]) -> None:
    """第四章基准特征图：40 次更新事件中文档级波及与主张级真实影响分布。"""
    rows = [r for r in m3_rows if r["change_type"] != "TOTAL"]
    x = np.arange(len(rows))
    w = 0.34
    labels = ["Schema 变更", "指标口径", "血缘切换", "数据行变更", "代码表(负对照)"]

    doc_v = np.array([int(r["doc_affected_pairs"]) for r in rows])
    loc_v = np.array([int(r["local_repair_pairs"]) for r in rows])
    maj_v = np.array([int(r["major_change_pairs"]) for r in rows])

    fig, ax = plt.subplots(figsize=(6.2, 2.85), dpi=300)
    ax.bar(
        x - w / 2, doc_v, width=w,
        color=COLORS["gray"], edgecolor="#4A5568", linewidth=0.65, hatch="...",
        label="文档级粗粒度波及", zorder=3,
    )
    ax.bar(
        x + w / 2, loc_v, width=w,
        color=COLORS["green"], edgecolor="#265934", linewidth=0.65, hatch="///",
        label="主张级低影响候选 (ρ < 0.5)", zorder=3,
    )
    ax.bar(
        x + w / 2, maj_v, width=w, bottom=loc_v,
        color=COLORS["red"], edgecolor="#7A2C2F", linewidth=0.65, hatch="xxx",
        label="主张级大改 (ρ ≥ 0.5)", zorder=3,
    )

    for i in range(len(rows)):
        ax.text(x[i] - w / 2, doc_v[i] + 22, f"{doc_v[i]}", ha="center", va="bottom", fontsize=8.0)
        clm = loc_v[i] + maj_v[i]
        ax.text(x[i] + w / 2, clm + 22, f"{clm}", ha="center", va="bottom", fontsize=8.0)

    ax.set_xticks(x)
    ax.set_xticklabels(labels)
    ax.set_ylim(0, 1300)
    ax.set_yticks([0, 300, 600, 900, 1200])
    ax.set_ylabel("受影响请求-更新对数（对）")
    style_grid(ax)
    ax.legend(
        loc="upper center", bbox_to_anchor=(0.5, 1.18),
        ncol=3, handlelength=1.4, columnspacing=1.0, handletextpad=0.4, fontsize=8.2,
    )

    save_thesis_fig(fig, FIG_CH4, "fig4_2_update_impact")
    plt.close(fig)


def main() -> int:
    apply_nju_thesis_style()
    m0_rows = read_csv(RES / "m0_real_benchmark_reuse.csv")
    prof_rows = read_csv(RES / "m1_stage_costs_profiles.csv")
    gemma_suite = json.loads((DATA / "gemma4_suite_summary.json").read_text(encoding="utf-8"))
    qwen_suite = json.loads((DATA / "qwen3_gpu02_suite_summary.json").read_text(encoding="utf-8"))
    model_conc_rows = read_csv(DATA / "model_concurrency_costs.csv")
    act_prod_rows = read_csv(DATA / "act_prod_costs.csv")
    m2_rows = read_csv(RES / "m2_summary_5seeds.csv")
    m3_rows = read_csv(RES / "m3_update_impact_by_type.csv")

    plot_fig1_1_real_reusability(m0_rows)
    plot_fig1_2_hard_measured(prof_rows, qwen_suite, model_conc_rows, act_prod_rows)
    plot_fig1_3_dual_model_gain(gemma_suite, qwen_suite, model_conc_rows, act_prod_rows)
    plot_ch4_static_baselines(m2_rows)
    plot_ch4_update_impact(m3_rows)

    print("已基于 v0.8.0 双模型实测数据生成第一章 3 张硬实测动机图与第四章基准特征图")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
