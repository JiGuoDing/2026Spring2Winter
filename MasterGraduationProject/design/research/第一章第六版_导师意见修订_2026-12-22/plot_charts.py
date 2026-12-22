"""Consensus winning quantitative charts for Chapter 1 (one claim per figure).

Designs selected via anonymous dual-agent (Antigravity + Codex) blind visual review:
  fig1-1: Single-panel vertical grouped bars (6 bars, /100 req)
  fig1-4: Dual-panel horizontal dumbbell (risk reversal across streams)
  fig1-5: Dual-panel 4-condition vertical grouped bars (8 bars, 2-item legend, 95% CIs)
  fig1-6: Vertical diverging grouped bars (normal tier vs LRU, 8 bars, y=0 line)
  fig1-7: Discrete frequency vertical bar chart (all 18 controlled events: 12/1/4/1)
  fig1-8: Clean 2-bar vertical stacked delivery breakdown (backend on shared 0 baseline)
"""
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

import numpy as np
from matplotlib.lines import Line2D
import plot_data as data
from plot_style import (AMBER, BLUE, GRAY, GRID, INK, OTHER_SAND, SUB, TEAL,
                        WAIT_GRAY, export, make_fig, panel_tag, patch_key)

scripts = Path.home() / '.gemini/config/skills/nature-figure/scripts'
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
    ax.set_xlabel('逐项叠加的复用校验条件')
    ax.set_ylabel('回答复用次数（次 / 百请求）')
    ax.legend(frameon=False, loc='upper right', ncol=2, fontsize=8.0, handlelength=1.4)
    fig.subplots_adjust(left=0.125, right=0.965, top=0.92, bottom=0.185)
    return fig, data.m


def tradeoff():
    """Fig 1-4: Horizontal dumbbell highlighting opposite misuse directions across streams."""
    streams = ['改写流', '基准流']  # y=0 bottom, y=1 top
    keys = ['independent', 'original']
    ref_k, new_k = 'v5_lightweight_feedback', 'adaptive'

    fig, (a, b) = make_fig(width=6.6, height=2.75, ncols=2, sharey=True)
    configs = [
        (a, 1, '有效复用（次 / 百请求）', (24, 66), range(25, 66, 10), '有效复用次数', 'a'),
        (b, 0, '误用（次 / 百请求）', (0.45, 2.95), np.arange(0.5, 2.6, 0.5), '误用次数（方向反转）', 'b'),
    ]
    for ax, idx, xlabel, xlim, xticks, title, letter in configs:
        for y, s in enumerate(keys):
            v0 = data.tradeoff[s]['points'][ref_k][idx]
            v1 = data.tradeoff[s]['points'][new_k][idx]
            worse = (idx == 0 and v1 > v0)
            col = AMBER if worse else TEAL
            ax.plot([v0, v1], [y, y], color=col, lw=2.1, solid_capstyle='round', zorder=2)
            ax.scatter(v0, y, s=58, facecolors='white', edgecolors='#5E6E7E', linewidths=1.5, zorder=3)
            ax.scatter(v1, y, s=62, color=col, zorder=4)
            dx = (xlim[1] - xlim[0]) * 0.036
            ax.text(v0 + (-dx if v0 < v1 else dx), y + 0.17, f'{v0:.2f}',
                    ha='right' if v0 < v1 else 'left', va='bottom', fontsize=7.8, color=SUB)
            ax.text(v1 + (dx if v1 > v0 else -dx), y - 0.18, f'{v1:.2f}',
                    ha='left' if v1 > v0 else 'right', va='top', fontsize=7.9, color=col, weight='bold')
        ax.set_yticks([0, 1], streams)
        ax.set_ylim(-0.58, 1.58)
        ax.set_xlim(*xlim)
        ax.set_xticks(xticks)
        ax.set_xlabel(xlabel)
        panel_tag(ax, letter, title, x=-0.12 if idx == 1 else -0.08, y=1.08)

    handles = [
        Line2D([0], [0], marker='o', color='none', markerfacecolor='white',
               markeredgecolor='#5E6E7E', markeredgewidth=1.5, markersize=6.6, label='原反馈门控'),
        Line2D([0], [0], marker='o', color='none', markerfacecolor=TEAL, markersize=6.9, label='联合判定（改善）'),
        Line2D([0], [0], marker='o', color='none', markerfacecolor=AMBER, markersize=6.9, label='联合判定（误用增加）'),
    ]
    fig.legend(handles=handles, loc='upper center', bbox_to_anchor=(0.52, 0.985),
               ncol=3, frameon=False, fontsize=7.9, handletextpad=0.4, columnspacing=1.5)
    fig.subplots_adjust(left=0.105, right=0.965, top=0.75, bottom=0.225, wspace=0.16)
    return fig, data.tradeoff


def retention_summary():
    """Fig 1-5: Unified 2-color 4-condition bars (combined GDSF vs unified LRU)."""
    j = data.strategies.index(data.new)
    streams = ['基准流', '改写流']
    x = np.arange(2)
    w = 0.32
    sav_n = [data.retention[s]['normal']['savings'][j] for s in ('original', 'independent')]
    sav_h = [data.retention[s]['heavy']['savings'][j] for s in ('original', 'independent')]
    ci_n = [data.retention[s]['normal']['combined_ci'] for s in ('original', 'independent')]
    ci_h = [data.retention[s]['heavy']['combined_ci'] for s in ('original', 'independent')]
    mis_n = [data.retention[s]['normal']['misuse'][j] for s in ('original', 'independent')]
    mis_h = [data.retention[s]['heavy']['misuse'][j] for s in ('original', 'independent')]

    fig, (a, b) = make_fig(width=6.6, height=3.05, ncols=2)
    # Unified 2-item legend: normal tier = BLUE, heavy tier = GRAY (consistent across both panels)
    b1 = a.bar(x - w / 2, sav_n, w, color=BLUE, label='常规成本档',
               yerr=[[v - c[0] for v, c in zip(sav_n, ci_n)], [c[1] - v for v, c in zip(sav_n, ci_n)]],
               error_kw=dict(ecolor=INK, elinewidth=0.9, capsize=2.8))
    b2 = a.bar(x + w / 2, sav_h, w, color=GRAY, label='高成本档',
               yerr=[[v - c[0] for v, c in zip(sav_h, ci_h)], [c[1] - v for v, c in zip(sav_h, ci_h)]],
               error_kw=dict(ecolor=INK, elinewidth=0.9, capsize=2.8))
    for bars, cis in ((b1, ci_n), (b2, ci_h)):
        for bar, ci in zip(bars, cis):
            a.text(bar.get_x() + bar.get_width() / 2, ci[1] + 0.35, f'{bar.get_height():.2f}%',
                   ha='center', va='bottom', fontsize=7.6, color=INK)
    a.set_xticks(x, streams)
    a.set_ylim(0, 14.0)
    a.set_yticks(range(0, 15, 2))
    a.set_xlabel('测试流')
    a.set_ylabel('相对 LRU 平均时延降幅（%）')
    panel_tag(a, 'a', '平均前台时延降幅（含 95% 区间）', x=-0.17, y=1.06)

    b3 = b.bar(x - w / 2, mis_n, w, color=BLUE)
    b4 = b.bar(x + w / 2, mis_h, w, color=GRAY)
    for bars in (b3, b4):
        for bar in bars:
            h = bar.get_height()
            b.text(bar.get_x() + bar.get_width() / 2, h + 4.5, f'+{h:.0f}',
                   ha='center', va='bottom', fontsize=7.7, color=INK)
    b.set_xticks(x, streams)
    b.set_ylim(0, 210)
    b.set_yticks(range(0, 201, 50))
    b.set_xlabel('测试流')
    b.set_ylabel('相对 LRU 新增误用（次）')
    panel_tag(b, 'b', '新增误用次数（每 45,000 请求）', x=-0.17, y=1.06)

    fig.legend(handles=[patch_key(BLUE, '常规成本档'), patch_key(GRAY, '高成本档')],
               loc='upper center', bbox_to_anchor=(0.51, 0.985), ncol=2, frameon=False,
               fontsize=8.0, handlelength=1.4, columnspacing=1.8)
    fig.subplots_adjust(left=0.10, right=0.97, top=0.77, bottom=0.185, wspace=0.33)
    return fig, data.retention


def stage_breakdown():
    """Fig 1-6: Diverging vertical grouped bars (normal tier vs unified LRU)."""
    stages = ['规划', '检索', 'SQL', '回答生成']
    keys = ['plan_ms', 'rag_ms', 'act_ms', 'resp_ms']
    v_orig = [data.stages['original']['normal'][data.lru][k] for k in keys]
    v_ind = [data.stages['independent']['normal'][data.lru][k] for k in keys]
    x = np.arange(len(stages))
    w = 0.34

    fig, (ax,) = make_fig(width=6.2, height=3.15, ncols=1)
    b1 = ax.bar(x - w / 2, v_orig, w, color=BLUE, label='基准流（常规档）')
    b2 = ax.bar(x + w / 2, v_ind, w, color=TEAL, label='改写流（常规档）')
    for bars in (b1, b2):
        for bar in bars:
            h = bar.get_height()
            va = 'bottom' if h >= 0 else 'top'
            offset = 9 if h >= 0 else -10
            ax.text(bar.get_x() + bar.get_width() / 2, h + offset,
                    f'{h:+.1f}'.replace('-', '−'),
                    ha='center', va=va, fontsize=7.6, color=INK)
    ax.axhline(0, color=INK, lw=0.9)
    ax.set_xticks(x, stages)
    ax.set_ylim(-185, 420)
    ax.set_yticks(range(-100, 401, 100))
    ax.set_xlabel('请求处理阶段')
    ax.set_ylabel('相对 LRU 的耗时节省（ms / 请求，正值表示节省）')
    ax.legend(frameon=False, loc='upper left', ncol=2, fontsize=8.0, handlelength=1.4)
    fig.subplots_adjust(left=0.145, right=0.965, top=0.925, bottom=0.175)
    return fig, data.stages


def calls():
    """Fig 1-7: Discrete distribution of call savings across all 18 controlled events."""
    counts = {0: 0, 1: 0, 2: 0, 3: 0}
    for r in data.e:
        v = int(float(r['calls']))
        counts[v] = counts.get(v, 0) + 1
    xs = sorted(counts)
    ys = [counts[k] for k in xs]
    colors = [GRAY if k == 0 else BLUE for k in xs]

    fig, (ax,) = make_fig(width=5.8, height=2.95, ncols=1)
    bars = ax.bar(xs, ys, width=0.52, color=colors)
    for bar, y in zip(bars, ys):
        ax.text(bar.get_x() + bar.get_width() / 2, y + 0.35, f'{y}',
                ha='center', va='bottom', fontsize=8.2, weight='bold', color=INK)
    ax.set_xticks(xs, [f'{k} 次' for k in xs])
    ax.set_ylim(0, 14.5)
    ax.set_yticks(range(0, 15, 3))
    ax.set_xlabel('相对增强依赖图每轮减少的后端调用次数')
    ax.set_ylabel('更新事件数（个）')
    ax.legend(handles=[patch_key(GRAY, '与增强依赖图持平（12 个事件）'),
                       patch_key(BLUE, '进一步减少调用（6 个事件）')],
              frameon=False, loc='upper right', fontsize=7.9, handlelength=1.4)
    fig.subplots_adjust(left=0.125, right=0.965, top=0.92, bottom=0.19)
    return fig, dict(distribution=counts, total_events=len(data.e), reduced_events=len(data.events))


def delivery():
    """Fig 1-8: 2-bar vertical stacked delivery time breakdown (backend on shared 0 baseline)."""
    names = ['增强依赖图', '按需局部重执行']
    rows = [data.d[2], data.d[3]]
    backend = [r['backend_ms'] / 1000 for r in rows]
    model = [r['model_ms'] / 1000 for r in rows]
    other = [r['other_ms'] / 1000 for r in rows]
    x = np.arange(2)
    w = 0.42

    fig, (ax,) = make_fig(width=5.6, height=3.25, ncols=1)
    ax.bar(x, backend, w, color=BLUE, label='后端访问（SQL + 检索）')
    ax.bar(x, model, w, bottom=backend, color=WAIT_GRAY, label='模型等待')
    ax.bar(x, other, w, bottom=np.array(backend) + np.array(model), color=OTHER_SAND, label='其他开销')
    for i in range(2):
        total = backend[i] + model[i] + other[i]
        ax.text(x[i], backend[i] / 2, f'{backend[i]:.2f} s', ha='center', va='center',
                color='white', fontsize=7.9, weight='bold')
        share = f'\n（{rows[i]["model_share"]:.2%}）' if i == 1 else ''
        ax.text(x[i], backend[i] + model[i] / 2, f'{model[i]:.2f} s{share}', ha='center', va='center',
                color=INK, fontsize=7.8)
        ax.text(x[i], total + 18, f'总计 {total:.2f} s', ha='center', va='bottom',
                color=INK, fontsize=7.9, weight='bold')
    ax.set_xticks(x, names)
    ax.set_yticks(range(0, 801, 200))
    ax.set_ylim(0, 865)
    ax.set_xlim(-0.55, 1.55)
    ax.set_xlabel('重执行方法（13 个共同通过事件，未计入初态构建）')
    ax.set_ylabel('累计交付时间（s）')
    ax.legend(frameon=False, loc='upper center', bbox_to_anchor=(0.50, 1.13),
              ncol=3, fontsize=7.7, handlelength=1.4, columnspacing=1.2)
    fig.subplots_adjust(left=0.135, right=0.96, top=0.835, bottom=0.19)
    return fig, [dict(name=n, **{k: r[k] for k in ('calls', 'backend_ms', 'model_ms', 'other_ms', 'wall_ms', 'model_share')})
                 for n, r in zip(names, rows)]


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
            (6, 'fig1-6', stage_breakdown),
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
