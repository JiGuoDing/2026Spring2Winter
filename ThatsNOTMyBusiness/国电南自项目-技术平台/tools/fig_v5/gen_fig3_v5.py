# -*- coding: utf-8 -*-
"""Generate Fig 3 (v5 unified spec): 2400x2082 @ 300 DPI.

Strict compliance with 《五图统一修改计划书（含全文图风格统一规范 v5）》 Section 4.3 & fig3.json:
- Includes W3: rollback banner shifted under base-provisioning card (lanes 3-4),
  Active line runs straight down, plus 10th amber return arrow (banner left -> 状态跟踪与切换).
- 31 boxes, 67 text draws, 10 connectors (+ 2 legend arrow samples).
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from v5_kit import AMBER_B, AMBER_T, AMBER_TXT, B100, INK, NAVY, PITCH, SUB, TEAL, TEXT, WHITE, V5Kit

DEFAULT_PNG = r"C:\Users\48520\.gemini\antigravity\brain\299b3024-cb99-4d50-905d-b2873e6574c9\fig3_v5_final.png"
DEFAULT_JSON = r"C:\Users\48520\.gemini\antigravity\brain\299b3024-cb99-4d50-905d-b2873e6574c9\scratch\v5_out\fig3_out.json"


def build(out_png=DEFAULT_PNG, out_json=DEFAULT_JSON):
    os.makedirs(os.path.dirname(out_png), exist_ok=True)
    os.makedirs(os.path.dirname(out_json), exist_ok=True)
    k = V5Kit(2400, 2082)
    k.title("图 3　租户创建、分级配额校验与两阶段开通泳道流程图")

    HX1, HX2 = 40, 220
    LANES = ((240, 690), (850, 1250), (1410, 1860), (1920, 2360))
    LNAMES = ["申请与审批方", "主数据与编排", "底座编排", "服务与租户侧"]
    HY1, HY2 = 108, 156

    def card(id, title, lines, lane, y1):
        x1, x2 = LANES[lane][0] + 24, LANES[lane][1] - 24
        y2 = y1 + 106 + PITCH * (len(lines) - 1)
        k.box(id, x1, y1, x2, y2, WHITE, B100, 2, 10, kind="card")
        k.text(id + "t", title, x1 + 20, y1 + 12, 30, True, NAVY)
        for j, s in enumerate(lines):
            k.text(f"{id}_{j + 1}", s, x1 + 20, y1 + 60 + PITCH * j, 30, False, TEXT)
        return dict(l=x1, r=x2, t=y1, b=y2, m=(x1 + x2) // 2, c=(y1 + y2) // 2)

    def above(s, x_mid, y_shaft, colour=INK):
        w = int(round(k.tw(s, 28, True) + 24))
        k.label("lab_" + s, s, x_mid - w // 2, y_shaft - 6 - 40, colour=colour)
        return w

    # ---------- header bands ----------
    k.band("corner", HX1, HY1, HX2, HY2)
    k.text("corner_t", "环节 ＼ 泳道", (HX1 + HX2) / 2.0, HY1, 28, True, SUB, "cc", HY2)
    for i, (x1, x2) in enumerate(LANES):
        k.band(f"laneh{i + 1}", x1, HY1, x2, HY2)
        k.text(f"laneh{i + 1}t", LNAMES[i], (x1 + x2) / 2.0, HY1, 30, True, NAVY, "cc", HY2)

    # ---------- row headers ----------
    ROWS = [
        (176, 648, ["申请与", "预检"]),
        (668, 906, ["审批与", "建档"]),
        (926, 1366, ["阶段一", "底座开通"]),
        (1386, 1728, ["阶段二", "服务分流"]),
        (1748, 1986, ["管理员", "接管"]),
    ]
    for r, (y1, y2, ls) in enumerate(ROWS):
        k.band(f"rowh{r + 1}", HX1, y1, HX2, y2)
        top = y1 + (y2 - y1 - 27 - 44) // 2
        for j, s in enumerate(ls):
            k.text(f"rowh{r + 1}_{j + 1}", s, (HX1 + HX2) / 2.0, top + PITCH * j, 30, True, NAVY, "ct")

    # ---------- cards ----------
    a1 = card("a1", "分层发起申请", ["一级：集团或区域申请", "二级：一级管理员发起", "场站：不建租户，挂组织树"], 0, 196)
    a2 = card("a2", "选配与预检", ["勾选目录服务", "指定首任管理员账号", "父子配额预检"], 0, 430)
    b1 = card("b1", "定档审批", ["核验 BDRS 与升档条件", "核对父子配额余额", "重量级变更转运维工单"], 0, 688)
    b2 = card("b2", "事务建档", ["请求防重复提交", "分配 10 位租户编码", "单事务写主表与订购"], 1, 688)
    c1 = card("c1", "状态跟踪与切换", ["汇总各项就绪状态", "全部就绪切为 Active", "写入生命周期事件"], 1, 946)
    d1 = card("d1", "并行下发六项底座", ["命名空间 · Capsule", "Keycloak 用户组 · Harbor", "对象桶 · Git 配置快照", "并激活默认必选服务"], 2, 946)
    e1 = card("e1", "服务启动编排", ["读取订购清单", "按依赖顺序分流", "下发场景角色模板"], 1, 1406)
    f1 = card("f1", "A/B/C 分流启动", ["模式 A：调标准开通接口", "模式 B：独占部署", "模式 C：外部单点接入"], 3, 1406)
    f2 = card("f2", "管理员接管与授权", ["首任管理员激活登录", "挂接集团组织树", "按模板分配角色"], 3, 1768)

    # ---------- rollback banner (W3 right position) ----------
    BX1, BX2, BY1 = LANES[2][0] + 4, 2360 - 4, 1250
    k.box("banner", BX1, BY1, BX2, BY1 + 96, AMBER_T, AMBER_B, 2, 10, kind="banner")
    k.text("banner_1", "阶段一失败回滚：底座或必选服务重试 3 次仍失败，逆序清理已建项", (BX1 + BX2) / 2.0, BY1 + 16, 28, True, AMBER_TXT, "ct")
    k.text("banner_2", "主状态退回 Pending，tenant_id 锁定不复用", (BX1 + BX2) / 2.0, BY1 + 54, 28, False, AMBER_TXT, "ct")

    # ---------- amber note under A/B/C card ----------
    NX1, NX2, NY1, NH = f1["l"], f1["r"], f1["b"] + 10, 94
    k.box("note", NX1, NY1, NX2, NY1 + NH, AMBER_T, AMBER_B, 2, 10, kind="banner")
    k.text("note_1", "单项失败单独处理，", (NX1 + NX2) / 2.0, NY1 + 14, 28, True, AMBER_TXT, "ct")
    k.text("note_2", "不回滚底座", (NX1 + NX2) / 2.0, NY1 + 52, 28, True, AMBER_TXT, "ct")

    # ---------- 10 connectors (W3: straight Active + k10 amber return) ----------
    k.arrow("k1", (a1["m"], a1["b"]), (a2["m"], a2["t"]))
    k.arrow("k2", (a2["m"], a2["b"]), (b1["m"], b1["t"]))
    k.label("l2", "提交审批", a2["m"] + 14, (a2["b"] + b1["t"]) // 2 - 20)
    k.arrow("k3", (b1["r"], b1["c"]), (b2["l"], b2["c"]))
    above("审批通过", (b1["r"] + b2["l"]) // 2, b1["c"])
    k.path("k4", [(b2["r"], b2["c"]), (d1["m"], b2["c"]), (d1["m"], d1["t"])], "teal")
    k.label("l4", "触发编排", d1["m"] + 14, d1["t"] - 10 - 40, colour=TEAL)
    k.arrow("k5", (c1["r"] + 4, c1["c"]), (d1["l"] - 4, c1["c"]), "teal2")
    above("就绪回写", (c1["r"] + d1["l"]) // 2, c1["c"], TEAL)
    k.arrow("k6", (d1["m"], d1["b"]), (d1["m"], BY1), "amber")
    k.label("l6", "重试 3 次失败", d1["m"] + 14, (d1["b"] + BY1) // 2 - 20, colour=AMBER_TXT)
    k.arrow("k7", (c1["m"], c1["b"]), (e1["m"], e1["t"]))
    k.label("l7", "Active", e1["m"] + 14, c1["b"] + 10)
    k.arrow("k8", (e1["r"] + 4, e1["c"]), (f1["l"] - 4, f1["c"]), "teal")
    above("分流下发", (e1["r"] + f1["l"]) // 2, e1["c"], TEAL)
    k.arrow("k9", (f2["m"], NY1 + NH), (f2["m"], f2["t"]))
    k.path("k10", [(BX1, BY1 + 48), (c1["r"] - 26, BY1 + 48), (c1["r"] - 26, c1["b"])], "amber")

    # ---------- legend ----------
    k.legend(2010, [
        ("flow", "实线箭头：流程推进"),
        ("teal", "青绿虚线箭头：配置下发与状态回传"),
        ("box:" + AMBER_T + ":" + AMBER_B, "黄色框与线：异常与回滚"),
    ])

    k.save(out_png, out_json, dpi=300)
    print(f"FIG3 OK: {k.W}x{k.H}, boxes={len(k.boxes)}, texts={len(k.texts)}, lines={len(k.lines)}, colors={len(k.colors_used)}")


if __name__ == "__main__":
    p_png = sys.argv[1] if len(sys.argv) > 1 else DEFAULT_PNG
    p_js = sys.argv[2] if len(sys.argv) > 2 else DEFAULT_JSON
    build(p_png, p_js)
