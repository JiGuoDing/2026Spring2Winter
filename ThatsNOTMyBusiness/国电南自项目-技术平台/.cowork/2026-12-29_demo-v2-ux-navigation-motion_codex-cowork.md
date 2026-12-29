# Codex Cowork Decision Record — Demo v2 交互动效、向导稳态、导航体验与工单详情优化（Round 34）

- **Date**: 2026-12-29
- **Mode**: `co-design` + `split-verify`
- **Status**: `CLOSED (PASS)`（已完成 Round 1/2 方案收敛、全量实施、Gate 1–4 实测及 Round 3A/3B/3D/3E 分轨终审，最终结论 `R34_VERDICT: PASS | P0: 0, P1: 0`）
- **Codex Invocation**: `invoke-codex.ps1 -Mode exec -Sandbox read-only -Ephemeral`（继承 `config.toml` 推理配置）
- **Scope**:
  - Frontend: `demo/frontend/src/`（`tokens.css`、`style.css`、`Modal.vue`、`Drawer.vue`、`AppSelect.vue`、`App.vue`、`CreateTenantWizardModal.vue`、`AdminQuotas.vue`、`AdminOverview.vue`、`AdminMetering.vue`、`AdminTenants.vue`、`QuotaAdjustModal.vue`、`TenantMembers.vue`、`TenantWorkOrders.vue`）
  - Backend: `demo/backend/app/`（`models_sql.py`、`mode_a.py`、`onboarding.py`、`governance.py`、`main.py`）
  - Manual & Scripts: `交付物/多租户平台原型系统实战演示讲解手册-v0.2.md`、`demo/scripts/verify_e2e_v2.py`、`demo/scripts/verify_browser_r34_ux.mjs`

## 1. Round 1 — Parallel Divergence
- **Track A（前端交互、导航、动效与 AppSelect）**：完成 `Modal` 固定壳体、第 1 步常驻定高说明区、第 2 步诊断区驻留、统一上下文返回栏与面包屑、工单双 `<tr>` 平滑展开与 `AppSelect.vue` 替换方案设计。
- **Track B（后端演进、并发竞态与回归红队）**：识别出阶段二提前置 `Active` 导致的冻结竞态、重置与在途开通任务竞态、存量动态租户 `description` 迁移遗漏风险、`expected_version` 乐观锁缺失及跨租户 `popstate` 并发 Cookie 竞态。

## 2. Round 2 — Convergence Decisions (`CONVERGED`)

| 争议 | 裁决 | 最终决定与依据 |
|---|---|---|
| P0-1 服务开通节奏 | `SYNTHESIZE` | 否决前端缓播，采用后端两段事务真实推进（阶段一 `6×0.28s`，阶段二事务外 `0.75s`，默认 6 项纯等待 `4.68s`）；前端按 `expanded_services` 预填顺序，`500ms` 轮询上限 `60` 次；开通期间禁用底部按钮显示「开通中…」，全部落定后启用「完成」，`×` 随时可关；轮询耗尽改为「刷新进度」。 |
| P0-2 工单流转与迁移 | `CONSENSUS` | 末列「操作」仅保留「详情 / 收起」，流转按钮移入展开详情内并必经二次确认；后端支持可选 `expected_version` 乐观锁（不一致返回 `409`）；`description` 覆盖新建表、启动全量存量二级 Schema、重置 9 条条件回填三路径；成功后原地替换保持展开。现有 E2E、13 份 `.mjs` 与 `v0.2` 手册均无行内流转依赖。 |
| P0-3 导航与串行换签 | `SYNTHESIZE` | 统一导航栏与层级返回；同身份同门户历史栈定位索引差执行 `history.go(delta)`（如 `江苏省公司 → 新能源 → 火电` 返回省公司执行 `history.go(-2)` 并保留前进栈）；登录、换签、历史恢复统一串行队列并在完成后经 `/api/auth/me` 核验；深链接依据 `my_tenants` 实际授权判断省公司入口。 |
| P1-4 向导尺寸、AppSelect 与旧文案 | `SYNTHESIZE` | 固定外框 `940px × min(760px, 90vh)`，下方 `repeat(2, minmax(0, 1fr))`；右栏采用紧凑双行诊断卡（每条 `50px`，预算 `340px / 358px`），隔离明细默认折叠并在右栏局部滚动；替换全部 15 处 `<select>` 并同步更新验证选择器；同步 `models_sql.py` 中 L0/L1/L2/L3 共 8 处已废止的旧版准入表述至主方案第八章口径。 |

## 3. Round 3 — Post-Implementation Split-Verify（已通过）

| 轮次 | 结论 | 关键发现与处置 |
|---|---|---|
| Round 3A | `BLOCK`（P0: 2, P1: 9） | 识别出 `governance.py` 跨层级/跨池锁顺序倒置、`Decimal` 精度与校验顺序、阶段一/二状态流转与冻结拦截、`description` 迁移动态租户、`expected_version` 乐观锁、`App.vue` 会话换签竞态等事项，全部修复。 |
| Round 3B | `BLOCK`（P0: 1, P1: 6） | 确认关闭 `P0-01`、`P1-03`、`P1-04`、`P1-08`；继续修复统一固定加锁顺序（`L1 tenant → region pools ASC → [L2 child tenant] → change_request`）、原始 JSON `Decimal` 解析、脱敏边界与历史栈恢复竞态。 |
| Round 3C | 平台误报中止 | 提示词涉及无关鉴权审计关键词触发外部误报；调整为聚焦范围的中性复核。 |
| Round 3D | `FAIL`（P0: 0, P1: 1） | 除 `P1-01` 外所有 P0/P1 均已确认关闭；补充发现极大/极小指数（如 `1e-999999999999999999`）可能拉高 `ctx.prec`。随即完成 3 处最小修复：`App.vue` 中 `loginAs`/`ensureTenantInner` 在网络或解析异常时先清空本地身份再做序号判断，`onPopState` 将快速返回分支移入空闲判断条件内；`governance.py` 与 `main.py` 在设置 `ctx.prec` 前增加 `abs(exp) > 1000` 保护。 |
| Round 3E | `PASS`（P0: 0, P1: 0） | 经只读逐行核查并执行 100 个时序内存模拟及 Pydantic 2.14.3 极端指数实测，确认 `P1-01` 与极端指数保护全部关闭，未引入新增 P0/P1 缺陷。终审输出：`R34_VERDICT: PASS \| P0: 0, P1: 0`。 |

## 4. Gate 1–4 实测证据

- **Gate 1（`gpu04` 后端全量 E2E，`verify_e2e_v2.py`，PID `2625579`）**：`ALL 26 ENHANCED V2 E2E CHECK GROUPS PASSED.`（含并发跨层级锁 `ip:200/200, ne:200/200, cross:200/200`、29 位小数与 `1e-999999999999999999` 均返回 `400`、`gpu_disabled: true`）。
- **Gate 2（隔离存量库 `t_zzmigtest1` 幂等迁移测试并回滚）**：`GATE2_MIGRATION_TEST_PASS`。
- **Gate 3（双分辨率浏览器 UX 回归，`verify_browser_r34_ux.mjs`）**：`1440×900` 与 `1280×800` 均通过，`15/15 AppSelect`，`consoleErr=0`，`pageErr=0`，跨租户栈 `L1 → NE → TH → Back(-2)→L1 → Fwd→NE → Fwd→TH` 完整保留。
- **Gate 4（视觉截图目检）**：覆盖向导第 1/2/3 步、管理员 B 盐城海上风电返回栏、工单详情展开与流转确认弹窗及用户 A 脱敏视图（`如东海上风电场` 完整显示、`******（已脱敏）` 单行无裁切）。
- **说明**：`gpu04` 终端环境存在代理变量，运行 `democtl.sh` 与本地回环 `curl`/`verify_e2e_v2.py` 时需对 `127.0.0.1` 禁用代理；FastAPI 进程本身启动与运行均正常（本机 SSH 隧道 `task-3196` 直连 `/api/health` 正常）。
