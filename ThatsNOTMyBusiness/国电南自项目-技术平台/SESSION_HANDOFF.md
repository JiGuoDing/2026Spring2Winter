# Session Handoff: 国电南自项目—集团级多租户技术平台架构设计方案

> 本交接文档完整记录截至 2026-12-11 的架构定稿状态、已拍板与已拒绝决策、最新主方案基线及两份待施工迭代计划，使任意新会话或新机器上的 Agent 无需访问原对话即可确认待定项并推进主方案更新。

| Field | Value |
|---|---|
| Generated | 2026-12-11 20:23, Asia/Shanghai (UTC+8) |
| Source agent / session | Antigravity conversation `299b3024-cb99-4d50-905d-b2873e6574c9` |
| Handoff scope | Session plus project state（项目 `国电南自项目-技术平台`） |
| Project root | 仓库相对路径：`ThatsNOTMyBusiness/国电南自项目-技术平台`（本机路径：`q:\workspace\2026Spring2Winter\ThatsNOTMyBusiness\国电南自项目-技术平台`） |
| Repository state | `main` 分支 @ `85e677c`（`2026-12-11 01:15:51 +0800`）；本项目下有 2 个未跟踪的规划文件（`交付物/迭代计划-资源应用数据权限与认证衔接-v0.1.md`、`交付物/迭代计划-租户创建与资源权限分配流程细化-v0.1.md`，加上本次生成的 `SESSION_HANDOFF.md`），主方案 `.docx` 及其余项目文件均无未提交改动；仓库同级目录（如 `MasterGraduationProject`）存在与本项目无关的脏工作区 |
| Target environment | 另一位 Agent / 新对话会话 / 可能迁移至新机器 |
| Document completeness | Complete with listed gaps（仅余第 11 节 4 项用户确认与存量系统模式盘点清单待确认） |

## 1. 60-second continuation brief

- **Objective:** 在最新主方案 `交付物/多租户平台架构设计方案 - 1202.docx` 中，以**纯总体架构粒度（不动详细模块分册）**补齐客户方 2026-12-11 交流提出的两个核心问题：① **资源—应用—数据**三层之间的认证传递、凭据路由与权限绑定机制（含端到端示意图）；② **租户创建、分级配额切分、服务与首任管理员及人员分配、控制面交互顺序与失败回滚原则**（含四泳道流程图）。
- **Definition of done:** ① 先获得用户对第 11 节待确认项的明确拍板；② 留存只读备份 `交付物/多租户平台架构设计方案 - 1202-迭代前副本.docx`；③ 生成高清示意图并用视觉查看工具确认无遮挡、无溢出、无缺字方块；④ 原位更新 `多租户平台架构设计方案 - 1202.docx`（保持原字体/缩进/表框，同步目录、图号、表号，并同步 `增量设计-租户服务订购与两阶段开通-v0.1.md`）；⑤ 人工“去 AI 味”复查通过，`tools/wording_scan.py` 对主方案导出全文与增量文档均输出 `BAN 0 处，soft 0 处`，且未修改章节/表格/图片/备份文件 XML 字节一致。
- **Current state:** 上一轮增量设计（租户分级重构、两阶段开通、配额双轨、第四章（三）接入校验）已合入并交付用户；用户于 2026-12-04 手工补齐目录与列表格式形成最新基线 `多租户平台架构设计方案 - 1202.docx`。2026-12-11 本会话已将新一轮需求对齐并拆解成两份自包含迭代计划文档，**尚未修改 `1202.docx` 或任何 `.docx` 文件**。
- **Next move:** 在动手修改任何文档前，先向用户一次确认第 11 节的 4 项统筹问题（核心是两份迭代是否合并施工，以及 `图 3`/`图 4`/`图 5` 的分工重排）。
- **Main uncertainty:** 用户尚未拍板是否将两份迭代计划合并在同一轮施工中修改 `1202.docx`，以及是否采用 `图 3`（创建与分配时序）+ `图 4`（资源—应用—数据权限认证流转）+ `图 5`（隔离全景）的图号重构方案。
- **Must preserve:** ① 只写总体架构主方案，**不修改**各配套模块分册（`交付物/*方案-v0.1.md`）；② 修改 `1202.docx` 前必先留存副本，且严禁改动既有 `多租户平台架构设计方案-合入增量前副本.docx`；③ 守住纯中文模块名、集团 IAM、权威数据源、强制升档条件、三级阈值等定稿口径；④ 严守 `AGENTS.md`（禁止默认生成 HTML 页面）；⑤ 修改后必须人工去 AI 味（不写“机机调用”、概念对称空套标题或双破折号长句）。

## 2. User intent and boundaries

### Goal
面向发电集团多租户技术平台评审与架构交底，保持总体架构设计方案高内聚、可读、具备清晰实现指导性且不越界落入研发详细设计说明书，消除评审方对“各层权限孤立、空架子”“缺少创建与分配流程指导”的疑虑。

### Deliverables

| ID | Deliverable | Required form | Acceptance criteria | Status |
|---|---|---|---|---|
| D-01 | 主方案前序合入版 | `交付物/多租户平台架构设计方案 - 1201.docx`（原 `多租户平台架构设计方案.docx` 改名归档） | 含九模块、分级重构、两阶段开通、配额双轨与接入规则 | Done（已被用户排版版 `1202.docx` 继承） |
| D-02 | 当前最新主方案基线 | `交付物/多租户平台架构设计方案 - 1202.docx` | 用户于 `2026/12/4` 补齐目录与列表样式 | Done（现行待迭代目标文件） |
| D-03 | 资源—应用—数据衔接迭代计划 | `交付物/迭代计划-资源应用数据权限与认证衔接-v0.1.md` | `wording_scan.py` 输出 `BAN 0, soft 0`，明确 4 断点与 5 类数据权限落点 | Done（Verified 2026-12-11） |
| D-04 | 租户创建与分配流程迭代计划（纯架构收薄版） | `交付物/迭代计划-租户创建与资源权限分配流程细化-v0.1.md` | `wording_scan.py` 输出 `BAN 0, soft 0`，增补控制在不到 1 页 | Done（Verified 2026-12-11） |
| D-05 | 本会话交接包 | `SESSION_HANDOFF.md` | 通过完整性审计与用语扫描，可供跨 Agent 无损续接 | Done（本步生成） |
| D-06 | 下一轮主方案融合更新 | 更新后的 `交付物/多租户平台架构设计方案 - 1202.docx` + 留存副本 + 同步 `增量设计-v0.1.md` 台账 | 获得用户确认后施工；全量结构、视觉与 `wording_scan.py` 通过 | Pending（等待第 11 节确认） |

### Scope
- **Included:**
  - 更新总体架构主方案 `交付物/多租户平台架构设计方案 - 1202.docx` 及其嵌入式流程图，并在 `交付物/增量设计-租户服务订购与两阶段开通-v0.1.md` 同步登记决议。
  - 围绕“资源—应用—数据权限与认证端到端衔接”与“分层创建/三类分配/回滚架构原则”补齐方案正文、精简对照表与高清示意图。
- **Excluded:**
  - **不修改任何配套模块分册**（`交付物/*方案-v0.1.md`），用户明确确认详细分册不是其当前任务范围。
  - 不写入 10 位编码具体分段模板/资源前缀派生表、SPI 接口入参字段详表、大段 SQL DDL 或代码片段。
  - 不引入租户级灰度发布、三层配置继承引擎等重型机制。
- **Constraints:**
  - `AGENTS.md` 硬约束：除用户显式要求或调用 HTML 技能外，禁止生成 HTML 回复，统一输出纯 Markdown 或文本。
  - Word 版式约束：`1202.docx` 采用原位编辑或相邻锚点深拷贝 `<w:pPr>`/`<w:rPr>`/`<w:tbl>`，列表使用 `List Paragraph` 样式，不得破坏现有样式、页码目录或未改图文。
- **Success priorities:**
  1. **架构边界准确**（可指导研发理解核心机理，又不越界到接口/编码细则）；
  2. **表述像资深架构师亲笔撰写的工程材料**（零 AI 腔、零生硬自造词、零概念强行对称）；
  3. **版式与历史口径零回归**（`wording_scan.py` `BAN 0, soft 0`、旧编号零回流、副本零改动）。

### User preferences and decision-critical wording

| ID | Preference or quotation | Why it matters | Source |
|---|---|---|---|
| U-01 | “都改成集团 IAM 吧，避免出现捏造的现象” | 全篇人员身份源严禁出现未确认的第三方或旧系统代号，统一写作“集团 IAM” | 用户早期请求 #1 |
| U-02 | “修改 `多租户平台架构设计方案.docx` …… 可以先保留一个副本然后再开始修改” | 任何重要改版动工前必须先复制留存只读“迭代前副本” | 用户早期请求 #10 |
| U-03 | “你觉得这样设计‘租户与系统’是否有点复杂呢？”→“这个简化版的思路不错……不要写‘机机调用’，不要有这种 AI 味的表述，换成符合一般人类写的设计方案的表述风格。” | 宁简勿繁，不要过度设计；删除所有刻意概念对比标题与生硬缩写（如“机对机/两字简称”“人与系统/租户与系统”对比） | 2026-12-02 对话 |
| U-04 | “我不想写详细分册，因为那不是我的任务了，我只需要写好设计方案，把握整体架构就行。” | 严格锁死修改范围：只改总体设计方案 `.docx`，不改 `*方案-v0.1.md` | 2026-12-11 对话 |
| U-05 | “再回头看一下……还是不是架构层面的？有没有太细了……好的，就按这个思路修改优化一下迭代计划书吧。” | 主方案增补必须守住纯架构边界，不写编码分段/前缀模板和 SPI 入参字段表 | 2026-12-11 对话 |
| U-06 | “Do not create HTML pages by default.” | 回复必须保持纯 Markdown 文本 | `../../AGENTS.md` |

## 3. Decision record

| ID | Status | Decision or fact | Rationale and evidence | Consequence | Source |
|---|---|---|---|---|---|
| K-01 | **Confirmed** | **D1 服务目录归属**：目录元数据与订购台账归“租户模型与生命周期”，门户与服务台仅作交互展现入口 | 保持门户无状态、同源数据控制；已合入主方案表 1、表 2 | 后续新增端到端链路图时，服务目录元数据继续挂在租户控制面 | `增量设计-v0.1.md` §6.4 D1、`1202.docx` T0/T1 |
| K-02 | **Confirmed** | **D2 订购粒度**：`tenant_subscription` 采用单层 `service_id`，保留可选 `solution_id`/`product_id` 兼容两级目录 | 领域表简洁且不锁死客户概念模型对接 | 表 3 已包含 `tenant_subscription` 与 `service_catalog_item` | `增量设计-v0.1.md` §6.4 D2、`1202.docx` T2 |
| K-03 | **Confirmed** | **D3 租户分级模型**：一级按行政/区域、二级按行业/业态、基层电厂/场站默认落入二级组织树（`org_id`），满足 3 条件且经审批可例外单设独立电厂为二级租户 | 避免条块交错与数百小场站租户碎片化 | 新建租户与分配流程必须按一级/二级/场站三条路径分别说明 | `增量设计-v0.1.md` §6.4 D3、`1202.docx` P053–P055 |
| K-04 | **Confirmed** | **D4 配额双轨机制**：轻量级（弱关联，自动下发）+ 重量级（强关联，派发运维工单协同），以 4 条规则自动判定 | 兼顾日常变更效率与物理扩容/跨档迁移可行性 | 在创建/配额分配流程中沿用此分流逻辑 | `增量设计-v0.1.md` §6.4 D4、`1202.docx` P119–P120 |
| K-05 | **Confirmed** | **D5/D6 两阶段开通口径**：统一门户、统一待办等共性基础服务为不可取消默认必选项，随阶段一底座同步激活；既有子系统与外部 SaaS 的模式 A/B/C 清单暂不预设，留待盘点后入 `service_catalog_item` | 保证底座可用性，同时避免拍脑袋预设存量系统改造形态 | 阶段一/二流程与示意图必须按此口径绘制，不能写死具体子系统所属模式 | `增量设计-v0.1.md` §6.4 D5/D6、`1202.docx` P065–P066 |
| K-06 | **Confirmed** | **D7 第四章（三）纯工程表述**：聚焦“先验租户状态与订购再验个人 RBAC”及“外部接口凭客户端凭证/后台任务显式传 `tenant_id` 加载 `TenantContext`”，配套 3 行接入场景表（表 5） | 用户驳回概念对称写法及“机机”用词，要求回归一般人类工程文档风格 | `1202.docx` P086–P089、T4 已定型；下一轮画新图时复用相同术语 | `1202.docx` P086–P089、`增量设计-v0.1.md` §5.5 & D7 |
| K-07 | **Confirmed** | **12 月 4 日主方案基线迁移**：用户已将合入后的文档存为 `交付物/多租户平台架构设计方案 - 1202.docx` 并补充页码目录及 `List Paragraph` 样式 | 经文件列表时间戳与 `difflib` 结构核验确认 | 下一轮所有改动锚点必须以 `1202.docx`（133 段）为准，不得使用 `1201.docx` 的旧索引 | 文件系统核验 2026-12-11 |
| K-08 | **Confirmed** | **本轮迭代不改模块分册，仅更新主方案且守住纯架构边界**：不写 10 位编码段位与 8 行命名派生表、不写 5 个 SPI 入参表、不用 `Finalizer`/`request_id`/`CR.status.conditions` 等代码级细节 | 用户确认其职责为把握整体架构、不写详细分册，且已批准收薄后的 `迭代计划-租户创建与资源权限分配流程细化-v0.1.md` | 施工时主方案第三章（三）增补压缩至不到 1 页；第四章（四）保持机制级端到端说明 | 2026-12-11 对话与收薄后迭代计划 |
| K-09 | **Proposed** | **两份迭代合并施工与图号重排提案**：建议在同一施工批次修改 `1202.docx`，把创建与分配泳道图作为新版 `图 3`，把资源—应用—数据端到端流转图作为第四章新增 `图 4`，原 `图 4（L0–L3 隔离方案总览）` 顺延为 `图 5` | 合并施工只需做一次备份、目录/图号重排和全量验收，5 张图各司其职零重复 | **尚未获用户确认**；开工前须优先提问确认 | `迭代计划-租户创建...-v0.1.md` §5 Q1/Q2 |
| K-10 | **Proposed** | **五类数据覆盖范围与底层凭据托管通用口径**：正文与新图拟覆盖达梦/金仓、Ceph、IoTDB/Doris、Redis/MQ、大模型知识库（RAG）5 类形态；凭据托管写通用口径 `K8s Secret / 平台密钥托管服务` | 主方案目前未引入 Vault 等特定产品，避免无依据绑定选型 | **尚未获用户确认**；可在确认 Q1/Q2 时一并确认 | `迭代计划-资源应用数据...-v0.1.md` §5 Q2/Q3 |

## 4. Current state

### Completed work

| ID | Work | Output | Verification | Status |
|---|---|---|---|---|
| W-01 | 增量设计合入与第四章（三）工程化改造 | `交付物/多租户平台架构设计方案 - 1201.docx`（原名）、`增量设计-v0.1.md`、保留 `合入增量前副本.docx` | `wording_scan.py` `BAN 0, soft 0`；未改段 XML 零差异（2026-12-02） | Verified |
| W-02 | 用户侧排版整理 | `交付物/多租户平台架构设计方案 - 1202.docx`（`2026/12/4 12:46:15`） | Python 脚本核验 `133` 段、`7` 表、`4` 图、`1,216,123` 字节（2026-12-11） | Verified |
| W-03 | 资源—应用—数据认证权限衔接规划 | `交付物/迭代计划-资源应用数据权限与认证衔接-v0.1.md` | `wording_scan.py` `BAN 0, soft 0`；禁用正则全 0；`1202.docx` 未动 | Verified |
| W-04 | 租户创建与分配流程规划（纯架构收薄版） | `交付物/迭代计划-租户创建与资源权限分配流程细化-v0.1.md` | `wording_scan.py` `BAN 0, soft 0`；`Finalizer`/`request_id`/禁词/双破折号均 0；`1202.docx` 未动 | Verified |

### Current implementation and workspace state
- **Verified at:** 2026-12-11 20:23 (+08:00)
- **Repository:** `main` 分支 @ `85e677c`；`ThatsNOTMyBusiness/国电南自项目-技术平台/` 下仅新生成上述 2 份迭代计划 `.md` 与本 `SESSION_HANDOFF.md` 为未跟踪文件，其余所有文档已提交且干净。
- **Running services or jobs:** 无后台常驻进程、无运行中 subagent（系统曾通知重启，无残留任务）。
- **Build / test status:** 两份迭代计划均已通过 `tools/wording_scan.py`（`BAN 0 处，soft 0 处`）及全套禁词正则扫描；`多租户平台架构设计方案 - 1202.docx` 保持 `1,216,123` 字节未改。
- **Known incomplete areas:**
  - `1202.docx` 尚未执行新一轮更新（待用户确认第 11 节问题后施工）；
  - 新版 `图 3`（创建与多维分配泳道图）及新 `图 4`（资源—应用—数据端到端认证与权限流转图）尚未绘制 PNG；
  - `增量设计-租户服务订购与两阶段开通-v0.1.md` 尚待主方案改完后补充对应决议条目；
  - 客户存量“华电睿思”既有能力板块与计划接入外部 SaaS 系统的模式 A/B/C 盘点清单尚未确定（属于后续接入盘点阶段外部依赖）。

## 5. Alternatives, rejected paths, and superseded decisions

| ID | Option | Status | Reason | Conditions that would justify revisiting |
|---|---|---|---|---|
| A-01 | 5 维度重型“租户 ↔ 系统”扩展（含租户级灰度发布、版本锁定、三层配置继承引擎） | **Rejected** | 用户认为过重；对存量业务子系统改造代价大，属于过度设计 | 仅当未来合同明确要求多租户独立版本灰度与多层配置继承中心时 |
| A-02 | 第四章（三）标题写“‘人与系统’与‘租户与系统’的关系边界”及正文用“机机调用” | **Rejected** | 用户明确指出概念划分过于刻意且“机机调用”AI 味重 | 无（永久保持自然工程表述） |
| A-03 | 在 `1202.docx` 之外同步改写 `交付物/*方案-v0.1.md` 配套详细分册 | **Rejected** | 用户明确表示不写详细分册，仅把控总体架构主方案 | 用户明确指令启动各分册详细设计对齐时 |
| A-04 | 在第三章展开“10 位编码分段模板（2+2+1+5）与 8 行命名派生表”“5 个 SPI 入参表”及 `Finalizer`/`request_id`/`CR.status.conditions` | **Superseded / Rejected** | 经架构层级审查，这些属于详细设计/编码规范，易与后续开发细节或集团既定编码冲突 | 用户后续决定将总体方案转为详细设计说明书时 |
| A-05 | 保留旧术语（历史模块编号 `M1–M9` 除 `DM8` 外、`4A`、旧合规令号、`唯一真源`、`一票否决`、`水位线`、`A/B/C 组` 及 `tools/wording_scan.py` 中的禁用/空套词） | **Superseded** | 项目既有统一术语规范与 `tools/wording_scan.py` 强制约束 | 仅在维护无关的纯历史归档文件时例外 |
| A-06 | 在答复中默认生成可视化 HTML 页面 | **Rejected** | 仓库级 `AGENTS.md` 强制禁止 | 用户显式输入 `@answer-me-with-html` 或要求 HTML |

## 6. Artifacts and source map

| ID | Artifact or source | Role | Location | Authority | Last verified |
|---|---|---|---|---|---|
| S-01 | `多租户平台架构设计方案 - 1202.docx` | **当前权威主方案与唯一待改目标** | `交付物/多租户平台架构设计方案 - 1202.docx` | Authoritative（最新文件，`133` 段、`7` 表、`4` 图） | 2026-12-11 |
| S-02 | `迭代计划-资源应用数据权限与认证衔接-v0.1.md` | 迭代计划一（运行态三层权限与认证流转） | `交付物/迭代计划-资源应用数据权限与认证衔接-v0.1.md` | Authoritative（2026-12-11 定稿规划） | 2026-12-11 |
| S-03 | `迭代计划-租户创建与资源权限分配流程细化-v0.1.md` | 迭代计划二（租户创建、分配与回滚纯架构收薄版） | `交付物/迭代计划-租户创建与资源权限分配流程细化-v0.1.md` | Authoritative（2026-12-11 收薄定稿规划） | 2026-12-11 |
| S-04 | `增量设计-租户服务订购与两阶段开通-v0.1.md` | 前序增量决议与工程口径台账（D1–D7） | `交付物/增量设计-租户服务订购与两阶段开通-v0.1.md` | Supporting（下轮施工后同步补记决议） | 2026-12-02 |
| S-05 | `多租户平台架构设计方案-合入增量前副本.docx` | 12 月 1 日原始基线备份 | `交付物/多租户平台架构设计方案-合入增量前副本.docx` | Historical baseline（只读禁改） | 2026-12-02 |
| S-06 | `多租户平台架构设计方案 - 1201.docx` | 12 月 2 日合入后未加目录版 | `交付物/多租户平台架构设计方案 - 1201.docx` | Historical reference only | 2026-12-11 |
| S-07 | `HANDOFF.md` | 项目早期交接手册（背景、历史决策背景） | `HANDOFF.md` | Supporting background | 2026-11-28 |
| S-08 | `tools/wording_scan.py` | BAN / soft 用语自动检查脚本 | `tools/wording_scan.py` | Authoritative lint gate | 2026-12-11 |
| S-09 | `AGENTS.md` | 回复格式用户强制规则（禁止默认 HTML） | `../../AGENTS.md` | Authoritative user rule | 2026-12-11 |
| S-10 | 本机绘图脚本 `gen_revised_figs.py`（机器路径） | 复用色板与字体渲染 `fig1`–`fig4` 的 Pillow 脚本（内含过时的第 399 行旧图 4 文本注意仅复用其配色与工具函数） | 本机绝对路径：`C:\Users\48520\.gemini\antigravity\brain\299b3024-cb99-4d50-905d-b2873e6574c9\scratch\gen_revised_figs.py`（可移植替代：用 `Pillow` 按两份迭代计划规范新建绘图脚本） | Supporting scratch script（machine-specific） | 2026-12-11 |

## 7. Environment and reproduction

| Item | Value |
|---|---|
| Operating system | Windows（Windows PowerShell 5.1；不可用 `&&` 链式执行，改用 `;` 与 `$LASTEXITCODE`） |
| Runtime / compiler / application versions | `Python 3.14.10`（本机路径：`C:\Users\48520\AppData\Local\Programs\Python\Python314\python.exe`；系统默认 `python` 缺少 `PIL`/`python-docx`） |
| Package or dependency state | Python 3.14 环境已安装 `python-docx`、`Pillow`（`PIL`）、`pymupdf` |
| Required services | 无外部网络服务或凭证要求；绘图离线使用 Windows 本机中文字体（如 `msyh.ttc`/`simhei.ttf`） |
| Setup commands | 无需安装命令；直接在项目根目录使用上述 Python 3.14 解释器 |
| Run / build / test commands | `C:\Users\48520\AppData\Local\Programs\Python\Python314\python.exe tools\wording_scan.py "<target.md>"`（须输出 `BAN 0 处，soft 0 处`）；另见两份迭代计划第 7.3 节结构/XML/图片/正则校验命令 |
| Machine-specific caveats | Python 3.14 与历史 `scratch/` 脚本位于本机 `C:\Users\48520\...` 路径；若换机运行，请定位已安装 `python-docx` 与 `Pillow` 的 Python 环境并在项目内新建绘图临时脚本 |

## 8. Open issues, conflicts, and evidence gaps

| ID | Type | Issue | Evidence | Blocking? | Resolution needed |
|---|---|---|---|---|---|
| O-01 | **User decision** | 两份迭代计划是否**合并为同一施工批次**修改 `1202.docx`，以及**图号分工**（推荐方案：新版 `图 3` 讲创建与多维分配时序，新 `图 4` 讲资源—应用—数据端到端权限认证流转，原 `图 4` 顺延为 `图 5`） | 已写入两份迭代计划第五章 Q1/Q2 | **Yes**（阻塞 `1202.docx` 动笔施工与画图） | 向用户确认后立即按确认口径施工 |
| O-02 | **User decision** | 资源—应用—数据迭代中覆盖的 **5 类数据形态**（达梦/金仓、Ceph、IoTDB/Doris、Redis/MQ、大模型 RAG）是否齐全，以及底层数据凭据托管组件的书面口径（通用 `K8s Secret / 平台密钥托管服务` vs 指定具体产品） | 已写入 `迭代计划-资源应用数据...-v0.1.md` 第五章 Q2/Q3 | **Yes**（决定正文、5 类数据表与新图 4 细节） | 与用户一并确认 |
| O-03 | **Unknown** | 客户既有“华电睿思”能力板块与计划接入第三方 SaaS 分别归属模式 A、模式 B 还是模式 C 的具体系统清单 | `增量设计-v0.1.md` §6.5 Open Question #1 | **No**（已决策不提前预设，留待接入盘点入库 `service_catalog_item`） | 待项目组盘点完成后再行登记，不影响总体设计方案收口 |
| O-04 | **Verification gap** | `1202.docx` 为用户在 12/4 手工补目录和调整 `List Paragraph` 后的版本，需在施工时注意：新增二级标题后**顶部静态目录 `P001–P031` 需同步增补条目**（Word 页码域建议提示用户在 Word 内全选更新域），且克隆列表项须从 `P053` 等 `List Paragraph` 锚点克隆，避免退化为 `Normal` | 已通过 Python 检查确认 `1202.docx` `P001–P031` 与 `List Paragraph` 样式 | **No**（已查清锚点，施工时注意即可） | 修改脚本中显式处理目录与列表样式，并做改后 XML 检查 |
| O-05 | **Source note** | 仓库根目录下 `../../MasterGraduationProject` 存在大量未提交文件，与本项目完全无关 | `git status --short` 输出核验 | **No** | 严禁动用或误提交仓库其他目录文件，仅操作 `ThatsNOTMyBusiness/国电南自项目-技术平台/` |

## 9. Next actions

| Order | Action | Expected output | Acceptance test | Dependencies | Suggested owner | Status |
|---:|---|---|---|---|---|---|
| 1 | 向用户提出第 11 节汇总的 **4 项待确认决策**（图号与合并施工、5 类数据范围、凭据托管口径） | 用户明确回复拍板选项 | 用户给出清晰批准/修改口径 | 无 | New Agent → User | **Ready** |
| 2 | 复制 `交付物/多租户平台架构设计方案 - 1202.docx` 为 `交付物/多租户平台架构设计方案 - 1202-迭代前副本.docx` | 只读历史备份文件 | 副本字节数 `1,216,123` 与原文件一致且此后零改动 | Step 1 完成 | New Agent | Blocked by #1 |
| 3 | 按确认后的图号规范编写 Pillow 绘图脚本，生成高清 PNG（`1920×1140`, 300 DPI）：新版 `图 3`（创建与多维分配四泳道时序图）与 `图 4`（资源—应用—数据端到端认证权限流转图） | 两张高清 PNG，不含 `↔` 等缺字方块 | 用 `read_file` 肉眼审阅图片：零文字截断、零重叠、零箭头压字、零缺字框 | Step 1 完成 | New Agent | Blocked by #1 |
| 4 | 编写并运行 `python-docx` 原位修改脚本更新 `1202.docx`（按两份迭代计划第六章精确锚点写入第三章、第四章、第五章、第六章文本与表格、嵌入新图并重排图号与顶部目录），同步更新 `增量设计-v0.1.md` | 更新后的 `1202.docx` 与增量文档 | `1202-迭代前副本.docx` 未变；未改段落/未改表/未替换图 XML 字节一致；`图 1`–`图 N`、`表 1`–`表 M` 连续 | Steps 2, 3 完成 | New Agent | Blocked by #2, #3 |
| 5 | 对本轮所有新增/改写正文、表格与图内文案执行人工“去 AI 味”复查与顺平 | 无 AI 套话、无双破折号长句、无生硬缩写与详细设计越界表 | 全文语气自然一致，无超过 90 字不换句号的闷长句 | Step 4 完成 | New Agent | Blocked by #4 |
| 6 | 导出 `1202.docx` 全文并运行 `tools/wording_scan.py` 及全部禁词正则/XML 一致性校验 | 全绿校验报告（可附 `walkthrough.md`） | `wording_scan.py` 对 `1202.docx` 导出文本与增量文档均输出 `BAN 0 处，soft 0 处`，禁词正则 0 命中 | Step 5 完成 | New Agent | Blocked by #5 |

## 10. Continuation prompt

```text
Read the complete handoff at ThatsNOTMyBusiness/国电南自项目-技术平台/SESSION_HANDOFF.md before acting.

Treat these decisions as settled unless direct evidence conflicts with them:
- Only modify the overall architecture document (交付物/多租户平台架构设计方案 - 1202.docx) and update the incremental design log; NEVER modify module sub-docs (交付物/*方案-v0.1.md) or any historical backup copies.
- Keep the additions strictly at the pure architecture layer (do NOT add 10-bit coding/prefix mapping tables, SPI parameter field tables, or code-level terms like Finalizer/request_id/CR.status.conditions; do NOT use "机机调用" or contrived concept-symmetry headings).
- Always back up 1202.docx before editing, use Python 3.14 (with python-docx and Pillow), obey AGENTS.md (no HTML output unless explicitly requested), and run tools/wording_scan.py + manual de-AI review after edits.

Inspect these authoritative sources first:
- SESSION_HANDOFF.md
- 交付物/迭代计划-资源应用数据权限与认证衔接-v0.1.md
- 交付物/迭代计划-租户创建与资源权限分配流程细化-v0.1.md
- tools/wording_scan.py

Start with Next Action 1: concisely ask the user to confirm the 4 Priority Confirmations in Section 11 (combining both iterations, Figure 3/4/5 numbering, 5 data store types coverage, and credential store wording) before editing 1202.docx or generating new figures.
Do not repeat rejected options A-01 through A-06 unless the user explicitly asks to reopen them.
Report confirmations clearly, and after execution report exact file diffs, visual figure checks, and full verification output.
```

## 11. Priority confirmations

| Priority | Question or missing fact | Why it blocks or changes work | Safe default until confirmed |
|---:|---|---|---|
| 1 | **两份迭代计划是否合并在同一施工批次修改 `1202.docx`？** | 决定是一次备份+一次性调目录与索引，还是分两次改写产生多次锚点漂移 | 建议合并施工；未确认前不修改 `1202.docx` |
| 2 | **新图落位与图号统筹**：是否采用“升级新版 `图 3`（创建与分配时序）+ 新增 `图 4`（资源—应用—数据认证权限流转）+ 原隔离图顺延为 `图 5`”？ | 决定要绘制几张新图、是否删除替换现有 `media/image3.png` 以及第五章图号重排范围 | 推荐采用 `图 3` + `图 4` + `图 5` 三图分工 |
| 3 | **非关系库数据权限覆盖范围**：正文与新图纳入达梦/金仓、Ceph、IoTDB/Doris、Redis/MQ、大模型知识库（RAG）这 5 类是否完整，有无其他平台特定系统？ | 决定新 `图 4` 下半区与五类数据权限落点表内容 | 以这 5 类为准 |
| 4 | **租户底层凭据托管组件口径**：在正文中采用通用表述 `K8s Secret / 平台密钥托管服务`，还是写入某个已定型的具体组件名称？ | 防止出现未评审通过的组件选型硬绑定 | 采用通用表述 `K8s Secret / 平台密钥托管服务` |

## 12. Session topic coverage

| Topic discussed | Outcome | Handoff location |
|---|---|---|
| 人员身份源统一改回“集团 IAM” | Confirmed：全篇对齐集团 IAM，不捏造系统名 | §2 U-01, §7.2（引自迭代计划） |
| 方案实现风险梳理与全篇去 AI 味诊断及修改 | Confirmed：已完成多轮润色并经 `wording_scan.py` 验证 | §4 W-01 |
| 租户分级重构（一级行政+二级行业+场站入组织树 `org_id`） | Confirmed：合入主方案，配套 3 条例外升格条件 | §3 K-03 |
| 资源与服务/SaaS 分层、应用市场选配与两阶段开通（必选共性服务入阶段一、存量模式暂不写死） | Confirmed：已写实为 D1/D2/D5/D6 并合入主方案 | §3 K-01, K-02, K-05 |
| 配额调整强/弱关联双轨机制与 4 条分流判定 | Confirmed：写实为 D4 并合入第六章（二） | §3 K-04 |
| 主方案修改前先留存副本 | Confirmed：已留存 `合入增量前副本.docx`，下轮再留 `1202-迭代前副本.docx` | §2 U-02, §9 #2 |
| “租户与系统关系”简化、去刻意概念划分、去“机机调用”并更新第四章（三）与表 5 | Confirmed：定稿写入 `1201.docx` 并由 `1202.docx` 继承 | §3 K-06, §5 A-01, A-02 |
| 确认工作区最新设计方案基线 | Confirmed：`交付物/多租户平台架构设计方案 - 1202.docx`（`2026/12/4`） | §1, §3 K-07, §6 S-01 |
| 新需求一：资源、应用、数据三层权限与认证端到端衔接及示意图 | Planned：沉淀于 `交付物/迭代计划-资源应用数据权限与认证衔接-v0.1.md`，待 Q1–Q3 确认后施工 | §4 W-03, §8 O-01/O-02, §11 |
| 新需求二：租户创建与资源/权限分配流程细化（定位回纯架构层、不改分册、收薄偏代码/详细设计表格） | Planned：收薄版沉淀于 `交付物/迭代计划-租户创建与资源权限分配流程细化-v0.1.md`，待 Q1–Q2 确认后施工 | §3 K-08, §4 W-04, §5 A-03, A-04, §11 |
