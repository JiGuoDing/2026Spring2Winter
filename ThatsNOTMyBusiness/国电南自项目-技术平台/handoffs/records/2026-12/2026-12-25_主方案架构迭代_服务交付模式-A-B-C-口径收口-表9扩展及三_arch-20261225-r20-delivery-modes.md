<!-- handoff-v1 {"artifacts":[{"mutability":"mutable","path":"交付物/多租户平台架构设计方案.docx","role":"deliverable","sha256":"b4674001d0aa27402dfb43b16c754073252e11470fe5b9c5b602d5926ced20e6","size":2178168},{"mutability":"mutable","path":"交付物/服务交付模式优化调整计划书-v0.1.md","role":"report","sha256":"743266401765f8f35a8feb60b3fae3ca2553081a68ac56b4999bb4b1e06b0ef1","size":39850},{"mutability":"mutable","path":"交付物/增量设计-租户服务订购与两阶段开通-v0.1.md","role":"deliverable","sha256":"bc8cf076354dcbda7fa03061ef5fba71393128699759be16b68ace28cc861dc9","size":49390},{"mutability":"mutable","path":"tools/fig_v5/gen_fig1_v5.py","role":"repro-script","sha256":"4b44d4b0e66fb690b579894015bb58876890d63308d51d68097c5a86f630e6ea","size":10768},{"mutability":"mutable","path":"tools/fig_v5/gen_fig3_v5.py","role":"repro-script","sha256":"e2b38c5316ec945f351739b688c80dc2d698640dfde4b87b1724238e549da301","size":7117},{"mutability":"mutable","path":"tools/fig_v5/gen_fig5_v5.py","role":"repro-script","sha256":"eed2c785ec7f06aec85620031a2acb456bc0eae651bdeb52cc96bd025cff5427","size":6060},{"mutability":"immutable","path":"交付物/多租户平台架构设计方案 - 1225-服务交付模式优化前副本.docx","role":"snapshot","sha256":"c9f518011aa492d15637ca6563deb13581a1ba5e91f1f6dc4e1936cb2191dbe8","size":2170788}],"event":"2026-12-25","id":"arch-20261225-r20-delivery-modes","kind":"live","open_items":[{"blocking":true,"id":"DOC-WORD-TOC","owner":"用户","status":"open","summary":"在 Microsoft Word 中打开主方案更新目录域（Ctrl+A 后按 F9），目视核查新版图 1（14.40×9.58 cm）、图 2、图 3、图 5、扩展为 4 列的表 9 以及第六章分页与跨页表格","trigger":"对外发审前"},{"blocking":true,"id":"GIT-PORTABLE-COMMIT","owner":"用户授权后执行","status":"open","summary":"待核查并将 1221/1225 新变更与交接记录纳入 Git，同时解耦 verify_v5.py 对临时布局目录的依赖","trigger":"换机或归档前"},{"blocking":false,"id":"ARCH-ABC-INVENTORY","owner":"业务方与接入团队","status":"deferred","summary":"既有业务子系统、集团既有独立业务系统与外部应用的模式 A/B/C 归属（含模式 C 跳转/代理方式）盘点后录入 service_catalog_item","trigger":"子系统接入盘点阶段"},{"blocking":false,"id":"ARCH-KMS-CHOICE","owner":"架构与安全团队","status":"deferred","summary":"K8s Secret 与平台密钥托管服务的现场具体产品选型与对接口径","trigger":"详细设计与部署阶段"},{"blocking":false,"id":"ARCH-PENDING-COMP","owner":"研发团队","status":"deferred","summary":"阶段一开通失败退回 Pending 及先写库后触发编排的补偿细节（当前沿用现行架构口径）","trigger":"控制面实现阶段"},{"blocking":false,"id":"FIG4-THREE-TBD","owner":"架构师","status":"open","summary":"核对图 4 任务书遗留的 3 项架构师确认事项（数据域绑定执行主体等）是否已随 v5 定稿关闭","trigger":"下次图 4 迭代或评审确认时"},{"blocking":false,"id":"ARCHIVE-WITH-MIGRATIONS","owner":"用户授权后执行","status":"deferred","summary":"归档 1219/1220/1221/1225 过程副本前须同步写入 handoffs/migrations.json，避免打断历史记录校验","trigger":"决定清理过程副本时"},{"blocking":false,"id":"FIG6-CH7-TOPO-OPTIONAL","owner":"用户决策","status":"deferred","summary":"第六、七章默认不硬加图；若面向集团或省公司领导及运维评审，优先仅在第七章（一）补 1 张轻量《集团—区域—场站三级部署拓扑图》","trigger":"准备领导或运维专项评审前"}],"parents":["arch-20261221-r17-r19-fig12-ch6"],"recorded":"2026-12-25T14:05:56+08:00","resolved_items":[],"roles":{"author":"antigravity","executor":"antigravity","reviewer":"user","verification":"Python DOCX/XML/PNG 完整性与旧词清零校验 + 高清目视审图 + wording_scan (BAN 0, soft 0)"},"sources":["README.md","tools/wording_scan.py","交付物/服务交付模式优化调整计划书-v0.1.md","session:2026-12-25 用户审阅通过《服务交付模式优化调整计划书-v0.1.md》，明确决策 1 扩展表 9 新增第 4 列、决策 2 顺修 L1 表 9/图 5 数据库表述、决策 3 同步重绘并替换图 1/图 3/图 5 后指令开始实施"],"status":"待Word核验与收尾","summary":"完成《服务交付模式优化调整计划书-v0.1.md》全部三项决策落库：统一模式 A（共享激活）/ B（独占部署）/ C（外部接入）命名与范围、修正与隔离等级（L0–L3）的制约关系、扩展表 9 为 4 列并顺修 L1 数据库表述、区分模式 B 常规/重型独占及模式 C 跳转/代理审计边界、归位按需延迟启动与租户自建应用，并同步重绘替换图 1/图 3/图 5 及更新增量设计台账 D13。","task":"主方案架构迭代","title":"服务交付模式（A/B/C）口径收口、表9扩展及三图同步更新"} -->
# 服务交付模式（A/B/C）口径收口、表9扩展及三图同步更新

**主方案架构迭代** · 待Word核验与收尾 · 当次 · [返回索引](../../README.md)

事件 2026-12-25　记录 2026-12-25T14:05:56+08:00

完成《服务交付模式优化调整计划书-v0.1.md》全部三项决策落库：统一模式 A（共享激活）/ B（独占部署）/ C（外部接入）命名与范围、修正与隔离等级（L0–L3）的制约关系、扩展表 9 为 4 列并顺修 L1 数据库表述、区分模式 B 常规/重型独占及模式 C 跳转/代理审计边界、归位按需延迟启动与租户自建应用，并同步重绘替换图 1/图 3/图 5 及更新增量设计台账 D13。

前序　[图1四层化重构、图2自然化及第六章语序顺畅](2026-12-21_主方案架构迭代_图1四层化重构-图2自然化及第六章语序顺畅_arch-20261221-r17-r19-fig12-ch6.md)

角色　author: antigravity · executor: antigravity · reviewer: user · verification: Python DOCX/XML/PNG 完整性与旧词清零校验 + 高清目视审图 + wording_scan (BAN 0, soft 0)

## 本次增量

### 1. 主方案正文与表格收口（第 20 轮）
- 改前确认无 Word 锁文件，留存只读备份 `交付物/多租户平台架构设计方案 - 1225-服务交付模式优化前副本.docx`（`2,170,788 B`）。
- 严格按计划书更新 `16` 个正文段落（`P039/P046/P075/P080–P085/P091/P094/P107/P118/P127/P138/P168`），保留原有字体与 `eastAsia="zh-CN"` 属性；`P085` 取消项目符号改为 `Normal` 承接段，将按需延迟启动归位为模式 B 重算力能力选项并将全模式接入盘点句移至段末。
- 更新 `表 3`（`T3R6C3`、`T3R7C2` `delivery_mode` → `supported_delivery_modes`、`T3R7C3`）与 `表 5`（`T5R2C1–C3`、`T5R3C2`、`T5R4C2`）；将 `表 9` 扩展为 `5×4`（列宽 `[1250, 2250, 2400, 2406]` dxa，合计 `8306 dxa`），顺修 `T9R2C2` 为“分板块独立库实例 + 租户独立 Schema”并新增第 4 列“适配交付模式与约束”。

### 2. 三张 v5 架构图重绘与无损嵌入
- 更新 `gen_fig1_v5.py`（`extt`、`ext_3`、图例第 3 项）、`gen_fig3_v5.py`（`f1` 卡片三条模式文案）与 `gen_fig5_v5.py`（L1 数据与中间件首行“分板块库 + 租户独立 Schema”）；重绘 300 DPI PNG 并目视审图通过后直接替换 `.docx` 内对应 PNG 字节，保持 `wp:extent` 与 `a:ext` 原值不变（图 1 `c149bed2`、图 3 `be68d0ac`、图 5 `67ab2e19`；图 2 `dc51ca14` 与图 4 `b42d9185` 未动）。

### 3. 计划书、增量台账与导航同步
- 更新 `交付物/服务交付模式优化调整计划书-v0.1.md` 状态为已执行落库。
- 更新 `交付物/增量设计-租户服务订购与两阶段开通-v0.1.md` 6.4 节决议台账至 `D1–D13`（新增 `D13`）并对齐 6.5 节待确认项表述；同步更新 `README.md` 权威交付物摘要。

## 截至本阶段的任务状态

- **权威主方案**：`交付物/多租户平台架构设计方案.docx`（`2,178,168 B`，SHA256 `b4674001d0aa...`，`181` 段 `13,754` 字符、`10` 张表 `7,379` 字符，合计 `21,133` 字符，表 9 为 `5×4` 共 `8306 dxa`，`5` 张 v5 图）。
- **嵌图状态**：`image1.png` `c149bed2`（`2400×1596`）、`image2.png` `dc51ca14`（未动）、`image3.png` `be68d0ac`（`2400×2082`）、`image4.png` `b42d9185`（未动）、`image5.png` `67ab2e19`（`2400×1069`），均 300 DPI。
- **已验证**：`P085` 样式已转为 `Normal`；8 项旧词（`外部 SaaS`、`外部第三方 SaaS`、`外部单点接入`、`二者相互独立`、`Lazy Provisioning`、`按需懒启动`、`模式 A（逻辑激活`、`实例与 Schema 均独立`）全文 `0` 命中；9 项新口径词全部准确落位；主方案全文及三张重绘脚本通过 `tools/wording_scan.py`（`BAN 0 处，soft 0 处`）；三张新 PNG 高清目视检查无遮挡、无越界。
- **未验证**：尚未在 Microsoft Word 中打开主方案刷新目录域（`Ctrl+A` → `F9`），未目视核查扩展后的 4 列表 9 折行、图 1/图 3/图 5 及跨页排版效果；本轮变更尚未提交 Git。
- **冻结与边界**：`handoffs/README.md` 为唯一现行交接入口；严禁修改 `交付物/archive/` 下历史副本与冻结分册；答复遵循仓库级 `AGENTS.md`（默认纯 Markdown）。

## 下一步与验收

1. **Word 目视核验与目录刷新（需用户操作）**：在 Microsoft Word 中打开 `交付物/多租户平台架构设计方案.docx`，全选（`Ctrl+A`）按 `F9` 更新目录域，目视核查新版表 9（4 列排版）、图 1、图 3、图 5 及分页情况，验收后关闭 `DOC-WORD-TOC`。
2. **按需提交 Git（需用户授权）**：如准备提交本轮里程碑，先核查工作树并按 `GIT-PORTABLE-COMMIT` 决定提交范围与清理 `verify_v5.py` 临时路径依赖。
3. **接入盘点落表（业务协同）**：在子系统接入盘点阶段按 `ARCH-ABC-INVENTORY` 将既有子系统、集团既有独立系统与外部应用的模式 A/B/C（含模式 C 跳转或代理）逐项录入 `service_catalog_item`。

## 依据

- [README.md](../../../README.md)
- [wording_scan.py](../../../tools/wording_scan.py)
- [服务交付模式优化调整计划书-v0.1.md](../../../交付物/服务交付模式优化调整计划书-v0.1.md)
- 会话证据　2026-12-25 用户审阅通过《服务交付模式优化调整计划书-v0.1.md》，明确决策 1 扩展表 9 新增第 4 列、决策 2 顺修 L1 表 9/图 5 数据库表述、决策 3 同步重绘并替换图 1/图 3/图 5 后指令开始实施

## 产出与快照

| 路径 | 角色 | 可变性 | 大小 | SHA256 |
|---|---|---|---|---|
| [多租户平台架构设计方案.docx](../../../交付物/多租户平台架构设计方案.docx) | deliverable | mutable | 2178168 | b4674001d0aa |
| [服务交付模式优化调整计划书-v0.1.md](../../../交付物/服务交付模式优化调整计划书-v0.1.md) | report | mutable | 39850 | 743266401765 |
| [增量设计-租户服务订购与两阶段开通-v0.1.md](../../../交付物/增量设计-租户服务订购与两阶段开通-v0.1.md) | deliverable | mutable | 49390 | bc8cf076354d |
| [gen_fig1_v5.py](../../../tools/fig_v5/gen_fig1_v5.py) | repro-script | mutable | 10768 | 4b44d4b0e66f |
| [gen_fig3_v5.py](../../../tools/fig_v5/gen_fig3_v5.py) | repro-script | mutable | 7117 | e2b38c5316ec |
| [gen_fig5_v5.py](../../../tools/fig_v5/gen_fig5_v5.py) | repro-script | mutable | 6060 | eed2c785ec7f |
| [多租户平台架构设计方案 - 1225-服务交付模式优化前副本.docx](../../../交付物/多租户平台架构设计方案%20-%201225-服务交付模式优化前副本.docx) | snapshot | immutable | 2170788 | c9f518011aa4 |

## 未决与已关闭事项

### 未决事项

- `DOC-WORD-TOC` [open · 阻塞] 在 Microsoft Word 中打开主方案更新目录域（Ctrl+A 后按 F9），目视核查新版图 1（14.40×9.58 cm）、图 2、图 3、图 5、扩展为 4 列的表 9 以及第六章分页与跨页表格（责任方：用户；触发：对外发审前）
- `GIT-PORTABLE-COMMIT` [open · 阻塞] 待核查并将 1221/1225 新变更与交接记录纳入 Git，同时解耦 verify_v5.py 对临时布局目录的依赖（责任方：用户授权后执行；触发：换机或归档前）
- `ARCH-ABC-INVENTORY` [deferred · 非阻塞] 既有业务子系统、集团既有独立业务系统与外部应用的模式 A/B/C 归属（含模式 C 跳转/代理方式）盘点后录入 service_catalog_item（责任方：业务方与接入团队；触发：子系统接入盘点阶段）
- `ARCH-KMS-CHOICE` [deferred · 非阻塞] K8s Secret 与平台密钥托管服务的现场具体产品选型与对接口径（责任方：架构与安全团队；触发：详细设计与部署阶段）
- `ARCH-PENDING-COMP` [deferred · 非阻塞] 阶段一开通失败退回 Pending 及先写库后触发编排的补偿细节（当前沿用现行架构口径）（责任方：研发团队；触发：控制面实现阶段）
- `FIG4-THREE-TBD` [open · 非阻塞] 核对图 4 任务书遗留的 3 项架构师确认事项（数据域绑定执行主体等）是否已随 v5 定稿关闭（责任方：架构师；触发：下次图 4 迭代或评审确认时）
- `ARCHIVE-WITH-MIGRATIONS` [deferred · 非阻塞] 归档 1219/1220/1221/1225 过程副本前须同步写入 handoffs/migrations.json，避免打断历史记录校验（责任方：用户授权后执行；触发：决定清理过程副本时）
- `FIG6-CH7-TOPO-OPTIONAL` [deferred · 非阻塞] 第六、七章默认不硬加图；若面向集团或省公司领导及运维评审，优先仅在第七章（一）补 1 张轻量《集团—区域—场站三级部署拓扑图》（责任方：用户决策；触发：准备领导或运维专项评审前）
