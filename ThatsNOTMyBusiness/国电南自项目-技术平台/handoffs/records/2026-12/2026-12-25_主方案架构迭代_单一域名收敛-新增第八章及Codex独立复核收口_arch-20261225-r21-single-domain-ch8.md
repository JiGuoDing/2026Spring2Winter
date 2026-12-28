<!-- handoff-v1 {"artifacts":[{"mutability":"mutable","path":"交付物/多租户平台架构设计方案.docx","role":"deliverable","sha256":"10cf2833de243bbc2fffb586ca7037cd623229165214b6de765a92211af14470","size":2190865},{"mutability":"mutable","path":"tools/fig_v5/gen_fig1_v5.py","role":"repro-script","sha256":"290e3df82d21ddef96e407e20b1f40982ec2acc5c48171d8a3327ec246130448","size":10814},{"mutability":"mutable","path":"交付物/增量设计-租户服务订购与两阶段开通-v0.1.md","role":"deliverable","sha256":"1336d7b4ccd33f355db7f45f81ca33e0d3f50d7c6b23d60242259483a224c508","size":50749},{"mutability":"mutable","path":"交付物/单域名收敛与第八章及Demo总实施计划书-v0.1.md","role":"report","sha256":"36381913f433a8264838fbab29068b1ff73f81d05d0cec66a0eacd435a4327c6","size":4966},{"mutability":"mutable","path":".cowork/2026-12-25_domain-ch8-demo-plan_codex-cowork.md","role":"report","sha256":"d85f9bdca813fd45191b1b1d8cb70dc65d3f05245036f60d57db2236a136b43e","size":12363},{"mutability":"immutable","path":"交付物/多租户平台架构设计方案 - 1225-单域名与第八章修订前副本.docx","role":"snapshot","sha256":"b4674001d0aa27402dfb43b16c754073252e11470fe5b9c5b602d5926ced20e6","size":2178168}],"event":"2026-12-25","id":"arch-20261225-r21-single-domain-ch8","kind":"live","open_items":[{"blocking":true,"id":"DOC-WORD-TOC","owner":"用户","status":"open","summary":"在 Microsoft Word 中打开主方案更新目录域（Ctrl+A 后按 F9，目录项应由 29 项刷新至 33 项），目视核查新版图 1、扩展为 4 列的表 9 以及新增第八章与表 11 的分页排版","trigger":"对外发审前"},{"blocking":false,"id":"DEMO-GPU04-BUILD","owner":"antigravity+codex+用户","status":"open","summary":"阶段一已验收收口；待用户确认演示访问方式（自带笔记本 SSH 隧道投屏 vs 受控 HTTPS 端口）后启动阶段二 gpu04 瘦身版演示 Demo 开发与部署（1 个模块化 FastAPI + 1 个用户态 PostgreSQL 双 Schema/FORCE RLS/独立审计库 + 1 个按需模式 B 独占子进程 + 3 个核心工作台）","trigger":"领导汇报演示前"},{"blocking":true,"id":"GIT-PORTABLE-COMMIT","owner":"用户授权后执行","status":"open","summary":"待核查并将 1221/1225 变更与交接记录纳入 Git，同时解耦 verify_v5.py 对临时布局目录及旧图 1 尺寸的依赖","trigger":"换机或归档前"},{"blocking":false,"id":"ARCH-ABC-INVENTORY","owner":"业务方与接入团队","status":"deferred","summary":"既有业务子系统、集团既有独立业务系统与外部应用的模式 A/B/C 归属（含模式 C 跳转/代理方式）盘点后录入 service_catalog_item","trigger":"子系统接入盘点阶段"},{"blocking":false,"id":"ARCH-KMS-CHOICE","owner":"架构与安全团队","status":"deferred","summary":"K8s Secret 与平台密钥托管服务的现场具体产品选型与对接口径","trigger":"详细设计与部署阶段"},{"blocking":false,"id":"ARCH-PENDING-COMP","owner":"研发团队","status":"deferred","summary":"阶段一开通失败退回 Pending 及先写库后触发编排的补偿细节（当前沿用现行架构口径）","trigger":"控制面实现阶段"},{"blocking":false,"id":"FIG4-THREE-TBD","owner":"架构师","status":"open","summary":"核对图 4 任务书遗留的 3 项架构师确认事项（数据域绑定执行主体等）是否已随 v5 定稿关闭","trigger":"下次图 4 迭代或评审确认时"},{"blocking":false,"id":"ARCHIVE-WITH-MIGRATIONS","owner":"用户授权后执行","status":"deferred","summary":"归档 1219/1220/1221/1225 过程副本前须同步写入 handoffs/migrations.json，避免打断历史记录校验","trigger":"决定清理过程副本时"},{"blocking":false,"id":"FIG6-CH7-TOPO-OPTIONAL","owner":"用户决策","status":"deferred","summary":"第六至八章默认不硬加图；若面向集团或省公司领导及运维评审，优先仅在第七章（一）补 1 张轻量《集团—区域—场站三级部署拓扑图》","trigger":"准备领导或运维专项评审前"}],"parents":["arch-20261225-r20-delivery-modes"],"recorded":"2026-12-25T15:59:38+08:00","resolved_items":[],"roles":{"author":"antigravity+codex","executor":"antigravity","reviewer":"codex(gpt-6.3-astra max) + user","verification":"Codex split-verify + Python DOCX/XML/PNG 完整性校验 + wording_scan (BAN 0, soft 0)"},"sources":["README.md","tools/wording_scan.py","交付物/单域名收敛与第八章及Demo总实施计划书-v0.1.md",".cowork/2026-12-25_domain-ch8-demo-plan_codex-cowork.md","session:2026-12-25 业务方反馈单域名减负、落地可行性与 gpu04 演示 Demo 三项意见；Antigravity 与 Codex 完成两轮协同设计与第三轮瘦身审计后由用户批准执行，第 21 轮落库后完成 Codex split-verify 独立复核并修补全部 P1 与润色项"],"status":"待Word核验与收尾","summary":"按瘦身务实版完成第 21 轮主方案修订：10 段正文与 2 格表格收敛为单一固定域名加路径前缀（/admin/、/t/{tenant_id}/），重绘替换图 1（图 2–5 冻结），文末新增约千字三节一表第八章《落地实施与演进路径》（表 11），经 Codex split-verify 复核后全部修复 6 项 P1（含 39 处 w14:paraId 去重）与 5 条中文润色，并同步 D14/D15 台账。","task":"主方案架构迭代","title":"单一域名收敛、新增第八章及Codex独立复核收口"} -->
# 单一域名收敛、新增第八章及Codex独立复核收口

**主方案架构迭代** · 待Word核验与收尾 · 当次 · [返回索引](../../README.md)

事件 2026-12-25　记录 2026-12-25T15:59:38+08:00

按瘦身务实版完成第 21 轮主方案修订：10 段正文与 2 格表格收敛为单一固定域名加路径前缀（/admin/、/t/{tenant_id}/），重绘替换图 1（图 2–5 冻结），文末新增约千字三节一表第八章《落地实施与演进路径》（表 11），经 Codex split-verify 复核后全部修复 6 项 P1（含 39 处 w14:paraId 去重）与 5 条中文润色，并同步 D14/D15 台账。

前序　[服务交付模式（A/B/C）口径收口、表9扩展及三图同步更新](2026-12-25_主方案架构迭代_服务交付模式-A-B-C-口径收口-表9扩展及三_arch-20261225-r20-delivery-modes.md)

角色　author: antigravity+codex · executor: antigravity · reviewer: codex(gpt-6.3-astra max) + user · verification: Codex split-verify + Python DOCX/XML/PNG 完整性校验 + wording_scan (BAN 0, soft 0)

## 本次增量

### 1. 主方案第 21 轮修订（瘦身务实版）
- 留存只读备份 `交付物/多租户平台架构设计方案 - 1225-单域名与第八章修订前副本.docx`（`2,178,168 B`）。
- 精准修订 `10` 段正文（`P038/P044/P045/P046/P099/P104/P107/P127/P153/P172`）与 `2` 格表格（`T7R1C2/T8R1C2`）：全篇收敛为单一固定域名 + 路径前缀（`/admin/`、`/t/{tenant_id}/`），明确业务门户请求先核权换签再跳二级路径、按需服务展示态、管理/业务受众与会话分离、CSRF 与可信前端边界、Cilium API 版本现场实测确认、达梦 RLS 注入及异常清理。
- 文末新增**第八章《落地实施与演进路径》**（三节、`表 11` 4×4，列宽和 `8306 dxa`），明确既有睿思底座复用边界、一期最小范围生产试点不降第五章 L1 安全基线、以及演示原型与现网准入实测的边界。
- 仅重绘并替换 **图 1**（`tools/fig_v5/gen_fig1_v5.py` → `image1.png`，MD5 `bcd564bf`，`2400×1596`，300 DPI），**图 2–图 5 严格冻结未动**。

### 2. Codex `split-verify` 独立复核与收口修补
- Codex（`gpt-6.3-astra`, `max`）初评 `PASS_WITH_RISKS`（P0 为 0），指出 6 项 P1 与 5 条中文润色建议；已全部逐项修复：`P038/P127` 明确仅业务门户请求核对路径与令牌一致、`P045` 统一为跨租户切换必重签且清零“泛域名”词、`P186` 区分接入网关与三道校验防线、`P194` 限定为重型独占部署并拆清四类演练验收目标、`39` 处重复 `w14:paraId` 全部重新分配唯一值（总 `545`、`remaining_dups=0`），并采纳全部 5 处自然中文润色（`P046/P099/P172/P184/T11R2C3`）。

### 3. 决议台账与计划同步
- `增量设计-租户服务订购与两阶段开通-v0.1.md` 6.4 节扩展至 `D1–D15`（新增 `D14`、`D15`）；更新计划书与 `.cowork` 决议记录（含 Round 3 瘦身审计与 Round 4 复核结论）及 `README.md`。

## 截至本阶段的任务状态

- **权威主方案**：`交付物/多租户平台架构设计方案.docx`（SHA256 `10cf2833de24...`，`195` 段 `15,522` 字符、`11` 张表 `8,083` 字符，合计 `23,605` 字符，`5` 张 300 DPI v5 图）。
- **嵌图状态**：`image1.png` `bcd564bf`（`2400×1596`），`image2.png` `dc51ca14`、`image3.png` `be68d0ac`、`image4.png` `b42d9185`、`image5.png` `67ab2e19`（后四张均与备份逐字节一致）。
- **已验证**：`7` 项旧词（含`泛域名`、`独立管理域名`、`子域名为主`、`*.zhsc.chd.com`、`ClusterNetworkPolicy v1beta1`、`登录管理门户`、`事务开始前注入 RLS`）全篇 `0` 命中；`w14:paraId` 全局唯一（`545` 个、`0` 重复）；`P032` 目录结束标记与 29 对书签完好；`wording_scan.py` 全量 `BAN 0 处，soft 0 处`；Codex `split-verify` P0 为 0 且全部 P1/润色项已修复。
- **未验证**：尚未在 Microsoft Word 中刷新完整目录域（`Ctrl+A` → `F9`，预计 `29 → 33` 项）及目视检查整页渲染与表 11 分页；阶段二 `gpu04` 瘦身版 Demo 尚未开发部署；本轮尚未提交 Git。
- **冻结与边界**：`handoffs/README.md` 为唯一现行交接入口；严禁修改 `交付物/archive/` 下历史副本与冻结分册；答复遵守仓库级 `AGENTS.md`（默认纯 Markdown）。

## 下一步与验收

1. **Word 目视核验与目录刷新（需用户操作）**：在 Microsoft Word 中打开 `交付物/多租户平台架构设计方案.docx`，全选（`Ctrl+A`）按 `F9` 更新目录域（确认 33 项），目视检查新版图 1、表 9 四列与新增第八章（表 11）的分页排版。
2. **启动阶段二 `gpu04` 瘦身版演示 Demo（待用户确认访问方式）**：确认演示时采用“自带笔记本 SSH 加密隧道访问（零证书红屏、推荐）”还是“受控 HTTPS 端口”，随即推进 1 个模块化 FastAPI + 1 个用户态 PostgreSQL（双 Schema/`FORCE RLS`/独立审计库）+ 1 个按需模式 B 独占子进程 + 3 个核心工作台开发部署与 6 分钟五幕彩排。
3. **按需提交 Git（需用户授权）**：按 `GIT-PORTABLE-COMMIT` 核查提交范围并清理 `verify_v5.py` 旧路径与旧图 1 尺寸依赖。

## 依据

- [README.md](../../../README.md)
- [wording_scan.py](../../../tools/wording_scan.py)
- [单域名收敛与第八章及Demo总实施计划书-v0.1.md](../../../交付物/单域名收敛与第八章及Demo总实施计划书-v0.1.md)
- [2026-12-25_domain-ch8-demo-plan_codex-cowork.md](../../../.cowork/2026-12-25_domain-ch8-demo-plan_codex-cowork.md)
- 会话证据　2026-12-25 业务方反馈单域名减负、落地可行性与 gpu04 演示 Demo 三项意见；Antigravity 与 Codex 完成两轮协同设计与第三轮瘦身审计后由用户批准执行，第 21 轮落库后完成 Codex split-verify 独立复核并修补全部 P1 与润色项

## 产出与快照

| 路径 | 角色 | 可变性 | 大小 | SHA256 |
|---|---|---|---|---|
| [多租户平台架构设计方案.docx](../../../交付物/多租户平台架构设计方案.docx) | deliverable | mutable | 2190865 | 10cf2833de24 |
| [gen_fig1_v5.py](../../../tools/fig_v5/gen_fig1_v5.py) | repro-script | mutable | 10814 | 290e3df82d21 |
| [增量设计-租户服务订购与两阶段开通-v0.1.md](../../../交付物/增量设计-租户服务订购与两阶段开通-v0.1.md) | deliverable | mutable | 50749 | 1336d7b4ccd3 |
| [单域名收敛与第八章及Demo总实施计划书-v0.1.md](../../../交付物/单域名收敛与第八章及Demo总实施计划书-v0.1.md) | report | mutable | 4966 | 36381913f433 |
| [2026-12-25_domain-ch8-demo-plan_codex-cowork.md](../../../.cowork/2026-12-25_domain-ch8-demo-plan_codex-cowork.md) | report | mutable | 12363 | d85f9bdca813 |
| [多租户平台架构设计方案 - 1225-单域名与第八章修订前副本.docx](../../../交付物/多租户平台架构设计方案%20-%201225-单域名与第八章修订前副本.docx) | snapshot | immutable | 2178168 | b4674001d0aa |

## 未决与已关闭事项

### 未决事项

- `DOC-WORD-TOC` [open · 阻塞] 在 Microsoft Word 中打开主方案更新目录域（Ctrl+A 后按 F9，目录项应由 29 项刷新至 33 项），目视核查新版图 1、扩展为 4 列的表 9 以及新增第八章与表 11 的分页排版（责任方：用户；触发：对外发审前）
- `DEMO-GPU04-BUILD` [open · 非阻塞] 阶段一已验收收口；待用户确认演示访问方式（自带笔记本 SSH 隧道投屏 vs 受控 HTTPS 端口）后启动阶段二 gpu04 瘦身版演示 Demo 开发与部署（1 个模块化 FastAPI + 1 个用户态 PostgreSQL 双 Schema/FORCE RLS/独立审计库 + 1 个按需模式 B 独占子进程 + 3 个核心工作台）（责任方：antigravity+codex+用户；触发：领导汇报演示前）
- `GIT-PORTABLE-COMMIT` [open · 阻塞] 待核查并将 1221/1225 变更与交接记录纳入 Git，同时解耦 verify_v5.py 对临时布局目录及旧图 1 尺寸的依赖（责任方：用户授权后执行；触发：换机或归档前）
- `ARCH-ABC-INVENTORY` [deferred · 非阻塞] 既有业务子系统、集团既有独立业务系统与外部应用的模式 A/B/C 归属（含模式 C 跳转/代理方式）盘点后录入 service_catalog_item（责任方：业务方与接入团队；触发：子系统接入盘点阶段）
- `ARCH-KMS-CHOICE` [deferred · 非阻塞] K8s Secret 与平台密钥托管服务的现场具体产品选型与对接口径（责任方：架构与安全团队；触发：详细设计与部署阶段）
- `ARCH-PENDING-COMP` [deferred · 非阻塞] 阶段一开通失败退回 Pending 及先写库后触发编排的补偿细节（当前沿用现行架构口径）（责任方：研发团队；触发：控制面实现阶段）
- `FIG4-THREE-TBD` [open · 非阻塞] 核对图 4 任务书遗留的 3 项架构师确认事项（数据域绑定执行主体等）是否已随 v5 定稿关闭（责任方：架构师；触发：下次图 4 迭代或评审确认时）
- `ARCHIVE-WITH-MIGRATIONS` [deferred · 非阻塞] 归档 1219/1220/1221/1225 过程副本前须同步写入 handoffs/migrations.json，避免打断历史记录校验（责任方：用户授权后执行；触发：决定清理过程副本时）
- `FIG6-CH7-TOPO-OPTIONAL` [deferred · 非阻塞] 第六至八章默认不硬加图；若面向集团或省公司领导及运维评审，优先仅在第七章（一）补 1 张轻量《集团—区域—场站三级部署拓扑图》（责任方：用户决策；触发：准备领导或运维专项评审前）
