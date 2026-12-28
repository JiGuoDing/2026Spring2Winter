<!-- handoff-v1 {"artifacts":[{"mutability":"mutable","path":"交付物/Demo-v2实战演示讲解文书编写计划书-v0.1.md","role":"report","sha256":"bd74947f0823ede233f27df59fe335c56b6f824f3921ddccc621243b1c2f90c7","size":10207},{"mutability":"mutable","path":"交付物/多租户平台原型系统实战演示讲解手册-v0.1.md","role":"deliverable","sha256":"938e1de1413640c7c0ed45ea015e557022eed28501284bbd56e7be4b2229dc10","size":46721},{"mutability":"mutable","path":".cowork/2026-12-28_demo-v2-script-rehearsal_codex-cowork.md","role":"report","sha256":"49513b5df240bc7724305c9f2325136f44e5305c7c8cd2da5d46520f0713f754","size":4587}],"event":"2026-12-28","id":"arch-20261228-r25-demo-v2-presentation-manual","kind":"live","open_items":[{"blocking":true,"id":"DOC-WORD-TOC","owner":"用户","status":"open","summary":"在 Microsoft Word 中打开主方案更新目录域（Ctrl+A 后按 F9，目录项应由 29 项刷新至 33 项），目视核查新版图 1、扩展为 4 列的表 9 以及新增第八章与表 11 的分页排版","trigger":"对外发审前"},{"blocking":true,"id":"GIT-PORTABLE-COMMIT","owner":"用户授权后执行","status":"open","summary":"待核查并将 1221/1225/1227 变更、demo/ v2 源码与交接记录纳入 Git，同时解耦 verify_v5.py 对临时布局目录及旧图 1 尺寸的依赖","trigger":"换机或归档前"},{"blocking":false,"id":"DEMO-NONBLOCKING-RISKS","owner":"后续演进","status":"deferred","summary":"保留的非阻断演示风险：极端并发下阶段二异步回调与冻结竞态（租户级拦截仍有效）、E2E 模式 B 审计断言未限定当轮序号、以及少量极端网络中断分支，升级试点服务前按需补强","trigger":"从演示原型升级为试点服务前"},{"blocking":false,"id":"ARCH-ABC-INVENTORY","owner":"业务方与接入团队","status":"deferred","summary":"既有业务子系统、集团既有独立业务系统与外部应用的模式 A/B/C 归属（含模式 C 跳转/代理方式）盘点后录入 service_catalog_item","trigger":"子系统接入盘点阶段"},{"blocking":false,"id":"ARCH-KMS-CHOICE","owner":"架构与安全团队","status":"deferred","summary":"K8s Secret 与平台密钥托管服务的现场具体产品选型与对接口径","trigger":"详细设计与部署阶段"},{"blocking":false,"id":"ARCH-PENDING-COMP","owner":"研发团队","status":"deferred","summary":"阶段一开通失败退回 Pending 及先写库后触发编排的补偿细节（当前沿用现行架构口径）","trigger":"控制面实现阶段"},{"blocking":false,"id":"FIG4-THREE-TBD","owner":"架构师","status":"open","summary":"核对图 4 任务书遗留的 3 项架构师确认事项（数据域绑定执行主体等）是否已随 v5 定稿关闭","trigger":"下次图 4 迭代或评审确认时"},{"blocking":false,"id":"ARCHIVE-WITH-MIGRATIONS","owner":"用户授权后执行","status":"deferred","summary":"归档 1219/1220/1221/1225/1227 过程副本前须同步写入 handoffs/migrations.json，避免打断历史记录校验","trigger":"决定清理过程副本时"},{"blocking":false,"id":"FIG6-CH7-TOPO-OPTIONAL","owner":"用户决策","status":"deferred","summary":"第六至八章默认不硬加图；若面向集团或省公司领导及运维评审，优先仅在第七章（一）补 1 张轻量《集团—区域—场站三级部署拓扑图》","trigger":"准备领导或运维专项评审前"}],"parents":["arch-20261227-r24-demo-v2-console"],"recorded":"2026-12-28T01:00:28+08:00","resolved_items":[],"roles":{"author":"antigravity+codex","executor":"antigravity","reviewer":"codex(gpt-6.3-astra/high)","verification":"Edge 1440x900 live rehearsal (23 screenshots + addons_report.json 0 errors) + Codex Round 4-7 split-verify PASS (P0=0 P1=0 P2=0) + wording_scan BAN 0 soft 0"},"session":"2026-12-28 Round 25 Demo v2 实机彩排与实战演示讲解手册定稿","sources":["交付物/多租户平台架构设计方案.docx","交付物/Demo-v2实战演示讲解文书编写计划书-v0.1.md","交付物/多租户平台原型系统实战演示讲解手册-v0.1.md",".cowork/2026-12-28_demo-v2-script-rehearsal_codex-cowork.md","tools/wording_scan.py","session:2026-12-28 用户要求交付纯Markdown格式边操作边讲解手册，并须真实使用Demo v2原型边用边演练打磨计划书"],"status":"待Word核验与收尾","summary":"基于gpu04上运行的Demo v2完成七幕主线与四个可选加演模块的真实Edge全流程实机彩排（留存23张截图与加演零错误报告）及Codex截图复核，交付纯Markdown唯一权威实战演示讲解手册与修订后编写计划书，完整对齐主方案8章5图11表与原型12个菜单页；经Codex Round 4至Round 7四轮独立split-verify闭环全部P0/P1/P2，终审SCRIPT_VERDICT PASS（P0=0 P1=0 P2=0），三份文书wording_scan均为BAN 0处soft 0处。","task":"主方案架构迭代","title":"Demo v2实战演示讲解手册、实机彩排与Codex终审PASS收口"} -->
# Demo v2实战演示讲解手册、实机彩排与Codex终审PASS收口

**主方案架构迭代** · 待Word核验与收尾 · 当次 · [返回索引](../../README.md)

事件 2026-12-28　记录 2026-12-28T01:00:28+08:00

基于gpu04上运行的Demo v2完成七幕主线与四个可选加演模块的真实Edge全流程实机彩排（留存23张截图与加演零错误报告）及Codex截图复核，交付纯Markdown唯一权威实战演示讲解手册与修订后编写计划书，完整对齐主方案8章5图11表与原型12个菜单页；经Codex Round 4至Round 7四轮独立split-verify闭环全部P0/P1/P2，终审SCRIPT_VERDICT PASS（P0=0 P1=0 P2=0），三份文书wording_scan均为BAN 0处soft 0处。

前序　[Demo v2企业级双门户控制台升级、gpu04旁路部署及Codex终审PASS收口](2026-12-27_主方案架构迭代_Demo-v2企业级双门户控制台升级-gpu04_arch-20261227-r24-demo-v2-console.md)

来源　2026-12-28 Round 25 Demo v2 实机彩排与实战演示讲解手册定稿

角色　author: antigravity+codex · executor: antigravity · reviewer: codex(gpt-6.3-astra/high) · verification: Edge 1440x900 live rehearsal (23 screenshots + addons_report.json 0 errors) + Codex Round 4-7 split-verify PASS (P0=0 P1=0 P2=0) + wording_scan BAN 0 soft 0

## 本次增量

完成 Demo v2 实战演示讲解手册编写与全程实机彩排：经真实 Edge（1440x900）实测七幕主线及全部四个可选加演模块（A/B1/B2/C/D1/D2），挖掘并写入 10 条实操约束（动态租户编码与卡片插位、svc-defects 并发审计留痕、冻结后页签旧计数、409 与 503 文案差异、L2 进入向导第 2 步预期红条、独立审计链编号等）。经 Codex Round 4 至 Round 7 四轮独立 split-verify 闭环全部问题（包括冷启动顺序、高层路线三处过渡点击、急救卡分支、审计写入顺序及主方案引用对齐），最终获得 SCRIPT_VERDICT PASS（P0=0 P1=0 P2=0）。

## 截至本阶段的任务状态

gpu04（127.0.0.1:18090）持续运行 Demo v2（零 GPU、mode_b_running 为 false），本机 SSH 隧道保持在线；交付纯 Markdown 权威讲解手册、计划书与协同记录，三者均通过 wording_scan（BAN 0 处，soft 0 处）与 Codex 终审 PASS。主方案 Word 文档未改动，工作区未提交 Git。

## 下一步与验收

1. 汇报演练：开讲前打印手册第一章检查清单与 10 秒急救卡，按高层精简版（约 5 分 30 秒）或标准七幕版（约 16 分钟）对照 Demo v2 演示。2. Word 目录刷新：按 DOC-WORD-TOC 在 Microsoft Word 中全选按 F9 更新主方案目录域至 33 项。3. Git 提交：经用户授权后按 GIT-PORTABLE-COMMIT 统一提交。

## 依据

- [多租户平台架构设计方案.docx](../../../交付物/多租户平台架构设计方案.docx)
- [Demo-v2实战演示讲解文书编写计划书-v0.1.md](../../../交付物/Demo-v2实战演示讲解文书编写计划书-v0.1.md)
- [多租户平台原型系统实战演示讲解手册-v0.1.md](../../../交付物/多租户平台原型系统实战演示讲解手册-v0.1.md)
- [2026-12-28_demo-v2-script-rehearsal_codex-cowork.md](../../../.cowork/2026-12-28_demo-v2-script-rehearsal_codex-cowork.md)
- [wording_scan.py](../../../tools/wording_scan.py)
- 会话证据　2026-12-28 用户要求交付纯Markdown格式边操作边讲解手册，并须真实使用Demo v2原型边用边演练打磨计划书

## 产出与快照

| 路径 | 角色 | 可变性 | 大小 | SHA256 |
|---|---|---|---|---|
| [Demo-v2实战演示讲解文书编写计划书-v0.1.md](../../../交付物/Demo-v2实战演示讲解文书编写计划书-v0.1.md) | report | mutable | 10207 | bd74947f0823 |
| [多租户平台原型系统实战演示讲解手册-v0.1.md](../../../交付物/多租户平台原型系统实战演示讲解手册-v0.1.md) | deliverable | mutable | 46721 | 938e1de14136 |
| [2026-12-28_demo-v2-script-rehearsal_codex-cowork.md](../../../.cowork/2026-12-28_demo-v2-script-rehearsal_codex-cowork.md) | report | mutable | 4587 | 49513b5df240 |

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
