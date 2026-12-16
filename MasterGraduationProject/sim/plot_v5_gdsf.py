"""Render the two current Exp 2 figures from checked replay outputs."""
import argparse
from pathlib import Path

from exp_motivation.scripts.plot_style import COLORS, apply_nju_thesis_style, plt
from .audit_v5_gdsf import OUT, PILOT, read_json, verify

STEMS = ("异质缓存容量与重算成本对照", "重算成本改造的调用与时延分解")
LABELS = {
    "unified_lru_v5": "统一池 LRU",
    "fixed_gdsf_avoided": "固定分区改进 GDSF",
    "unified_gdsf_cover": "覆盖包 GDSF",
    "unified_gdsf_global": "仅改全局均值",
    "unified_gdsf_group": "仅改分组均值",
    "unified_gdsf_residual": "仅改回答成本",
    "unified_gdsf_avoided": "统一池改进 GDSF",
}


def comparison(data):
    fig, axes = plt.subplots(1, 5, figsize=(7.65, 2.77), sharey=True,
                             gridspec_kw={"width_ratios": [2.3, 1, 1, 1, 1], "wspace": .09})
    cols = [("mean_ms", "前台均值 / ms", ".2f"), ("pooled_p95", "P95 / ms", ".2f"),
            ("accuracy_pct", "准确率 / %", ".3f"), ("unsafe_pct", "不安全 / %", ".3f"),
            ("mgmt_ms", "管理 / ms", ".4f")]
    for j, (ax, (key, label, fmt)) in enumerate(zip(axes, cols)):
        ax.set_ylim(6.55, -.55)
        ax.set_title(label, fontsize=9, pad=6)
        ax.set_xticks([])
        ax.tick_params(left=False)
        if j:
            ax.set_xlim(0, 1)
            ax.spines[:].set_visible(False)
        for i, policy in enumerate(LABELS):
            v = data[policy][key]
            if i % 2 == 0:
                ax.axhspan(i-.5, i+.5, color="#EDF1F5", lw=0, zorder=-2)
            if not j:
                ax.barh(i, v, height=.53, color=COLORS["blue" if i == 6 else "gray"],
                        edgecolor="#333333", lw=.45, hatch="//" if i == 6 else "")
                ax.text(v+42, i, format(v, fmt), va="center", fontsize=8.5)
            else:
                ax.text(.5, i, format(v, fmt), ha="center", va="center")
    axes[0].set_yticks(range(7), list(LABELS.values()))
    axes[0].set_xlim(0, 3900)
    return fig


def breakdown(data):
    fig, (left, right) = plt.subplots(1, 2, figsize=(7.6, 2.75), gridspec_kw={"wspace": .48})
    modes = ("cover", "avoided")
    stages = [read_json(PILOT / f"v1_test_{i}_stages.json") for i in (4, 5, 6)]
    keys = ("nested_agg", "join", "plan", "resp", "rest")
    names = ["复杂聚合", "连接查询", "规划", "回答生成", "检索及其他"]
    counts = [[sum(s[m]["calls"][k] for s in stages) for k in keys[:2]] for m in modes]
    for j, label in enumerate(["覆盖包 GDSF", "改进 GDSF"]):
        bars = left.bar([x + (j-.5)*.36 for x in (0, 1)], counts[j], width=.34,
                        color=COLORS["gray" if j == 0 else "blue"], hatch="//" if j else "",
                        edgecolor="#222222", lw=.6, label=label)
        left.bar_label(bars, padding=2, fontsize=8.5)
    left.set_xticks([0, 1], names[:2])
    left.set_ylim(0, 4000)
    left.set_ylabel("三流工具执行次数")
    left.legend(loc="upper left", fontsize=8)
    delta = [sum(s["cover"]["elapsed_s"][k]-s["avoided"]["elapsed_s"][k] for s in stages)
             * 1000/data["unified_gdsf_cover"]["n"] for k in keys]
    delta.append(sum(delta))
    for i, v in enumerate(delta):
        right.barh(i, v, height=.52, color=COLORS["orange" if v < 0 else "blue"],
                   hatch="//" if i == 5 else "", edgecolor="#222222", lw=.5)
        right.text(v+1 if v >= 0 else v-1, i, f"{v:+.2f}", va="center",
                   ha="left" if v >= 0 else "right", fontsize=8.5)
    right.set_yticks(range(6), names+["合计"])
    right.set_xlim(-45, 90)
    right.invert_yaxis()
    right.axvline(0, lw=.6, color="black")
    left.set_xlabel("(a)  分难度的工具调用")
    right.set_xlabel("(b)  每请求前台节省 / ms")
    return fig


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", type=Path, default=OUT)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    data = verify(args.input)
    args.out.mkdir(exist_ok=True, parents=True)
    apply_nju_thesis_style()
    plt.rcParams["font.family"] = ["Times New Roman", "SimSun", "DejaVu Sans"]
    for stem, build in zip(STEMS, (comparison, breakdown)):
        fig = build(data)
        for ext in ("png", "svg", "pdf"):
            with (args.out / f"{stem}.{ext}").open("xb") as f:
                fig.savefig(f, format=ext, dpi=300, bbox_inches="tight", pad_inches=.05)
        plt.close(fig)


if __name__ == "__main__":
    main()
