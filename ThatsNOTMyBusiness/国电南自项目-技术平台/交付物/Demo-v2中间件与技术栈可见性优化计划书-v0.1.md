# Demo v2 中间件与技术栈可见性优化计划书（v0.1 · Round 30）

> **目标背景**：为回应用户对“汇报时避免空中楼阁、验证方案可开发与可实现性”的核心关切，本轮在不增加新业务菜单、不改变服务目录和既有计费/依赖规则的前提下，完成**讲解手册 `v0.2` 技术组件速查补齐 + 原型自然体现中间件与平台关系 + 4 处现存真实缺陷修复**。

## 一、设计原则与冻结边界

1. **用连续的工程因果替代静态名词堆砌**：切换隔离档位（`L1 ↔ L2`）时资源与隔离方案随之联动变化 → 开通完成后在租户详情页核验真实 PostgreSQL Schema 与按 10 位 `tenant_id` 派生的方案映射 → 发起业务请求时通过「演示工具」与「请求追踪」现场验证拦截与隔离。
2. **严守“真实核验 vs 方案映射”诚实边界**：
   - 基线 10 个租户中，3 家一级省公司不建业务 Schema，7 家二级业务租户真实建有 `t_<tenant_id>` 与双表 `FORCE RLS`；
   - 靖江独立电厂（L2）初始化了 `t_js01ip0001`，但未订购工单/设备服务且无样本，未部署真实独立数据库实例；
   - L3 当前仅复用区域 L2 池做容量预检，未接入独立物理集群或 `vCluster 0.37 LTS`；
   - 数据库对象状态一律由后端只读查询 `pg_catalog` 返回，前端不得凭字符串猜测。
3. **主方案口径严格对齐**：严禁引入主方案未采用的组件名（如 `Kafka`、`RabbitMQ`、`Nginx`、`MinIO`）；`PostgreSQL 16.4` 仅标注为原型验证底座，生产关系数据库选型为达梦 DM8 / 人大金仓 KingbaseES V9。
4. **冻结边界**：主方案 `.docx` 与 5 张配图、`v0.1` 历史手册、历史 `.cowork/`、历史交接记录、v1 `tenant_platform` 库与只增审计库 `tenant_audit` 历史数据均保持冻结不动；不覆盖存量库运行期配额或资源池容量；不提交 Git。

## 二、核心改动范围

### 1. 后端实时目录核验与只读接口
- `demo/backend/app/models_sql.py`：
  - 新增 `inspect_tenant_db_metadata(cur, tenant_id)`（只读 `pg_catalog.pg_namespace` / `pg_class` / `pg_policy`，区分 8 种真实状态，严禁读取业务表行数据或复用 `run_rls_self_check()`）。
  - 新增 `build_tenant_resource_bindings(cur, tenant_id)`（严格治理元数据白名单，区分一级省公司「省内资源分配」与二级租户「原型实时核验 + 5 项设计方案隔离映射」）。
- `demo/backend/app/main.py`：新增 `GET /admin/api/tenants/{tenant_id}/resource-bindings`（沿用 `require_admin_ctx(request, require_write=False)`，平台超管与只读安全审计员均可访问，不膨胀 `/admin/api/overview`）。
- `demo/backend/app/onboarding.py`：`get_onboarding_progress` 追加轻量 `db_verification` 字段，保留 6 步底座模拟流水不变。
- `demo/backend/app/governance.py` & `demo/backend/app/security.py`：修正模拟运维回调事件文案（不暗示真实建出独立库实例）；将拒绝轨迹 `db_layer` 的「未抵达数据库」收紧为「未访问目标业务数据，拒绝事件已记入审计库」。

### 2. 前端 4 处自然落点与现存缺陷修复
- `AdminTenants.vue` & `TenantDetailDrawer.vue`：修复一级省公司误标「独立自管（L2 自主管控）」缺陷；修复详情抽屉切换竞态（`watch([open, tenant_id])` + `loadSeq`/`bindSeq` + 清空旧数据）。
- `TenantDetailDrawer.vue`：新增第 4 页签「基础资源与隔离」（一级展示省内资源分配；二级分离「原型实时核验」与「设计方案隔离映射」两卡）；事件区给模拟运维回调补标「模拟」。
- `CreateTenantWizardModal.vue`：第 2 步三条校验行下方新增默认折叠的「预计隔离方案」（仅预检通过时展示，按 `resulting_tier` 动态渲染 4 行简表，不挤坏 `1280×800`）；第 3 步按 `db_verification` 动态展示 Schema 初始化结果并增加轮询上限（最多 30 次）。
- `AdminQuotas.vue`：修正副标题（区分新建拦截与存量调额转运维），每张资源池卡片仅补 1 句纯计算层隔离说明（由 `tier_scope` 派生，不依赖存量库 `description`）。
- `XrayDrawer.vue`：修复空 PID 误显「其他单位使用中」（按 `occupied_by_other` 判断，关闭/失败清空 `mainPid` 与 `modeB`），顶部增 1 行克制底注交代原型运行底座与生产对应组件。

### 3. 文档同步
- `交付物/多租户平台原型系统实战演示讲解手册-v0.2.md`：
  - 新增 **附录 C｜核心技术组件、平台职责与租户隔离速查表**（18 项，与主方案精确版本一致）；
  - 同步更新附录 A、附录 B；
  - 第四章完整版补两段短口播（第 2 步约 15 秒 + 建档后详情约 20 秒）；
  - 第五章新增 **加演 F｜四川 L1 ↔ L2 仅预检对照（不提交，须排在加演 B 之前）**。
- `demo/README.md`：将“每租户独立 Schema + 双表”收紧为“二级业务租户独立 Schema + 双表”，补充 `/resource-bindings` 接口说明。

## 三、五层验收标准

1. **静态编译与词表门禁**：`py_compile`、`npm run build`、扩展禁词扫描 `HARD_BANNED_HITS=0`、`tools/wording_scan.py` 零 `BAN` 项。
2. **既有 24 组 E2E 全回归**：`verify_e2e_v2.py` 全通过，保留全部既有契约与 `授权=2/空上下文=0`、`授权=3/空上下文=0` 等断言。
3. **8 组新增专项与双分辨率 Edge 实机回归（`1440×900` & `1280×800`）**：涵盖一级省公司、L1 江苏新能源、L2 靖江空样本、四川 L1↔L2 预检联动与设备档案隔离拦截、快速切换抽屉防串数据、审计员 `200` / 业务端 `403`、模式 B 无权限用户请求追踪文案及全视角 `0px` 溢出/对齐核验。
4. **Codex 独立只读 `split-verify` 终审**：输出 `R30_VERDICT: PASS | P0: 0, P1: 0`。
5. **留痕闭环**：补全 `.cowork/` 第 4 节、登记 Round 30 里程碑交接（`check --evidence` 退出码 `0`）、更新 `walkthrough.md` 并恢复本地 `18090` SSH 隧道。
