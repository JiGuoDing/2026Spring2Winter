<!-- handoff-v1 {"artifacts":[{"mutability":"mutable","path":"demo/backend/app/models_sql.py","role":"repro-script","sha256":"234e1e021b1085c2e9f75eded5be9edb1458cb9e5a4d9b5ab1317b624c1e3042","size":50482},{"mutability":"mutable","path":"demo/frontend/src/components/DemoToolsModal.vue","role":"repro-script","sha256":"d843ae86892cac83a456c485da509205e7a997678efc542ff0e3e636d9b9c8bb","size":23657},{"mutability":"mutable","path":"demo/frontend/src/views/admin/AdminGovernance.vue","role":"repro-script","sha256":"6d6a2b009a07a556cb536d1717c511d18eed62dc19c0d1b829075f029ee1079d","size":14282},{"mutability":"mutable","path":"demo/scripts/verify_e2e_v2.py","role":"repro-script","sha256":"d7262bfbfa79ec27db498d43dd23577c4c838a618f9a68726138a4d105b2c991","size":50959},{"mutability":"mutable","path":"demo/README.md","role":"deliverable","sha256":"72415291b21bc450411a4361054187cb982a9fad8cc33ca498be25ae2b656329","size":12985},{"mutability":"mutable","path":"交付物/多租户平台原型系统实战演示讲解手册-v0.2.md","role":"deliverable","sha256":"b8046b7e5c753cdf707ced4e3b1a7a897eb053a129f9e49a04faccbb952f609c","size":31238}],"event":"2026-12-28","id":"arch-20261228-r28-demo-anonymize-names","kind":"live","open_items":[{"blocking":true,"id":"DOC-WORD-TOC","owner":"用户","status":"open","summary":"在 Microsoft Word 中打开主方案更新目录域（Ctrl+A 后按 F9，目录项应由 29 项刷新至 33 项），目视核查新版图 1、扩展为 4 列的表 9 以及新增第八章与表 11 的分页排版","trigger":"对外发审前"},{"blocking":true,"id":"GIT-PORTABLE-COMMIT","owner":"用户授权后执行","status":"open","summary":"待核查并将 1221/1225/1227 变更、demo/ v2 源码与交接记录纳入 Git，同时解耦 verify_v5.py 对临时布局目录及旧图 1 尺寸的依赖","trigger":"换机或归档前"},{"blocking":false,"id":"DEMO-NONBLOCKING-RISKS","owner":"后续演进","status":"deferred","summary":"保留的非阻断演示风险：极端并发下阶段二异步回调与冻结竞态（租户级拦截仍有效）、E2E 模式 B 审计断言未限定当轮序号、以及少量极端网络中断分支，升级试点服务前按需补强","trigger":"从演示原型升级为试点服务前"},{"blocking":false,"id":"ARCH-ABC-INVENTORY","owner":"业务方与接入团队","status":"deferred","summary":"既有业务子系统、集团既有独立业务系统与外部应用的模式 A/B/C 归属（含模式 C 跳转/代理方式）盘点后录入 service_catalog_item","trigger":"子系统接入盘点阶段"},{"blocking":false,"id":"ARCH-KMS-CHOICE","owner":"架构与安全团队","status":"deferred","summary":"K8s Secret 与平台密钥托管服务的现场具体产品选型与对接口径","trigger":"详细设计与部署阶段"},{"blocking":false,"id":"ARCH-PENDING-COMP","owner":"研发团队","status":"deferred","summary":"阶段一开通失败退回 Pending 及先写库后触发编排的补偿细节（当前沿用现行架构口径）","trigger":"控制面实现阶段"},{"blocking":false,"id":"FIG4-THREE-TBD","owner":"架构师","status":"open","summary":"核对图 4 任务书遗留的 3 项架构师确认事项（数据域绑定执行主体等）是否已随 v5 定稿关闭","trigger":"下次图 4 迭代或评审确认时"},{"blocking":false,"id":"ARCHIVE-WITH-MIGRATIONS","owner":"用户授权后执行","status":"deferred","summary":"归档 1219/1220/1221/1225/1227 过程副本前须同步写入 handoffs/migrations.json，避免打断历史记录校验","trigger":"决定清理过程副本时"},{"blocking":false,"id":"FIG6-CH7-TOPO-OPTIONAL","owner":"用户决策","status":"deferred","summary":"第六至八章默认不硬加图；若面向集团或省公司领导及运维评审，优先仅在第七章（一）补 1 张轻量《集团—区域—场站三级部署拓扑图》","trigger":"准备领导或运维专项评审前"}],"parents":["arch-20261228-r27-demo-v2-rigor-usability"],"recorded":"2026-12-28T14:52:40+08:00","resolved_items":[],"roles":{"author":"antigravity","executor":"antigravity","reviewer":"automated E2E + Edge visual inspection","verification":"Zero unexpected legacy name hits in source & DB (migration v2_anonymize_names_v1) + 24-group E2E (2234 audit events) + Edge 1440x900 live screenshots (00/07/08/11 verified) + wording_scan BAN 0 soft 0"},"sources":["交付物/多租户平台原型系统实战演示讲解手册-v0.1.md","交付物/多租户平台架构设计方案.docx","tools/wording_scan.py","session:2026-12-28 用户要求原型系统 demo 去掉全部人名，改为用户A、管理员B等指代性标识，保留真实地名"],"status":"待Word核验与收尾","summary":"按用户要求将 Demo v2 后端种子、一次性幂等迁移、前端提示、demo/README.md、讲解手册 v0.2 与验收脚本中的全部 15 个个人姓名统一替换为角色指代标识（管理员A/B/C、审计员A、用户A–K），保留全部真实地名与电厂名称；独立只增审计库 tenant_audit 与旧历史记录保持只增不改；已部署至 gpu04（后端 PID=2147363，前端 index-BS2nbHme.js），通过源码零意外残留扫描、DB 全表零命中核验、24 组 E2E、带角色选择页截图的 Edge 复排及 wording_scan（BAN 0 处，soft 0 处）。","task":"主方案架构迭代","title":"Demo v2全量去人名化（改为管理员A/B/C、审计员A与用户A-K指代标识）"} -->
# Demo v2全量去人名化（改为管理员A/B/C、审计员A与用户A-K指代标识）

**主方案架构迭代** · 待Word核验与收尾 · 当次 · [返回索引](../../README.md)

事件 2026-12-28　记录 2026-12-28T14:52:40+08:00

按用户要求将 Demo v2 后端种子、一次性幂等迁移、前端提示、demo/README.md、讲解手册 v0.2 与验收脚本中的全部 15 个个人姓名统一替换为角色指代标识（管理员A/B/C、审计员A、用户A–K），保留全部真实地名与电厂名称；独立只增审计库 tenant_audit 与旧历史记录保持只增不改；已部署至 gpu04（后端 PID=2147363，前端 index-BS2nbHme.js），通过源码零意外残留扫描、DB 全表零命中核验、24 组 E2E、带角色选择页截图的 Edge 复排及 wording_scan（BAN 0 处，soft 0 处）。

前序　[Demo v2严谨性与易用性精进、讲解手册v0.2及Codex五轮终审PASS收口](2026-12-28_主方案架构迭代_Demo-v2严谨性与易用性精进-讲解手册v0-_arch-20261228-r27-demo-v2-rigor-usability.md)

角色　author: antigravity · executor: antigravity · reviewer: automated E2E + Edge visual inspection · verification: Zero unexpected legacy name hits in source & DB (migration v2_anonymize_names_v1) + 24-group E2E (2234 audit events) + Edge 1440x900 live screenshots (00/07/08/11 verified) + wording_scan BAN 0 soft 0

## 本次增量

完成 Demo v2 全量去人名化改造：6 个预设身份改为 管理员A/审计员A/管理员B/管理员C/用户A/用户B，3 个目录成员改为 用户C/用户D/用户E，设备与工单种子负责人改为 用户A/用户C/用户D/用户F–用户K（保留全部 user_id 与真实地名/电厂名称及通用默认值 值班人员/值班专工）；models_sql.py 新增一次性幂等迁移 v2_anonymize_names_v1 并同步 reset_demo_business_data()；同步 DemoToolsModal.vue、AdminGovernance.vue、demo/README.md、讲解手册 v0.2 与 verify_e2e_v2.py 去人名化断言。主方案 .docx、v0.1 历史手册与历史 .cowork/交接记录均冻结未改，独立审计库 tenant_audit 保持只增不改。

## 截至本阶段的任务状态

gpu04（127.0.0.1:18090，后端 PID=2147363，前端 index-BS2nbHme.js / index-CfvGyDtO.css，backup-r27/ 已留存）运行干净 10 租户基线（38/48 核，mode_b_running=false，gpu_disabled=true，biz_role_super=false，biz_role_bypassrls=false），本机 SSH 隧道 task-1900 持续在线。schema_migrations 含 v2_anonymize_names_v1 与 v2_three_platform_v1，demo_users 与全部基线业务表旧人名命中为 0；独立审计库 2318 条事件 SHA-256 哈希链完整无篡改（注：历史已写入 tenant_audit 的只增审计记录按不可篡改原则保留原样）。工作区未提交 Git。

## 下一步与验收

1. 访问 http://127.0.0.1:18090/admin/ 使用 管理员A / 审计员A / 管理员B / 管理员C / 用户A / 用户B 按 交付物/多租户平台原型系统实战演示讲解手册-v0.2.md 演示。2. 按 DOC-WORD-TOC 在 Microsoft Word 中更新主方案目录域。3. 经用户授权后按 GIT-PORTABLE-COMMIT 提交 Git。

## 依据

- [多租户平台原型系统实战演示讲解手册-v0.1.md](../../../交付物/多租户平台原型系统实战演示讲解手册-v0.1.md)
- [多租户平台架构设计方案.docx](../../../交付物/多租户平台架构设计方案.docx)
- [wording_scan.py](../../../tools/wording_scan.py)
- 会话证据　2026-12-28 用户要求原型系统 demo 去掉全部人名，改为用户A、管理员B等指代性标识，保留真实地名

## 产出与快照

| 路径 | 角色 | 可变性 | 大小 | SHA256 |
|---|---|---|---|---|
| [models_sql.py](../../../demo/backend/app/models_sql.py) | repro-script | mutable | 50482 | 234e1e021b10 |
| [DemoToolsModal.vue](../../../demo/frontend/src/components/DemoToolsModal.vue) | repro-script | mutable | 23657 | d843ae86892c |
| [AdminGovernance.vue](../../../demo/frontend/src/views/admin/AdminGovernance.vue) | repro-script | mutable | 14282 | 6d6a2b009a07 |
| [verify_e2e_v2.py](../../../demo/scripts/verify_e2e_v2.py) | repro-script | mutable | 50959 | d7262bfbfa79 |
| [README.md](../../../demo/README.md) | deliverable | mutable | 12985 | 72415291b21b |
| [多租户平台原型系统实战演示讲解手册-v0.2.md](../../../交付物/多租户平台原型系统实战演示讲解手册-v0.2.md) | deliverable | mutable | 31238 | b8046b7e5c75 |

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
