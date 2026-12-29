<!-- handoff-v1 {"artifacts":[{"mutability":"mutable","path":"交付物/讲解手册v0.2落地衔接表述优化补充计划书-v0.1.md","role":"report","sha256":"6b8f04a20e9b76fd96934a18273774f27f4f9b191be9168c75264a9402a87622","size":8495},{"mutability":"mutable","path":"交付物/多租户平台原型系统实战演示讲解手册-v0.2.md","role":"deliverable","sha256":"9bb5d2a7fd5300ff2d3b186bc797fd1bc386c84ea00e1b616f19e02af10af751","size":33038},{"mutability":"mutable","path":".cowork/2026-12-29_manual-v02-landing-bridging_codex-cowork.md","role":"report","sha256":"83f5306ca32892cc26f4b2bb4cc897e3821d714b014acd3610812525638debba","size":3466}],"event":"2026-12-29","id":"arch-20261229-r35-manual-v02-landing-bridging","kind":"live","open_items":[{"blocking":true,"id":"GIT-PORTABLE-COMMIT","owner":"用户授权后执行","status":"open","summary":"待核查并将 1221/1225/1227/1229 变更、demo/ v2 源码与交接记录纳入 Git，同时解耦 verify_v5.py 对临时布局目录及旧图 1 尺寸的依赖","trigger":"换机或归档前"},{"blocking":false,"id":"DEMO-NONBLOCKING-RISKS","owner":"后续演进","status":"deferred","summary":"保留的非阻断演示风险：E2E 模式 B 审计断言未限定当轮序号（阶段二冻结竞态与前端极端网络中断清理已于 Round 34 补强），升级试点服务前按需继续完善","trigger":"从演示原型升级为试点服务前"},{"blocking":false,"id":"ARCH-ABC-INVENTORY","owner":"业务方与接入团队","status":"deferred","summary":"既有业务子系统、集团既有独立业务系统与外部应用的模式 A/B/C 归属（含模式 C 跳转/代理方式）核对接入清单后录入 service_catalog_item","trigger":"子系统接入清单核对阶段"},{"blocking":false,"id":"ARCH-KMS-CHOICE","owner":"架构与安全团队","status":"deferred","summary":"K8s Secret 与平台密钥托管服务的现场具体产品选型与对接口径","trigger":"详细设计与部署阶段"},{"blocking":false,"id":"ARCH-PENDING-COMP","owner":"研发团队","status":"deferred","summary":"阶段一开通失败退回 Pending 及先写库后触发编排的补偿细节（当前沿用现行架构口径）","trigger":"控制面实现阶段"},{"blocking":false,"id":"FIG4-THREE-TBD","owner":"架构师","status":"open","summary":"核对图 4 任务书遗留的 3 项架构师确认事项（数据域绑定执行主体等）是否已随 v5 定稿关闭","trigger":"下次图 4 迭代或评审确认时"},{"blocking":false,"id":"ARCHIVE-WITH-MIGRATIONS","owner":"用户授权后执行","status":"deferred","summary":"归档 1219/1220/1221/1225/1227/1229 过程副本前须同步写入 handoffs/migrations.json，避免打断历史记录校验","trigger":"决定清理过程副本时"},{"blocking":false,"id":"FIG6-CH7-TOPO-OPTIONAL","owner":"用户决策","status":"deferred","summary":"第七章默认不硬加图；若面向集团或省公司领导及运维评审，可按需在第七章（一）补 1 张轻量《集团—区域—场站三级部署拓扑图》（第八章（二）已新增分期演进图 6）","trigger":"准备领导或运维专项评审前"}],"parents":["arch-20261229-r34-demo-v2-ux-motion"],"recorded":"2026-12-29T13:46:17+08:00","resolved_items":[],"roles":{"author":"Antigravity Coordinator","executor":"Antigravity Execution","reviewer":"Codex 只读独立复核（Round 1 联合设计 + Round 2 复核）","verification":"wording_scan.py（BAN 0/soft 0）、主方案 SHA-256 核验与 Codex R35_VERDICT: PASS（P0: 0, P1: 0）"},"sources":["交付物/讲解手册v0.2落地衔接表述优化补充计划书-v0.1.md","交付物/多租户平台架构设计方案.docx","session: 2026-12-29 用户确认在汇报材料中自然补充身份、权限、隔离从原型到生产的衔接表述，不改动主方案与 Demo v2 代码。"],"status":"已验证","summary":"围绕汇报时身份、权限、隔离与真实系统的衔接说明，仅修订 交付物/多租户平台原型系统实战演示讲解手册-v0.2.md（主方案 .docx、v0.1 手册与 Demo v2 代码保持冻结）：精简版自然融入 4 处口播并校正 403 边界，完整版补充 4 处工程实现，第五节新增检修工单改造行并拆分接入分流与降级策略，Q&A 增强 6 条追问并附加演 A 提示，文末新增附录 D 备查对照表。wording_scan BAN 0/soft 0，主方案 SHA-256 不变，Codex 只读复核 PASS（P0: 0, P1: 0），5 项 P2 表达微调已全部同步采纳。","task":"主方案架构迭代","title":"Round 35 讲解手册 v0.2 落地衔接表述优化补充"} -->
# Round 35 讲解手册 v0.2 落地衔接表述优化补充

**主方案架构迭代** · 已验证 · 当次 · [返回索引](../../README.md)

事件 2026-12-29　记录 2026-12-29T13:46:17+08:00

围绕汇报时身份、权限、隔离与真实系统的衔接说明，仅修订 交付物/多租户平台原型系统实战演示讲解手册-v0.2.md（主方案 .docx、v0.1 手册与 Demo v2 代码保持冻结）：精简版自然融入 4 处口播并校正 403 边界，完整版补充 4 处工程实现，第五节新增检修工单改造行并拆分接入分流与降级策略，Q&A 增强 6 条追问并附加演 A 提示，文末新增附录 D 备查对照表。wording_scan BAN 0/soft 0，主方案 SHA-256 不变，Codex 只读复核 PASS（P0: 0, P1: 0），5 项 P2 表达微调已全部同步采纳。

前序　[Round 34 Demo v2 交互动效、向导稳态、层级导航与工单详情优化](2026-12-29_主方案架构迭代_Round-34-Demo-v2-交互动效-向导_arch-20261229-r34-demo-v2-ux-motion.md)

角色　author: Antigravity Coordinator · executor: Antigravity Execution · reviewer: Codex 只读独立复核（Round 1 联合设计 + Round 2 复核） · verification: wording_scan.py（BAN 0/soft 0）、主方案 SHA-256 核验与 Codex R35_VERDICT: PASS（P0: 0, P1: 0）

## 本次增量

仅修订 交付物/多租户平台原型系统实战演示讲解手册-v0.2.md，并落盘补充计划书与协同决策记录：
1. 精简版（390 秒预算不变）：在第 2/3/4/6 步自然融入计算与网络隔离、集团账号授权、场站范围与敏感字段独立控制、检修工单接入分工，并将第 4 步边界校正为「403 验证原型入口的跨租户路径拦截，FORCE RLS 验证数据库行级隔离」。
2. 完整版：第 2/4/5/7 条顺着既有画面补充 L1 隔离要求、服务端核权换签、数据权限适配 SDK 与 SQL 免手拼机制、以及模式 A/B/C 分流说明。
3. 第五节：新增「首批共享应用改造」行（以检修工单为例），拆分「存量应用接入分流」与「控制面异常降级与备用方案」，补全试点验证（含 IAM 身份映射、跨单位切换与权限变更）及高隔离业务接入即执行相应标准。
4. 第六节：保持 Q1–Q12 编号不变，增强 Q2/Q3/Q4/Q5/Q7/Q10，并在加演 A 注明其可作 Q3/Q4/Q5 共用加演。
5. 新增附录 D：提供身份、权限、隔离三项速记（面向领导 vs 面向信息部）及五维衔接对照表供备查。
6. 同步采纳 Codex 复核提出的全部 5 项 P2 表达微调（明确 SDK 与 RLS 分工、精简第 6 步重复开场、展开降级表述、贴合服务端核权传参现实与删去多余定语）。

## 截至本阶段的任务状态

主方案 交付物/多租户平台架构设计方案.docx（SHA-256 ed9f5c06c226b4ea89cb125cf8ae8dcafb515bf16979a3e3853da6eb337d99ec）、v0.1 讲解手册、demo/ 源码、gpu04 在线实例（PID 2625579）及本机隧道 task-3196 均保持冻结未改动。讲解手册 v0.2（共 203 行）、补充计划书与协同记录均已通过 wording_scan.py（BAN 0 / soft 0）；Codex 只读独立复核返回 R35_VERDICT: PASS | P0: 0, P1: 0（5 项 P2 已全部采纳）。修订后口播时长尚未经过真人现场计时。

## 下一步与验收

1. 汇报前确认本机 18090 隧道在线，按修订后的 交付物/多租户平台原型系统实战演示讲解手册-v0.2.md 做一次真人计时彩排，重点关注精简版第 6 步及完整版第 5 条口播节奏。
2. 用户授权后推进 GIT-PORTABLE-COMMIT，将近期主方案、配图脚本、demo/ v2 源码与交接记录纳入版本控制。

## 依据

- [讲解手册v0.2落地衔接表述优化补充计划书-v0.1.md](../../../交付物/讲解手册v0.2落地衔接表述优化补充计划书-v0.1.md)
- [多租户平台架构设计方案.docx](../../../交付物/多租户平台架构设计方案.docx)
- 会话证据　 2026-12-29 用户确认在汇报材料中自然补充身份、权限、隔离从原型到生产的衔接表述，不改动主方案与 Demo v2 代码。

## 产出与快照

| 路径 | 角色 | 可变性 | 大小 | SHA256 |
|---|---|---|---|---|
| [讲解手册v0.2落地衔接表述优化补充计划书-v0.1.md](../../../交付物/讲解手册v0.2落地衔接表述优化补充计划书-v0.1.md) | report | mutable | 8495 | 6b8f04a20e9b |
| [多租户平台原型系统实战演示讲解手册-v0.2.md](../../../交付物/多租户平台原型系统实战演示讲解手册-v0.2.md) | deliverable | mutable | 33038 | 9bb5d2a7fd53 |
| [2026-12-29_manual-v02-landing-bridging_codex-cowork.md](../../../.cowork/2026-12-29_manual-v02-landing-bridging_codex-cowork.md) | report | mutable | 3466 | 83f5306ca328 |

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
