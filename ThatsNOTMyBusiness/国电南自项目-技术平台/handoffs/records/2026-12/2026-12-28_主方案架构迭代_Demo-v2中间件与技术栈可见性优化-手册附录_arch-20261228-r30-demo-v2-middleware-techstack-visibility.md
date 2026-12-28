<!-- handoff-v1 {"artifacts":[{"mutability":"mutable","path":"交付物/Demo-v2中间件与技术栈可见性优化计划书-v0.1.md","role":"report","sha256":"60e59d5a1ed9b5526786b7f4a765a55ed7317cc7896fb26a23015834a943836a","size":6101},{"mutability":"mutable","path":".cowork/2026-12-28_demo-v2-middleware-techstack-visibility_codex-cowork.md","role":"report","sha256":"aa1e93f63c73c02e00c27daa5b5e4fe8380542dff66b999795f8c0de29798f18","size":6683},{"mutability":"mutable","path":"交付物/多租户平台原型系统实战演示讲解手册-v0.2.md","role":"deliverable","sha256":"0e79cf4651bdf48dc725f47576cfadc2cfd12d3e268db8aff18a358aec6b4b0e","size":39437},{"mutability":"mutable","path":"demo/README.md","role":"deliverable","sha256":"5229110135ddd63d01726099d4a21424638a8d86df867bfe625e785fb81aac7f","size":13760},{"mutability":"mutable","path":"demo/backend/app/models_sql.py","role":"repro-script","sha256":"0166b89786257147f48429172d1991a89e08ea67ffca211ada1d5e602f8a1cc4","size":75959},{"mutability":"mutable","path":"demo/backend/app/main.py","role":"repro-script","sha256":"5e0dc94aa08731c940f5b4f35d3d12b4deadda832e0e6073314ec6998d3c8d77","size":69124},{"mutability":"mutable","path":"demo/backend/app/onboarding.py","role":"repro-script","sha256":"c5202b5e36c33a6430b725f74ac213f73e408a8cc7916ad485a55f423c2eff47","size":44142},{"mutability":"mutable","path":"demo/backend/app/governance.py","role":"repro-script","sha256":"db53bd9f80f282eb28f0afb2398feb4777be459fe11a4f1c0ea41d4e3c230fe2","size":42313},{"mutability":"mutable","path":"demo/backend/app/security.py","role":"repro-script","sha256":"d102fd1738213d7f29140dfc7ef58e206a732c0e263159bd8b4a120384ede64b","size":24605},{"mutability":"mutable","path":"demo/frontend/src/views/admin/TenantDetailDrawer.vue","role":"repro-script","sha256":"2f99fd8c219313882b9f7b54b8e0113d999a2f488186d1cc2ede7ce104f44f47","size":18643},{"mutability":"mutable","path":"demo/frontend/src/views/admin/CreateTenantWizardModal.vue","role":"repro-script","sha256":"315ad14d7e92a94e784a70070be4fa20abb2aefad6beea940ff2e35e8986ff3c","size":37103},{"mutability":"mutable","path":"demo/frontend/src/views/admin/AdminQuotas.vue","role":"repro-script","sha256":"e04b42e7fa38bafb31012687086fd1ed312f1902613cdc2d857ffc7e67d658d7","size":7676},{"mutability":"mutable","path":"demo/frontend/src/views/admin/AdminTenants.vue","role":"repro-script","sha256":"f7f1f41f1f488f2416562a1c990e01df5147b1db220f51b78a30b66ce08be3cc","size":9197},{"mutability":"mutable","path":"demo/frontend/src/components/XrayDrawer.vue","role":"repro-script","sha256":"81a31e4094f1e24c5ccebe7c1a0d05755087c9d90eada9430370ad49583a1fd4","size":4720}],"event":"2026-12-28","id":"arch-20261228-r30-demo-v2-middleware-techstack-visibility","kind":"live","open_items":[{"blocking":true,"id":"DOC-WORD-TOC","owner":"用户","status":"open","summary":"在 Microsoft Word 中打开主方案更新目录域（Ctrl+A 后按 F9，目录项应由 29 项刷新至 33 项），目视核查新版图 1、扩展为 4 列的表 9 以及新增第八章与表 11 的分页排版","trigger":"对外发审前"},{"blocking":true,"id":"GIT-PORTABLE-COMMIT","owner":"用户授权后执行","status":"open","summary":"待核查并将 1221/1225/1227 变更、demo/ v2 源码与交接记录纳入 Git，同时解耦 verify_v5.py 对临时布局目录及旧图 1 尺寸的依赖","trigger":"换机或归档前"},{"blocking":false,"id":"DEMO-NONBLOCKING-RISKS","owner":"后续演进","status":"deferred","summary":"保留的非阻断演示风险：极端并发下阶段二异步回调与冻结竞态（租户级拦截仍有效）、E2E 模式 B 审计断言未限定当轮序号、以及少量极端网络中断分支，升级试点服务前按需补强","trigger":"从演示原型升级为试点服务前"},{"blocking":false,"id":"ARCH-ABC-INVENTORY","owner":"业务方与接入团队","status":"deferred","summary":"既有业务子系统、集团既有独立业务系统与外部应用的模式 A/B/C 归属（含模式 C 跳转/代理方式）盘点后录入 service_catalog_item","trigger":"子系统接入盘点阶段"},{"blocking":false,"id":"ARCH-KMS-CHOICE","owner":"架构与安全团队","status":"deferred","summary":"K8s Secret 与平台密钥托管服务的现场具体产品选型与对接口径","trigger":"详细设计与部署阶段"},{"blocking":false,"id":"ARCH-PENDING-COMP","owner":"研发团队","status":"deferred","summary":"阶段一开通失败退回 Pending 及先写库后触发编排的补偿细节（当前沿用现行架构口径）","trigger":"控制面实现阶段"},{"blocking":false,"id":"FIG4-THREE-TBD","owner":"架构师","status":"open","summary":"核对图 4 任务书遗留的 3 项架构师确认事项（数据域绑定执行主体等）是否已随 v5 定稿关闭","trigger":"下次图 4 迭代或评审确认时"},{"blocking":false,"id":"ARCHIVE-WITH-MIGRATIONS","owner":"用户授权后执行","status":"deferred","summary":"归档 1219/1220/1221/1225/1227 过程副本前须同步写入 handoffs/migrations.json，避免打断历史记录校验","trigger":"决定清理过程副本时"},{"blocking":false,"id":"FIG6-CH7-TOPO-OPTIONAL","owner":"用户决策","status":"deferred","summary":"第六至八章默认不硬加图；若面向集团或省公司领导及运维评审，优先仅在第七章（一）补 1 张轻量《集团—区域—场站三级部署拓扑图》","trigger":"准备领导或运维专项评审前"}],"parents":["arch-20261228-r29-demo-v2-ux-alignment-copy-polish"],"recorded":"2026-12-28T20:28:48+08:00","resolved_items":[],"roles":{"author":"antigravity","executor":"antigravity","reviewer":"codex gpt-6.3-astra (ultra, co-design R1/R2 + split-verify R1/R2)","verification":"49-file banned/component scan (0 hits) + 24-group E2E (2964 audit events) + dual-viewport Edge C1-C8 & P1-01/02/03 checks + Codex R30_VERDICT: PASS (P0:0, P1:0, P2:2)"},"sources":["交付物/多租户平台架构设计方案.docx","交付物/多租户平台原型系统实战演示讲解手册-v0.1.md","tools/wording_scan.py","session:2026-12-28 用户确认采取方案 2（手册速查表 + 原型自然体现中间件与平台关系），强调验证可开发可实现性并同意实施计划"],"status":"待Word核验与收尾","summary":"围绕避免空中楼阁与验证可开发可实现性，完成讲解手册 v0.2 新增附录 C 18 项技术组件速查表（与主方案精确版本一致）及加演 F（四川 L1/L2 仅预检对照），在 Demo v2 落地 4 处克制自然落点（租户详情第 4 页签基础资源与隔离、向导第 2 步折叠预计隔离方案、配额池卡计算层说明、请求追踪运行底座底注），新增治理表与 pg_catalog 只读核验接口 /resource-bindings，并修复 4 项现存缺陷与 R1 检出 3 项 P1/4 项 P2，经 Codex R2 终审收口（R30_VERDICT: PASS，P0: 0，P1: 0，P2: 2）。","task":"主方案架构迭代","title":"Demo v2中间件与技术栈可见性优化、手册附录C及Codex R2终审PASS收口"} -->
# Demo v2中间件与技术栈可见性优化、手册附录C及Codex R2终审PASS收口

**主方案架构迭代** · 待Word核验与收尾 · 当次 · [返回索引](../../README.md)

事件 2026-12-28　记录 2026-12-28T20:28:48+08:00

围绕避免空中楼阁与验证可开发可实现性，完成讲解手册 v0.2 新增附录 C 18 项技术组件速查表（与主方案精确版本一致）及加演 F（四川 L1/L2 仅预检对照），在 Demo v2 落地 4 处克制自然落点（租户详情第 4 页签基础资源与隔离、向导第 2 步折叠预计隔离方案、配额池卡计算层说明、请求追踪运行底座底注），新增治理表与 pg_catalog 只读核验接口 /resource-bindings，并修复 4 项现存缺陷与 R1 检出 3 项 P1/4 项 P2，经 Codex R2 终审收口（R30_VERDICT: PASS，P0: 0，P1: 0，P2: 2）。

前序　[Demo v2布局对齐、交互清晰度、去AI味文案打磨及Codex R2终审PASS收口](2026-12-28_主方案架构迭代_Demo-v2布局对齐-交互清晰度-去AI味文案_arch-20261228-r29-demo-v2-ux-alignment-copy-polish.md)

角色　author: antigravity · executor: antigravity · reviewer: codex gpt-6.3-astra (ultra, co-design R1/R2 + split-verify R1/R2) · verification: 49-file banned/component scan (0 hits) + 24-group E2E (2964 audit events) + dual-viewport Edge C1-C8 & P1-01/02/03 checks + Codex R30_VERDICT: PASS (P0:0, P1:0, P2:2)

## 本次增量

完成 Round 30 方案 2 实施与 Codex 终审闭环：1）后端新增只读系统目录核验 inspect_tenant_db_metadata（SAVEPOINT 安全回滚，区分 8 种真实状态，异常返回 None/未知）与白名单治理视图 build_tenant_resource_bindings，新增 GET /admin/api/tenants/{tenant_id}/resource-bindings（平台超管与只读审计员可读，零业务行/凭据），/progress 追加 db_verification；修正 governance.py 模拟运维回调文案与 security.py 三处拒绝轨迹 db_layer；2）前端新增租户详情第 4 页签「基础资源与隔离」（一级省内资源分配；二级实时核验 + L0-L3 五项方案映射，冻结态显示「已暂停（租户冻结）」，物理 L3 强制禁用 vCluster），向导第 2 步增加默认折叠「预计隔离方案」（严格随 resulting_tier 与 veto_flags 联动，30 次轮询上限覆盖失败重试），配额池卡补计算层说明并修 L60 副标题，请求追踪修空 PID 误判并补底座底注，同时修复一级省公司误标「独立自管」及详情抽屉切换竞态；3）讲解手册 v0.2 新增附录 C（18 项组件精确版本速查表）、同步附录 A/B、补 2 段完整版口播并新增「加演 F｜四川 L1/L2 仅预检对照」，README 收紧 Schema 范围与只读接口说明。Codex R1 返回 FAIL（P0:0, P1:3, P2:4），全部修复复测后 R2 返回 R30_VERDICT: PASS，P0: 0，P1: 0，P2: 2。主方案 .docx 与 5 图、v0.1 手册、历史 .cowork/交接记录及只增审计库 tenant_audit 均冻结未改。

## 截至本阶段的任务状态

gpu04（127.0.0.1:18090，后端 PID=2419937，前端 index-FMI9OKk1.js 297823B / index-D38G4hMv.css 18884B，backup-r29/ 已留存）运行干净 10 租户基线（38/48 核，mode_b_running=false，gpu_disabled=true，biz_role_super=false，biz_role_bypassrls=false），本机 SSH 隧道 task-2615 已重建在线。49 文件禁词与禁用组件名扫描 0 命中；24 组 E2E 全过（2964 审计事件）；双分辨率 Edge C1-C8 及 P1-01/02/03 专项全过；Codex R2 终审 PASS（保留 2 项非阻断 P2：P2-05 混合订购状态提示可进一步细化、P2-06 跨租户重试回调触发列表刷新时会重置另一打开抽屉的页签但无数据串显）。工作区未提交 Git。

## 下一步与验收

1. 通过本机 http://127.0.0.1:18090/admin/ 对照 交付物/多租户平台原型系统实战演示讲解手册-v0.2.md（特别是附录 C 与加演 F）验收演示。2. 按 DOC-WORD-TOC 在 Microsoft Word 中更新主方案目录域并目视核查分页排版。3. 经用户授权后按 GIT-PORTABLE-COMMIT 提交 Git。

## 依据

- [多租户平台架构设计方案.docx](../../../交付物/多租户平台架构设计方案.docx)
- [多租户平台原型系统实战演示讲解手册-v0.1.md](../../../交付物/多租户平台原型系统实战演示讲解手册-v0.1.md)
- [wording_scan.py](../../../tools/wording_scan.py)
- 会话证据　2026-12-28 用户确认采取方案 2（手册速查表 + 原型自然体现中间件与平台关系），强调验证可开发可实现性并同意实施计划

## 产出与快照

| 路径 | 角色 | 可变性 | 大小 | SHA256 |
|---|---|---|---|---|
| [Demo-v2中间件与技术栈可见性优化计划书-v0.1.md](../../../交付物/Demo-v2中间件与技术栈可见性优化计划书-v0.1.md) | report | mutable | 6101 | 60e59d5a1ed9 |
| [2026-12-28_demo-v2-middleware-techstack-visibility_codex-cowork.md](../../../.cowork/2026-12-28_demo-v2-middleware-techstack-visibility_codex-cowork.md) | report | mutable | 6683 | aa1e93f63c73 |
| [多租户平台原型系统实战演示讲解手册-v0.2.md](../../../交付物/多租户平台原型系统实战演示讲解手册-v0.2.md) | deliverable | mutable | 39437 | 0e79cf4651bd |
| [README.md](../../../demo/README.md) | deliverable | mutable | 13760 | 5229110135dd |
| [models_sql.py](../../../demo/backend/app/models_sql.py) | repro-script | mutable | 75959 | 0166b8978625 |
| [main.py](../../../demo/backend/app/main.py) | repro-script | mutable | 69124 | 5e0dc94aa087 |
| [onboarding.py](../../../demo/backend/app/onboarding.py) | repro-script | mutable | 44142 | c5202b5e36c3 |
| [governance.py](../../../demo/backend/app/governance.py) | repro-script | mutable | 42313 | db53bd9f80f2 |
| [security.py](../../../demo/backend/app/security.py) | repro-script | mutable | 24605 | d102fd173821 |
| [TenantDetailDrawer.vue](../../../demo/frontend/src/views/admin/TenantDetailDrawer.vue) | repro-script | mutable | 18643 | 2f99fd8c2193 |
| [CreateTenantWizardModal.vue](../../../demo/frontend/src/views/admin/CreateTenantWizardModal.vue) | repro-script | mutable | 37103 | 315ad14d7e92 |
| [AdminQuotas.vue](../../../demo/frontend/src/views/admin/AdminQuotas.vue) | repro-script | mutable | 7676 | e04b42e7fa38 |
| [AdminTenants.vue](../../../demo/frontend/src/views/admin/AdminTenants.vue) | repro-script | mutable | 9197 | f7f1f41f1f48 |
| [XrayDrawer.vue](../../../demo/frontend/src/components/XrayDrawer.vue) | repro-script | mutable | 4720 | 81a31e4094f1 |

## 未决与已关闭事项

### 未决事项

- `DOC-WORD-TOC` [open · 阻塞] 在 Microsoft Word 中打开主方案更新目录域（Ctrl+A 后按 F9，目录项应由 29 项刷新至 33 项），目视核查新版图 1、扩展为 4 列的表 9 以及新增第八章与表 11 的分页排版（责任方：用户；触发：对外发审前）
- `GIT-PORTABLE-COMMIT` [open · 阻塞] 待核查并将 1221/1225/1227 变更、demo/ v2 源码与交接记录纳入 Git，同时解耦 verify_v5.py 对临时布局目录及旧图 1 尺寸的依赖（责任方：用户授权后执行；触发：换机或归档前）
- `DEMO-NONBLOCKING-RISKS` [deferred · 非阻塞] 保留的非阻断演示风险：极端并发下阶段二异步回调与冻结竞态（租户级拦截仍有效）、E2E 模式 B 审计断言未限定当轮序号、以及少量极端网络中断分支，升级试点服务前按需补强（责任方：后续演进；触发：从演示原型升级为试点服务前）
- `ARCH-ABC-INVENTORY` [deferred · 非阻塞] 既有业务子系统、集团既有独立业务系统与外部应用的模式 A/B/C 归属（含模式 C 跳转/代理方式）盘点后录入 service_catalog_item（责任方：业务方与接入团队；触发：子系统接入盘点阶段）
- `ARCH-KMS-CHOICE` [deferred · 非阻塞] K8s Secret 与平台密钥托管服务的现场具体产品选型与对接口径（责任方：架构与安全团队；触发：详细设计与部署阶段）
- `ARCH-PENDING-COMP` [deferred · 非阻塞] 阶段一开通失败退回 Pending 及先写库后触发编排的补偿细节（当前沿用现行架构口径）（责任方：研发团队；触发：控制面实现阶段）
- `FIG4-THREE-TBD` [open · 非阻塞] 核对图 4 任务书遗留的 3 项架构师确认事项（数据域绑定执行主体等）是否已随 v5 定稿关闭（责任方：架构师；触发：下次图 4 迭代或评审确认时）
- `ARCHIVE-WITH-MIGRATIONS` [deferred · 非阻塞] 归档 1219/1220/1221/1225/1227 过程副本前须同步写入 handoffs/migrations.json，避免打断历史记录校验（责任方：用户授权后执行；触发：决定清理过程副本时）
- `FIG6-CH7-TOPO-OPTIONAL` [deferred · 非阻塞] 第六至八章默认不硬加图；若面向集团或省公司领导及运维评审，优先仅在第七章（一）补 1 张轻量《集团—区域—场站三级部署拓扑图》（责任方：用户决策；触发：准备领导或运维专项评审前）
