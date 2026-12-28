# Demo v2 企业级控制台升级联合设计 — Codex Cowork Verdict

| Field | Value |
|---|---|
| **Date** | `2026-12-27` |
| **Mode & Tier** | `co-design` · `Standard` (2 Parallel Tracks + Round 2 Convergence) |
| **Domain Profile** | Enterprise Multi-Tenant Console UX & Cloud-Native Prototype Architecture |
| **Target Scope** | `demo/backend/app/`、`demo/frontend/src/`、`demo/scripts/`、`demo/README.md` |
| **Models & Reasoning** | Antigravity Coordinator × Codex (`reasoning_effort=max` Round 1, `high` Round 2, `-Sandbox read-only -Ephemeral`) |
| **Rounds & Status** | `6` round(s) · `CONVERGED` (Rounds 1–2 `co-design` + Rounds 3–6 `split-verify` → **`DEMO_V2_VERDICT: PASS`, `P0: 0, P1: 0, P2: 0`**) |

---

## 1. Executive Verdict

**结论：方案完成两轮联合设计与契约收口，正式进入 M0–M3 实施阶段。** 蓝图在保留四项不可压缩真实能力（网关防线与 429/冻结、PostgreSQL 16 `FORCE RLS` 与动态脱敏、模式 B 真实独立子进程零 GPU、独立只增审计库 SHA-256 链）的前提下，完成双门户 7+5 左侧目录导航、通用 Modal/Drawer 与 3 步建档向导、江苏/山东/四川真实省份基线、11 项服务目录、实时 DB 驱动授权与 `tenant_platform_v2` 旁路零损迁移。

---

## 2. P0 / P1 Resolution Table

| ID | Sev | Issue | Resolution |
|---|---|---|---|
| `C-P0-1` | `P0` | 拆分 `svc-portal` 与 `svc-todo` 必选服务后与 L2/L3 校验冲突 | 统一按 `is_mandatory` 识别并在阶段一就绪；L2/L3 仍严禁共享业务应用（`svc-maint`/`svc-asset`/`svc-defects`） |
| `C-P0-2` | `P0` | 动态授权若只改 `require_portal_ctx` 会导致 `/me`、换签、透视与工作台不一致 | 共用单一 `resolve_effective_authz()`；所有角色显式白名单，默认拒绝未知角色与空权限；`login-as` 严格限制 `is_demo_preset=TRUE` |
| `C-P0-3` | `P0` | 同域 Cookie 与免重登权限演示冲突及隐式自动提权 | 清除解锁、初始化与点击导航三处隐式提权；`2→4→2` 验证使用双独立 CookieJar/浏览器上下文保持被测成员 JWT 不变 |
| `C-P0-4` | `P0` | 服务依赖重复预占、并发审批超配与重型回调绕过配额 | 统一去重公式（`必选 ∪ 选配 ∪ 递归依赖`），固定锁顺序校验父租户与资源池；审批与运维回调幂等且不得绕过父级余额 |
| `C-P0-5` | `P0` | 遗漏 `DEMO_PLATFORM_DB` 时启动初始化可能误写 v1 旧库 | 在任何 DDL、种子与重置前强制校验 `current_database() == 'tenant_platform_v2'`；`democtl.sh` 拆分 PG 启动与逻辑库初始化 |
| `C-P1-1..6` | `P1` | 深层刷新路由、依赖顺序开通、重型 `PendingOps`、4 字段口径分离、`次/10秒` 单位、历史审计先筛后分页 | 全部纳入 M1/M2 契约；`reset_demo_business_data()` 同时恢复基线订购、成员授权并保留 `reserved_tenant_ids` |

---

## 3. Anti-Overengineering Pruning Confirmed

- 前端不引入外部 UI/图表库或 CDN，仅复用 1 个通用 Modal、1 个通用 Drawer、1 个向导与内联 SVG 微组件。
- 后端不建设通用工作流引擎、WebSocket 或独立 `audit_outbox` 后台守护线程；仅增 1 张统一变更申请表 `tenant_change_request` 与 1 张真实业务 RLS 表 `equipment_assets`。
- 限流演练改由 `u-expert` 顺序切换并加 App 层互斥锁，不建后端独立模拟会话引擎。

---

## 4. Implementation & Multi-Round `split-verify` Audit (Rounds 3–6)

| Round | Verdict | Open Defects | Key Actions Taken |
| :--- | :--- | :--- | :--- |
| **Round 3** | `NEEDS_REVISION` | `P0: 3, P1: 15+, P2: 7` | 修复新建自管租户误授权父级、重型服务重试直跳 `Ready`、强隔离回退共享池与超配；补齐 `pool-sd-l2`/`pool-sc-l2`（共 6 池）、固定锁顺序、空授权默认拒绝、工单乐观锁、配额模板字段 `api_window_limit`、调额弹窗 `immediate` 初始化、`democtl.sh` 边界校验与 `audit_db` 护栏 |
| **Round 4** | `NEEDS_REVISION` | `P0: 0, P1: 6, P2: 4` | 原 3 项 P0 全部关闭；继续修复普通重启覆盖运行态、否决条件租户禁降档 L3、`PendingOps` 订阅版本绑定与退订作废（含 `Cancelled` 约束迁移）、基线成员授权一致性、模式 B `last_result` 权限裁剪、`democtl.sh` 启动 PID 保护与 `postgres.log` 预设 600 |
| **Round 5** | `NEEDS_REVISION` | `P0: 0, P1: 2, P2: 0` | `P1-R2/R4/R5/R6` 及全部 P2 关闭；补齐 `quota_template`/`demo_users` 的 `force_reset` 保护，以及拒绝无 `subscription_version` 的旧运维单回调（`409`）并扩展退订后重购 E2E |
| **Round 6** | **`PASS`** | **`P0: 0, P1: 0, P2: 0`** | `P1-R1` 与 `P1-R3` 彻底关闭；`gpu04`（PID `1653582`）实测重启保留、20 组增强版 E2E 全过（`842` 审计事件）、直连 PG `WITH_CHECK_BLOCKED_OK: 42501`、v1 `tenant_platform` 6 租户无损、无头 Edge `[B1]`–`[B11]` 全过 |
