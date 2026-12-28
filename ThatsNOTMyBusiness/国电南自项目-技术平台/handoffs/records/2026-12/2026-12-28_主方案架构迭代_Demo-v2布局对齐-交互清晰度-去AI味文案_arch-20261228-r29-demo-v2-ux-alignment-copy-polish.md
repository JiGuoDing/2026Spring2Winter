<!-- handoff-v1 {"artifacts":[{"mutability":"mutable","path":"交付物/Demo-v2视觉对齐与产品化文案优化计划书-v0.1.md","role":"report","sha256":"a3a6ed90bd371c2c956416fee0ce52d495434dcdbdc029b28e322c95a54a0883","size":5407},{"mutability":"mutable","path":".cowork/2026-12-28_demo-v2-ux-alignment-copy-polish_codex-cowork.md","role":"report","sha256":"3b1c1a4295d5b9c585e40dc571d634a8597cce53c2d8516075708873293b46b0","size":6974},{"mutability":"mutable","path":"demo/README.md","role":"deliverable","sha256":"f868baf8c279d1190671d3fcf4b68b23d1603b99f40b019655d49f9cce811ef5","size":13367},{"mutability":"mutable","path":"交付物/多租户平台原型系统实战演示讲解手册-v0.2.md","role":"deliverable","sha256":"72c603ee48d23f15dd1748884d1c78a54fca974c96fac5d2e43dec7800d6f1dc","size":31473},{"mutability":"mutable","path":"demo/frontend/src/style.css","role":"repro-script","sha256":"b97688cef7ef12375db8480764567d7727a06d6442998d9e95ebe040d6909041","size":15722},{"mutability":"mutable","path":"demo/frontend/src/views/admin/QuotaAdjustModal.vue","role":"repro-script","sha256":"53750c3da827d32f3dd58b7ae8e7e5edec1c8c5bfeac8c2bd27cd400388288b7","size":7688},{"mutability":"mutable","path":"demo/frontend/src/views/tenant/TenantHome.vue","role":"repro-script","sha256":"50225936fc23c544db11cb18ad6254777170414b72424708305586b2b0feed3b","size":25122},{"mutability":"mutable","path":"demo/frontend/src/components/DemoToolsModal.vue","role":"repro-script","sha256":"87ddef7a9a34b09727dd6074237a897ad5b1b0066eeb61d549d49c35ee5dfc9a","size":23848},{"mutability":"mutable","path":"demo/backend/app/models_sql.py","role":"repro-script","sha256":"0461b02e35ba874ade2721371bf2e34a55b549c016a820395bebeb87ba2ed1f6","size":50000},{"mutability":"mutable","path":"demo/backend/app/mode_b_manager.py","role":"repro-script","sha256":"1ac52b4ba7eb019256b88cf70a5dc434c559201e2703fdee82f05f7075321fe5","size":12317},{"mutability":"mutable","path":"demo/backend/app/main.py","role":"repro-script","sha256":"5b45ab41e8b6437f85a8618e16a0226fbc572e2b6af8b09130472479bf503a4f","size":68792}],"event":"2026-12-28","id":"arch-20261228-r29-demo-v2-ux-alignment-copy-polish","kind":"live","open_items":[{"blocking":true,"id":"DOC-WORD-TOC","owner":"用户","status":"open","summary":"在 Microsoft Word 中打开主方案更新目录域（Ctrl+A 后按 F9，目录项应由 29 项刷新至 33 项），目视核查新版图 1、扩展为 4 列的表 9 以及新增第八章与表 11 的分页排版","trigger":"对外发审前"},{"blocking":true,"id":"GIT-PORTABLE-COMMIT","owner":"用户授权后执行","status":"open","summary":"待核查并将 1221/1225/1227 变更、demo/ v2 源码与交接记录纳入 Git，同时解耦 verify_v5.py 对临时布局目录及旧图 1 尺寸的依赖","trigger":"换机或归档前"},{"blocking":false,"id":"DEMO-NONBLOCKING-RISKS","owner":"后续演进","status":"deferred","summary":"保留的非阻断演示风险：极端并发下阶段二异步回调与冻结竞态（租户级拦截仍有效）、E2E 模式 B 审计断言未限定当轮序号、以及少量极端网络中断分支，升级试点服务前按需补强","trigger":"从演示原型升级为试点服务前"},{"blocking":false,"id":"ARCH-ABC-INVENTORY","owner":"业务方与接入团队","status":"deferred","summary":"既有业务子系统、集团既有独立业务系统与外部应用的模式 A/B/C 归属（含模式 C 跳转/代理方式）盘点后录入 service_catalog_item","trigger":"子系统接入盘点阶段"},{"blocking":false,"id":"ARCH-KMS-CHOICE","owner":"架构与安全团队","status":"deferred","summary":"K8s Secret 与平台密钥托管服务的现场具体产品选型与对接口径","trigger":"详细设计与部署阶段"},{"blocking":false,"id":"ARCH-PENDING-COMP","owner":"研发团队","status":"deferred","summary":"阶段一开通失败退回 Pending 及先写库后触发编排的补偿细节（当前沿用现行架构口径）","trigger":"控制面实现阶段"},{"blocking":false,"id":"FIG4-THREE-TBD","owner":"架构师","status":"open","summary":"核对图 4 任务书遗留的 3 项架构师确认事项（数据域绑定执行主体等）是否已随 v5 定稿关闭","trigger":"下次图 4 迭代或评审确认时"},{"blocking":false,"id":"ARCHIVE-WITH-MIGRATIONS","owner":"用户授权后执行","status":"deferred","summary":"归档 1219/1220/1221/1225/1227 过程副本前须同步写入 handoffs/migrations.json，避免打断历史记录校验","trigger":"决定清理过程副本时"},{"blocking":false,"id":"FIG6-CH7-TOPO-OPTIONAL","owner":"用户决策","status":"deferred","summary":"第六至八章默认不硬加图；若面向集团或省公司领导及运维评审，优先仅在第七章（一）补 1 张轻量《集团—区域—场站三级部署拓扑图》","trigger":"准备领导或运维专项评审前"}],"parents":["arch-20261228-r28-demo-anonymize-names"],"recorded":"2026-12-28T16:05:13+08:00","resolved_items":[],"roles":{"author":"antigravity","executor":"antigravity","reviewer":"codex gpt-6.3-astra (ultra, read-only split-verify R1/R2)","verification":"47-file hard-banned scan (0 hits) + 24-group E2E (2604 audit events) + dual-viewport Edge real pixel diffs & race/409 checks + Codex R29_VERDICT: PASS (P0:0, P1:0, P2:3)"},"sources":["交付物/多租户平台架构设计方案.docx","交付物/多租户平台原型系统实战演示讲解手册-v0.1.md","tools/wording_scan.py","session:2026-12-28 用户提出三项原型优化意见（模式B页签重命名、全站卡片对齐、全站去生硬AI味文案）并审阅确认计划书"],"status":"待Word核验与收尾","summary":"完成 Demo v2 全站 8 组 16px 卡片错位与 3 组 5px 卡头差修复、Mode B 入口清晰化（复算实例运行状态/测点复算实例）与防误停校验、全站去 AI 味自然化文案打磨及两处隐患修复（/api/quota 补返 level 与竞态防覆盖），部署至 gpu04（PID=2222547，前端 index-CC2kOmPz.js），经 47 文件零禁词扫描、24 组 E2E、双分辨率 Edge 实测回归与 Codex 两轮终审收口（R29_VERDICT: PASS，P0: 0，P1: 0，P2: 3）。","task":"主方案架构迭代","title":"Demo v2布局对齐、交互清晰度、去AI味文案打磨及Codex R2终审PASS收口"} -->
# Demo v2布局对齐、交互清晰度、去AI味文案打磨及Codex R2终审PASS收口

**主方案架构迭代** · 待Word核验与收尾 · 当次 · [返回索引](../../README.md)

事件 2026-12-28　记录 2026-12-28T16:05:13+08:00

完成 Demo v2 全站 8 组 16px 卡片错位与 3 组 5px 卡头差修复、Mode B 入口清晰化（复算实例运行状态/测点复算实例）与防误停校验、全站去 AI 味自然化文案打磨及两处隐患修复（/api/quota 补返 level 与竞态防覆盖），部署至 gpu04（PID=2222547，前端 index-CC2kOmPz.js），经 47 文件零禁词扫描、24 组 E2E、双分辨率 Edge 实测回归与 Codex 两轮终审收口（R29_VERDICT: PASS，P0: 0，P1: 0，P2: 3）。

前序　[Demo v2全量去人名化（改为管理员A/B/C、审计员A与用户A-K指代标识）](2026-12-28_主方案架构迭代_Demo-v2全量去人名化-改为管理员A-B-C_arch-20261228-r28-demo-anonymize-names.md)

角色　author: antigravity · executor: antigravity · reviewer: codex gpt-6.3-astra (ultra, read-only split-verify R1/R2) · verification: 47-file hard-banned scan (0 hits) + 24-group E2E (2604 audit events) + dual-viewport Edge real pixel diffs & race/409 checks + Codex R29_VERDICT: PASS (P0:0, P1:0, P2:3)

## 本次增量

完成 Round 29 三项体验优化与 Codex 终审闭环：1）管理端页签改为「复算实例运行状态」、总览第 4 卡改为「测点复算实例」，新增停止确认弹窗与锁内 expected_tenant_id/expected_pid 校验（缺项返回 400、不符返回 409、空体保留兼容），租户端弹窗改「测点批量复算」并补齐 loadSeq 与 409 清理刷新；2）删除误命中横向卡片的全局 .card + .card { margin-top: 16px; }，补齐 4 个缺失基础工具类与 .paired-cards，统一审计筛选栏 32px 与「演示工具」双列按钮顶边 0px；3）全站清理「台账」「计量与分摊」「槽位」「启动台」「水位」「突刺」「探针」「已闭环」「集中收口」「缺陷统计」「审计治理」等生硬词句（models_sql.py 保留 UPSERT 全部 18 列），修正「演示工具」停机警告提示；4）修复 /t/{tenant_id}/api/quota 漏返 level 及 QuotaAdjustModal 迟到预检竞态；5）同步 demo/README.md 与讲解手册 v0.2。Codex R1 返回 BLOCK（P0:0, P1:3, P2:7），修复全部 P1/P2 并实机复测后，R2 返回 R29_VERDICT: PASS | P0: 0, P1: 0, P2: 3。主方案 .docx、v0.1 手册、历史 .cowork/交接记录及只增审计库 tenant_audit 均冻结未改。

## 截至本阶段的任务状态

gpu04（127.0.0.1:18090，后端 PID=2222547，前端 index-CC2kOmPz.js 284895B / index-D1WMYFlN.css 18708B，backup-r28/ 已留存）运行干净 10 租户基线（38/48 核，mode_b_running=false，gpu_disabled=true，biz_role_super=false，biz_role_bypassrls=false），本机 SSH 隧道 task-1900 持续在线。47 文件扩展禁词扫描 0 命中；24 组 E2E 全过（2604 审计事件）；双分辨率 Edge 实测全 0px 错位与 0px 溢出（含审计页非 tbody 禁词扫描、P2-01 400/409/200、P1-01/02a/02b 竞态与真实 409 抢占）；Codex R2 终审 PASS（保留 3 项非阻断低风险 P2：P2-01 显式传 null 快照、P2-08 409 后 /workspace 恰逢 503 残留旧 PID/按钮、P2-09 既有迟到调额提交可能关闭重开的新草稿）。工作区未提交 Git。

## 下一步与验收

1. 访问 http://127.0.0.1:18090/admin/ 按 交付物/多租户平台原型系统实战演示讲解手册-v0.2.md 演示（双窗加演请提前分别解锁后再清剪贴板）。2. 按 DOC-WORD-TOC 在 Microsoft Word 中更新主方案目录域并目视核查分页排版。3. 经用户授权后按 GIT-PORTABLE-COMMIT 提交 Git。

## 依据

- [多租户平台架构设计方案.docx](../../../交付物/多租户平台架构设计方案.docx)
- [多租户平台原型系统实战演示讲解手册-v0.1.md](../../../交付物/多租户平台原型系统实战演示讲解手册-v0.1.md)
- [wording_scan.py](../../../tools/wording_scan.py)
- 会话证据　2026-12-28 用户提出三项原型优化意见（模式B页签重命名、全站卡片对齐、全站去生硬AI味文案）并审阅确认计划书

## 产出与快照

| 路径 | 角色 | 可变性 | 大小 | SHA256 |
|---|---|---|---|---|
| [Demo-v2视觉对齐与产品化文案优化计划书-v0.1.md](../../../交付物/Demo-v2视觉对齐与产品化文案优化计划书-v0.1.md) | report | mutable | 5407 | a3a6ed90bd37 |
| [2026-12-28_demo-v2-ux-alignment-copy-polish_codex-cowork.md](../../../.cowork/2026-12-28_demo-v2-ux-alignment-copy-polish_codex-cowork.md) | report | mutable | 6974 | 3b1c1a4295d5 |
| [README.md](../../../demo/README.md) | deliverable | mutable | 13367 | f868baf8c279 |
| [多租户平台原型系统实战演示讲解手册-v0.2.md](../../../交付物/多租户平台原型系统实战演示讲解手册-v0.2.md) | deliverable | mutable | 31473 | 72c603ee48d2 |
| [style.css](../../../demo/frontend/src/style.css) | repro-script | mutable | 15722 | b97688cef7ef |
| [QuotaAdjustModal.vue](../../../demo/frontend/src/views/admin/QuotaAdjustModal.vue) | repro-script | mutable | 7688 | 53750c3da827 |
| [TenantHome.vue](../../../demo/frontend/src/views/tenant/TenantHome.vue) | repro-script | mutable | 25122 | 50225936fc23 |
| [DemoToolsModal.vue](../../../demo/frontend/src/components/DemoToolsModal.vue) | repro-script | mutable | 23848 | 87ddef7a9a34 |
| [models_sql.py](../../../demo/backend/app/models_sql.py) | repro-script | mutable | 50000 | 0461b02e35ba |
| [mode_b_manager.py](../../../demo/backend/app/mode_b_manager.py) | repro-script | mutable | 12317 | 1ac52b4ba7eb |
| [main.py](../../../demo/backend/app/main.py) | repro-script | mutable | 68792 | 5b45ab41e8b6 |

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
