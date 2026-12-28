# -*- coding: utf-8 -*-
"""Generate Fig 1 (v5 unified spec, 4-layer Data Plane redesign): 2400x1596 @ 300 DPI.

Design highlights:
- Compresses Hybrid Isolation Runtime Layer (378 px -> 264 px, 34.6% -> 21.0% of Data Plane).
- Adds Tenant Context & Data Permission Adaptation Layer (220 px, 17.5%) between Runtime and Base
  to explicitly connect resources, applications, and data via tenant_id / org_id.
- Strictly follows v5 visual spec: Microsoft YaHei, font sizes {40, 30, 28}, ALLOWED_PALETTE only,
  zero dark blocks outside the 84 px top title bar.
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
    k = V5Kit(2400, 1596)
    k.title("图 1　多租户技术平台总体架构")

    # ---------- actor role pills ----------
    k.pill("pill1", "平台管理员 · 安全审计员", 728, 108, 156, WHITE, B300, TEXT, pad=16)
    k.pill("pill2", "租户用户（业务人员 · 租户管理员）", 1176, 108, 156, WHITE, B300, TEXT, pad=16)

    # ---------- three-platform peer collaboration callout ----------
    CX1, CY_C1, CX2, CY_C2 = 1612, 94, 2360, 180
    CCX = (CX1 + CX2) // 2
    k.box("collab", CX1, CY_C1, CX2, CY_C2, S50, B300, 2, 8, kind="card")
    k.text("collab_t", "技术平台 · 数据平台 · 人工智能平台（平级协同）", CCX, 104, 30, True, NAVY, "ct")
    k.text("collab_n", "多租户平台属技术平台，另两平台服务按需接入", CCX, 142, 28, False, SUB, "ct")

    # ---------- management zone frame ----------
    ZX1, ZY1, ZX2, ZY2 = 462, 196, 2360, 1484
    k.box("zone", ZX1, ZY1, ZX2, ZY2, WHITE, B300, 2, 14, kind="frame")
    zs = "管理信息区（安全Ⅲ区）"
    ztw = int(round(k.tw(zs, 30, True) + 40))
    k.frame_tab("zone_tab", zs, 1411 - ztw // 2, 1411 - ztw // 2 + ztw, ZY1, WHITE, B300, INK)

    # ---------- data plane region ----------
    k.box("dp", 478, 212, 1860, 1468, S100, None, 0, 12, kind="region")
    k.text("dp_l", "数据面", 498, 224, 30, True, NAVY)

    # 1. entry layer panel (h=420, unchanged)
    k.box("entry", 494, 266, 1844, 686, WHITE, None, 0, 10, kind="panel")
    k.text("entry_l", "单域名入口层", 514, 278, 30, True, NAVY)
    CY1, CY2 = 320, 566
    portal_lines = ["租户管理系统", "入驻审核 · 定档复核", "服务目录上架 · 配额模板维护", "资源监控 · 全局只读审计"]
    C1X1, C1X2, C2X1, C2X2, EX1, EX2 = 508, 948, 964, 1389, 1405, 1830
    k.titled("c1", "平台管理门户 /admin/", portal_lines, C1X1, CY1, C1X2, CY2)
    k.titled("c2", "业务门户 /t/{tenant_id}/", ["一级租户专属首页", "二级默认聚合在一级首页", "例外独立电厂", "启用自管后开放专属首页"], C2X1, CY1, C2X2, CY2)
    k.box("ext", EX1, CY1, EX2, CY2, S50, MUTE, 2, 0, (10, 6), kind="dashed")
    k.text("extt", "外部与既有系统接入", EX1 + 20, CY1 + 12, 30, True, SUB)
    for j, s in enumerate(["单点登录跳转接入", "经网关受控代理访问", "受控代理支持限流审计"]):
        k.text(f"ext_{j + 1}", s, EX1 + 20, 403 + PITCH * j, 30, False, TEXT)
    k.box("gw", 508, 622, 1830, 672, B200, None, 0, 8, kind="bar")
    g1, g2 = "统一 API 网关：", "验签鉴权 · 入口租户与令牌一致性校验 · 按交付模式动态路由"
    gx = int(round((508 + 1830) / 2 - (k.tw(g1, 30, True) + k.tw(g2)) / 2))
    k.lead("gw_t", g1, g2, gx, 622, 672)

    # 2. hybrid isolation runtime layer panel (h=264, compressed from 378)
    k.box("rt", 494, 742, 1844, 1006, WHITE, None, 0, 10, kind="panel")
    k.text("rt_l", "混合隔离运行层", 514, 754, 30, True, NAVY)
    k.note("rt_n", "同一平台并存共享与独占隔离空间", 514 + int(round(k.tw("混合隔离运行层", 30, True))) + 20, 754, 784)
    TY1, TY2 = 796, 992
    tiers = [
        ("L1", "L1 逻辑隔离（默认）", ["共享服务池 · 独立命名空间", "默认拒绝网络 · 库实例行过滤"], True),
        ("L2", "L2 强化隔离", ["独占应用实例 · 独占节点池", "独立库实例或独占 Schema", "独立缓存与消息实例"], False),
        ("L3", "L3 强隔离", ["独立物理或虚拟集群", "独立控制面与网络平面", "独立数据库与中间件集群"], False),
    ]
    tier_x = ((508, 938), (954, 1384), (1400, 1830))
    for i, (t, name, ls, has_l0) in enumerate(tiers):
        x1, x2 = tier_x[i]
        col, tint, border = TIER[t]
        k.box("tier" + t, x1, TY1, x2, TY2, tint, border, 2, 8, kind="tier")
        k.text(f"tier{t}t", name, x1 + 20, TY1 + 12, 30, True, col)
        for j, s in enumerate(ls):
            k.text(f"tier{t}_{j + 1}", s, x1 + 20, TY1 + 56 + 44 * j, 30, False, TEXT)
        if has_l0:
            s = "L0 仅限非生产例外"
            pw = int(round(k.tw(s, 28, True) + 32))
            px = (x1 + x2) // 2 - pw // 2
            k.box("l0", px, TY2 - 12 - 40, px + pw, TY2 - 12, WHITE, B100, 2, 6, kind="pill")
            k.text("l0", s, px + 16, TY2 - 52, 28, True, SUB, "lc", TY2 - 12)

    # 3. NEW: tenant context & data permission adaptation layer (h=220)
    k.box("adapt", 494, 1062, 1844, 1282, WHITE, None, 0, 10, kind="panel")
    k.text("adapt_l", "租户上下文与数据权限适配层", 514, 1074, 30, True, NAVY)
    k.note(
        "adapt_n",
        "以 tenant_id 串联资源、应用与数据",
        514 + int(round(k.tw("租户上下文与数据权限适配层", 30, True))) + 20,
        1074,
        1104,
    )
    AY1, AY2 = 1116, 1268
    adapt_cards = [
        ("adapt1", "应用身份与上下文", ["透传签名 TenantContext", "RBAC 与 org_id 归属校验"]),
        ("adapt2", "数据路由与行级过滤", ["按租户切换动态数据源", "注入 tenant_id 与 RLS 过滤"]),
        ("adapt3", "凭据托管与资源绑定", ["按 tenant_id 取库/桶凭据", "联动配额与网络策略约束"]),
    ]
    for (cid, title, ls), (x1, x2) in zip(adapt_cards, tier_x):
        k.titled(cid, title, ls, x1, AY1, x2, AY2, title_colour=NAVY, fill=S50, outline=B100, width=2, r=8, pad=20)

    # 4. base layer panel (h=114)
    k.box("base", 494, 1338, 1844, 1452, WHITE, None, 0, 10, kind="panel")
    k.text("base_l", "基础设施底座", 514, 1350, 30, True, NAVY)
    k.note("base_n", "（复用既有）", 514 + int(round(k.tw("基础设施底座", 30, True))) + 12, 1350, 1380)
    BY1, BY2 = 1392, 1438
    base_x = ((508, 827), (843, 1161), (1177, 1496), (1512, 1830))
    for i, (s, (x1, x2)) in enumerate(zip(["容器算力池", "分板块数据库", "独立中间件", "对象存储与密钥"], base_x)):
        k.box(f"base{i + 1}", x1, BY1, x2, BY2, WHITE, B100, 2, 8, kind="card")
        k.text(f"base{i + 1}", s, x1 + 20, BY1, 30, True, NAVY, "lc", BY2)

    # ---------- control plane region ----------
    k.box("cp", 1924, 212, 2340, 1468, TEAL_T, None, 0, 12, kind="region")
    k.text("cp_l", "控制面", 1944, 224, 30, True, TEAL)
    k.text("cp_n", "多租户控制与治理平面", 1944, 260, 30, True, NAVY)
    cp_cards = [
        ("租户编排与目录", ["租户档案", "服务目录", "两阶段开通"]),
        ("身份联邦与权限", ["集团 IAM 身份联邦", "签发租户令牌", "RBAC 与行级权限"]),
        ("隔离定档与配额", ["四维定档", "三层配额", "双准入校验"]),
        ("观测计量与审计", ["租户观测与计量", "配置一致校验", "全局审计"]),
    ]
    CPX1, CPX2 = 1938, 2326
    ct, cb = 302, 1452
    ch = (cb - ct - 3 * 14) / 4.0
    for i, (t, ls) in enumerate(cp_cards):
        y1 = int(round(ct + i * (ch + 14)))
        y2 = int(round(ct + i * (ch + 14) + ch))
        k.box(f"cp{i + 1}", CPX1, y1, CPX2, y2, WHITE, B100, 2, 8, kind="card")
        top = y1 + int(round((y2 - y1 - 182) / 2.0))
        k.text(f"cp{i + 1}t", t, CPX1 + 20, top, 30, True, NAVY)
        for j, s in enumerate(ls):
            k.text(f"cp{i + 1}_{j + 1}", s, CPX1 + 20, top + 48 + PITCH * j, 30, False, TEXT)

    # ---------- production zone (centered to ZY1..ZY2 -> mid_y=840) ----------
    mid_y = (ZY1 + ZY2) // 2
    PH = 370
    PY1, PY2 = mid_y - PH // 2, mid_y - PH // 2 + PH
    k.box("prod", 40, PY1, 330, PY2, WHITE, ORANGE_B, 2, 14, kind="frame")
    ptw = int(round(k.tw("生产控制区", 30, True) + 40))
    k.frame_tab("prod_tab", "生产控制区", 56, 56 + ptw, PY1, WHITE, ORANGE_B, ORANGE)
    k.text("prod_z", "安全Ⅰ/Ⅱ区", 56, PY1 + 28, 28, False, ORANGE_TXT)
    cardA = ["电厂 DCS", "场站 SCADA", "只读采集数据", "单向汇聚"]
    AY_P1 = PY1 + 68
    k.box("cardA", 56, AY_P1, 314, AY_P1 + 206, WHITE, B100, 2, 8, kind="card")
    for j, s in enumerate(cardA):
        k.text(f"cardA_{j + 1}", s, 76, AY_P1 + 20 + PITCH * j, 30, False, TEXT)
    k.box("cardB", 56, AY_P1 + 218, 314, AY_P1 + 286, WHITE, B100, 2, 8, kind="card")
    k.text("cardB", "不设租户", 76, AY_P1 + 218, 30, False, TEXT, "lc", AY_P1 + 286)
    SY1 = mid_y - 107
    k.box("strip", 374, SY1, 418, SY1 + 214, ORANGE_T, ORANGE_B, 2, 8, kind="strip")
    for j, ch_ in enumerate("横向单向隔离"):
        k.text(f"strip_{j + 1}", ch_, 396, SY1 + 8 + 34 * j, 28, True, ORANGE, "ct", vertical=True)

    # ---------- connectors ----------
    k.arrow("k1", (728, 156), (728, CY1))
    k.arrow("k2", (1176, 156), (1176, CY1))
    for i, ax in enumerate((723, 1169, 1615)):
        k.arrow(f"k{i + 3}", (ax, 672), (ax, 742))
    ext_x = EX1 + 100
    k.arrow("k6", (ext_x, 622), (ext_x, CY2))
    k.arrow("k7_rt", (1169, 1006), (1169, 1062))
    k.arrow("k7", (1169, 1282), (1169, 1338))
    k.arrow("k8", (330, mid_y), (374, mid_y), "orange")
    k.arrow("k9", (418, mid_y), (462, mid_y), "orange")
    k.arrow("k10", (1864, 476), (1920, 476), "teal2")
    k.arrow("k11", (1864, 874), (1920, 874), "teal2")
    k.arrow("k12", (1864, 1172), (1920, 1172), "teal2")

    k.label("lab_mode", "模式 C 受控代理", ext_x + 12, 622 - 6 - 40)
    k.label("lab_adapt", "透传可信租户身份与权限上下文", 1169 + 14, 1006 + 8)
    k.label("lab_base", "按隔离等级与租户凭据访问底层资源", 1169 + 14, 1282 + 8)

    # ---------- legend ----------
    k.legend(1508, [
        ("flow", "实线箭头：请求与数据流"),
        ("teal2", "青绿虚线箭头：配置下发与状态回传"),
        ("dashbox", "虚线框：外部与既有系统（不占平台算力存储）"),
    ])

    k.save(out_png, out_json, dpi=300)
    print(f"FIG1 OK: {k.W}x{k.H}, boxes={len(k.boxes)}, texts={len(k.texts)}, lines={len(k.lines)}, colors={len(k.colors_used)}")


if __name__ == "__main__":
    p_png = sys.argv[1] if len(sys.argv) > 1 else DEFAULT_PNG
    p_js = sys.argv[2] if len(sys.argv) > 2 else DEFAULT_JSON
    build(p_png, p_js)
