# -*- coding: utf-8 -*-
"""Generate Fig 4 (v5 unified spec): 2400x1579 @ 300 DPI.

Strict compliance with 《五图统一修改计划书（含全文图风格统一规范 v5）》 Section 4.4 & fig4.json:
- 38 boxes, 94 text draws, 8 connectors (+ 2 legend arrow samples).
- Enlarged arrows: 56 px between steps, 84 px from dependencies down to steps.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from v5_kit import AMBER_B, AMBER_T, AMBER_TXT, B100, NAVY, PITCH, S100, TEAL, TEXT, WHITE, V5Kit

DEFAULT_PNG = r"C:\Users\48520\.gemini\antigravity\brain\299b3024-cb99-4d50-905d-b2873e6574c9\fig4_v5_final.png"
DEFAULT_JSON = r"C:\Users\48520\.gemini\antigravity\brain\299b3024-cb99-4d50-905d-b2873e6574c9\scratch\v5_out\fig4_out.json"


def build(out_png=DEFAULT_PNG, out_json=DEFAULT_JSON):
    os.makedirs(os.path.dirname(out_png), exist_ok=True)
    os.makedirs(os.path.dirname(out_json), exist_ok=True)
    k = V5Kit(2400, 1579)
    k.title("图 4　资源、应用与数据端到端认证及权限流转示意图")

    HX1, HX2 = 40, 220
    ROWS = [(108, 392, ["开通期", "三层绑定"]), (412, 560, ["依赖提供"]), (580, 1120, ["运行期", "四步校验"]), (1140, 1483, ["走查实例"])]
    for r, (y1, y2, ls) in enumerate(ROWS):
        k.band(f"rowh{r + 1}", HX1, y1, HX2, y2)
        top = y1 + (y2 - y1 - 27 - 44 * (len(ls) - 1)) // 2
        for j, s in enumerate(ls):
            k.text(f"rowh{r + 1}_{j + 1}", s, (HX1 + HX2) / 2.0, top + PITCH * j, 30, True, NAVY, "ct")

    STEP = ((240, 722), (786, 1268), (1332, 1814), (1878, 2360))
    DEPS = [
        ("租户主表与订购清单", "状态、冻结、有效期"),
        ("权限策略模板", "角色、菜单、数据范围"),
        ("密钥托管与动态路由", "库账号、AK/SK、口令"),
        ("网络与计算隔离", "默认拒绝，禁跨租户直连"),
    ]
    STEPS = [
        ("第一步　入口准入", "第一道防线 · 网关层", "进门：验身份、验租户", ["先剥外部头再验令牌或凭证", "核对入口与令牌租户一致", "核对租户状态与订购关系", "重注可信 X-Tenant-Id"], "可信 X-Tenant-Id"),
        ("第二步　应用鉴权", "第二道防线 · 服务层", "办事：验角色、验归属", ["写入 TenantContext", "校验 RBAC 菜单与 API", "校验对象归属，防越权", "透传签名上下文"], "签名租户上下文"),
        ("第三步　数据适配", "第三道防线 · 数据层", "取数：换凭据、加条件", ["按 tenant_id 切换连接池", "拼接 tenant_id 与 org_id", "注入 RLS 会话变量", "敏感列动态脱敏"], "库账号与过滤条件"),
        ("第四步　存储层校验", "第三道防线 · 数据层", "校验：存储层再拦一道", ["关系库：账号与 RLS", "对象存储：桶策略与签名", "时序库：路径与视图隔离", "缓存、消息、向量库隔离"], "脱敏后的结果"),
    ]
    WALK = [
        ("第一步", ["持 Keycloak JWT 进入网关", "该省新能源为 Active", "且已订购检修系统", "重注租户头"]),
        ("第二步", ["应用加载 TenantContext", "核对“风场运维”角色", "核对该风电场 org_id", "拦截跨场站访问"]),
        ("第三步", ["切换新能源达梦 Schema", "注入 org_id 与 RLS", "时序库按路径直达", "换取短时效预签名链接"]),
        ("第四步", ["RLS 与标签过滤生效", "手机号脱敏后返回", "设备档案、功率曲线", "图纸、问答结果"]),
    ]

    # ---------- row 1: three-layer binding ----------
    k.box("tid", 240, 128, 520, 372, WHITE, B100, 2, 10, kind="card")
    k.text("tidt", "tenant_id", 260, 192, 38, True, NAVY)
    k.text("tid_1", "10 位唯一编码", 260, 246, 28, False, TEXT)
    k.text("tid_2", "跨层关联键", 260, 284, 28, False, TEXT)
    k.arrow("k0", (526, 250), (694, 250), "teal")
    w0 = int(round(k.tw("同步绑定", 28, True) + 24))
    k.label("l0", "同步绑定", 610 - w0 // 2, 204, colour=TEAL)
    BIND = ((700, 1240), (1260, 1800), (1820, 2360))
    for i, (title, lines) in enumerate([
        ("资源域绑定", ["命名空间 · 节点池", "配额模板（Capsule）", "独立密钥空间"]),
        ("应用域绑定", ["订购清单与有效期", "场景角色模板", "功能权限 + data_scope"]),
        ("数据域绑定", ["分板块 Schema / RLS", "Ceph 桶 · 测点前缀", "RAG 标签 · 动态路由", "租户访问凭据"]),
    ]):
        x1, x2 = BIND[i]
        k.titled(f"bind{i + 1}", title, lines, x1, 128, x2, 372)

    # ---------- row 2: dependencies ----------
    DY1, DY2 = 426, 537
    SY1, SY2 = 629, 972
    for i, (title, line) in enumerate(DEPS):
        x1, x2 = STEP[i]
        k.box(f"dep{i + 1}", x1, DY1, x2, DY2, WHITE, B100, 2, 10, kind="card")
        k.text(f"dep{i + 1}t", title, x1 + 20, DY1 + 18, 30, True, NAVY)
        k.text(f"dep{i + 1}_1", line, x1 + 20, DY1 + 66, 30, False, TEXT)
        k.arrow(f"kd{i + 1}", ((x1 + x2) // 2, DY2 + 4), ((x1 + x2) // 2, SY1 - 4), "teal")

    # ---------- row 3: four checks ----------
    for i, (title, defence, summary, lines, _) in enumerate(STEPS):
        x1, x2 = STEP[i]
        k.box(f"step{i + 1}", x1, SY1, x2, SY2, WHITE, B100, 2, 10, kind="card")
        k.text(f"step{i + 1}t", title, x1 + 20, SY1 + 18, 30, True, NAVY)
        k.chip(f"step{i + 1}c", defence, x1 + 20, SY1 + 58, 40)
        k.text(f"step{i + 1}s", summary, x1 + 20, SY1 + 112, 30, True, TEXT)
        for j, s in enumerate(lines):
            k.text(f"step{i + 1}_{j + 1}", s, x1 + 20, SY1 + 160 + PITCH * j, 30, False, TEXT)
        if i < 3:
            k.arrow(f"kf{i + 1}", (x2 + 4, SY1 + 31), (STEP[i + 1][0] - 4, SY1 + 31))

    BY1, BY2 = SY2 + 14, SY2 + 64
    k.box("banner", 240, BY1, 2360, BY2, AMBER_T, AMBER_B, 2, 8, kind="banner")
    b1, b2 = "任一步校验不通过：", "拒绝请求，并写入审计事件"
    bx = 1300 - (k.tw(b1, 30, True) + k.tw(b2)) / 2.0
    k.lead("banner_a", b1, b2, bx, BY1, BY2, 30, AMBER_TXT, AMBER_TXT)

    for i, (_, _, _, _, out) in enumerate(STEPS):
        x1, x2 = STEP[i]
        OY1, OY2 = BY2 + 14, BY2 + 64
        k.box(f"out{i + 1}", x1, OY1, x2, OY2, S100, None, 0, 8, kind="strip")
        a, b = "产出：", out
        k.lead(f"out{i + 1}a", a, b, (x1 + x2) / 2.0 - (k.tw(a, 30, True) + k.tw(b)) / 2.0, OY1, OY2)

    # ---------- row 4: walkthrough ----------
    WH1, WH2 = 1140, 1188
    k.band("walkh", 240, WH1, 2360, WH2)
    k.text("walkh_t", "走查实例：某省公司-新能源风电场运维员日常访问", 1300, WH1, 30, True, NAVY, "cc", WH2)
    WY1, WY2 = WH2 + 20, WH2 + 275
    for i, (tag, lines) in enumerate(WALK):
        x1, x2 = STEP[i]
        k.box(f"walk{i + 1}", x1, WY1, x2, WY2, WHITE, B100, 2, 10, kind="card")
        k.chip(f"walk{i + 1}c", tag, x1 + 20, WY1 + 18, 40)
        for j, s in enumerate(lines):
            k.text(f"walk{i + 1}_{j + 1}", s, x1 + 20, WY1 + 72 + PITCH * j, 30, False, TEXT)

    # ---------- legend ----------
    k.legend(WY2 + 44, [
        ("flow", "实线箭头：流程推进"),
        ("teal", "青绿虚线箭头：配置下发与状态回传"),
        ("box:" + AMBER_T + ":" + AMBER_B, "黄色框：拦截与异常"),
    ])

    k.save(out_png, out_json, dpi=300)
    print(f"FIG4 OK: {k.W}x{k.H}, boxes={len(k.boxes)}, texts={len(k.texts)}, lines={len(k.lines)}, colors={len(k.colors_used)}")


if __name__ == "__main__":
    p_png = sys.argv[1] if len(sys.argv) > 1 else DEFAULT_PNG
    p_js = sys.argv[2] if len(sys.argv) > 2 else DEFAULT_JSON
    build(p_png, p_js)
