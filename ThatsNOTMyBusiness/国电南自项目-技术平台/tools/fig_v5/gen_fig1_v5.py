# -*- coding: utf-8 -*-
"""Generate Fig 1 (v5 unified spec): 2400x1434 @ 300 DPI.

Strict compliance with 《图 1 改版任务书（按全文图风格统一规范 v5）》 Section 5 & Section 6:
- 35 boxes, 81 texts (82 draws), 11 connectors (+ 2 legend arrow samples), 26 colors.
- Font sizes: 40 bold (title bar), 30 bold/reg, 28 bold/reg (NO 38 in Fig 1).
- Zero dark blocks outside the 84 px top title bar.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from v5_kit import (
    B100, B200, B300, INK, MUTE, NAVY,
    ORANGE, ORANGE_B, ORANGE_T, ORANGE_TXT,
    PITCH, S100, S50, SUB, TEXT, TEAL, TEAL_T, TIER, WHITE, V5Kit,
)

DEFAULT_PNG = r"C:\Users\48520\.gemini\antigravity\brain\299b3024-cb99-4d50-905d-b2873e6574c9\fig1_v5_final.png"
DEFAULT_JSON = r"C:\Users\48520\.gemini\antigravity\brain\299b3024-cb99-4d50-905d-b2873e6574c9\scratch\v5_out\fig1_out.json"


def build(out_png=DEFAULT_PNG, out_json=DEFAULT_JSON):
    os.makedirs(os.path.dirname(out_png), exist_ok=True)
    os.makedirs(os.path.dirname(out_json), exist_ok=True)
    k = V5Kit(2400, 1434)
    k.title("图 1　多租户技术平台总体架构")

    # ---------- actor role pills ----------
    k.pill("pill1", "平台管理员 · 安全审计员", 728, 108, 156, WHITE, B300, TEXT, pad=16)
    k.pill("pill2", "租户用户（业务人员 · 租户管理员）", 1176, 108, 156, WHITE, B300, TEXT, pad=16)

    # ---------- management zone frame ----------
    ZX1, ZY1, ZX2, ZY2 = 462, 196, 2360, 1322
    k.box("zone", ZX1, ZY1, ZX2, ZY2, WHITE, B300, 2, 14, kind="frame")
    zs = "管理信息区（安全Ⅲ区）"
    ztw = int(round(k.tw(zs, 30, True) + 40))
    k.frame_tab("zone_tab", zs, 1411 - ztw // 2, 1411 - ztw // 2 + ztw, ZY1, WHITE, B300, INK)

    # ---------- data plane region ----------
    k.box("dp", 478, 212, 1860, 1306, S100, None, 0, 12, kind="region")
    k.text("dp_l", "数据面", 498, 224, 30, True, NAVY)

    # entry layer panel
    k.box("entry", 494, 266, 1844, 686, WHITE, None, 0, 10, kind="panel")
    k.text("entry_l", "入口层", 514, 278, 30, True, NAVY)
    CY1, CY2 = 320, 566
    portal_lines = ["租户管理系统", "入驻审核 · 定档复核", "服务目录上架 · 配额模板维护", "资源监控 · 全局只读审计"]
    C1X1, C1X2, C2X1, C2X2, EX1, EX2 = 508, 948, 964, 1389, 1405, 1830
    k.titled("c1", "平台管理门户", portal_lines, C1X1, CY1, C1X2, CY2)
    k.titled("c2", "多租户业务门户群", ["一级租户独立门户", "二级聚合在所属一级下", "例外独立电厂", "审批后开放独立入口"], C2X1, CY1, C2X2, CY2)
    k.box("ext", EX1, CY1, EX2, CY2, S50, MUTE, 2, 0, (10, 6), kind="dashed")
    k.text("extt", "外部受控接入", EX1 + 20, CY1 + 12, 30, True, SUB)
    for j, s in enumerate(["单点登录跳转接入", "经网关受控代理访问", "出站限流与审计拦截"]):
        k.text(f"ext_{j + 1}", s, EX1 + 20, 403 + PITCH * j, 30, False, TEXT)
    k.box("gw", 508, 622, 1830, 672, B200, None, 0, 8, kind="bar")
    g1, g2 = "统一 API 网关：", "验签鉴权 · 入口租户与令牌一致性校验 · 按交付模式动态路由"
    gx = int(round((508 + 1830) / 2 - (k.tw(g1, 30, True) + k.tw(g2)) / 2))
    k.lead("gw_t", g1, g2, gx, 622, 672)

    # runtime layer panel
    k.box("rt", 494, 742, 1844, 1120, WHITE, None, 0, 10, kind="panel")
    k.text("rt_l", "混合隔离运行层", 514, 754, 30, True, NAVY)
    k.note("rt_n", "同一平台并存共享与独占隔离空间", 514 + int(round(k.tw("混合隔离运行层", 30, True))) + 20, 754, 784)
    TY1, TY2 = 796, 1106
    tiers = [
        ("L1", "L1 逻辑隔离（默认）", ["共享多租户服务池", "独立命名空间", "默认拒绝网络策略", "独立库实例与行过滤"], True),
        ("L2", "L2 强化隔离", ["独占应用实例", "独占节点池", "独立库实例或独占 Schema", "独立缓存与消息实例"], False),
        ("L3", "L3 强隔离", ["独立物理或虚拟集群", "独立控制面", "独立数据库集群", "独立中间件集群"], False),
    ]
    tier_x = ((508, 938), (954, 1384), (1400, 1830))
    for i, (t, name, ls, has_l0) in enumerate(tiers):
        x1, x2 = tier_x[i]
        col, tint, border = TIER[t]
        k.box("tier" + t, x1, TY1, x2, TY2, tint, border, 2, 8, kind="tier")
        k.text(f"tier{t}t", name, x1 + 20, TY1 + 12, 30, True, col)
        for j, s in enumerate(ls):
            k.text(f"tier{t}_{j + 1}", s, x1 + 20, TY1 + 58 + PITCH * j, 30, False, TEXT)
        if has_l0:
            s = "L0 仅限非生产例外"
            pw = int(round(k.tw(s, 28, True) + 32))
            px = (x1 + x2) // 2 - pw // 2
            k.box("l0", px, TY2 - 12 - 44, px + pw, TY2 - 12, WHITE, B100, 2, 6, kind="pill")
            k.text("l0", s, px + 16, TY2 - 56, 28, True, SUB, "lc", TY2 - 12)

    # base layer panel
    k.box("base", 494, 1176, 1844, 1290, WHITE, None, 0, 10, kind="panel")
    k.text("base_l", "基础设施底座", 514, 1188, 30, True, NAVY)
    k.note("base_n", "（复用既有）", 514 + int(round(k.tw("基础设施底座", 30, True))) + 12, 1188, 1218)
    BY1, BY2 = 1230, 1276
    base_x = ((508, 827), (843, 1161), (1177, 1496), (1512, 1830))
    for i, (s, (x1, x2)) in enumerate(zip(["容器算力池", "分板块数据库", "独立中间件", "对象存储与密钥"], base_x)):
        k.box(f"base{i + 1}", x1, BY1, x2, BY2, WHITE, B100, 2, 8, kind="card")
        k.text(f"base{i + 1}", s, x1 + 20, BY1, 30, True, NAVY, "lc", BY2)

    # ---------- control plane region ----------
    k.box("cp", 1924, 212, 2340, 1306, TEAL_T, None, 0, 12, kind="region")
    k.text("cp_l", "控制面", 1944, 224, 30, True, TEAL)
    k.text("cp_n", "多租户控制与治理平面", 1944, 260, 30, True, NAVY)
    cp_cards = [
        ("租户编排与目录", ["租户档案", "服务目录", "两阶段开通"]),
        ("身份联邦与权限", ["集团 IAM 身份联邦", "签发租户令牌", "RBAC 与行级权限"]),
        ("隔离定档与配额", ["四维定档", "三层配额", "双准入校验"]),
        ("观测计量与审计", ["租户观测与计量", "配置一致校验", "全局审计"]),
    ]
    CPX1, CPX2 = 1938, 2326
    ct, cb = 302, 1290
    ch = (cb - ct - 3 * 14) / 4.0
    for i, (t, ls) in enumerate(cp_cards):
        y1 = int(round(ct + i * (ch + 14)))
        y2 = int(round(ct + i * (ch + 14) + ch))
        k.box(f"cp{i + 1}", CPX1, y1, CPX2, y2, WHITE, B100, 2, 8, kind="card")
        top = y1 + int(round((y2 - y1 - 182) / 2.0))
        k.text(f"cp{i + 1}t", t, CPX1 + 20, top, 30, True, NAVY)
        for j, s in enumerate(ls):
            k.text(f"cp{i + 1}_{j + 1}", s, CPX1 + 20, top + 48 + PITCH * j, 30, False, TEXT)

    # ---------- production zone ----------
    PH = 370
    PY1, PY2 = 759 - PH // 2, 759 - PH // 2 + PH
    k.box("prod", 40, PY1, 330, PY2, WHITE, ORANGE_B, 2, 14, kind="frame")
    ptw = int(round(k.tw("生产控制区", 30, True) + 40))
    k.frame_tab("prod_tab", "生产控制区", 56, 56 + ptw, PY1, WHITE, ORANGE_B, ORANGE)
    k.text("prod_z", "安全Ⅰ/Ⅱ区", 56, PY1 + 28, 28, False, ORANGE_TXT)
    cardA = ["电厂 DCS", "场站 SCADA", "只读采集数据", "单向汇聚"]
    AY1 = PY1 + 68
    k.box("cardA", 56, AY1, 314, AY1 + 206, WHITE, B100, 2, 8, kind="card")
    for j, s in enumerate(cardA):
        k.text(f"cardA_{j + 1}", s, 76, AY1 + 20 + PITCH * j, 30, False, TEXT)
    k.box("cardB", 56, AY1 + 218, 314, AY1 + 286, WHITE, B100, 2, 8, kind="card")
    k.text("cardB", "不设租户", 76, AY1 + 218, 30, False, TEXT, "lc", AY1 + 286)
    mid_y = 759
    SY1 = mid_y - 107
    k.box("strip", 374, SY1, 418, SY1 + 214, ORANGE_T, ORANGE_B, 2, 8, kind="strip")
    for j, ch_ in enumerate("横向单向隔离"):
        k.text(f"strip_{j + 1}", ch_, 396, SY1 + 8 + 34 * j, 28, True, ORANGE, "ct", vertical=True)

    # ---------- 11 connectors ----------
    k.arrow("k1", (728, 156), (728, CY1))
    k.arrow("k2", (1176, 156), (1176, CY1))
    for i, ax in enumerate((723, 1169, 1615)):
        k.arrow(f"k{i + 3}", (ax, 672), (ax, 742))
    ext_x = EX1 + 100
    k.arrow("k6", (ext_x, 622), (ext_x, CY2))
    k.arrow("k7", (1169, 1120), (1169, 1176))
    k.arrow("k8", (330, mid_y), (374, mid_y), "orange")
    k.arrow("k9", (418, mid_y), (462, mid_y), "orange")
    k.arrow("k10", (1864, 443), (1920, 443), "teal2")
    k.arrow("k11", (1864, 951), (1920, 951), "teal2")
    k.label("lab_mode", "模式 C", ext_x + 12, 622 - 6 - 40)
    k.label("lab_base", "按隔离等级取用共享或独占资源", 1169 + 14, 1120 + 8)

    # ---------- legend ----------
    k.legend(1346, [
        ("flow", "实线箭头：请求与数据流"),
        ("teal2", "青绿虚线箭头：配置下发与状态回传"),
        ("dashbox", "虚线框：外部应用（不占平台算力存储）"),
    ])

    k.save(out_png, out_json, dpi=300)
    print(f"FIG1 OK: {k.W}x{k.H}, boxes={len(k.boxes)}, texts={len(k.texts)}, lines={len(k.lines)}, colors={len(k.colors_used)}")


if __name__ == "__main__":
    p_png = sys.argv[1] if len(sys.argv) > 1 else DEFAULT_PNG
    p_js = sys.argv[2] if len(sys.argv) > 2 else DEFAULT_JSON
    build(p_png, p_js)
