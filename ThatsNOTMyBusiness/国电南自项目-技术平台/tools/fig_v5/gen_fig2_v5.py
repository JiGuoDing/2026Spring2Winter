# -*- coding: utf-8 -*-
"""Generate Fig 2 (v5 unified spec): 2400x1066 @ 300 DPI.

Strict compliance with 《五图统一修改计划书（含全文图风格统一规范 v5）》 Section 4.2 & fig2.json:
- 35 boxes, 62 text draws, 0 connectors.
- Nine goal strips merged into clean single-line 28 px strips.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from v5_kit import B100, B200, B300, NAVY, PITCH, S100, SUB, TEXT, WHITE, V5Kit

DEFAULT_PNG = r"C:\Users\48520\.gemini\antigravity\brain\299b3024-cb99-4d50-905d-b2873e6574c9\fig2_v5_final.png"
DEFAULT_JSON = r"C:\Users\48520\.gemini\antigravity\brain\299b3024-cb99-4d50-905d-b2873e6574c9\scratch\v5_out\fig2_out.json"


def build(out_png=DEFAULT_PNG, out_json=DEFAULT_JSON):
    os.makedirs(os.path.dirname(out_png), exist_ok=True)
    os.makedirs(os.path.dirname(out_json), exist_ok=True)
    k = V5Kit(2400, 1066)
    k.title("图 2　三大能力域与九个功能模块")

    FR = ((40, 800), (820, 1580), (1600, 2360))
    FT, HB = 124, 56
    domains = [
        ("租户接入与身份", "租户建档、身份认证与统一入口", [
            ("M1", "租户模型与生命周期", ["租户档案 · 四维定档", "入驻审批 · 两阶段开通与退订注销"], "租户入驻、变更与注销全程规范流转"),
            ("M2", "统一身份与权限", ["集团 IAM 联邦对接 · 令牌签发", "RBAC 与行级权限 · 三层防越权校验"], "统一账号按租户分权，逐层防越权"),
            ("M3", "统一门户与自助服务", ["管理与业务双端门户 · 服务目录选配", "自助申请 · 开通进度与用量审计查询"], "提供统一入口，方便自助选配与进度用量查询"),
        ]),
        ("运行隔离与配额管控", "资源隔离、配额管控与子系统接入", [
            ("M4", "分级隔离管控", ["L0–L3 四档模板 · 准入策略校验", "默认网络隔离 · 容器租户标签注入"], "按定档结果落实计算、网络与数据隔离"),
            ("M5", "资源配额与限额管控", ["12 套模板 15 项配额 · 编排/准入/网关联合限额", "临时扩容审批 · 到期自动回收"], "先定额度后使用，超限拦截并按流程审批扩容"),
            ("M6", "子系统接入适配", ["四类存储适配 SDK · 租户标识自动注入", "标准开通回调接口 · 接入规范检查"], "降低业务系统改造成本，规范多租户接入"),
        ]),
        ("观测、配置与安全审计", "用量计量、配置托管与操作审计", [
            ("M7", "运行观测与计量分摊", ["租户级指标、日志与链路监控", "资源用量采集折算 · 成本分摊报表"], "各租户资源消耗与成本分摊清晰可查"),
            ("M8", "配置托管与自动纠偏", ["Git 分仓托管配置 · 租户快照留存", "模式 B 独占部署 · 偏离自动修复"], "保障线上配置与托管版本一致且可追溯"),
            ("M9", "安全审计与合规", ["统一归集认证、准入与变更事件", "按租户分片存储 · 哈希链防篡改"], "关键操作全程留痕，防篡改且可追溯核验"),
        ]),
    ]
    CH, CG, CY0 = 228, 14, 240
    FB = CY0 + 3 * CH + 2 * CG + 16
    for d, (x1, x2) in enumerate(FR):
        name, sub, mods = domains[d]
        k.box(f"dom{d + 1}", x1, FT, x2, FB, S100, B300, 2, 14, kind="frame")
        k.box(f"dom{d + 1}_h", x1 + 2, FT + 2, x2 - 2, FT + HB, B200, None, 0, 12, kind="colhead")
        k.d.rectangle([x1 + 2, FT + HB - 12, x2 - 3, FT + HB], fill=k._use(B200))
        k.text(f"dom{d + 1}t", name, (x1 + x2) / 2.0, FT, 30, True, NAVY, "cc", FT + HB)
        k.text(f"dom{d + 1}s", sub, (x1 + x2) / 2.0, FT + HB + 16, 30, False, SUB, "ct")
        for m, (num, title, lines, goal) in enumerate(mods):
            cid = f"m{d * 3 + m + 1}"
            y1 = CY0 + m * (CH + CG)
            y2 = y1 + CH
            cx1, cx2 = x1 + 16, x2 - 16
            k.box(cid, cx1, y1, cx2, y2, WHITE, B100, 2, 10, kind="card")
            cw = k.chip(cid + "_n", num, cx1 + 20, y1 + 16, 40)
            k.text(cid + "t", title, cx1 + 20 + cw + 16, y1 + 16, 30, True, NAVY, "lc", y1 + 56)
            for j, s in enumerate(lines):
                k.text(f"{cid}_{j + 1}", s, cx1 + 20, y1 + 70 + PITCH * j, 30, False, TEXT)
            k.box(cid + "_g", cx1 + 12, y1 + 172, cx2 - 12, y1 + 216, S100, None, 0, 6, kind="strip")
            k.lead(cid + "_ga", "目标：", goal, cx1 + 32, y1 + 172, y1 + 216, 28)

    k.box("foot", 40, FB + 24, 2360, FB + 74, S100, None, 0, 8, kind="strip")
    k.text("foot_t", "各模块仅通过十四项标准接口交互，严禁共享数据库或跨模块直接调用内部方法", 1200, FB + 24, 30, False, SUB, "cc", FB + 74)

    k.save(out_png, out_json, dpi=300)
    print(f"FIG2 OK: {k.W}x{k.H}, boxes={len(k.boxes)}, texts={len(k.texts)}, lines={len(k.lines)}, colors={len(k.colors_used)}")


if __name__ == "__main__":
    p_png = sys.argv[1] if len(sys.argv) > 1 else DEFAULT_PNG
    p_js = sys.argv[2] if len(sys.argv) > 2 else DEFAULT_JSON
    build(p_png, p_js)
