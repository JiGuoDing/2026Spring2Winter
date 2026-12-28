# Round 27：Demo v2 逻辑严谨性与易用性精进及讲解手册重构 — Codex Cowork 决策记录

| Field | Value |
|---|---|
| **Date** | `2026-12-28` |
| **Mode & Tier** | `co-design` + `critique-debate` · `Standard`（含用户反馈后的第 3 轮校准复核） |
| **Domain Profile** | Technical Design, Prototype UX & Executive Presentation |
| **Target Scope** | `demo/backend/app/*`、`demo/frontend/src/*`、`demo/scripts/verify_e2e_v2.py`、`交付物/多租户平台原型系统实战演示讲解手册-v0.1.md` |
| **Models & Reasoning** | Antigravity Coordinator × Codex `gpt-6.3-astra`（`reasoning_effort=ultra`，只读冷启动） |
| **Rounds & Status** | 3 轮 · `CONVERGED`（经用户校准确认后进入实施） |

---

## 1. Executive Verdict

Round 27 最初由 Track A（汇报战略）与 Track B（UX 与严密性红队）并行冷启动评审，确认 Demo v2 后端已具备扎实的治理、隔离与审计机制，核心短板在于**关键验证能力埋在原始 JSON 中、存在 3 处与主方案不一致的术语/文案偏差、工单页正常加载会误触发 `SERVICE_RBAC_DENIED` 噪音，以及建档预检失败时缺少双账本对照**。第 2 轮收敛后，用户进一步明确校准方向：**不追求高大上包装，默认单窗完整演示平台使用方法、以“三详三略”拉开节奏，突出可靠、可用、易用与逻辑严谨**。第 3 轮复核据此完成瘦身定稿：保留 6 项克制高杠杆 Demo 改造、两个版本均完整提交 1 次建档、计量前移至建档后、以“一家新单位 + 一张存量工单（`WO-JS-0186`）+ 一条越权记录（请求 ID）”贯穿全程，冻结主方案 `.docx` 与 5 张配图。

---

## 2. P0 / P1 Dispute Resolution Table

| ID | Sev | Issue | Initial Tension | Decisive Evidence / Reversal | Final Call & Status |
|---|---|---|---|---|---|
| `D1` | `P0` | 单窗完整路线 vs 双窗免重登主线 | R1 Track A 主张双窗 `2→4→2` 作主线；用户校准要求回归清晰易用的平台完整使用方法、避免过度复杂化 | `main.py:310-317` 单窗切身份会重签 Cookie；`verify_e2e_v2.py:254-267` 已实测同一会话免重登。单窗降低现场操作风险并保留完整使用路径 | **SYNTHESIZED**：默认单浏览器窗口全程演示，双窗免重登 `2→4→2` 降为按需追问加演（`CONSENSUS`） |
| `D2` | `P0` | 三平台协同与模式 B/C 叙事位置 | R1 Track A 倾向全部移入附录；Round 26 刚明确三平台平级协同定位 | `AdminOverview.vue:91-106` 与 `TenantHome.vue:236-244` 已有平台横条与徽标；总览 1 句话点清分工不打断主线 | **SYNTHESIZED**：总览保留 15 秒三平台分工点位；完整版保留 1 次模式 B 复算卡片与休眠释放；OA/财务/数据/AI 弹窗归入专题追问（`CONSENSUS`） |
| `D3` | `P0` | 6 项 Demo 改造范围与反过度设计 | 需区分“真严谨/易用改进”与“花哨交互”；`onboarding.py:225-234` 池超限提前抛错，`api.ts:38` 未透出 `X-Request-Id`，`TenantWorkOrders.vue:49-78` 并发查未订购缺陷接口 | 核验源码确认全部 6 项均有真实断点；`AdminOverview` 悬停联动高亮与 503 自动全链路动画属非必要复杂度 | **ADOPTED（瘦身版）**：保留 `P0-1/2/3` + `P1-1/2/3`；砍掉总览联动高亮，模式 B 卡片极简瘦身（503 复核留工具箱），新增 E2E 第 `[24]` 组（`CONSENSUS`） |
| `D4` | `P1` | 主方案 `.docx` 与术语一致性 | `QuotaAdjustModal.vue:130-131` 误写虚拟/物理隔离；`CreateTenantWizardModal.vue:236` B/S 标签与主方案第五章（一）不符；`App.vue:344` 误写令牌“物理隔离” | 核对主方案第五章（一）与图 5/表 9，确认问题均在前端文案，主方案本身无矛盾 | **ADOPTED**：主方案 `.docx` 与 5 张配图冻结；统一修复前端 3 处术语偏差；保留 `v0.1` 手册并发布 `v0.2`（`CONSENSUS`） |
| `D5` | `P1` | 精简版是否提交建档与计量位置 | R2 曾建议预检止步不提交；R3 复核指出“提交建档才完整展示可用性”，且计量插在 403 与审计之间会打断因果 | `v0.1` 精简路线已验证 2–3 秒即可提交建档；建档后紧接计量更符合时间顺序，建档后 4 张卡片与 `32/34` 余量须提前写入手册 | **ADOPTED**：精简版（6 分 30 秒）与完整版（13 分钟）均真实提交 1 次 `9→6` 建档；完整版计量前移至建档后；403 后直奔林若兰按请求 ID 查账验链（`CONSENSUS`） |

---

## 3. Actionable Next Steps

1. **[P0]** 实施 `P0-1`（`TenantWorkOrders.vue` 权限边界条 + 按 `allowed_services` 按需加载消除 `SERVICE_RBAC_DENIED` 噪音）、`P0-2`（`mode_a.py` 补双表元数据和 `relrowsecurity` 校验、修复 `main.py` X-Ray 固定 `0/0`、`DemoToolsModal.vue` 简洁实证卡）与 `P0-3`（`api.ts` 透出 `X-Request-Id`、`audit.py` SQL 前置精确过滤、审计页请求 ID 查证框、`DemoToolsModal` 严禁 `401` 标绿、`XrayDrawer` 防竞态）。
2. **[P1]** 实施 `P1-1`（`onboarding.py` 仅 `preview` 阶段返回 `diagnostics` 三约束且保留原 HTTP `400` 字符串 `detail`、`CreateTenantWizardModal` 三约束并排对比）、`P1-2`（对齐 B/D/R/S 与 L2/L3 与会话分离文案、BDRS `150ms` 防抖、模板变更立即作废旧预检、折叠模拟步骤与补偿提醒）及 `P1-3`（`TenantHome.vue` 模式 B 简洁结果卡 + JSON 折叠）。
3. **[P0]** 构建部署至 `gpu04`（先备份 `backup-r26/`），新增并跑通 24 组 E2E、真实 Edge `1440×900` 单窗全链路复排、定稿 `v0.2` 手册并通过 `wording_scan.py`、`split-verify` 与 Round 27 交接登记。

---

## 4. Unresolved Trade-offs Requiring User Decision

None — all P0/P1 issues converged after Round 3 calibration and user confirmation.

---

## 5. P2 Local Polish Appendix (Quarantined)

- `DemoToolsModal.vue`: 复制请求 ID 时兼容非 HTTPS 环境剪贴板回退并保留可选文本。
- `TenantHome.vue`: 点击「设备资产台账」直达 `/work-orders?tab=assets` 页签。
- 手册 `v0.2`: 移除旧版中“401 也标绿”“正常浏览出现 `SERVICE_RBAC_DENIED`”“手记哈希前缀”“口算 `34-26=8`”等历史补丁话术。

---

## 6. Round-by-Round Audit Trail

- **Round 1 (Blind Divergence, Parallel Tracks A & B)**: Track A 诊断出当前手册前 60% 偏重菜单与创建流程、故事在第二幕断裂、缺少差异化记忆点；Track B 逐行源码审查定位 7 处断点（双账本失败清空、向导 B/S 偏差与切模板不作废预检、工单页并发请求未订购 `svc-defects` 制造噪音、RLS 仅打 JSON 且 X-Ray 写死 `0/0`、`DemoToolsModal` 将 `401` 标绿、缺少请求 ID 审计过滤、`XrayDrawer` 迟到响应竞态），并否决了 3 个反模式（万能模拟中心、下发全量前端隐藏、全绿伪动画）。
- **Round 2 (Delta Debate, `D1–D4`)**: 四项争议全部收敛（`CONVERGENCE_READY: YES`），确立轻量实现边界与 E2E `[24]` 组设计，并发现 `QuotaAdjustModal.vue:130-131` 与 `App.vue:344` 两处额外术语偏差。
- **Round 3 (User Calibration Review)**: 按用户“不过度高大上、保留完整平台使用方法、详略得当、凸显可靠/可用/易用”校准方案，Codex 给出 `NEEDS_TRIM` 并收束三条关键调整（两版本均提交建档、计量前移与技术探针归加演、锁定“一家新单位 + `WO-JS-0186` + 请求 ID”贯穿主线与瘦身 6 项 Demo 改造）。用户确认后启动实施。

---

## 7. Implementation `split-verify` Closure (Rounds 1–5)

| 轮次 | 结论 | 关键进展 |
|---|---|---|
| R1 | `R27_VERDICT: BLOCK \| P0: 0, P1: 10, P2: 10` | 检出并发竞态、双表权限快照、X-Ray 越权过滤、幂等建档、RLS 严格校验与响应体解析等 10 项 P1。 |
| R2 | `R27_VERDICT: BLOCK \| P0: 0, P1: 7, P2: 9` | 收口 `P1-01`、`P1-06`、`P1-08` 与 `P2-01`。 |
| R3 | `R27_VERDICT: BLOCK \| P0: 0, P1: 6, P2: 8` | 确认 `P1-03` 方案、`P2-03`、指定截图与手册 `v0.2`（`BAN 0 处，soft 0 处`）全部通过。 |
| R4 | `R27_VERDICT: BLOCK \| P0: 0, P1: 3, P2: 0` | 收口 `P1-02`（单条 SQL 快照）、`P1-09`（65 组异常 RLS 模拟）、`P1-10`（HTTP 200 限定与复算横幅），以及 24/24 E2E v4 与 Edge v4 截图 `04`/`06`；仅余 `P1-04`、`P1-05`、`P1-07` 三处前端边界。 |
| R5 | **`R27_VERDICT: PASS \| P0: 0, P1: 0, P2: 0`** | 修复 `App.vue` 默认捕获 `authSeq` 并递增 `meSeq`、`DemoToolsModal.vue` 严格校验 `typeof rawDetail === 'string'`、`CreateTenantWizardModal.vue` 增加 `polling`/`pollExhausted` 与定时器清理；重建 `index-C-2SG0r2.js` 部署至 `gpu04`（后端 `PID=2119811` 未重启），Edge v5 复排全过（`request_id=f52e6c1db3`）后终审通过。 |

> [!NOTE]
> `R27_VERDICT: PASS | P0: 0, P1: 0, P2: 0` 针对 R5 聚焦范围（`P1-04`、`P1-05`、`P1-07`）；此前 R1–R3 已记录的 8 项非阻断展示级小改进（失焦重复预检、卸载中止、非 HTTPS 自动复制剪贴板回退提示等）留作后续迭代参考，不影响当前汇报与演示可靠性。
