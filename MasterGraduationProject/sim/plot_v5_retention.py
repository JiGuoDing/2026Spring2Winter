"""Conceptual diagram for §1.1, independent of the quantitative result plots."""
import argparse
from pathlib import Path
from matplotlib.patches import Rectangle

from exp_motivation.scripts.plot_style import apply_nju_thesis_style, plt


def draw():
    apply_nju_thesis_style()
    plt.rcParams["font.family"] = ["Times New Roman", "SimSun", "DejaVu Sans"]
    fig, ax = plt.subplots(figsize=(7.6, 2.55))
    ax.set(xlim=(0, 12), ylim=(0, 4))
    ax.axis("off")

    def box(x, y, width, header, body):
        ax.add_patch(Rectangle((x-width/2, y-.55), width, 1.1, facecolor="#F5F8FC",
                               edgecolor="#324B64", linewidth=.85))
        ax.text(x, y+.23, header, color="#183F68", ha="center", va="center", fontsize=10)
        ax.text(x, y-.22, body, ha="center", va="center", fontsize=8.7)

    def arrow(a, b):
        ax.annotate("", xy=b, xytext=a, arrowprops=dict(arrowstyle="->", lw=.9,
                    color="#324B64", shrinkA=0, shrinkB=0))

    box(1.84, 3.32, 3.6, "有限容量下选择留存对象", "按频次、重算成本与大小排序")
    box(6, 3.32, 3.6, "外部信息更新", "标记需要核验的读取及其依赖")
    box(10.16, 3.32, 3.6, "后续请求到达", "核对当前计划、权限和版本")
    arrow((3.64, 3.32), (4.2, 3.32))
    arrow((7.8, 3.32), (8.36, 3.32))
    ax.plot([10.16, 10.16, 1.84], [2.77, 2.37, 2.37], color="#324B64", lw=.9)
    for x in (1.84, 6, 10.16):
        arrow((x, 2.37), (x, 1.95))
    box(1.84, 1.4, 3.6, "结果仍然有效", "直接复用")
    box(6, 1.4, 3.6, "部分依赖发生变化", "重算变化或新增的步骤")
    box(10.16, 1.4, 3.6, "结果缺失或无法核验", "重新执行或安全回退")
    ax.text(6, .34, "逐步取得所需结果，完成请求后按实际执行情况更新缓存", ha="center", va="center")
    return fig


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--out", type=Path, required=True)
    dest = p.parse_args().out
    dest.mkdir(parents=True, exist_ok=True)
    fig = draw()
    for ext in ("png", "svg", "pdf"):
        with (dest / f"统一容量留存与按需复用.{ext}").open("xb") as f:
            fig.savefig(f, format=ext, dpi=300, bbox_inches="tight", pad_inches=.05)
