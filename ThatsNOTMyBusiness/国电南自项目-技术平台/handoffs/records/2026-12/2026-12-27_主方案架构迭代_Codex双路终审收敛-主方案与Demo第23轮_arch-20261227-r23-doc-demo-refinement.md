<!-- handoff-v1 {"artifacts":[{"mutability":"mutable","path":"交付物/多租户平台架构设计方案.docx","role":"deliverable","sha256":"d4ef815f9faef83b60aafe73b5c2423f387ffc4eba8ef8105960164af9d06af2","size":2191919},{"mutability":"immutable","path":"交付物/多租户平台架构设计方案 - 1227-终审精修前副本.docx","role":"snapshot","sha256":"10cf2833de243bbc2fffb586ca7037cd623229165214b6de765a92211af14470","size":2190865},{"mutability":"mutable","path":"交付物/增量设计-租户服务订购与两阶段开通-v0.1.md","role":"deliverable","sha256":"e6ed707296918fef4f012347324bddeb12be67b0db0e691e4ef61fb181c2acba","size":51114},{"mutability":"mutable","path":"交付物/单域名收敛与第八章及Demo总实施计划书-v0.1.md","role":"report","sha256":"4007af57ba6407df20817e900d46f1744965162558572914a7d60e829e545d71","size":5044},{"mutability":"mutable","path":".cowork/2026-12-27_r23-doc-demo-refinement_codex-cowork.md","role":"report","sha256":"a9f44c545b5403faade31051f1fcf2bcd4e3051e410798f052bce11128bf3b30","size":7391},{"mutability":"mutable","path":"demo/README.md","role":"deliverable","sha256":"263f8706d8e1d3e31757bb4a4a3648c0b71e663529c1887b2643f8e80e12b117","size":9797},{"mutability":"mutable","path":"demo/scripts/verify_e2e.py","role":"repro-script","sha256":"3d158b6138bb874ac90368abaf74bcc1b3d6e3e67b36182b0fbad16c620db733","size":18356},{"mutability":"mutable","path":"demo/backend/app/main.py","role":"deliverable","sha256":"c6b37fb6ddc9983227c46373782914876a2614c27ac2c4f9485c3c008b4f92be","size":38714},{"mutability":"mutable","path":"demo/backend/app/security.py","role":"deliverable","sha256":"c02349a391cdf37eb6a7a763149e9e336e952f67fb84896ca96a154008b07f1d","size":18192},{"mutability":"mutable","path":"demo/backend/app/models_sql.py","role":"deliverable","sha256":"52cb3a428955048ec9ab6e3c58b73056f91c1bc8f8084167d2bf4f722bf860e0","size":22671},{"mutability":"mutable","path":"demo/backend/app/onboarding.py","role":"deliverable","sha256":"62b42c5ec82a86dc0557aac186655d3246a60f236a618b55d40cc095705f19b2","size":22025},{"mutability":"mutable","path":"demo/backend/app/mode_b_manager.py","role":"deliverable","sha256":"d7329146328912484853f9adc8ad201d6ad0823fcd7aaf29bde4542307527aa7","size":10538}],"event":"2026-12-27","id":"arch-20261227-r23-doc-demo-refinement","kind":"live","open_items":[{"blocking":true,"id":"DOC-WORD-TOC","owner":"用户","status":"open","summary":"在 Microsoft Word 中打开主方案更新目录域（Ctrl+A 后按 F9，目录项应由 29 项刷新至 33 项），目视核查新版图 1、扩展为 4 列的表 9 以及新增第八章与表 11 的分页排版","trigger":"对外发审前"},{"blocking":true,"id":"GIT-PORTABLE-COMMIT","owner":"用户授权后执行","status":"open","summary":"待核查并将 1221/1225/1227 变更、demo/ 源码与交接记录纳入 Git，同时解耦 verify_v5.py 对临时布局目录及旧图 1 尺寸的依赖","trigger":"换机或归档前"},{"blocking":false,"id":"DEMO-NONBLOCKING-RISKS","owner":"后续演进","status":"deferred","summary":"保留的非阻断演示风险：极端并发下阶段二异步回调与冻结竞态（租户级拦截仍有效）、E2E 模式 B 审计断言未限定当轮序号、以及少量极端网络中断分支，升级试点服务前按需补强","trigger":"从演示原型升级为试点服务前"},{"blocking":false,"id":"ARCH-ABC-INVENTORY","owner":"业务方与接入团队","status":"deferred","summary":"既有业务子系统、集团既有独立业务系统与外部应用的模式 A/B/C 归属（含模式 C 跳转/代理方式）盘点后录入 service_catalog_item","trigger":"子系统接入盘点阶段"},{"blocking":false,"id":"ARCH-KMS-CHOICE","owner":"架构与安全团队","status":"deferred","summary":"K8s Secret 与平台密钥托管服务的现场具体产品选型与对接口径","trigger":"详细设计与部署阶段"},{"blocking":false,"id":"ARCH-PENDING-COMP","owner":"研发团队","status":"deferred","summary":"阶段一开通失败退回 Pending 及先写库后触发编排的补偿细节（当前沿用现行架构口径）","trigger":"控制面实现阶段"},{"blocking":false,"id":"FIG4-THREE-TBD","owner":"架构师","status":"open","summary":"核对图 4 任务书遗留的 3 项架构师确认事项（数据域绑定执行主体等）是否已随 v5 定稿关闭","trigger":"下次图 4 迭代或评审确认时"},{"blocking":false,"id":"ARCHIVE-WITH-MIGRATIONS","owner":"用户授权后执行","status":"deferred","summary":"归档 1219/1220/1221/1225/1227 过程副本前须同步写入 handoffs/migrations.json，避免打断历史记录校验","trigger":"决定清理过程副本时"},{"blocking":false,"id":"FIG6-CH7-TOPO-OPTIONAL","owner":"用户决策","status":"deferred","summary":"第六至八章默认不硬加图；若面向集团或省公司领导及运维评审，优先仅在第七章（一）补 1 张轻量《集团—区域—场站三级部署拓扑图》","trigger":"准备领导或运维专项评审前"}],"parents":["arch-20261225-r22-gpu04-demo"],"recorded":"2026-12-27T19:24:37+08:00","resolved_items":[],"roles":{"author":"antigravity+codex","executor":"antigravity","reviewer":"codex(max/high)","verification":"Codex Round 23 split-verify (DOC PASS, DEMO PASS_WITH_RISKS) + gpu04 2x11 E2E + headless Edge 5-act UI + wording_scan (BAN 0, soft 0)"},"sources":["交付物/多租户平台架构设计方案.docx","交付物/增量设计-租户服务订购与两阶段开通-v0.1.md","交付物/单域名收敛与第八章及Demo总实施计划书-v0.1.md",".cowork/2026-12-27_r23-doc-demo-refinement_codex-cowork.md","demo/README.md","tools/wording_scan.py","session:2026-12-27 用户确认执行第 23 轮收敛优化计划书，完成阶段 A 文档精修、阶段 B Demo 修补与 gpu04 双轮回归及无头 Edge 五幕浏览器实测，最终通过 Codex split-verify 收口"],"status":"待Word核验与收尾","summary":"基于 Codex 双路冷启动审阅与反过度设计辩论收敛，完成第 23 轮精修：主方案保持 195 段、11 表、5 图字节不变，精准消除 8 处跨章规则与合规口径隐患、落实 5 处中文润色与文档工程整理（DOC_VERDICT: PASS）；Demo 修复 6 处五幕演示断点与 4 处规则偏差，部署 gpu04 后通过连续两轮 11 项回归与真实无头 Edge 五幕浏览器实测（DEMO_VERDICT: PASS_WITH_RISKS，P0/P1 为 0）。","task":"主方案架构迭代","title":"Codex双路终审收敛、主方案与Demo第23轮精修及五幕实测收口"} -->
# Codex双路终审收敛、主方案与Demo第23轮精修及五幕实测收口

**主方案架构迭代** · 待Word核验与收尾 · 当次 · [返回索引](../../README.md)

事件 2026-12-27　记录 2026-12-27T19:24:37+08:00

基于 Codex 双路冷启动审阅与反过度设计辩论收敛，完成第 23 轮精修：主方案保持 195 段、11 表、5 图字节不变，精准消除 8 处跨章规则与合规口径隐患、落实 5 处中文润色与文档工程整理（DOC_VERDICT: PASS）；Demo 修复 6 处五幕演示断点与 4 处规则偏差，部署 gpu04 后通过连续两轮 11 项回归与真实无头 Edge 五幕浏览器实测（DEMO_VERDICT: PASS_WITH_RISKS，P0/P1 为 0）。

前序　[gpu04瘦身版多租户演示Demo构建部署与Codex三轮核销收口](2026-12-25_主方案架构迭代_gpu04瘦身版多租户演示Demo构建部署与Co_arch-20261225-r22-gpu04-demo.md)

角色　author: antigravity+codex · executor: antigravity · reviewer: codex(max/high) · verification: Codex Round 23 split-verify (DOC PASS, DEMO PASS_WITH_RISKS) + gpu04 2x11 E2E + headless Edge 5-act UI + wording_scan (BAN 0, soft 0)

## 本次增量

### 1. 阶段 A：主方案与配套 Markdown 精修（五图冻结）
- 留存只读备份 `交付物/多租户平台架构设计方案 - 1227-终审精修前副本.docx`，精确修订 8 组跨章规则与合规口径（A1–A8）、5 处自然中文润色（P066/P075/P124/P150/P186），保持 195 段、11 张表、5 张图 MD5 逐字节不变、w14:paraId 零重复；为表 4/5/11 题注补 keep_with_next=True，清理 python-docx/2013 文档属性残留并在 word/settings.xml 写入 updateFields=true。
- 同步更新 `增量设计-租户服务订购与两阶段开通-v0.1.md` 文首历史章节声明及 D11/D14，更新 `单域名收敛与第八章及Demo总实施计划书-v0.1.md` 过时阶段标题。

### 2. 阶段 B：Demo 规则对齐、五幕修复与实测验证
- 后端：海岚基线配额升级为 48 核 / 100 QPS（旧库启动升级与重置同步刷新），补父行 FOR UPDATE、服务开销与 QPS 总额校核、子档位不低于父基线、A 类禁勾 B 类 CRD、L3 禁选 OA 跳转、field_operator 服务级 RBAC 白名单、冻结 Ready/Suspended 联动与禁冻期重试、跨租户隐藏占用方编码及模式 B 延迟启动与失败审计；解锁口令比对统一 UTF-8 字节编码，E2E 改用假口令测 URL 失效。
- 前端（dist/assets/index-CVoT2j9e.js）：同帧提交会话与路由消除第二幕额外 403，滨江置灰禁点，运维员隐藏模式 B/C，模式 B 失败显示 HTTP 503 并清除旧 18000 点结果，第五幕改按 sub 绑定组件 key、App 层加演练互斥锁与 u-expert 4x6 并发、重置清除模拟篡改红框，apiFetch 统一 15s 超时与异常封装。
- 实测：gpu04 主进程 PID 1575464，连续两轮 verify_e2e.py 全量通过（审计链 186 至 228），日志与口令权限 600、零口令泄露、零孤儿进程、零 GPU 占用；真实无头 Edge 五幕浏览器实测 ALL_BROWSER_5_ACT_CHECKS_PASSED。

### 3. 终审收口
- Codex Round 23 split-verify：DOC_VERDICT=PASS，DEMO_VERDICT=PASS_WITH_RISKS，P0/P1 缺陷均为 0。

## 截至本阶段的任务状态

- 主方案：`交付物/多租户平台架构设计方案.docx`（SHA256 d4ef815f9fae...）已通过 Codex PASS，待用户在 Word 中 Ctrl+A 后按 F9 刷新目录域至 33 项。
- 演示 Demo：`gpu04`（127.0.0.1:18090，PID 1575464）运行正常并通过双轮回归与真实浏览器五幕实测；详见 `demo/README.md`。
- 口径扫描：全部更新文档均通过 `tools/wording_scan.py`（BAN 0 处，soft 0 处）。
- 未提交 Git：第 20–23 轮变更与 `demo/` 源码均保留在工作区，待用户授权后统一提交。

## 下一步与验收

1. Word 目录刷新与分页目视核验（需用户操作）：打开主方案全选按 F9 更新目录域（确认 33 项）。
2. 领导汇报演示（立即可用）：本机建立 SSH 隧道 `ssh -N -L 127.0.0.1:18090:127.0.0.1:18090 gpu04`，投屏前用 `democtl.sh status` 获取口令完成浏览器解锁，现场巡检用 `democtl.sh health`，按 `demo/README.md` 6 分钟五幕剧本演示。
3. 按需提交 Git（需用户授权）：按 `GIT-PORTABLE-COMMIT` 核查提交范围。

## 依据

- [多租户平台架构设计方案.docx](../../../交付物/多租户平台架构设计方案.docx)
- [增量设计-租户服务订购与两阶段开通-v0.1.md](../../../交付物/增量设计-租户服务订购与两阶段开通-v0.1.md)
- [单域名收敛与第八章及Demo总实施计划书-v0.1.md](../../../交付物/单域名收敛与第八章及Demo总实施计划书-v0.1.md)
- [2026-12-27_r23-doc-demo-refinement_codex-cowork.md](../../../.cowork/2026-12-27_r23-doc-demo-refinement_codex-cowork.md)
- [README.md](../../../demo/README.md)
- [wording_scan.py](../../../tools/wording_scan.py)
- 会话证据　2026-12-27 用户确认执行第 23 轮收敛优化计划书，完成阶段 A 文档精修、阶段 B Demo 修补与 gpu04 双轮回归及无头 Edge 五幕浏览器实测，最终通过 Codex split-verify 收口

## 产出与快照

| 路径 | 角色 | 可变性 | 大小 | SHA256 |
|---|---|---|---|---|
| [多租户平台架构设计方案.docx](../../../交付物/多租户平台架构设计方案.docx) | deliverable | mutable | 2191919 | d4ef815f9fae |
| [多租户平台架构设计方案 - 1227-终审精修前副本.docx](../../../交付物/多租户平台架构设计方案%20-%201227-终审精修前副本.docx) | snapshot | immutable | 2190865 | 10cf2833de24 |
| [增量设计-租户服务订购与两阶段开通-v0.1.md](../../../交付物/增量设计-租户服务订购与两阶段开通-v0.1.md) | deliverable | mutable | 51114 | e6ed70729691 |
| [单域名收敛与第八章及Demo总实施计划书-v0.1.md](../../../交付物/单域名收敛与第八章及Demo总实施计划书-v0.1.md) | report | mutable | 5044 | 4007af57ba64 |
| [2026-12-27_r23-doc-demo-refinement_codex-cowork.md](../../../.cowork/2026-12-27_r23-doc-demo-refinement_codex-cowork.md) | report | mutable | 7391 | a9f44c545b54 |
| [README.md](../../../demo/README.md) | deliverable | mutable | 9797 | 263f8706d8e1 |
| [verify_e2e.py](../../../demo/scripts/verify_e2e.py) | repro-script | mutable | 18356 | 3d158b6138bb |
| [main.py](../../../demo/backend/app/main.py) | deliverable | mutable | 38714 | c6b37fb6ddc9 |
| [security.py](../../../demo/backend/app/security.py) | deliverable | mutable | 18192 | c02349a391cd |
| [models_sql.py](../../../demo/backend/app/models_sql.py) | deliverable | mutable | 22671 | 52cb3a428955 |
| [onboarding.py](../../../demo/backend/app/onboarding.py) | deliverable | mutable | 22025 | 62b42c5ec82a |
| [mode_b_manager.py](../../../demo/backend/app/mode_b_manager.py) | deliverable | mutable | 10538 | d73291463289 |

## 未决与已关闭事项

### 未决事项

- `DOC-WORD-TOC` [open · 阻塞] 在 Microsoft Word 中打开主方案更新目录域（Ctrl+A 后按 F9，目录项应由 29 项刷新至 33 项），目视核查新版图 1、扩展为 4 列的表 9 以及新增第八章与表 11 的分页排版（责任方：用户；触发：对外发审前）
- `GIT-PORTABLE-COMMIT` [open · 阻塞] 待核查并将 1221/1225/1227 变更、demo/ 源码与交接记录纳入 Git，同时解耦 verify_v5.py 对临时布局目录及旧图 1 尺寸的依赖（责任方：用户授权后执行；触发：换机或归档前）
- `DEMO-NONBLOCKING-RISKS` [deferred · 非阻塞] 保留的非阻断演示风险：极端并发下阶段二异步回调与冻结竞态（租户级拦截仍有效）、E2E 模式 B 审计断言未限定当轮序号、以及少量极端网络中断分支，升级试点服务前按需补强（责任方：后续演进；触发：从演示原型升级为试点服务前）
- `ARCH-ABC-INVENTORY` [deferred · 非阻塞] 既有业务子系统、集团既有独立业务系统与外部应用的模式 A/B/C 归属（含模式 C 跳转/代理方式）盘点后录入 service_catalog_item（责任方：业务方与接入团队；触发：子系统接入盘点阶段）
- `ARCH-KMS-CHOICE` [deferred · 非阻塞] K8s Secret 与平台密钥托管服务的现场具体产品选型与对接口径（责任方：架构与安全团队；触发：详细设计与部署阶段）
- `ARCH-PENDING-COMP` [deferred · 非阻塞] 阶段一开通失败退回 Pending 及先写库后触发编排的补偿细节（当前沿用现行架构口径）（责任方：研发团队；触发：控制面实现阶段）
- `FIG4-THREE-TBD` [open · 非阻塞] 核对图 4 任务书遗留的 3 项架构师确认事项（数据域绑定执行主体等）是否已随 v5 定稿关闭（责任方：架构师；触发：下次图 4 迭代或评审确认时）
- `ARCHIVE-WITH-MIGRATIONS` [deferred · 非阻塞] 归档 1219/1220/1221/1225/1227 过程副本前须同步写入 handoffs/migrations.json，避免打断历史记录校验（责任方：用户授权后执行；触发：决定清理过程副本时）
- `FIG6-CH7-TOPO-OPTIONAL` [deferred · 非阻塞] 第六至八章默认不硬加图；若面向集团或省公司领导及运维评审，优先仅在第七章（一）补 1 张轻量《集团—区域—场站三级部署拓扑图》（责任方：用户决策；触发：准备领导或运维专项评审前）
