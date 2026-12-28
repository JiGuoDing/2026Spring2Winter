# Round 29：Demo v2 布局对齐、交互 clarity 与全站自然化文案打磨 — Codex Cowork 决策记录

| Field | Value |
|---|---|
| **Date** | `2026-12-28` |
| **Mode & Tier** | `co-design` + `critique-debate` · `Standard`（2 轮收敛） |
| **Domain Profile** | Prototype UX, Layout Engineering & Enterprise Product Copy |
| **Target Scope** | `demo/frontend/src/*`、`demo/backend/app/*`、`demo/README.md`、`交付物/多租户平台原型系统实战演示讲解手册-v0.2.md` |
| **Models & Reasoning** | Antigravity Coordinator × Codex `gpt-6.3-astra`（`reasoning_effort=ultra`，只读冷启动） |
| **Rounds & Status** | 2 轮 · `CONVERGED`（用户确认后启动实施） |

---

## 1. Executive Verdict

经实机 `1440×900` 几何体检（15 个视角/弹窗）与 Codex 双路评审（Track A 产品文案与去 AI 味、Track B 布局对齐与回归红线），定位全站 8 处 `16px` 顶边错位均源自 `style.css` 全局 `.card + .card { margin-top: 16px; }` 误命中横向网格卡片；另有 3 处 `5px` 配对卡头高度差与 4 个缺失基础工具类（33 处引用）。文案方面将内部实现概念替换为面向操作者的自然表达（如「模式 B 独占槽位」→「复算实例运行状态」、「计量与分摊」→「用量与成本」、「设备资产台账」→「设备档案」），同时严守全部协议值与安全校验原文，并修复两处真实功能隐患（管理端防误停并发易主保护、二级租户调额入口漏返 `level` 字段及过期预检失效）。

---

## 2. P0 / P1 Dispute & Discovery Ledger

| ID | Sev | Issue | Key Evidence | Final Call & Status |
|---|---|---|---|---|
| `D1` | `P0` | Mode B 页签命名与范围边界 | `mode_b_manager.py:21–46` 仅管理 `svc-recalc` 独立子进程，不涵盖全部模式 B 服务 | 定稿为「复算实例运行状态」（`AdminSubscriptions`）与「测点复算实例」（总览第 4 卡），新增停止确认弹窗与 `expected_tenant_id`/`expected_pid` 锁内 `409` 防误停校验（`CONSENSUS`） |
| `D2` | `P0` | 8 组 `16px` 卡片错位与 4 个缺失工具类 | `task-2224.log` 实测 7 个视角 8 组顶边差 `16px`；`.mt-1`/`.mb-1`/`.gap-1`/`.items-start` 未定义（33 处） | 删除全局 `.card + .card` 并显式控制抽屉/弹窗间距，补齐 4 个工具类，增加 `.paired-cards` 消除 `5px` 卡头差（`CONSENSUS`） |
| `D3` | `P0` | 二级租户调额入口缺失与过期预检 | `main.py:1088` `/api/quota` 漏查 `level` 字段，`TenantQuotas.vue:67` 条件恒假；`QuotaAdjustModal.vue` 改表不清旧预检 | 补回 `level` 字段并监听 5 个表单项改动立即清空 `preview`；浏览器分别验证管理员B（切入江苏新能源）与管理员C（靖江）均可见（`CONSENSUS`） |
| `D4` | `P1` | 目录名称迁移与存量库字段安全 | `models_sql.py:531–542` 的 UPSERT 同时维护存量库 `provider_platform` 等字段 | 仅改 13 项种子元组中的名称与描述，保留原完整 UPSERT 列集合（`CONSENSUS`） |
| `D5` | `P1` | 业务弹窗状态新鲜度与待办枚举裸露 | `TenantHome.vue` 打开复算弹窗与 409 失败未刷新状态；`mode_a.py:258` 直接拼接 `action_type（decision_class）` | 弹窗打开与失败时自动刷新；待办标题与状态改自然中文映射；故障演练折入次级区并提示影响（`CONSENSUS`） |
| `D6` | `P0` | 文案调整不得误伤协议与安全判定 | `DemoToolsModal.vue` 403/503、`api.ts` 解析失败、`onboarding` 分组、`mode_a` 状态机、`verify_e2e_v2.py` 断言 | 严格冻结协议值与判定原文，仅改展示文案；主方案 `.docx` 与 `v0.1` 手册及历史审计记录保持冻结（`CONSENSUS`） |

---

## 3. Round-by-Round Audit Trail

- **Round 1 (Blind Parallel Tracks A & B)**: Track A 诊断出当前界面混杂产品操作、架构讲解与开发说明，提出全站导航/13 项服务/高频词自然化对照词典与反过度改写护栏；Track B 复核几何体检日志并查出 4 个缺失样式类、3 张裸表滚动缺失、`/api/quota` 漏返 `level` 入口缺陷及 19 处 E2E/安全精确匹配红线。
- **Round 2 (Convergence Review)**: Codex 额外检出 4 项遗漏风险（确认弹窗期间实例易主误停 `409`、复算弹窗打开/失败未刷新、调额表单修改后旧预检未作废、`_seed_catalog` UPSERT 不可缩减列集合），并确认三项命名裁决（`复算实例运行状态`、`数据查询服务`、保留 `配额与资源池`）。全部补入计划后获用户确认启动实施。

---

## 4. Implementation `split-verify` Closure

- **R1 终审（`task-2386`，只读冷启动）**：`R29_VERDICT: BLOCK | P0: 0, P1: 3, P2: 7`。确认协议红线、锁内 409 防误停、`/api/quota` 补返 `level`、13 项服务与 UPSERT 18 列完整保留、主要并排卡片对齐与 47 个文件硬性禁词零命中，同时检出 3 项竞态与提示一致性 P1（`P1-01` 调额预检迟到响应覆盖、`P1-02` 复算弹窗迟到 `load()` 及 409 失败未清状态、`P1-03` 演示工具误称「不影响正常业务操作」）及 7 项非阻断 P2（`P2-01` 缺项防误停快照、`P2-02` 审计筛选栏 35px/32px、`P2-03` 演示工具双列按钮错位 25px、`P2-04` 残留「缺陷统计」「审计治理」、`P2-05/06` 手册加演步骤、`P2-07` README 脚本说明）。
- **修复与部署**：全部修复 3 项 P1 与 7 项 P2（`mode_b_manager.py`、`models_sql.py` 注释、`QuotaAdjustModal.vue`、`TenantHome.vue`、`DemoToolsModal.vue`、`AdminSubscriptions.vue`、`AdminGovernance.vue`、`TenantWorkOrders.vue`、`CreateTenantWizardModal.vue`、`demo/README.md` 与讲解手册 `v0.2`），重建前端产物（`index-CC2kOmPz.js` / `index-D1WMYFlN.css`）并部署至 `gpu04`（`PID=2222547`，`backup-r28/` 留存）。
- **R2 实机复测**：
  - 47 个源码/产物/文档扩展禁词扫描：`SCANNED_FILES=47 HARD_BANNED_HITS=0`；
  - 24 组增强版 E2E（`task-2461.log`）：`ALL 24 ENHANCED V2 E2E CHECK GROUPS PASSED.`（`2604` 审计事件）；
  - 加强版双分辨率 Edge 几何（真实像素差 + 非 `tbody` 审计禁词扫）与竞态/409 回归（`task-2481.log`）：`ALL_R29_R2_CHECKS_PASSED`（`audit-filter` 全 `32px`、`DemoTools` 按钮顶边 `458/458` 与 `408/408` 差值 `0px`、`P2-01` 400/409/200、`P1-01` 丢弃迟到预检、`P1-02a` 延迟 `/todos` 不覆盖、`P1-02b` 真实 409 抢占后清结果并刷新，基线已重置回 10 租户 / `mode_b_running=false`）。
- **R2 聚焦终审（`task-2486`，只读复核）**：**`R29_VERDICT: PASS | P0: 0, P1: 0, P2: 3`**。`P1-01~03` 与 `P2-02~07` 全部核销；保留 3 项低风险非阻断 P2 供后续演进按需处理（`P2-01` 显式传 `{"expected_pid":null}` 未与空体区分、`P2-08` 409 后 `/workspace` 恰逢 503 时旧 PID/按钮残留但后端仍防误停、`P2-09` 既有迟到调额提交响应可能关闭重开的新草稿）。
