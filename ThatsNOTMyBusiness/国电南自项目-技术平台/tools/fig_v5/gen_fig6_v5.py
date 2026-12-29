# -*- coding: utf-8 -*-
"""Generate Fig 6 (v5 unified spec): 2400x800 @ 300 DPI.

图 6　多租户平台分期建设与演进路径示意图
- Canvas: 2400 x 800 px @ 300 DPI (14.4 x 4.8 cm in Word).
- Strictly follows v5 visual spec: Microsoft YaHei {40, 30, 28} px, ALLOWED_PALETTE only,
  84 px NAVY top title bar, zero dark blocks outside title bar, zero gradients/shadows/bars.
- Three equal-sized stepped phase cards (720 x 468 px, gap 80 px, stepped up 52 px each),
  linked by style="flow" swallow-tail arrows, with a bottom mainline strip.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from v5_kit import B100, NAVY, PITCH, S100, TEAL, TEAL_T, TEXT, TIER, WHITE, V5Kit

DEFAULT_PNG = r"C:\Users\48520\.gemini\antigravity\brain\a30d4219-a74d-4aa3-acdc-9cc361b82c18\scratch\r33\fig6_v5_final.png"
DEFAULT_JSON = r"C:\Users\48520\.gemini\antigravity\brain\a30d4219-a74d-4aa3-acdc-9cc361b82c18\scratch\r33\fig6_v5_final.json"


def build(out_png=DEFAULT_PNG, out_json=DEFAULT_JSON):
    os.makedirs(os.path.dirname(out_png), exist_ok=True)
    os.makedirs(os.path.dirname(out_json), exist_ok=True)
    k = V5Kit(2400, 800)
    k.title("图 6　多租户平台分期建设与演进路径示意图")

    phases = [
        dict(
            id="p1", x1=40, y1=212, w=720, h=468,
            title="一期　生产试点",
            col=TIER["L1"][0], tint=TIER["L1"][1], border=TIER["L1"][2],
            scope="一家区域公司、两个业务板块及下属场站",
            core=["统一门户对接集团 IAM，开通两级租户", "按 L1 要求接入首批共享应用"],
            goal="场站人员可按权限办理日常业务",
        ),
        dict(
            id="p2", x1=840, y1=160, w=720, h=468,
            title="二期　分批推广",
            col=TEAL, tint=TEAL_T, border=B100,
            scope="更多区域公司和业务板块",
            core=["接入更多共享应用、独占应用和独立系统", "按模板分配配额，按租户统计用量"],
            goal="各单位可核对资源用量和分摊成本",
        ),
        dict(
            id="p3", x1=1640, y1=108, w=720, h=468,
            title="三期　加强隔离",
            col=TIER["L2"][0], tint=TIER["L2"][1], border=TIER["L2"][2],
            scope="定为 L2 或 L3 的核心业务及 B 类外部合作方",
            core=["按隔离等级配置独占节点池或独立集群", "支持跨档迁移、独立备份和恢复"],
            goal="迁移或恢复后，各租户的数据仍相互隔离",
        ),
    ]

    for p in phases:
        pid, x1, y1 = p["id"], p["x1"], p["y1"]
        x2, y2 = x1 + p["w"], y1 + p["h"]
        k.box(pid, x1, y1, x2, y2, p["tint"], p["border"], 2, 12, kind="tier")
        k.text(f"{pid}t", p["title"], (x1 + x2) / 2.0, y1, 30, True, p["col"], "cc", y1 + 64)

        # Inner white rounded content cards (side inset 16 px, text inset 20 px)
        bx1, bx2 = x1 + 16, x2 - 16
        tx = bx1 + 20

        # Block 1: 覆盖范围 (y+64 .. y+168)
        k.box(f"{pid}_b1", bx1, y1 + 64, bx2, y1 + 168, WHITE, B100, 2, 8, kind="card")
        k.text(f"{pid}_b1_l", "覆盖范围", tx, y1 + 64 + 14, 28, True, NAVY)
        k.text(f"{pid}_b1_t", p["scope"], tx, y1 + 64 + 60, 30, False, TEXT)

        # Block 2: 核心建设 (y+182 .. y+334)
        k.box(f"{pid}_b2", bx1, y1 + 182, bx2, y1 + 334, WHITE, B100, 2, 8, kind="card")
        k.text(f"{pid}_b2_l", "核心建设", tx, y1 + 182 + 14, 28, True, NAVY)
        for j, line in enumerate(p["core"]):
            k.text(f"{pid}_b2_t{j + 1}", line, tx, y1 + 182 + 60 + PITCH * j, 30, False, TEXT)

        # Block 3: 阶段目标 (y+348 .. y+452)
        k.box(f"{pid}_b3", bx1, y1 + 348, bx2, y1 + 452, WHITE, B100, 2, 8, kind="card")
        k.text(f"{pid}_b3_l", "阶段目标", tx, y1 + 348 + 14, 28, True, NAVY)
        k.text(f"{pid}_b3_t", p["goal"], tx, y1 + 348 + 60, 28, False, TEXT)

    # Phase transition arrows (style="flow")
    k.arrow("k1", (760, 420), (832, 420), "flow")
    k.arrow("k2", (1560, 368), (1632, 368), "flow")

    # Bottom mainline strip
    k.box("mainline", 40, 704, 2360, 776, S100, None, 0, 8, kind="strip")
    lead_txt = "建设主线　"
    rest_txt = "统一租户开通与授权流程，逐步扩大接入范围，按业务需要加强资源隔离"
    mx = 1200 - (k.tw(lead_txt, 28, True) + k.tw(rest_txt, 28, False)) / 2.0
    k.lead("mainline_t", lead_txt, rest_txt, mx, 704, 776, 28, NAVY, TEXT)

    k.save(out_png, out_json, dpi=300)
    print(f"FIG6 OK: {k.W}x{k.H}, boxes={len(k.boxes)}, texts={len(k.texts)}, lines={len(k.lines)}, colors={len(k.colors_used)}")


if __name__ == "__main__":
    p_png = sys.argv[1] if len(sys.argv) > 1 else DEFAULT_PNG
    p_js = sys.argv[2] if len(sys.argv) > 2 else DEFAULT_JSON
    build(p_png, p_js)
