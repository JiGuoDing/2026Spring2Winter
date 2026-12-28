# -*- coding: utf-8 -*-
"""Generate Fig 5 (v5 unified spec): 2400x1069 @ 300 DPI.

Strict compliance with 《五图统一修改计划书（含全文图风格统一规范 v5）》 Section 4.5 & fig5.json:
- Includes W2: '隔离强度递增' label left of escalation arrow.
- 30 boxes, 58 text draws, 1 connector (+ 1 legend arrow sample).
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from v5_kit import AMBER_B, AMBER_T, AMBER_TXT, B100, B200, NAVY, PITCH, S100, TEXT, TIER, WHITE, V5Kit

DEFAULT_PNG = r"C:\Users\48520\.gemini\antigravity\brain\299b3024-cb99-4d50-905d-b2873e6574c9\fig5_v5_final.png"
DEFAULT_JSON = r"C:\Users\48520\.gemini\antigravity\brain\299b3024-cb99-4d50-905d-b2873e6574c9\scratch\v5_out\fig5_out.json"


def build(out_png=DEFAULT_PNG, out_json=DEFAULT_JSON):
    os.makedirs(os.path.dirname(out_png), exist_ok=True)
    os.makedirs(os.path.dirname(out_json), exist_ok=True)
    k = V5Kit(2400, 1069)
    k.title("图 5　L0–L3 隔离方案总览")

    # ---------- rule strips ----------
    k.box("strip1", 40, 108, 2360, 158, S100, None, 0, 8, kind="strip")
    k.lead("s1", "定档：", "B（业务类型）、D（数据敏感度）、R（监管合规要求）、S（SLA 等级）各计 1–5 分，总分 T = B + D + R + S，范围 4–20 分", 64, 108, 158)
    k.box("strip2", 40, 170, 2360, 220, AMBER_T, AMBER_B, 2, 8, kind="banner")
    k.text("s2", "强制升档：满足任一条件即直接划入 L3，不再按总分定档", 1200, 170, 30, True, AMBER_TXT, "cc", 220)

    # ---------- escalation arrow (W2) ----------
    AY = 262
    k.text("free_esc", "隔离强度递增", 40, AY, 30, True, NAVY, "lc", AY, free=True)
    k.arrow("k1", (252, AY), (2358, AY))

    # ---------- table ----------
    HX1, HX2 = 40, 220
    COLS = ((240, 755), (775, 1290), (1310, 1825), (1845, 2360))
    T0 = 292
    NAME_Y = T0 + 14
    SC_Y1, SC_Y2 = T0 + 54, T0 + 140
    rows = [
        ("计算与", "网络", [
            ["共享命名空间、共享入口", "无差异化网络策略"],
            ["独立命名空间与资源配额", "受限 Pod 安全基线", "默认拒绝网络策略"],
            ["在 L1 基础上增加", "独占物理节点池", "独立服务账号", "独立子网段与网关入口"],
            ["独立集群（物理或虚拟）", "独立控制面", "独立网络平面", "独立防火墙策略"],
        ]),
        ("数据与", "中间件", [
            ["共享库共享表 + 行过滤", "同中间件实例", "逻辑前缀区分"],
            ["分板块库 + 租户独立 Schema", "行过滤与数据库 RLS", "缓存与消息逻辑隔离", "对象存储独立桶或前缀"],
            ["独立实例或独占 Schema", "独占连接池与独立密钥", "独立缓存与消息实例", "独立存储桶"],
            ["独立数据库集群", "独立中间件集群", "独立备份域与恢复策略"],
        ]),
        ("适用", "对象", [
            ["仅限非生产例外"],
            ["默认档位", "A 类主体打分进入"],
            ["B 类外部主体的最低档", "A 类主体打分可达"],
            ["强制升档情形", "如涉密或外部自定义控制器"],
        ]),
    ]
    names = ["L0 配置隔离", "L1 逻辑隔离（默认）", "L2 强化隔离", "L3 强隔离"]
    scores = ["T ≤ 6", "7 ≤ T ≤ 9", "10 ≤ T ≤ 13", "T ≥ 14"]
    keys = ["L0", "L1", "L2", "L3"]
    BOTTOM = SC_Y2 + 14
    for _, _, cells in rows:
        n = max(len(c) for c in cells)
        BOTTOM += 16 + 27 + PITCH * (n - 1) + 16 + 14
    BOTTOM -= 14
    for i, (x1, x2) in enumerate(COLS):
        t = keys[i]
        col, tint, border = TIER[t]
        k.box("tier" + t, x1, T0, x2, BOTTOM, tint, border, 2, 12, kind="tier")
        k.text(f"tier{t}t", names[i], (x1 + x2) / 2.0, NAME_Y, 30, True, col, "ct")
        k.box("score" + t, x1 + 14, SC_Y1, x2 - 14, SC_Y2, WHITE, B100, 2, 8, kind="card")
        cx = (x1 + x2) / 2.0
        if t == "L3":
            s = "或强制升档"
            cw = int(round(k.tw(s, 28, True) + 32))
            gw = k.tw(scores[i], 38, True)
            left = cx - (gw + 16 + cw) / 2.0
            k.text("score" + t, scores[i], left, SC_Y1, 38, True, col, "lc", SC_Y2)
            k.box("chip", left + gw + 16, SC_Y1 + 21, left + gw + 16 + cw, SC_Y1 + 65, AMBER_T, AMBER_B, 2, 6, kind="chip")
            k.text("chip", s, left + gw + 32, SC_Y1 + 21, 28, True, AMBER_TXT, "lc", SC_Y1 + 65)
        else:
            k.text("score" + t, scores[i], cx, SC_Y1, 38, True, col, "cc", SC_Y2)

    k.box("hdr0", HX1, T0, HX2, SC_Y2, B200, None, 0, 8, kind="rowhead")
    for j, s in enumerate(["定档", "判据"]):
        k.text(f"hdr0_{j + 1}", s, (HX1 + HX2) / 2.0, T0 + (SC_Y2 - T0 - 27 - 44) // 2 + PITCH * j, 30, True, NAVY, "ct")

    y = SC_Y2 + 14
    for r, (l1, l2, cells) in enumerate(rows):
        n = max(len(c) for c in cells)
        h = 16 + 27 + PITCH * (n - 1) + 16
        k.box(f"hdr{r + 1}", HX1, y, HX2, y + h, B200, None, 0, 8, kind="rowhead")
        for j, s in enumerate([l1, l2]):
            k.text(f"hdr{r + 1}_{j + 1}", s, (HX1 + HX2) / 2.0, y + (h - 27 - 44) // 2 + PITCH * j, 30, True, NAVY, "ct")
        for i, (x1, x2) in enumerate(COLS):
            t = keys[i]
            k.box(f"cell{t}_{r + 1}", x1 + 14, y, x2 - 14, y + h, WHITE, B100, 2, 8, kind="card")
            for j, s in enumerate(cells[i]):
                k.text(f"cell{t}_{r + 1}_{j + 1}", s, x1 + 34, y + 16 + PITCH * j, 30, False, TEXT)
        y += h + 14

    k.legend(BOTTOM + 24, [
        ("flow", "实线箭头：隔离强度递增"),
        ("box:" + AMBER_T + ":" + AMBER_B, "黄色框：强制升档"),
    ])

    k.save(out_png, out_json, dpi=300)
    print(f"FIG5 OK: {k.W}x{k.H}, boxes={len(k.boxes)}, texts={len(k.texts)}, lines={len(k.lines)}, colors={len(k.colors_used)}")


if __name__ == "__main__":
    p_png = sys.argv[1] if len(sys.argv) > 1 else DEFAULT_PNG
    p_js = sys.argv[2] if len(sys.argv) > 2 else DEFAULT_JSON
    build(p_png, p_js)
