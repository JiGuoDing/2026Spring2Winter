<!-- handoff-v1 {"artifacts":[{"mutability":"mutable","path":"交付物/Demo-v2交互动效与导航体验优化计划书-v0.1.md","role":"report","sha256":"1594e569be8ebe7a3096753b318341c6d7edd067f77795e4832d0119e6e66594","size":8945},{"mutability":"mutable","path":"交付物/多租户平台原型系统实战演示讲解手册-v0.2.md","role":"deliverable","sha256":"90b492baa086e09ed32f184845ba84979d42c1b96907370f206b8c8779e8cd75","size":27179},{"mutability":"mutable","path":".cowork/2026-12-29_demo-v2-ux-navigation-motion_codex-cowork.md","role":"report","sha256":"172f28b250b78fa5fd94625716ffaa385d9b8726ef7987c1db2815ef944e0c3b","size":6376},{"mutability":"mutable","path":"demo/scripts/verify_e2e_v2.py","role":"repro-script","sha256":"4cb05f2b1b73733b6bf544513400669c9a39eb4fecbfc68e44a481c75442da32","size":65709},{"mutability":"mutable","path":"demo/scripts/verify_browser_r34_ux.mjs","role":"repro-script","sha256":"65af60d62e26518b0f34c7b8781a94102252f7403ae4ad08eab511c14a5fdf3c","size":44633}],"event":"2026-12-29","id":"arch-20261229-r34-demo-v2-ux-motion","kind":"live","open_items":[{"blocking":true,"id":"GIT-PORTABLE-COMMIT","owner":"用户授权后执行","status":"open","summary":"待核查并将 1221/1225/1227/1229 变更、demo/ v2 源码与交接记录纳入 Git，同时解耦 verify_v5.py 对临时布局目录及旧图 1 尺寸的依赖","trigger":"换机或归档前"},{"blocking":false,"id":"DEMO-NONBLOCKING-RISKS","owner":"后续演进","status":"deferred","summary":"保留的非阻断演示风险：E2E 模式 B 审计断言未限定当轮序号（阶段二冻结竞态与前端极端网络中断清理已于 Round 34 补强），升级试点服务前按需继续完善","trigger":"从演示原型升级为试点服务前"},{"blocking":false,"id":"ARCH-ABC-INVENTORY","owner":"业务方与接入团队","status":"deferred","summary":"既有业务子系统、集团既有独立业务系统与外部应用的模式 A/B/C 归属（含模式 C 跳转/代理方式）核对接入清单后录入 service_catalog_item","trigger":"子系统接入清单核对阶段"},{"blocking":false,"id":"ARCH-KMS-CHOICE","owner":"架构与安全团队","status":"deferred","summary":"K8s Secret 与平台密钥托管服务的现场具体产品选型与对接口径","trigger":"详细设计与部署阶段"},{"blocking":false,"id":"ARCH-PENDING-COMP","owner":"研发团队","status":"deferred","summary":"阶段一开通失败退回 Pending 及先写库后触发编排的补偿细节（当前沿用现行架构口径）","trigger":"控制面实现阶段"},{"blocking":false,"id":"FIG4-THREE-TBD","owner":"架构师","status":"open","summary":"核对图 4 任务书遗留的 3 项架构师确认事项（数据域绑定执行主体等）是否已随 v5 定稿关闭","trigger":"下次图 4 迭代或评审确认时"},{"blocking":false,"id":"ARCHIVE-WITH-MIGRATIONS","owner":"用户授权后执行","status":"deferred","summary":"归档 1219/1220/1221/1225/1227/1229 过程副本前须同步写入 handoffs/migrations.json，避免打断历史记录校验","trigger":"决定清理过程副本时"},{"blocking":false,"id":"FIG6-CH7-TOPO-OPTIONAL","owner":"用户决策","status":"deferred","summary":"第七章默认不硬加图；若面向集团或省公司领导及运维评审，可按需在第七章（一）补 1 张轻量《集团—区域—场站三级部署拓扑图》（第八章（二）已新增分期演进图 6）","trigger":"准备领导或运维专项评审前"}],"parents":["arch-20261229-r33-p2-closure"],"recorded":"2026-12-29T12:55:49+08:00","resolved_items":[],"roles":{"author":"Antigravity Coordinator","executor":"Antigravity Execution","reviewer":"Codex 只读独立复核（Round 3A/3B/3D/3E）","verification":"verify_e2e_v2.py（26 组全通过）、隔离迁移测试、verify_browser_r34_ux.mjs（1440×900 与 1280×800）、视觉目检与 wording_scan.py"},"sources":["交付物/Demo-v2交互动效与导航体验优化计划书-v0.1.md","session: 2026-12-29 用户反馈 6 项 Demo v2 交互与动效改进意见并确认执行计划。"],"status":"已验证","summary":"完成用户确认的 6 项 Demo v2 交互与动效改进（向导第 1 步定高与第 2 步无闪烁诊断、两段事务真实开通节奏与「完成」按钮、全局返回与面包屑及跨租户前进/后退历史栈、工单双行平滑展开与流转二次确认+乐观锁、统一动效令牌与 15 处 AppSelect 替换）；同步 v0.2 讲解手册，部署至 gpu04（PID 2625579），通过 26 组 E2E、存量迁移回滚、双分辨率浏览器回归（15/15 AppSelect，consoleErr=0，pageErr=0）、视觉目检、wording_scan 及 Codex Round 3E 终审 PASS（P0: 0, P1: 0）。","task":"主方案架构迭代","title":"Round 34 Demo v2 交互动效、向导稳态、层级导航与工单详情优化"} -->
# Round 34 Demo v2 交互动效、向导稳态、层级导航与工单详情优化

**主方案架构迭代** · 已验证 · 当次 · [返回索引](../../README.md)

事件 2026-12-29　记录 2026-12-29T12:55:49+08:00

完成用户确认的 6 项 Demo v2 交互与动效改进（向导第 1 步定高与第 2 步无闪烁诊断、两段事务真实开通节奏与「完成」按钮、全局返回与面包屑及跨租户前进/后退历史栈、工单双行平滑展开与流转二次确认+乐观锁、统一动效令牌与 15 处 AppSelect 替换）；同步 v0.2 讲解手册，部署至 gpu04（PID 2625579），通过 26 组 E2E、存量迁移回滚、双分辨率浏览器回归（15/15 AppSelect，consoleErr=0，pageErr=0）、视觉目检、wording_scan 及 Codex Round 3E 终审 PASS（P0: 0, P1: 0）。

前序　[Round 33 三项 P2 细节修正与 Codex R3 零缺陷通过](2026-12-29_主方案架构迭代_Round-33-三项-P2-细节修正与-Cod_arch-20261229-r33-p2-closure.md)

角色　author: Antigravity Coordinator · executor: Antigravity Execution · reviewer: Codex 只读独立复核（Round 3A/3B/3D/3E） · verification: verify_e2e_v2.py（26 组全通过）、隔离迁移测试、verify_browser_r34_ux.mjs（1440×900 与 1280×800）、视觉目检与 wording_scan.py

## 本次增量

围绕用户提出的 6 项体验改进完成前后端改造、手册同步与 gpu04 部署验证：
1. 新建租户向导第 1 步固定外框（940px × min(760px, 90vh)）并常驻 3 行定高说明栏，切换 0/1/3/5 条 L3 触发条件无拉伸与滚动条抖动；
2. 向导第 2 步改为紧凑双栏与稳定诊断区，点击服务项不再触发整窗闪烁，并将全部 8 处旧版准入表述同步至主方案第八章口径；
3. 向导第 3 步采用后端两段事务真实推进开通顺序（阶段一 6×0.28s、阶段二事务外 0.75s），前端 500ms 轮询并呈现「开通中…」/「完成」/「刷新进度」三态按钮；
4. 全站补齐层级返回按钮与面包屑（含管理员 B 进入盐城海上风电后「← 返回江苏省公司」），基于串行会话队列与历史索引差实现 history.go(delta) 并完整保留前进栈；
5. 工单列表改为双行平滑展开详情（含四步进度条、关联设备卡片与可选 description 字段三路径幂等迁移），状态流转统一移入详情内并强制二次确认与 expected_version（409）乐观锁；
6. 统一 Modal/Drawer/Toast/折叠面板动效令牌并尊重 prefers-reduced-motion，新增自定义动画组件 AppSelect.vue 替换全部 15 处原生 <select>；同步加固跨层级固定加锁顺序（L1 tenant → region pools ASC → L2 child tenant → change_request）、原始 JSON Decimal 精确解析与极端指数（abs(exp) > 1000）拒绝。

## 截至本阶段的任务状态

主方案文档 交付物/多租户平台架构设计方案.docx 与 v0.1 手册保持冻结未改动；Demo v2 已更新并运行于 gpu04（FastAPI PID 2625579，CUDA_VISIBLE_DEVICES=""，backup-r33 保留），本机 SSH 隧道 task-3196（127.0.0.1:18090）直连正常。verify_e2e_v2.py 全量 26 组通过（含并发跨层级锁 200/200 与 1e-999999999999999999 返回 400）；隔离存量迁移测试回滚通过；verify_browser_r34_ux.mjs 在 1440×900 与 1280×800 均通过（15/15 AppSelect，consoleErr=0，pageErr=0）；截图目检确认无截断或换行异常；wording_scan.py 检查全部修改文件均为 BAN 0 / soft 0；Codex Round 3E 终审 PASS（P0: 0, P1: 0）。说明：gpu04 终端存在代理变量，执行 democtl.sh 与本地回环 E2E 时须对 127.0.0.1 禁用代理。

## 下一步与验收

1. 汇报前确认本机 18090 隧道在线，按 交付物/多租户平台原型系统实战演示讲解手册-v0.2.md 演练向导三步开通、层级返回、工单展开确认等关键操作。
2. 用户授权后推进 GIT-PORTABLE-COMMIT，将近期主方案、配图脚本、demo/ v2 源码与交接记录一并纳入版本控制。

## 依据

- [Demo-v2交互动效与导航体验优化计划书-v0.1.md](../../../交付物/Demo-v2交互动效与导航体验优化计划书-v0.1.md)
- 会话证据　 2026-12-29 用户反馈 6 项 Demo v2 交互与动效改进意见并确认执行计划。

## 产出与快照

| 路径 | 角色 | 可变性 | 大小 | SHA256 |
|---|---|---|---|---|
| [Demo-v2交互动效与导航体验优化计划书-v0.1.md](../../../交付物/Demo-v2交互动效与导航体验优化计划书-v0.1.md) | report | mutable | 8945 | 1594e569be8e |
| [多租户平台原型系统实战演示讲解手册-v0.2.md](../../../交付物/多租户平台原型系统实战演示讲解手册-v0.2.md) | deliverable | mutable | 27179 | 90b492baa086 |
| [2026-12-29_demo-v2-ux-navigation-motion_codex-cowork.md](../../../.cowork/2026-12-29_demo-v2-ux-navigation-motion_codex-cowork.md) | report | mutable | 6376 | 172f28b250b7 |
| [verify_e2e_v2.py](../../../demo/scripts/verify_e2e_v2.py) | repro-script | mutable | 65709 | 4cb05f2b1b73 |
| [verify_browser_r34_ux.mjs](../../../demo/scripts/verify_browser_r34_ux.mjs) | repro-script | mutable | 44633 | 65af60d62e26 |

## 未决与已关闭事项

### 未决事项

- `GIT-PORTABLE-COMMIT` [open · 阻塞] 待核查并将 1221/1225/1227/1229 变更、demo/ v2 源码与交接记录纳入 Git，同时解耦 verify_v5.py 对临时布局目录及旧图 1 尺寸的依赖（责任方：用户授权后执行；触发：换机或归档前）
- `DEMO-NONBLOCKING-RISKS` [deferred · 非阻塞] 保留的非阻断演示风险：E2E 模式 B 审计断言未限定当轮序号（阶段二冻结竞态与前端极端网络中断清理已于 Round 34 补强），升级试点服务前按需继续完善（责任方：后续演进；触发：从演示原型升级为试点服务前）
- `ARCH-ABC-INVENTORY` [deferred · 非阻塞] 既有业务子系统、集团既有独立业务系统与外部应用的模式 A/B/C 归属（含模式 C 跳转/代理方式）核对接入清单后录入 service_catalog_item（责任方：业务方与接入团队；触发：子系统接入清单核对阶段）
- `ARCH-KMS-CHOICE` [deferred · 非阻塞] K8s Secret 与平台密钥托管服务的现场具体产品选型与对接口径（责任方：架构与安全团队；触发：详细设计与部署阶段）
- `ARCH-PENDING-COMP` [deferred · 非阻塞] 阶段一开通失败退回 Pending 及先写库后触发编排的补偿细节（当前沿用现行架构口径）（责任方：研发团队；触发：控制面实现阶段）
- `FIG4-THREE-TBD` [open · 非阻塞] 核对图 4 任务书遗留的 3 项架构师确认事项（数据域绑定执行主体等）是否已随 v5 定稿关闭（责任方：架构师；触发：下次图 4 迭代或评审确认时）
- `ARCHIVE-WITH-MIGRATIONS` [deferred · 非阻塞] 归档 1219/1220/1221/1225/1227/1229 过程副本前须同步写入 handoffs/migrations.json，避免打断历史记录校验（责任方：用户授权后执行；触发：决定清理过程副本时）
- `FIG6-CH7-TOPO-OPTIONAL` [deferred · 非阻塞] 第七章默认不硬加图；若面向集团或省公司领导及运维评审，可按需在第七章（一）补 1 张轻量《集团—区域—场站三级部署拓扑图》（第八章（二）已新增分期演进图 6）（责任方：用户决策；触发：准备领导或运维专项评审前）
