# Round 32：讲解手册 v0.2 落地可行性强化与精简打磨 — Codex Cowork 决策记录

| Field | Value |
|---|---|
| **Date** | `2026-12-29` |
| **Mode & Tier** | `co-design` + `critique-debate` · `Standard`（2 轮收敛） |
| **Domain Profile** | Executive Presentation Narrative, Architecture Fidelity & Prototype Evidence Audit |
| **Target Scope** | `交付物/多租户平台原型系统实战演示讲解手册-v0.2.md`（冻结 Demo v2 代码、主方案 `.docx` 与 `v0.1` 手册） |
| **Models & Reasoning** | Antigravity Coordinator × Codex `gpt-6.3-astra`（`reasoning_effort=ultra`，只读冷启动） |
| **Rounds & Status** | 2 轮 · `CONVERGED`（采纳 Round 2 四项修正后用户确认实施） |

---

## 1. Executive Verdict

经 Codex 双路盲审（Track A 叙事与瘦身、Track B 架构红队与事实漂移）及 Round 2 收敛仲裁，确认在不改 Demo v2 代码前提下，将现行 `v0.2` 手册由 **273 行 / 约 9,300 汉字**精简至 **195–215 行 / 6,200–7,000 汉字**，前移整合一屏「从原型到生产：一期落地可行性收口卡」，完整保留附录 C 18 项精确版本查证表，并根除 2 项 P0、9 项 P1 与 8 项 P2 漂移/红线问题。

---

## 2. P0 / P1 Dispute & Discovery Ledger

| ID | Sev | Issue | Key Evidence | Final Call & Status |
|---|---|---|---|---|
| `P0-01` | `P0` | Q2「老系统走外部接入」与主方案模式划分冲突 | `models_sql.py:517,522–523` 燃料管理登记为模式 B 常规独占；主方案三（三）、表 9 明确未改造老旧单体走 B、独立运行既有系统走 C | 改写 Q2 区分 A/B/C 且强调 L2 涉敏及 L3 须受控代理，具体归属由现网盘点核定（`CONSENSUS`） |
| `P0-02` | `P0` | 加演 D「证明共享业务未受波及」结论越界 | `mode_b_manager.py:116–131`、`DemoToolsModal.vue:274–313` 仅确认子进程回收后一次工单查询返回 HTTP 200 | 收窄为「本次故障回收后该工单查询仍可正常使用」，保留未接入 Chaos Mesh 披露（`CONSENSUS`） |
| `D1` | `P1` | 篇幅目标与附录 C 是否缩减为 5 组 | Round 30 用户要求可查证组件选型；Track B 确认 18 项版本与主方案 100% 一致 | 否决缩为 5 组，保留 18 项并收紧描述、修正 5 处细节；以 ~200 行 / ~6,700 汉字为中心目标（`CONSENSUS`） |
| `D2` | `P1` | 两版实证点分配、盐城空工单路径、成本顺序与动态按钮数 | `TenantHome.vue` 无空工单表；`TenantWorkOrders.vue` 调工单/设备各计 1 次使 `¥696.00` 变为 `¥696.03`；`AdminQuotas.vue` 显示动态 N 家 | 精简版含真实 Schema + 无 `WHERE` RLS/403 + `42501`（复算 PID 留完整版）；完整版先看成本再进盐城「工单与设备」核验空表并切江苏新能源；配额池写「查看 N 家单位」（`SYNTHESIZE`） |
| `D3` | `P1` | 主方案落地口径与加演操作顺序修正 | 主方案五（三）、七（二）、八（一）（二）（三）、表 11；四川基线 `26/36` 核，先 B 后 F 会变为 `34/36` 触发超额 | 收口卡三分法 + 达梦开工前实测 + 授权过期降级与冻结撤权时延 + 6 项一期验收；固化 F 先于 B、核对最终选配、等待重置提示与区分订购/运行态（`SYNTHESIZE`） |

---

## 3. Round-by-Round Audit Trail

- **Round 1（只读并行双轨）**：
  - Track A（叙事与极简表达）：诊断 `v0.2` 篇幅失衡（前言及附录占近 70%、关键落地说明藏在 L273、四处实证分散），提出 4 列时间表、三段式脚本、收口卡与 Q&A 瘦身方案。
  - Track B（架构红队与事实漂移）：核验 18 项组件版本与 24 项 Round 31 指纹全部一致，检出 2 项 P0（`P0-01`、`P0-02`）、9 项 P1（`P1-01..09`）与 8 项 P2（`P2-01..08`），并梳理 8 项后台真实执行硬证据与禁吹边界。
- **Round 2（收敛仲裁）**：对 D1（`CONSENSUS`）、D2（`SYNTHESIZE`）、D3（`SYNTHESIZE`）给出 4 项具体补充修正（盐城空工单路径及动态按钮数、重排 390/780 秒预算、达梦开工前实测及授权过期降级与一期完整安全基线、F 先于 B 与审计补偿提醒），全部纳入最终修订计划书并获用户确认执行。

---

## 4. Implementation `split-verify` Closure

- **篇幅与文风门禁**：精修后 `交付物/多租户平台原型系统实战演示讲解手册-v0.2.md` 共 **183 行 / 6,053 汉字**（较原 273 行 / 约 9,300 汉字精简约 33%–35%），完整保留附录 C 18 项精确版本号与一屏落地收口卡；`tools/wording_scan.py` 检查计划书、协同记录与手册 `v0.2` 均 **`BAN 0 / soft 0`**。
- **加强版实机验证（`scratch/r32_manual_steps.log`）**：无头 Edge 实测通过全部 9 步新增/关键路径（`STEP1_RESET_NOTICE_OK`、`查看 2 家单位`、`STEP3_CREATE_SCHEMA_OK ms=3634 serviceRowsReady=6/6`、`CPU 折算 ¥696.00 + 0 + 0`、`查看 3 家单位`、盐城「当前场站权限范围内暂无工单。」、切回江苏新能源、计量增量 `calls=2 amount=696.03`、审计员A `42501` 检查与最终基线重置），`ALL_R32_MANUAL_STEPS_VERIFIED`。
- **Codex 两轮只读 `split-verify`**：
  - **R1（`task-3156`）**：`R32_VERDICT: FAIL | P0: 0, P1: 3, P2: 9`。确认 `P0-01`/`P0-02`、落地收口卡、附录 A、实机证据、文风与冻结边界全部通过；检出 3 项 P1（`P1-01` 双窗独立解锁、`P1-02` 加演 A 撤勾大丰重保存、`P1-03` 加演 B 四川名称/8 核/订购明细页签）与 9 项 P2。
  - **修复与 R2（`task-3173`）**：一次性修复 3 项 P1 与 9 项 P2 并加强服务表逐行 `6/6` 校验，复核输出 **`R32_VERDICT: PASS | P0: 0, P1: 0, P2: 1`**。唯一非阻断提示（L181「停机时长累计」歧义）已同步改为「复算实例运行时长在停止回收时计入」。
