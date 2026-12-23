"""Senior-thesis-aligned multi-baseline charts for Chapter 1.

Design principles (consistent with lab senior theses & visualization integrity):
  - Full L-shaped axes (0.8 pt), outward ticks (3.5 pt), zero hatching, >=7.0 pt text.
  - Proposed method emphasized in crimson red (OUR_RED) and placed rightmost in bars/dots.
  - Row-major top shared legends matching visual order.
  fig1-1: Single-panel vertical grouped bars (6 bars, /100 req) [unchanged]
  fig1-4: 2x2 four-panel bar chart (all 24 bars horizontally labeled to 2 decimals)
  fig1-5: 2x2 multi-baseline point/marker chart (absolute ms & misuse, independent y-axes)
  fig1-6: Dual-panel 3-tier proportional capacity line chart (10%, 25%, 50%, absolute ms)
  fig1-7: 4-method dual-panel backend call bars (SQL, RAG, Total + totals & drop %)
  fig1-8: Dual-panel delivery analysis: (a) backend time (s), (b) stacked total time (s)
"""
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

from matplotlib.lines import Line2D
import matplotlib.pyplot as plt
import numpy as np
import plot_data as data
from plot_style import (AMBER, BLUE, GRAY, GRID, INK, LAB_BLUE, LAB_GRAY, LAB_GREEN,
                        LAB_OCHRE, LAB_PURPLE, OTHER_SAND, OUR_RED, TEAL,
                        WAIT_GRAY, export, make_fig, panel_tag, patch_key)

scripts = Path.home() / '.gemini/config/skills/nature-figure/scripts'
if not (scripts / 'audit_panel_alignment.py').is_file():
    scripts = Path.home() / '.codex/skills/nature-figure/scripts'
sys.path.insert(0, str(scripts))
from audit_panel_alignment import require_matplotlib_panel_alignment


def risk():
    """Fig 1-1: Strengthening validation cuts misuse steeply but reduces valid reuse."""
    labels = ['仅按相似度', '再核对业务对象', '再核对可见版本']
    safe = [100 * int(r['safe']) / int(r['total']) for r in data.m]
    bad = [100 * int(r['unsafe']) / int(r['total']) for r in data.m]
    x = np.arange(len(labels))
    w = 0.33

    fig, (ax,) = make_fig(width=6.0, height=3.05, ncols=1)
    b1 = ax.bar(x - w / 2, safe, w, color=BLUE, label='有效复用')
    b2 = ax.bar(x + w / 2, bad, w, color=AMBER, label='误用')
    for bars in (b1, b2):
        for bar in bars:
            h = bar.get_height()
            ax.text(bar.get_x() + bar.get_width() / 2, h + 1.15, f'{h:.2f}',
                    ha='center', va='bottom', fontsize=7.8, color=INK)
    ax.set_xticks(x, labels)
    ax.set_ylim(0, 64)
    ax.set_yticks(range(0, 61, 10))
    ax.set_xlabel('逐项增加的复用条件')
    ax.set_ylabel('每百次请求的回答复用次数')
    ax.legend(frameon=False, loc='upper right', ncol=2, fontsize=8.0, handlelength=1.4)
    fig.subplots_adjust(left=0.125, right=0.965, top=0.92, bottom=0.185)
    return fig, data.m


def tradeoff():
    """Fig 1-4: 2x2 four-panel bar chart; all 24 bars horizontally labeled to 2 decimals."""
    methods = data.exp1_methods
    colors = [LAB_GRAY, LAB_OCHRE, LAB_BLUE, LAB_GREEN, LAB_PURPLE, OUR_RED]
    x = np.arange(len(methods))
    w = 0.62

    fig, axes = plt.subplots(2, 2, figsize=(6.9, 4.95), dpi=300, sharey='row')
    specs = [
        (axes[0, 0], 'original', 'safe100', '标准表达', 'a', (0, 77), range(0, 61, 20), '每百次请求的安全复用次数', True, False),
        (axes[0, 1], 'independent', 'safe100', '多样表达', 'b', (0, 77), range(0, 61, 20), '', False, False),
        (axes[1, 0], 'original', 'risk100', '标准表达', 'c', (0, 7.6), range(0, 7, 2), '每百次请求的误用次数', True, True),
        (axes[1, 1], 'independent', 'risk100', '多样表达', 'd', (0, 7.6), range(0, 7, 2), '', False, True),
    ]
    for ax, sample, field, title, letter, ylim, yticks, ylabel, show_y, show_x in specs:
        ys = [data.exp1_multi[sample][mk][field] for mk, _ in methods]
        ax.bar(x, ys, width=w, color=colors, zorder=3)
        pad = (ylim[1] - ylim[0]) * 0.022
        for i, v in enumerate(ys):
            ax.text(x[i], v + pad, f'{v:.2f}', ha='center', va='bottom',
                    fontsize=7.1, color=OUR_RED if i == 5 else INK,
                    weight='bold' if i == 5 else 'normal')
        ax.set_xticks([])
        ax.set_xlim(-0.58, 5.58)
        ax.set_ylim(*ylim)
        ax.set_yticks(yticks)
        if show_y:
            ax.set_ylabel(ylabel)
        if show_x:
            ax.set_xlabel('回答复用判定方法（顺序同图例）', labelpad=6)
        panel_tag(ax, letter, title, x=-0.16 if show_y else -0.07, y=1.06)

    order = [0, 3, 1, 4, 2, 5]
    handles = [patch_key(colors[i], methods[i][1]) for i in order]
    fig.legend(handles=handles, loc='upper center', bbox_to_anchor=(0.51, 0.985),
               ncol=3, frameon=False, fontsize=7.4, handlelength=1.35, columnspacing=1.0)
    fig.subplots_adjust(left=0.095, right=0.975, top=0.81, bottom=0.085, hspace=0.33, wspace=0.12)
    return fig, data.exp1_multi


def retention_summary():
    """Fig 1-5: 2x2 multi-baseline point/marker chart (absolute ms & misuse, independent y-axes)."""
    methods = data.exp2_main_methods
    colors = [LAB_GRAY, LAB_BLUE, LAB_GREEN, LAB_PURPLE, LAB_OCHRE, OUR_RED]
    markers = ['s', '^', 'v', 'D', 'P', 'o']
    sizes = [5.4, 5.8, 5.8, 5.0, 6.2, 6.8]
    offsets = np.linspace(-0.29, 0.29, len(methods))
    x_base = np.array([0.0, 1.0])

    fig, axes = plt.subplots(2, 2, figsize=(6.95, 5.20), dpi=300)
    specs = [
        (axes[0, 0], 'original', 'mean_ms', '标准表达 · 平均前台时延', 'a', (1800, 2560), [2000, 2200, 2400], '平均前台时延（ms）', '{:.0f}', True),
        (axes[0, 1], 'independent', 'mean_ms', '多样表达 · 平均前台时延', 'b', (3460, 4060), [3600, 3800, 4000], '平均前台时延（ms）', '{:.0f}', False),
        (axes[1, 0], 'original', 'unsafe_reuses', '标准表达 · 误用次数', 'c', (822, 932), [840, 880, 920], '误用次数（次）', '{:.0f}', True),
        (axes[1, 1], 'independent', 'unsafe_reuses', '多样表达 · 误用次数', 'd', (548, 822), [600, 700, 800], '误用次数（次）', '{:.0f}', False),
    ]
    for ax, sample, field, title, letter, ylim, yticks, ylabel, fmt_s, is_left in specs:
        ax.grid(axis='y', color=GRID, lw=0.65, zorder=0)
        ax.axvline(0.5, color=GRID, lw=0.95, ls=':', zorder=1)
        span = ylim[1] - ylim[0]
        for i, (mk, _) in enumerate(methods):
            ys = [data.exp2_main[f'{sample}_{c}'][mk][field] for c in ('normal', 'heavy')]
            xs = x_base + offsets[i]
            ax.plot(xs, ys, linestyle='none', marker=markers[i], markersize=sizes[i],
                    markerfacecolor=colors[i], markeredgecolor='white', markeredgewidth=0.55,
                    zorder=5 if i == 5 else 4)
            # Label ONLY 统一池 LRU (idx=0) and 分摊与选择性淘汰 GDSF（本文）(idx=5), placed off gridlines & markers
            if i in (0, 5):
                for j, (xp, yp) in enumerate(zip(xs, ys)):
                    if field == 'mean_ms':
                        if sample == 'original' and i == 0:
                            va, dy, dx, ha = 'top', -span * 0.048, 0.0, 'center'
                        elif sample == 'original' and i == 5:
                            # Standard red (1932 / 1984) cleanly below 2000 gridline
                            va, dy, dx, ha = 'top', -span * 0.052, 0.0, 'center'
                            if yp > 1960:
                                va, dy, dx, ha = 'top', -span * 0.092, 0.0, 'center'
                        elif sample == 'independent' and i == 0:
                            va, dy, dx, ha = 'bottom', span * 0.042, 0.0, 'center'
                        else:
                            # Diversified red (3590/3662) cleanly clear of 3600 gridline
                            if yp < 3610:
                                va, dy, dx, ha = 'top', -span * 0.050, 0.0, 'center'
                            else:
                                ax.text(xp + 0.045, yp + span * 0.005, fmt_s.format(yp), ha='left', va='center',
                                        fontsize=7.0, color=OUR_RED, weight='bold', zorder=6)
                                continue
                    else:
                        if sample == 'original' and i == 0:
                            va, dy, dx, ha = 'bottom', span * 0.048, 0.0, 'center'
                        elif sample == 'original' and i == 5:
                            ax.text(xp + 0.048, yp + span * 0.035, fmt_s.format(yp), ha='left', va='center',
                                    fontsize=7.0, color=OUR_RED, weight='bold', zorder=6)
                            continue
                        elif sample == 'independent' and i == 0:
                            va, dy, dx, ha = 'top', -span * 0.048, 0.0, 'center'
                        else:
                            ax.text(xp + 0.045, yp, fmt_s.format(yp), ha='left', va='center',
                                    fontsize=7.0, color=OUR_RED, weight='bold', zorder=6)
                            continue
                    ax.text(xp + dx, yp + dy, fmt_s.format(yp), ha=ha, va=va,
                            fontsize=7.0, color=OUR_RED if i == 5 else SUB_GRAY(),
                            weight='bold' if i == 5 else 'normal', zorder=6)
        ax.set_xticks(x_base, ['常规档', '高成本档'])
        ax.set_xlim(-0.46, 1.66)
        ax.set_ylim(*ylim)
        ax.set_yticks(yticks)
        ax.set_ylabel(ylabel)
        panel_tag(ax, letter, title, x=-0.20, y=1.06)

    handles = [
        Line2D([0], [0], linestyle='none', marker=markers[i], markersize=sizes[i],
               markerfacecolor=colors[i], markeredgecolor='white', markeredgewidth=0.5,
               label=methods[i][1])
        for i in [0, 3, 1, 4, 2, 5]
    ]
    fig.legend(handles=handles, loc='upper center', bbox_to_anchor=(0.51, 0.985),
               ncol=3, frameon=False, fontsize=7.4, handletextpad=0.4, columnspacing=1.0)
    fig.subplots_adjust(left=0.115, right=0.975, top=0.815, bottom=0.09, hspace=0.36, wspace=0.30)
    return fig, data.exp2_main


def SUB_GRAY():
    return '#5B6774'


def capacity_sensitivity():
    """Fig 1-6: Dual-panel 3-tier proportional capacity line chart (10%, 25%, 50%, absolute ms)."""
    methods = data.exp2_budget_line_methods
    colors = [LAB_GRAY, LAB_BLUE, LAB_GREEN, LAB_PURPLE, OUR_RED]
    markers = ['s', '^', 'v', 'D', 'o']
    lstyles = ['--', '-.', ':', (0, (4, 2)), '-']
    lwidths = [1.35, 1.35, 1.50, 1.35, 2.1]
    msizes = [5.0, 5.4, 5.4, 4.7, 5.8]
    ratios = data.exp2_budget_ratios

    fig, (a, b) = make_fig(width=6.9, height=3.65, ncols=2, sharey=False)
    configs = [
        (a, 'original', '标准表达（常规档）', 'a', (680, 6650), [2000, 4000, 6000]),
        (b, 'independent', '多样表达（常规档）', 'b', (2000, 7750), [2500, 4500, 6500]),
    ]
    for ax, sample, title, letter, ylim, yticks in configs:
        ax.grid(axis='y', color=GRID, lw=0.65, zorder=0)
        span = ylim[1] - ylim[0]
        for i, (mk, _) in enumerate(methods):
            ys = data.exp2_budgets_ratio[sample]['methods'][mk]
            if i == 4:
                # Hollow red ring lets overlapping markers at 10% (diversified) and 50% remain visible
                ax.plot(ratios, ys, color=colors[i], marker=markers[i], linestyle=lstyles[i],
                        linewidth=lwidths[i], markersize=6.2,
                        markerfacecolor='white', markeredgecolor=OUR_RED, markeredgewidth=1.55,
                        zorder=5)
            else:
                ax.plot(ratios, ys, color=colors[i], marker=markers[i], linestyle=lstyles[i],
                        linewidth=lwidths[i], markersize=msizes[i],
                        markeredgecolor='white', markeredgewidth=0.5,
                        zorder=4 if i == 0 else 3)
        # Clean value labels on the proposed red curve, plus 统一池 LRU at 50% to make wide-budget reversal unmistakable
        our_ys = data.exp2_budgets_ratio[sample]['methods'][data.new]
        lru_50 = data.exp2_budgets_ratio[sample]['methods'][data.lru][-1]
        if sample == 'original':
            label_offsets = [(-1.8, -span * 0.068, 'left'), (0.0, -span * 0.072, 'center'), (-0.4, -span * 0.078, 'right')]
            ax.text(50.0, lru_50 + span * 0.070, f'LRU {lru_50:.0f}', ha='right', va='bottom',
                    fontsize=7.0, color=SUB_GRAY(), zorder=6)
        else:
            label_offsets = [(-2.0, -span * 0.075, 'left'), (0.0, -span * 0.068, 'center'), (-0.4, -span * 0.088, 'right')]
            ax.text(50.0, lru_50 + span * 0.080, f'LRU {lru_50:.0f}', ha='right', va='bottom',
                    fontsize=7.0, color=SUB_GRAY(), zorder=6)
        for r_val, y_val, (dx, dy, ha) in zip(ratios, our_ys, label_offsets):
            ax.text(r_val + dx, y_val + dy, f'{y_val:.0f}', ha=ha, va='top',
                    fontsize=7.1, color=OUR_RED, weight='bold', zorder=6)
        ax.set_xticks(ratios, [f'{r}%' for r in ratios])
        ax.set_xlim(5, 55)
        ax.set_ylim(*ylim)
        ax.set_yticks(yticks)
        ax.set_xlabel('缓存容量占峰值的比例')
        ax.set_ylabel('平均前台时延（ms）')
        panel_tag(ax, letter, title, x=-0.19, y=1.06)

    order = [0, 3, 1, 4, 2]
    handles = [
        Line2D([0], [0], color=colors[i], marker=markers[i], linestyle=lstyles[i],
               linewidth=lwidths[i], markersize=6.0 if i == 4 else msizes[i],
               markerfacecolor='white' if i == 4 else colors[i],
               markeredgecolor=OUR_RED if i == 4 else 'white',
               markeredgewidth=1.4 if i == 4 else 0.4,
               label=methods[i][1])
        for i in order
    ]
    fig.legend(handles=handles, loc='upper center', bbox_to_anchor=(0.51, 0.985),
               ncol=3, frameon=False, fontsize=7.3, handlelength=2.2, columnspacing=1.05)
    fig.subplots_adjust(left=0.105, right=0.975, top=0.735, bottom=0.165, wspace=0.28)
    return fig, data.exp2_budgets_ratio


def calls():
    """Fig 1-7: 4-method Exp 3 cumulative backend calls with total labels & drop %."""
    labels = data.exp3_arm_labels
    colors = [LAB_GRAY, LAB_BLUE, LAB_GREEN, OUR_RED]
    cats = [('sql', '只读查询'), ('rag', '文档检索'), ('calls', '合计')]
    n_m = len(labels)
    w = 0.195
    offsets = (np.arange(n_m) - (n_m - 1) / 2.0) * w
    x = np.arange(len(cats))

    fig, (a, b) = make_fig(width=6.9, height=3.40, ncols=2, sharey=True)
    for ax, key, title, letter in [
        (a, 'controlled', '受控执行（18 个事件）', 'a'),
        (b, 'autonomous_common13', '自主执行（各方法均合格的 13 个事件）', 'b'),
    ]:
        rows = data.exp3_calls[key]
        drop_pct = 100.0 * (rows[2]['calls'] - rows[3]['calls']) / rows[2]['calls']
        drop_lbl = f'−{drop_pct:.1f}%'
        for i in range(n_m):
            ys = [rows[i][ck] for ck, _ in cats]
            ax.bar(x + offsets[i], ys, width=w * 0.88, color=colors[i], label=labels[i])
        tot_vals = [rows[i]['calls'] for i in range(n_m)]
        for i, tv in enumerate(tot_vals):
            ax.text(x[2] + offsets[i], tv + 12, f'{tv}', ha='center', va='bottom',
                    fontsize=7.0, color=OUR_RED if i == 3 else INK,
                    weight='bold' if i == 3 else 'normal')
        x1, x2 = x[2] + offsets[2], x[2] + offsets[3]
        yb = tot_vals[2] + 92
        ax.plot([x1, x1, x2, x2], [tot_vals[2] + 64, yb, yb, tot_vals[3] + 64],
                color=OUR_RED, lw=0.85, solid_capstyle='round')
        ax.text((x1 + x2) / 2 + 0.02, yb + 12, drop_lbl, ha='center', va='bottom',
                fontsize=7.2, color=OUR_RED, weight='bold')
        ax.set_xticks(x, [cl for _, cl in cats])
        ax.set_xlim(-0.55, 2.60)
        ax.set_ylim(0, 665)
        ax.set_yticks(range(0, 601, 150))
        ax.set_xlabel('调用类别')
        if letter == 'a':
            ax.set_ylabel('累计后端调用次数（次）')
        panel_tag(ax, letter, title, x=-0.16 if letter == 'a' else -0.09, y=1.06)

    order = [0, 2, 1, 3]
    handles = [patch_key(colors[i], labels[i]) for i in order]
    fig.legend(handles=handles, loc='upper center', bbox_to_anchor=(0.51, 0.985),
               ncol=2, frameon=False, fontsize=7.6, handlelength=1.35, columnspacing=1.8)
    fig.subplots_adjust(left=0.095, right=0.975, top=0.74, bottom=0.17, wspace=0.12)
    return fig, data.exp3_calls


def delivery():
    """Fig 1-8: Dual-panel (a) backend access time & (b) total delivery time breakdown."""
    rows = data.exp3_delivery
    short_ticks = ['完整\n重执行', '按原依赖图\n重新读取', '按分支选择\n读取步骤', '按需局部\n重执行']
    method_colors = [LAB_GRAY, LAB_BLUE, LAB_GREEN, OUR_RED]
    backend = np.array([r['backend_ms'] / 1000.0 for r in rows])
    model = np.array([r['model_ms'] / 1000.0 for r in rows])
    other = np.array([r['other_ms'] / 1000.0 for r in rows])
    totals = backend + model + other
    x = np.arange(len(rows))
    w = 0.62

    fig, (a, b) = make_fig(width=6.9, height=3.45, ncols=2, sharey=False)

    # Panel (a): Backend access time (0-based, highlights −21.02% reduction)
    a.bar(x, backend, w, color=method_colors, zorder=3)
    for i, bv in enumerate(backend):
        a.text(x[i], bv + 3.2, f'{bv:.2f}', ha='center', va='bottom',
               fontsize=7.3, color=OUR_RED if i == 3 else INK,
               weight='bold' if i == 3 else 'normal')
    backend_drop_pct = 100.0 * (backend[2] - backend[3]) / backend[2]
    total_drop_pct = 100.0 * (totals[2] - totals[3]) / totals[2]
    our_model_share_pct = 100.0 * model[3] / totals[3]
    bx_top = backend[2] + 22
    a.plot([x[2], x[2], x[3], x[3]], [backend[2] + 15, bx_top, bx_top, backend[3] + 15],
           color=OUR_RED, lw=0.85, solid_capstyle='round')
    a.text((x[2] + x[3]) / 2, bx_top + 3.5, f'−{backend_drop_pct:.2f}%', ha='center', va='bottom',
           fontsize=7.3, color=OUR_RED, weight='bold')
    a.set_xticks(x, short_ticks)
    a.set_ylim(0, 192)
    a.set_yticks(range(0, 161, 40))
    a.set_xlim(-0.55, len(rows) - 0.45)
    a.set_xlabel('重执行方法')
    a.set_ylabel('累计后端访问时间（s）')
    panel_tag(a, 'a', '累计后端访问时间', x=-0.18, y=1.06)

    # Panel (b): Stacked total delivery time (honestly shows model wait share)
    b.bar(x, backend, w, color=BLUE, label='后端访问（SQL + 检索）', zorder=3)
    b.bar(x, model, w, bottom=backend, color=WAIT_GRAY, label='模型等待', zorder=3)
    b.bar(x, other, w, bottom=backend + model, color=OTHER_SAND, label='其他开销', zorder=3)
    for i in range(len(rows)):
        b.text(x[i], backend[i] / 2, f'{backend[i]:.1f}', ha='center', va='center',
               color='white', fontsize=7.0, weight='bold')
        if i == 3:
            b.text(x[i], backend[i] + model[i] / 2, f'{model[i]:.1f}\n({our_model_share_pct:.1f}%)',
                   ha='center', va='center', color=INK, fontsize=7.0, weight='bold')
        else:
            b.text(x[i], backend[i] + model[i] / 2, f'{model[i]:.1f}',
                   ha='center', va='center', color=INK, fontsize=7.0)
        b.text(x[i], totals[i] + 18, f'{totals[i]:.2f}', ha='center', va='bottom',
               color=OUR_RED if i == 3 else INK, fontsize=7.0,
               weight='bold' if i == 3 else 'normal')
    tx_top = totals[2] + 114
    b.plot([x[2], x[2], x[3], x[3]], [totals[2] + 84, tx_top, tx_top, totals[3] + 84],
           color=OUR_RED, lw=0.85, solid_capstyle='round')
    b.text((x[2] + x[3]) / 2, tx_top + 14, f'−{total_drop_pct:.2f}%', ha='center', va='bottom',
           fontsize=7.2, color=OUR_RED, weight='bold')
    b.set_xticks(x, short_ticks)
    b.set_ylim(0, 985)
    b.set_yticks(range(0, 801, 200))
    b.set_xlim(-0.55, len(rows) - 0.45)
    b.set_xlabel('重执行方法')
    b.set_ylabel('累计交付时间（s）')
    panel_tag(b, 'b', '累计交付时间构成', x=-0.18, y=1.06)

    a_handles = [patch_key(method_colors[i], data.exp3_arm_labels[i]) for i in range(4)]
    fig.legend(handles=[a_handles[i] for i in [0, 2, 1, 3]], loc='upper center',
               bbox_to_anchor=(0.285, 0.985), ncol=2, frameon=False,
               fontsize=7.1, handlelength=1.25, columnspacing=0.95)
    b_handles = [
        patch_key(BLUE, '后端访问（SQL + 检索）'),
        patch_key(WAIT_GRAY, '模型等待'),
        patch_key(OTHER_SAND, '其他开销'),
    ]
    fig.legend(handles=b_handles, loc='upper center',
               bbox_to_anchor=(0.76, 0.985), ncol=2, frameon=False,
               fontsize=7.1, handlelength=1.25, columnspacing=0.95)
    fig.subplots_adjust(left=0.095, right=0.975, top=0.735, bottom=0.195, wspace=0.30)
    return fig, rows


def render_charts(out):
    result = {}
    with TemporaryDirectory(prefix='ch1-alignment-') as tmp:
        qa = Path(os.environ.get('CH1_QA', tmp)).resolve()
        if qa.is_relative_to(out.resolve()):
            raise ValueError('CH1_QA must be outside the figure directory')
        qa.mkdir(parents=True, exist_ok=True)
        specs = [
            (1, 'fig1-1-risk', risk),
            (4, 'fig1-4', tradeoff),
            (5, 'fig1-5', retention_summary),
            (6, 'fig1-6', capacity_sensitivity),
            (7, 'fig1-7', calls),
            (8, 'fig1-8', delivery),
        ]
        for idx, stem, builder in specs:
            fig, payload = builder()
            if len(fig.axes) > 1:
                require_matplotlib_panel_alignment(
                    fig,
                    json_out=qa / f'{stem}.json',
                    tolerance_pt=1.5,
                    gutter_tolerance_pt=1.5,
                    require_panel_labels=True,
                    strict=False,
                )
            export(fig, out, stem)
            result[idx] = payload
    return result
