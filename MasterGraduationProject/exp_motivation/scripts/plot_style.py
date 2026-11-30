"""南京大学硕士学位论文风格绘图样式模块（参考课题组往届优秀硕士论文排版）。

视觉规范（对齐师兄毕业论文图 3-6 / 图 3-7 / 图 3-8）：
  - 字体：中文宋体（SimSun）+ 英文与数字 Times New Roman，与论文正文完全一致
  - 边框：标准四边封闭细黑框（top/right/bottom/left 均保留），极浅水平网格线
  - 配色与纹理：经典学术低饱和色 + 清晰斜线/网格纹理（黑白打印同样清晰可辨）
  - 图例：顶部居中单行带细框图例；子图标题居中置于子图正下方，如 (a) ...、(b) ...
  - 极简原则：图内不堆砌长段文字框与复杂箭头，让读者 2 秒内看懂柱高与趋势对比
"""
from __future__ import annotations

from pathlib import Path

import matplotlib as mpl
mpl.use("Agg")
import matplotlib.pyplot as plt

# 经典学术论文配色（参考师兄图 3-6 / 3-7，高对比度且耐看）
COLORS = {
    "red": "#C44E52",      # 突出/本文关注/风险高
    "blue": "#4C72B0",     # 经典主蓝
    "green": "#55A868",    # 正向/局部修复
    "orange": "#DD8452",   # 橙色/工具/次级对比
    "purple": "#8172B3",   # 紫色/大改
    "yellow": "#E5D83B",   # 高亮辅色
    "gray": "#B8C0CC",     # 中性对照/文档级粗粒度
    "teal": "#3B9AB2",     # 参考线/检索
}


def apply_nju_thesis_style() -> None:
    """应用课题组硕士学位论文统一 Matplotlib 样式。"""
    mpl.rcParams.update({
        "font.family": ["Times New Roman", "STSong", "SimSun"],
        "mathtext.fontset": "stix",
        "axes.unicode_minus": False,
        "svg.fonttype": "none",
        "pdf.fonttype": 42,
        "ps.fonttype": 42,
        "font.size": 9.0,
        "axes.labelsize": 9.5,
        "xtick.labelsize": 8.5,
        "ytick.labelsize": 8.5,
        "legend.fontsize": 8.5,
        "axes.spines.top": True,
        "axes.spines.right": True,
        "axes.spines.left": True,
        "axes.spines.bottom": True,
        "axes.linewidth": 0.85,
        "axes.edgecolor": "#222222",
        "xtick.direction": "out",
        "ytick.direction": "out",
        "xtick.major.width": 0.75,
        "ytick.major.width": 0.75,
        "xtick.major.size": 3.0,
        "ytick.major.size": 3.0,
        "text.color": "#111111",
        "axes.labelcolor": "#111111",
        "xtick.color": "#111111",
        "ytick.color": "#111111",
        "legend.frameon": True,
        "legend.edgecolor": "#BFBFBF",
        "legend.facecolor": "white",
        "legend.framealpha": 1.0,
        "figure.facecolor": "white",
        "axes.facecolor": "white",
        "hatch.linewidth": 0.6,
    })


def save_thesis_fig(fig: plt.Figure, out_dir: Path, stem: str) -> None:
    """导出矢量 PDF、可编辑 SVG 与 300 DPI 高清 PNG。"""
    out_dir.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_dir / f"{stem}.pdf", bbox_inches="tight", pad_inches=0.04)
    fig.savefig(out_dir / f"{stem}.svg", bbox_inches="tight", pad_inches=0.04)
    fig.savefig(out_dir / f"{stem}.png", dpi=300, bbox_inches="tight", pad_inches=0.04)
