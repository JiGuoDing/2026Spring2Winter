# Session Handoff: 流式智能体异质缓存第一章第四版定稿与多路线迭代交接

> **历史快照。** 本文保留当时的项目、机器和决策记录。接手以[根目录交接](../../../SESSION_HANDOFF.md)为入口；下文的续作提示不构成当前授权。除实际超链接外，历史路径及命令以项目根目录为基准。

> 接手本会话请先阅读本交接文档，向作者确认《改后初版_第四版_gemini_审阅意见_20261211.md》中的路线选择（方向一单章瘦身，或方向二情景 A/B 双章拆分）、章节编号及是否补跑实验，随后在零数据编造前提下推进文本重构、正式制图与未完成实证闭环。

| Field | Value |
|---|---|
| Generated | 2026-12-11 01:12, Asia/Shanghai (UTC+8) |
| Source agent / session | Antigravity（会话 ID `352f0621-5747-4259-8a47-0a6af881cbf5`，本机标识）+ 本地 OpenAI Codex CLI（`gpt-6.2-astra`、`high`、只读沙箱）协同 |
| Handoff scope | Session plus project state（覆盖第一章第四版撰写与五轮 Codex 审稿、依赖感知局部修复框架融入方案、`k8s-15` 远程数据集目录整理、工作区新引入的 Gemini 审阅与瘦身/拆章建议书；并索引并行的 `SESSION_HANDOFF_2026-12-10_DSH_k8s15-stageB.md`） |
| Project root | `MasterGraduationProject/`（本机路径：`c:\workspace\2026Spring2Winter\MasterGraduationProject`；上级 Git 仓库根目录：`c:\workspace\2026Spring2Winter`） |
| Repository state | 分支 `main` 位于 `b0443b7`（`补充 DARP 试验、修复成本评估与会话交接材料`）；**存在未提交变更与未跟踪文件**：<br>- Modified (`M`): `SESSION_HANDOFF.md`（本交接文件更新）<br>- Untracked (`??`): `design/research/DARP融入第一章与实验设计方案_2026-12-10.md`、`design/research/DARP融入第一章与实验设计方案_第二轮审阅意见_2026-12-10.md`、`design/research/改后初版_第四版_gemini_审阅意见_20261211.md`、`docs/cowork/2026-12-10_ch1-v4-drafting_codex-cowork.md`、`thesis/ch1/第一章_改后初稿_第四版.md` |
| Target environment | Windows PowerShell 5.1（命令分隔符用 `;`，禁用 `&&`/`||`）、Python `3.14.10`、Codex CLI（经 `../.agents/skills/local-codex/scripts/invoke-codex.ps1`）；远程集群 `k8s-15` 推理与数据集节点（仅路径与状态说明） |
| Document completeness | Complete with listed gaps（已通过全量文本自动化与 Codex 五轮核验；待办与决策差距见第 8、11 节） |

---

## 1. 60-second continuation brief

- **Objective:** 完成硕士学位论文研究主体“面向流式智能体的异质缓存机制与生命周期管理策略”的学术正文定稿与实证闭环——既保持 `v1_long_v12_clean`、`Stage 1B`、`plan_slot_binding` 与队列校准的 100% 数据溯源严谨性，又通过结构重构（单章瘦身或双章拆分 + 表转图 + 符号表 + 伪代码）达到课题组硕士毕业论文的清晰呈现标准。
- **Definition of done:**
  1. 作者在 **方向一（单章深度瘦身，~20 页，移出尚未跑通的答案层 DARP）** 与 **方向二（连续双章拆分：情景 A 补跑 DARP 答案层实验 vs. 情景 B 立足已闭环实证）** 之间拍板并确定章节编号；
  2. 完成重构定稿文本、新增《主要符号说明表》与算法伪代码、完成 C1–C4 正式可视化图表替换高密度表格（并修正 `fig1_1_hard_measured.png` 横轴标签 `Qwen3-27B` → `Qwen3.8-27B`）；
  3. 明确完成或确认边界：若选择情景 A 则完成 DARP 阶段 0 八板块简报与 `M1/M2/M3` 答案层 LLM 对照；若需要人工一致性锚点则由作者本人完成 60 条 `dataset/labels/to_review.csv` 复核；若条件允许，在 C4 补充逐层消融基线 `c1_lru_lazy`；
  4. 用户决定是否将当前未跟踪定稿与文档纳入 Git 提交。
- **Current state:**
  - **第一章第四版已撰就并通过 Codex 五轮双轨审校（`ZERO_P0_P1: YES`）：** `thesis/ch1/第一章_改后初稿_第四版.md`（593 行、64,347 字符）全面对齐现行非李雅普诺夫 `C1–C4` 主线及 `sim/results/v1_long_v12_clean/` 213 次运行数据，全部 P0/P1 已关闭，自动化校验全通过（5 个本地链接有效、`[1]–[27]` 连续一致、`表 1-1` 至 `表 1-14` 与 `图 1-1` 至 `图 1-4` 连续、零禁用词）。
  - **DARP 融入方案与远程 `k8s-15` 数据集已整理就绪：** `design/research/DARP融入第一章与实验设计方案_2026-12-10.md` 已完成两轮优化与定稿；`k8s-15:/data1/jgd/workplace/agent_trace_dataset` 已建立索引、代理操作规范与校验文件清单。
  - **新出现的架构迭代输入（未执行）：** 工作区新出现 `design/research/改后初版_第四版_gemini_审阅意见_20261211.md`，指出第四版虽数据零硬伤但存在“单章机制超载（7 块内容 / 30–35 页）”“开篇 DARP 钩子与未接入主表的预期错位”“三处背景—设计逻辑断层与四处实验归因短板”“代码审计口吻与 14 张高密度表格疲劳”等结构病灶，提出方向一（单章瘦身）与方向二（双章拆分）执行蓝图与强制作业红线。
- **Next move:** 执行《改后初版_第四版_gemini_审阅意见_20261211.md》第 6.1 节规定的 **第 0 步强制确认**：先请用户明确选定方向一还是方向二（情景 A/B）、目标章节编号，以及本轮是否同步绘图与补跑实验，获准后再输出大纲与图表映射表并动手改写。
- **Main uncertainty:** 用户尚未选定“单章瘦身”还是“双章拆分（情景 A 补 DARP vs. 情景 B 不补 DARP）”；同时 `k8s-15` 并行会话的轻量修复器选型（E2B vs. E4B + 程序化 SQL 门控）与 60 条人工复核 `κ` 均处于待批准/待执行状态。
- **Must preserve:**
  1. **冻结资产零改动：** `thesis/ch1/第一章_改后初稿_第三版.md`、`design/current/第一章_最新方案设计定稿_2026-12-09.md`、`dataset/`、`sim/`、`exp_motivation/` 及既有归档不得擅改或覆盖；
  2. **写作与人设分工：** 遵守 `MasterGraduationProject/AGENTS.md`（观点先行、肯定句、完整研究名称代称、不默认生成 HTML、禁用“遗憾的是”“效果有限”）；正文须由主执行 Agent 亲自执笔润色，Codex（`gpt-6.2-astra`、`high`）仅作只读顾问/红队审查；
  3. **五条内容红线：** 严禁编造或篡改任何数值与统计显著性（如 Holm 校正 `p_holm=0.124`、逐流超限、`Qwen` 3 流样本局限）；严禁混淆离散事件仿真、真机执行与部署画像合成（含 `Stage 1B` 目标 SQL 已可用假设）口径；严禁把未跑的 DARP 答案层实验写成已发生结果；严禁删丢四大核心学术护城河；正文中清除代码审计味（路径、SHA-256、函数名与置零死分支）；
  4. **Git 安全：** Git 仓库根目录位于外层目录 `2026Spring2Winter/`，严禁使用 `git add -A`。

---

## 2. User intent and boundaries

### Goal

用户在 2026-12-10 至 2026-12-11 期间先后推动完成四项核心目标：
1. 全面评估并设计**依赖感知局部修复框架（DARP）**如何自然融入第一章与联合实验设计，覆盖多类真实企业取数智能体拓扑而非局限于单月度环比；
2. 核查并整理远程节点 `k8s-15` 上的数据集目录，设立强制审计回查约束；
3. 综合项目全部最新材料（非李雅普诺夫 `v1_long_v12_clean`、`Stage 1B`、`plan_slot_binding`、`DARP` 方案），由 Antigravity 亲自执笔、Codex（`gpt-6.2-astra`, `high`）多轮红队协同打磨，交付高质量的**第一章改后初稿第四版**；
4. 当前需要形成完整可接续的会话交接文档，以便新会话围绕已落地的第四版初稿与最新提出的双轨瘦身/拆章审阅意见继续定稿。

### Deliverables

| ID | Deliverable | Required form | Acceptance criteria | Status |
|---|---|---|---|---|
| `D-01` | 远程数据集目录整理与审计规范 | `k8s-15` 节点 `INDEX.md`、`AGENTS.md`、`AUDIT_LOG.md`、SHA-256 清单 | 包含全目录树、强制操作审计提醒与 `v1_long_v12` 校验记录 | Done（已在远程节点完成） |
| `D-02` | DARP 融入第一章与实验设计定稿方案 | `design/research/DARP融入第一章与实验设计方案_2026-12-10.md` | 纳入 4 类拓扑、两阶段预算合同、统一终点方程，完成 Codex 审阅打磨 | Done（未提交 Git） |
| `D-03` | 第一章改后初稿第四版（完整实证核验版） | `thesis/ch1/第一章_改后初稿_第四版.md` | 零 P0/P1（Codex 5 轮终审签署 `ZERO_P0_P1: YES`）、自动化链接/引文/JSON 全对 | Done（未提交 Git） |
| `D-04` | 多轮 Codex Cowork 决策记录 | `docs/cowork/2026-12-10_ch1-v4-drafting_codex-cowork.md` | 完整记录 Phase 1 与 Rounds 1–5 采信/纠偏轨迹 | Done（未提交 Git） |
| `D-05` | 完整可迁移会话交接文档 | `SESSION_HANDOFF.md` | 符合 `session-handoff` 技能规范，全引用路径可验证，无凭据泄漏 | Done（本次更新） |
| `D-06` | 第四版学术体例重构（瘦身/拆章 + 图表 + 伪代码） | `thesis/ch1/` 重构定稿与正式实验图 | 按用户选定的方向一或方向二落地，满足审阅意见 Checklist | Pending（待用户确认方向） |
| `D-07` | 待补实证闭环（DARP 答案层试点、`c1_lru_lazy`、60 条人工 `κ`） | 实验数据与汇总日志 | 真实执行后落盘，按口径回填论文 | Pending（依路线决定） |

### Scope

- **Included:** 第一章第四版写作、红队核验、DARP 方案衔接、交接文档生成、按 `改后初版_第四版_gemini_审阅意见_20261211.md` 准备下一阶段论文结构重构的准备工作。
- **Excluded:** 在用户确认方向前擅自大改或拆分第四版正文结构；擅自运行未授权的重型 LLM 实验；擅自执行 `git commit` / `git add -A`；修改第三版快照或 `dataset/`/`sim/`/`exp_motivation/` 冻结数据；默认生成 HTML 回复。
- **Constraints:** Windows PowerShell 5.1 语法约束；`MasterGraduationProject/AGENTS.md` 写作与科研诚信规范；所有结论仅基于真实工具输出与仓库源码/JSON/CSV 核验；严禁编造或推断未运行的实验结果。
- **Success priorities:** 数据与归因真实准确 > 学术叙事与逻辑自洽 > 篇幅精简与可视化清晰。

### User preferences and decision-critical wording

| ID | Preference or quotation | Why it matters | Source |
|---|---|---|---|
| `U-01` | “这个只保留候选吧，正式论文中应该不会有单独的消融章节” | 实验三/DARP 的消融应融入对应实验评估或机制拆解子段，不单辟独立消融章 | 用户对实验设计计划的确认（会话第 9 轮） |
| `U-02` | “为什么要长周期月度环比底座构造？为什么要把场景限定死了？难道 data agent 只有这种任务吗？” | 严禁把 DARP 局限于“月度环比报表”，必须涵盖多板块分析、多实体分组、时序邻接与全局耦合回退 4 类真实取数拓扑 | 用户纠正（会话第 10 轮） |
| `U-03` | “最终初稿成文我希望是你看来执笔，codex只是你思考过程中的顾问、队友和辅助。调用codex时使用astra模型，推理强度使用high。” | 主笔权归 Antigravity；调用本地 Codex 固定参数 `-Model "gpt-6.2-astra" -ReasoningEffort high`（只读沙箱） | 用户明确授权（会话第 14–15 轮） |
| `U-04` | “在其中提醒后续的 Agent，每次对这个数据集目录进行操作时，要做好记录，以便后续审计与回查。” | `k8s-15` 数据集目录任何变动均须先记 `AUDIT_LOG.md` 并遵循该目录下 `AGENTS.md` | 用户要求（会话第 7 轮） |
| `U-05` | 不得默认创建 HTML 页面；必须用完整名称指代研究内容；严禁“遗憾的是”“效果有限”及高频“不是……而是……”对比句式。 | 全局与项目级强制规范，违反即构成审阅退修项 | `AGENTS.md`（根目录与项目目录） |

---

## 3. Decision record

| ID | Status | Decision or fact | Rationale and evidence | Consequence | Source |
|---|---|---|---|---|---|
| `K-01` | Confirmed | 现行主线为非李雅普诺夫精简方案（`C1–C4`，主策略 `route_y_full` = `route_y_c1 + route_y_c2 + single_round_fair`），已完整摘除在线周期 LP 预筛与跨轮李雅普诺夫虚拟队列。 | 活跃 `sim/` 源码与 `v1_long_v12_clean` 全量盲测结果均已切换至单轮精确 MCKP + 实证双门槛门控；第四版扫描李雅普诺夫残影为 0。 | 不得在正文中将已废弃的周期 LP 或对偶影子价格恢复为现行策略。 | `design/current/第一章_最新方案设计定稿_2026-12-09.md`；第四版自动化审计 |
| `K-02` | Confirmed | `v1_long_v12_clean` 主仿真尚未接入 DARP 单条答案单元级修复分支；DARP 定位于动作 `a=1` 的内层拓扑自适应扩展，目前仅完成原生 200 题 SQL 审计、数据库聚合层先导回放与 3090 Stage B 整段改写内部测试。 | `sim/c4_queue_and_runner.py` 写回状态未保存 `K_v` 与单元片段；`summary_report.json` 主表由 `single_round_fair` + `Stage 1B` 驱动。 | 第四版及后续改写中，严禁把表 1-14 的 `2.04× / 2.19×` 吞吐增益归因于 DARP 单元级修复。 | Round 1 Track A/B 审查；`sim/c4_queue_and_runner.py:1876-1921` |
| `K-03` | Confirmed | 安全准确率损失约束 `delta_acc_ucb_pct` 须精确区分为“逐流单侧 95% 聚类上界的算术均值”与“逐流独立表现”。 | `C1` 主策略三流均值 `2.54 pp`，逐流 `1.168 / 3.341 / 3.106 pp`（1 条低于 3 pp，2 条略高）；`C4 2×` 均值 `2.39 pp`，逐流 `0.774 / 2.878 / 3.515 pp`；`C2 t=50%` 均值 `4.47 pp`（`3.051 / 5.601 / 4.749 pp`）。 | 不得写“所有未见流均严格低于 3%”，大口径指标与逐流越界必须透明并报。 | `sim/results/v1_long_v12_clean/summary_tables.csv`；`sim/c4_queue_and_runner.py:2622` |
| `K-04` | Confirmed | 多负载压测 `C4` 的 `slo_goodput_rps` 按 `0.5× / 1× / 2×` 对应 `96 h (345,600 s) / 48 h (172,800 s) / 24 h (86,400 s)` 缩放评价窗；联合 SLO 达标率分子同时要求“准确、安全且按时”。 | 验证自 `sim/run_v1_long_benchmarks.py:827-836` 与 `sim/c4_queue_and_runner.py:1175-1179`；每流保持 `15,000` 请求，纯时延超限率单独记录。 | 第四版表 1-7 与表 1-14 已对齐此定义；后续转图须保留一致口径。 | `sim/run_v1_long_benchmarks.py:827-836`；`sim/c4_queue_and_runner.py:1175` |
| `K-05` | Confirmed | `Stage 1B` 中 `Gemma-4 + cpu_100k + c8` 唯一开启局部修复开关的 `+30.65% [+12.39%, +42.93%]` 结论**依赖“决策时目标 SQL 结果已可用、局部路径不额外支付 `ACT` 重取开销”的假设**。 | Codex Round 3 复算证实：同一 20 对局部变更样本若须额外支付一次 `1,489.98 ms` 的 `ACT` 成本，净省时点估计降至 `+9.86% [-9.43%, +22.61%]`，区间跨零不再过双门槛。 | 表 1-12 与任何后续讨论必须明示这一前提与敏感性结果。 | `dataset/costs/measure_repair_v2_sql_injected.py:55,666`；`r4_final_gate` 复核 |
| `K-06` | Confirmed | 外层维护（C3）跨部署与时间窗统计边界：`Qwen3.8` 全流对 `full_regen_all`/`token_bucket_fair` 仅含 3 个同号流级差值，`p_holm=0.0` 不支持大样本显著性外推；`Gemma-4 CPU` 在 `all_non_placebo`（`+0.8686 pp, p=0.0002`）有改善但跨 4 部署主比较族 `burst_only` 经 Holm 校正为 `p_holm=0.124`（未达显著）；时序安慰剂配对 `v1_test_4` 后台工作量降幅为 `68.7%`（`352.283 → 110.417 s`）。 | 验证自 `sim/run_v1_long_benchmarks.py:123-148, 938-975` 与 `summary_report.json`；全流吞吐与 `lazy_ondemand` 差仅 `-0.0001` 至 `+0.0006 req/s`。 | 任何重构改写均不得将 `p_holm=0.124` 或 3 流重采样结果粉饰为全域统计显著。 | `sim/results/v1_long_v12_clean/summary_report.json`；`summary_tables.csv:87,177` |
| `K-07` | Confirmed | 计划槽位绑定 `Gemma-4` 端到端质量检验（`plan_e2e_quality_30.jsonl`）覆盖 `30` 条配对请求（`26` 道母题），按时间序冷启动组 SQL 可执行非空率为 **`30/30（100.00%）`**，`EX_value`（`ordered=False` 无序多重集比对）为 `18/30（60.00%）`，纯绑定组为 `30/30` 与 `19/30（63.33%）`，McNemar `p=1.000` 不作等效断言。 | Round 2 Track B 从 `plan_e2e_quality_30.jsonl` 逐行核出此前表 1-10 冷启动组误写为 `29/30` 并已修正；`verify_plan_e2e_quality.py:476` 显式传 `ordered=False`。 | 第四版表 1-10 已完全修正，后续简表须沿用 `30/30` 与 `26` 道母题口径。 | `dataset/costs/plan_e2e_quality_30.jsonl`；`dataset/costs/verify_plan_e2e_quality.py:476,560` |
| `K-08` | Confirmed | 原生 200 题 SQL 审计结果与接口边界：`64` 单标量 + `69` 纯分组 `plain_groupby`（全部 69 题含全局主张，`v0→v1 / v1→v2` 全变化 `20/8`、两端均 $\ge 3$ 行变动交集 `14/7`）+ `8` `window_monthly_top1` + `8` `window_monthly_mom` + `8` `two_stage_entity_agg` + `5` 单行多列聚合 + `38` 强全局耦合 = 严格 200 题；既有模式分类器对 `124/200` 题返回 `unknown`。 | 由 Codex Track B 在 3 个 SQLite 快照上逐题只读执行 600 次参考 SQL 完整复现。 | 第四版已修正旧称“5 道明细表”为“5 道单行多列聚合”，并取消容易引起混淆的“12 桶”计数。 | `dataset/tasks/tasks.jsonl`；`design/research/DARP融入第一章与实验设计方案_2026-12-10.md` |
| `K-09` | Confirmed | DARP 两阶段契约排序：`unknown`/无契约条目自阶段 A 报价起全程走完整刷新，不经过 $\operatorname{Assemble}_{Q,v'}$；进入探测后按 `B1 定位与重绑 → B2 签名比对（含契约变化重生成）确定 m → B3 剩余成本选路及（含原路线涨价）补额 → B4 执行所选路线并发布`。 | 解决 Round 2–3 发现的“模型调用早于选路补额”及“无契约全文调组装函数”逻辑冲突。 | 后续编写 DARP 伪代码时必须严格遵循此无冲突流程。 | 第四版 `§1.3.3(2)` |
| `K-10` | Confirmed | `fig1_1_real_reusability.png` 中 Spider/BIRD 实测为由 SQL 提取的结构重复代理（同库表集合/算子签名/规范化 SQL），非实际 RAG 检索命中；`fig1_1_hard_measured.png` 左图为实测阶段耗时均值合成画像，右图含 `Gemma-4` 模型与 `ACT` 两组并发 P95，且图内横轴标签 `Qwen3-27B` 指正文 `Qwen3.8-27B`。 | 核对自 `exp_motivation/scripts/m0_real_benchmark_reuse.py` 与 `plot_fig1_1.py:189`；`exp_motivation/` 目录在撰写第四版期间被列为冻结目录未改图。 | 若后续决定解冻制图脚本，应同步修改 `plot_fig1_1.py` 图内横轴与纵轴标签，消除图文补丁感。 | `exp_motivation/scripts/plot_fig1_1.py`；`m0_real_benchmark_reuse.py` |
| `K-11` | Confirmed | `k8s-15:/data1/jgd/workplace/agent_trace_dataset` 已整理完成索引 `INDEX.md`、行为规范 `AGENTS.md`、审计日志 `AUDIT_LOG.md` 与 `v1_long_v12` 上传校验文件，核心文件数 124 个（另含 `v1_long_v12` 目录）。 | 在会话第 6–7 轮经 SSH 直接核对并写入。 | 后续若需从远程取数或上传实验产物，须先更新 `AUDIT_LOG.md`。 | 远程节点 `k8s-15:/data1/jgd/workplace/agent_trace_dataset/`（机器路径） |
| `K-12` | Proposed | 将《第一章_改后初稿_第四版.md》按课题组硕士论文标尺进一步重构为**方向一（单章深度瘦身，~20 页，剥离未闭环 DARP 至展望章）**或**方向二（按请求流 vs. 更新流拆分为连续两章：情景 A 补跑 DARP 答案层，或情景 B 立足现有闭环）**，并执行“去代码审计化”与“14 密表转图+符号表+2 段伪代码”。 | 来源于最新落盘的 `design/research/改后初版_第四版_gemini_审阅意见_20261211.md`；第四版目前内容约 30–35 页、14 张表、无伪代码，且存在审阅意见所指三处断层与四处归因短板。 | **尚未获用户拍板**，是下一会话最优先的确认事项。 | `design/research/改后初版_第四版_gemini_审阅意见_20261211.md` |
| `K-13` | Superseded | 第四版第 1 稿与第 2 稿中的“全流严格满足 3% 约束”“Qwen 全局显著”“表 1-11 `0.2000/0.2059`”“表 1-10 冷启动 `29/30`”“图 1-3 `act` 在 `rag` 前”等表述。 | 已在第四版 Rounds 1–5 迭代中全部核实修正。 | 以当前磁盘上的第四版定稿文本为准，不得回退早期草稿数值。 | `docs/cowork/2026-12-10_ch1-v4-drafting_codex-cowork.md` |
| `K-14` | Unknown | 两个尚未执行的经验实证：① `dataset/labels/to_review.csv` 60 条分层人工安全标签一致性 `κ`；② DARP 阶段 0 八板块简报、同模型 `M1/M2/M3` 答案层拆解及非数值主张盲态核查结果（含与 `Stage B` `gemma-4-e2b` 程序化 SQL 门控接入正式 pipeline 的消融）。 | 代码/协议已就绪，实际评测尚未在 LLM 端跑完或由作者标注。 | 在实测完成前，只陈述已制定协议或标明未覆盖，绝不预写数值。 | 第四版 `§1.4.4(3)` 与 `§1.4.6`；`SESSION_HANDOFF_2026-12-10_DSH_k8s15-stageB.md` |

---

## 4. Current state

### Completed work

| ID | Work | Output | Verification | Status |
|---|---|---|---|---|
| `W-01` | 远程 `k8s-15` 数据集整理与审计建立 | 远程目录 `INDEX.md`、`AGENTS.md`、`AUDIT_LOG.md`、`UPLOAD_SHA256_20261210_v1_long_v12.txt` | 会话第 7 轮 SSH 校验上传与清单完整性 | Verified（当时）/ 本会话未重新 SSH |
| `W-02` | DARP 融入第一章与联合实验方案定稿 | `design/research/DARP融入第一章与实验设计方案_2026-12-10.md` | 完成两轮审阅与用户确认后的边界打磨 | Verified |
| `W-03` | 第一章改后初稿第四版撰写与五轮 Codex 红队收敛 | `thesis/ch1/第一章_改后初稿_第四版.md`（593 行） | Codex Round 5 `ZERO_P0_P1: YES` + 末次编辑后 `audit_ch1_v4.py` 全绿 | Verified |
| `W-04` | 多轮协同审稿决策归档 | `docs/cowork/2026-12-10_ch1-v4-drafting_codex-cowork.md` | 与 Rounds 1–5 输出一致 | Verified |
| `W-05` | 外部引入的第四版深度审阅意见书（新输入） | `design/research/改后初版_第四版_gemini_审阅意见_20261211.md`（217 行） | 已通读全篇，作为下阶段重构与决策蓝本 | Verified（作为建议书，待用户裁决） |

### Current implementation and workspace state

- **Verified at:** `2026-12-11 01:12 +08:00`
- **Repository:** `MasterGraduationProject/`（所属上级仓库 `2026Spring2Winter`），branch `main` at `b0443b7`；工作区存在上述 5 个未跟踪文件及已更新的 `SESSION_HANDOFF.md`；冻结的 `v0.3.0`/`第三版.md`/`dataset/`/`sim/`/`exp_motivation/` 在本会话全程未改动。
- **Running services or jobs:** 本机无运行中的后台脚本或 Codex 任务；远程 `k8s-15` 截至 2026-12-10 15:20（见 `SESSION_HANDOFF_2026-12-10_DSH_k8s15-stageB.md`）处于 `gemma-4-e2b`（NodePort `30811`）运行状态、`E4B` 与 `27B` 缩容为 `0`（本次未重新核查 `k8s-15` 在线状态）。
- **Build / test status:**
  - 第四版定稿末次编辑后自动化审计（`audit_ch1_v4.py`）：`5` 处本地图片/文件链接 `Broken: []`；正文引文首次出现 `[1]–[27]` 与末尾 `27` 条文献严格 1-to-1 匹配；`表 1-1` 至 `表 1-14`、`图 1-1` 至 `图 1-4` 连续；禁用表达与李雅普诺夫残影均命中 `0`；核心 JSON 交叉验证全部 `True`；
  - 历史 `verify.py --all`、`dataset/costs/tests`、`sim/tests` 等在上一轮交接已全绿，本会话未改动 `sim/` 与 `dataset/`。
- **Known incomplete areas:** 见第 8 节（未定重构路线、DARP 答案层 LLM 实验待跑、`c1_lru_lazy` 缺位、60 条人工标注待完成、正文仍为高密度代码审计体/待画正式实验图）。

### Evidence and experiment results

| ID | Question | Setup or comparison | Result | Interpretation status | Evidence |
|---|---|---|---|---|---|
| `E-01` | 零泄漏在线风险门控能否在可控质量代价下提升吞吐（`C1`） | `Gemma-4 \| gpu_100k \| 25%` 3 条未见流，对比 `exact_only`、`ungated_semantic`、`fixed_cosine(0.95)` | `route_y_c1` 较 `exact_only` 有效吞吐 `+28.7%`（`0.0417 → 0.0537 req/s`），已知过期 `0.00%`，未见风格精确率 `96.73%`；逐流损失上界均值 `2.54 pp`（逐流 `1.168 / 3.341 / 3.106 pp`） | Supported（均值低于 `3.0 pp`，2 条单流略超；欠人工 `κ` 锚定） | `sim/results/v1_long_v12_clean/summary_report.json`；`summary_tables.csv` |
| `E-02` | 参数化计划槽位绑定能否消除同模型自由改写返工 | `plan_slot_binding` 954 并发与 30 配对请求（26 母题）真机 SQLite 执行 | 命中微基准 P50 `0.0143–0.0147 ms`；Gemma-4 30 请求均耗时从 `3,344.2 ms` 降至 `603.7 ms`（`-81.95%`）；结构错配 `24/24` 拦截；SQL 可执行率 `30/30`，`EX_value`（`ordered=False`）`19/30`（含冷回退 `30/30`、`18/30`） | Supported（点估计不劣于从头规划，小样本 `p=1.000` 不宣称统计学等效） | `dataset/costs/plan_slot_binding_summary.json`；`plan_e2e_quality_30.jsonl` |
| `E-03` | 有限容量路径集合调度能否保护 `rag` 完整证据包（`C2`） | `Gemma-4 \| gpu_100k (10/25/50%)` 与 `cpu_100k (25%)` | `gpu 25%` `rag` 完整包命中率 `22.85%`（较 `GDSF` `+11.69 pp`、较 `LRU` `+7.25 pp`、较 `per_pool_resp_residual` `+3.28 pp`）；`cpu 25%` `raw_goodput` `0.1856 → 0.1927`、较 MILP 差缩小 `4.92 pp`；`gpu 50%` 较 MILP 差 `11.57%`（伴随损失上界 `4.47 pp`） | Supported（组合优势显著；`gpu 25%` 因检索占比小端到端吞吐与残差基线持平 `0.0537 req/s`） | `sim/results/v1_long_v12_clean/summary_report.json` |
| `E-04` | 同模型局部改写+自核验的真实成本边界（`Stage 1B`） | 3 模型 × 2 部署（40 对/槽位，15 更新事件聚类 Bootstrap） | 仅 `Gemma-4 + cpu_100k + c8` 在“目标 SQL 证据已可用”下双下界 $>0$（`+30.65% [+12.39%, +42.93%]`）；加计 `ACT 1,489.98 ms` 降为 `+9.86% [-9.43%, +22.61%]`；其余 5 组（含 `Qwen3.8` 局部 20 对均值 `190.2 s`）区间跨零或全负 | Supported（关键负收益发现，高度依赖目标 SQL 可用前提） | `dataset/costs/repair_v2/repair_v2_summary.json`；`measure_repair_v2_sql_injected.py` |
| `E-05` | 外层单轮精确 MCKP 维护收益与代价（`C3`） | 4 部署 × 5 策略全量盲测 + 30 分钟块 Bootstrap + 时序安慰剂 | 消除无约束 `2.27×–5.90×` 算力越界及 `Qwen` 高达 `364.0` 次（`62.8%`）丢弃，压控在 `16.3%–28.5%`；`Gemma CPU` `all_non_placebo` SLO `+0.8686 pp (p=0.0002)`、`burst_only` `p_holm=0.124`；时序安慰剂配对 `v1_test_4` 工作量降 `68.7%` | Supported（防失控价值充分，全流均值与按需近持平 `-0.0001~+0.0006 req/s`） | `sim/results/v1_long_v12_clean/summary_report.json`；`summary_tables.csv` |
| `E-06` | 高负载压测下完整闭环的端到端系统收益（`C4`） | `Gemma-4 \| cpu_100k \| 25%`，`0.5× (96h) / 1× (48h) / 2× (24h)` | `2×` 负载下 `route_y_full` 吞吐达 `0.1083 req/s`（无缓存 `2.19×`、`lru_lazy` `+31.3%`），前台 P95 尾延迟从无缓存 `184.74 s`、强基线 `49.88 s` 降至 `15.42 s`（降 `69.1%`），三流损失上界均值 `2.39 pp`（逐流 `0.774 / 2.878 / 3.515 pp`） | Supported（缺 `c1_lru_lazy` 逐层消融基线） | `sim/results/v1_long_v12_clean/summary_report.json`；`summary_tables.csv` |
| `E-07` | 队列校准误差校验 | 现行 `sim/c4_queue_and_runner.py` 重算原始实测 | ACT `M/G/4`（争用 `1.5538×`）在 `c=1/8/16` 误差 `0.00% / 8.56% / 5.18%`；3 模型并发对数线性留出与分时块均值误差全 $\le 11.34\%$ | Supported | `sim/c4_queue_and_runner.py:298-427` |
| `E-08` | DARP 先导审计、聚合层回放与 3090 轻量测试 | 原生 200 题 SQL + `source_02/03.json` + RTX 3090 `E2B` | 200 题互斥审计、`69/69` 纯分组含全局主张、`124/200 unknown`；`source_02/03` 10 对全通过参照，3 实质变更对耗中和降 `12.0%/12.8%`（微秒级）；3090 E2B `local_change` P50 `1.63–2.29 s`，全串序列相似度 `0.954/0.960/0.987` | Supported（先导/微基准级别；答案层 LLM 闭环待执行） | `dataset/tasks/tasks.jsonl`；`exp_motivation/darp_pilot/source_02.json`、`source_03.json`；`dataset/costs/repair_v2_hetero_3090/hetero_summary_e2b.json` |

---

## 5. Alternatives, rejected paths, and superseded decisions

| ID | Option | Status | Reason | Conditions that would justify revisiting |
|---|---|---|---|---|
| `A-01` | 在线周期 LP 对偶乘子准入 + 跨轮李雅普诺夫虚拟队列维护 | Superseded | 公平基准对比未带来稳定增量且增重超参数耦合，已于 2026-12-09 全面归档摘除。 | 若拓展至多租户异步柔性 SLA 场景可重启评估（仅第二章后）。 |
| `A-02` | 将 DARP 场景限定为单一“长周期月度环比简报” | Rejected | 用户明确驳回（易被审稿质疑场景过于狭隘、不代表真实 Data Agent 多样任务）。 | 不重访。 |
| `A-03` | 在正式学位论文中设置单独的“消融实验章” | Rejected | 用户明确要求消融试验不独立成章，仅作为对应方法章内的核心机制验证。 | 不重访。 |
| `A-04` | 宣称“全部未见流严格小于 3% 约束”或“Qwen 跨流全流显著改善 (`p_holm=0.0`)” | Rejected | 违背实证数据口径与重采样样本量限制（仅 3 条流），已于 Codex 审稿中彻底清除。 | 仅当增加测试流数量或调整在线风险预算重新仿真后按新数据判断。 |
| `A-05` | 在《第一章第四版》现行“单章 30–35 页、14 密表、含代码审计细节与未闭环 DARP”体例上直接定稿交卷 | Proposed for refactoring | 《改后初版_第四版_gemini_审阅意见_20261211.md》指出该形态对抗盲审存在结构超载与预期违背风险，提出方向一与方向二重构。 | **若用户明确要求保留当前第四版全文结构仅微调文字**，则不执行大规模拆章或删节。 |
| `A-06` | `gemma-4-E2B-it + 程序化 SQL 门控` 直接进正式主表结论 | Deferred | 尚缺 claim 级漏检率独立评估与写入正式 `measure_repair_v2_hetero_3090.py` 的消融闭环。 | 完成 claim 级盲态验收并与同源全文改写同台对照后可纳入论文（情景 A）。 |

---

## 6. Artifacts and source map

| ID | Artifact or source | Role | Location | Authority | Last verified |
|---|---|---|---|---|---|
| `S-01` | 第一章第四版正文（本次主交付） | Authoritative draft | `thesis/ch1/第一章_改后初稿_第四版.md` | Codex 5 轮审定 + 脚本校验通过 | 2026-12-11 |
| `S-02` | Gemini 结构审阅与双轨迭代设想（最新待决蓝本） | Guiding proposal | `design/research/改后初版_第四版_gemini_审阅意见_20261211.md` | 待用户选定方向一或方向二 | 2026-12-11 |
| `S-03` | Codex Cowork 决策记录 | Supporting trace | `docs/cowork/2026-12-10_ch1-v4-drafting_codex-cowork.md` | 本次协同真实过程归档 | 2026-12-11 |
| `S-04` | DARP 融入与实验设计终稿 | Authoritative design | `design/research/DARP融入第一章与实验设计方案_2026-12-10.md` | 用户+两轮打磨确认 | 2026-12-10 |
| `S-05` | 非李雅普诺夫第一章设计定稿 | Authoritative design | `design/current/第一章_最新方案设计定稿_2026-12-09.md` | 对齐现行 `sim/` 代码与 `v12_clean` | 2026-12-09 |
| `S-06` | `k8s-15` Stage B 与推理服务并行交接 | Supporting handoff | `SESSION_HANDOFF_2026-12-10_DSH_k8s15-stageB.md` | DSH 会话遗留 | 2026-12-10 |
| `S-07` | 第一章第三版（历史冻结对照） | Historical snapshot | `thesis/ch1/第一章_改后初稿_第三版.md` | 仅留存，严禁覆写 | 2026-12-10 |
| `S-08` | 全量盲测锁定汇总与逐流明细 | Measured sim evidence | `sim/results/v1_long_v12_clean/summary_report.json`、`summary_tables.csv`、`preregistered_lock.json` | 权威实证数据源 | 2026-12-10 |
| `S-09` | Stage 1B 修复标定与 3090 E2B 内部测试 | Measured hardware evidence | `dataset/costs/repair_v2/repair_v2_summary.json`、`dataset/costs/repair_v2_hetero_3090/hetero_summary_e2b.json` | 权威标定数据源 | 2026-12-10 |
| `S-10` | 计划槽位绑定微基准与 SQLite 执行记录 | Measured hardware evidence | `dataset/costs/plan_slot_binding_summary.json`、`dataset/costs/plan_e2e_quality_30.jsonl` | 权威实证数据源 | 2026-12-10 |
| `S-11` | 原生冻结 200 题、人工复核列表与 DARP 先导 JSON | Measured / audit baseline | `dataset/tasks/tasks.jsonl`、`dataset/labels/to_review.csv`、`exp_motivation/darp_pilot/source_02.json`、`source_03.json` | 只读核查基准 | 2026-12-10 |
| `S-12` | 核心仿真器实现（C1/C2/C3/C4/契约） | Code authority | `sim/online_cluster.py`、`sim/set_scheduler.py`、`sim/maintenance.py`、`sim/contracts.py`、`sim/c4_queue_and_runner.py`、`sim/run_v1_long_benchmarks.py` | 仿真逻辑最高权威 | 2026-12-10 |
| `S-13` | 动机图脚本与现有插图（图 1-1 / 1-2 源） | Visualization / frozen | `exp_motivation/scripts/plot_fig1_1.py`、`exp_motivation/figures/` | 动机图源码与 PNG | 2026-12-10 |
| `S-14` | 本地 Codex 封装脚本（跨上级仓库） | Tooling helper | `../.agents/skills/local-codex/scripts/invoke-codex.ps1` | 只读协同调用脚本 | 2026-12-10 |
| `S-15` | 项目写作与科研诚信规范 | Hard rule | `AGENTS.md`（及上级目录 `../AGENTS.md`） | 最高优先规范 | 2026-12-10 |
| `S-16` | 远程数据集目录（机器绑定路径） | External data root | `k8s-15:/data1/jgd/workplace/agent_trace_dataset/{INDEX.md,AGENTS.md,AUDIT_LOG.md,UPLOAD_SHA256_20261210_v1_long_v12.txt}` | 远程节点操作规范 | 2026-12-10（本会话未二次校验） |

> **本机临时/草稿工作目录说明：** 上一会话多轮 Codex prompt/output 与自动化核查脚本 `audit_ch1_v4.py` 位于本机 Antigravity 产物目录（`C:\Users\48520\.gemini\antigravity\brain\352f0621-5747-4259-8a47-0a6af881cbf5\scratch\ch1_v4_cowork\`），属于单机临时路径，迁移设备不依赖该目录。

---

## 7. Environment and reproduction

| Item | Value |
|---|---|
| Operating system | Windows（当前工作区运行于 Windows PowerShell 5.1） |
| Runtime / compiler / application versions | Python `3.14.10`（注：系统默认 `python` 缺少 `numpy`，纯标准库脚本可正常运行；若重跑完整 `sim/` 须使用含 `numpy/scipy` 的项目环境或远程 Linux 环境） |
| Package or dependency state | `c4_queue_and_runner.py` 及 `run_v1_long_benchmarks.py` 需要 `numpy`、`scipy.optimize.milp` |
| Required services | 本地 OpenAI Codex CLI（`gpt-6.2-astra`、`high`）；若需补跑 DARP 或 E2B 答案层实验，依赖 `k8s-15` 节点 vLLM 服务（具体运维与环境变量见 `SESSION_HANDOFF_2026-12-10_DSH_k8s15-stageB.md`，本文不记录任何凭据） |
| Setup commands | 无需额外初始化；查看仓库状态：`git status --short` |
| Run / build / test commands | **Codex 只读审稿调用模板：** `powershell -ExecutionPolicy Bypass -File "..\.agents\skills\local-codex\scripts\invoke-codex.ps1" -Mode exec -Sandbox read-only -Ephemeral -Model "gpt-6.2-astra" -ReasoningEffort high -WorkDir "c:\workspace\2026Spring2Winter\MasterGraduationProject" -PromptFile "<prompt.txt>" -OutputFile "<out.md>"` |
| Machine-specific caveats | Shell 严禁使用 `&&` 或 `||`；Git 仓库在上级目录 `2026Spring2Winter/`，操作 `git add` 时务必显式指定文件；`k8s-15` 数据目录操作须先读取其 `AGENTS.md` 并追加 `AUDIT_LOG.md` |

---

## 8. Open issues, conflicts, and evidence gaps

| ID | Type | Issue | Evidence | Blocking? | Resolution needed |
|---|---|---|---|---|---|
| `O-01` | User decision | 第四版下一步演化路线未定：**方向一（单章深度瘦身，~20 页，移出未跑 DARP）** vs. **方向二情景 A（双章拆分 + 补跑 DARP 答案层）** vs. **方向二情景 B（双章拆分 + 立足现有闭环）**，以及目标章节编号（第三章，或第三、四章）。 | `design/research/改后初版_第四版_gemini_审阅意见_20261211.md` 第 6.1 节已列为第 0 步强制确认项。 | Yes（阻塞任何大规模文本重构或拆章） | 新会话第 1 步向作者发起明确选择题确认。 |
| `O-02` | Evidence gap | DARP 阶段 0 八板块简报、`M1/M2/M3` 同模型机制拆解与 14 类边界验收实验尚未执行 LLM 端到端实测。 | 第四版 `§1.4.4(3)` 与 `§1.4.6` 如实标注待执行。 | Conditional（若选方向二情景 A 则阻塞；选方向一或情景 B 则不阻塞） | 仅在用户批准情景 A 后开发运行并写入对应章节。 |
| `O-03` | Evidence gap | 实验四（C4）缺乏 `c1_lru_lazy`（开启 `C1` + `LRU` + 按需重算）逐层消融，难直接量化 `0.0497 → 0.0605 req/s` 中 `C1` 与 `C2/C3` 的逐层独立净贡献；同时实验三（C3）缺高负载下 `burst_only` 突发窗口相对 `lazy_ondemand` 的 P95 尾延迟对比。 | 审阅意见 `§1.1` 与 `§2.2(2)` 明确指出该抗辩短板。 | No（可在重构阶段视算力环境决定是否低成本补跑或从现有日志提取） | 与用户确认是否执行低成本 `c1_lru_lazy` 补测。 |
| `O-04` | Verification gap | 60 条分层人工安全标签复核（`dataset/labels/to_review.csv`）尚未执行，`κ` 一致率统计缺失。 | 第四版 `§1.4.2` 与 `§1.4.6` 已标注；作者须亲自标注以防泄露。 | No（已用规则谓词交代边界；建议作者完成以补强答辩锚点） | 提醒作者安排时间填写 `to_review.csv` 后脚本汇总。 |
| `O-05` | Visualization / quality | 第四版目前含 14 张高密度数据表、0 段标准算法伪代码，且正文残留“代码审计体”（内部文件名、SHA-256、函数名与置零死分支）；`fig1_1_hard_measured.png` 内模型横轴标签仍为 `Qwen3-27B`。 | 审阅意见模块一、二与 `exp_motivation/scripts/plot_fig1_1.py`。 | Yes（直接影响重构定稿验收 Checklist） | 在确定方向后执行表转图、补 1 张符号表 + 2 段伪代码并去审计化清洗，视权限决定是否重绘 `fig1_1`。 |
| `O-06` | Evidence boundary | `Stage 1B` 唯一开启局部修复的配置（`Gemma-4 + cpu_100k + c8`）净省时依赖“目标 SQL 结果已可用、局部不付 `ACT` 成本”假设；外加一次 `ACT` 成本后 CI 即跨零。 | Codex Round 3 P1 敏感性复算与第四版第 466 行。 | No（已在第 4 版透明陈述，重构时须作为重要边界保留） | 重构中不得删去该边界与表格。 |
| `O-07` | Workspace state | 5 个新定稿/审阅/交接文件尚处于 Git 未跟踪（`??`）或未提交（`M`）状态。 | `git status --short`。 | No | 询问用户本阶段结束后按哪些文件分组提交至 Git。 |

---

## 9. Next actions

| Order | Action | Expected output | Acceptance test | Dependencies | Suggested owner | Status |
|---:|---|---|---|---|---|---|
| 1 | **执行第 0 步强制确认**：向用户确认（a）选定**方向一（单章瘦身）**还是**方向二（情景 A 补 DARP / 情景 B 立足闭环）**；（b）目标章节编号；（c）本次是否同步产出正式实验绘图脚本及补跑 `c1_lru_lazy` / DARP 实验；（d）如何提交当前未跟踪文件。 | 用户明确决策答复 | 四个问题均有明确裁决，无歧义 | `S-01`、`S-02` | Agent + User | **Ready**（首项动作） |
| 2 | **输出重构大纲与图表映射**：在动笔重构正文前，按《改后初版_第四版_gemini_审阅意见_20261211.md》第 1 步要求，先提交精简逐节大纲、每节保留/删减要点、《主要符号说明表》草稿与“原表 → 新图/精简表/伪代码”映射清单。 | 经确认的重构规划与映射表 | 覆盖 4 项核心护城河、3 处断层修复、4 项归因补强，无一遗漏 | Action 1 完成 | Agent + User | Blocked on Action 1 |
| 3 | **（可选，依 Action 1 授权）补跑轻量消融/提示人工标注**：若用户批准，从 `k8s-15` 或本地含 `numpy` 环境补充 `c1_lru_lazy` 消融与 `burst_only` 尾延迟统计；如选情景 A，推进阶段 0 八板块简报与 `M1/M2/M3` 答案层实验；提醒作者填完 `dataset/labels/to_review.csv`。 | 真实新增实测 JSON/CSV 与一致性 `κ` | 数据落盘且可复现，严禁杜撰 | Action 1 授权、含 `numpy` 环境 / `k8s-15` | Agent / User | Conditional |
| 4 | **生成正式论文可视化图表（并更新图 1-1 标签）**：依据 `sim/results/v1_long_v12_clean/` 与 `repair_v2_summary.json` 绘制 C1 帕累托/未见风格图、C2 完整包与 MILP 收敛图、C3 预算倍率红线图与 C4 高负载吞吐/P95 压降图；视权限统一 `fig1_1` 标签。 | 高分辨率中文字体无乱码 PDF/PNG 图件 | 图表数值与第四版/JSON 逐位一致 | Action 1–2（及 Action 3 如有） | Agent | Blocked on Action 1 |
| 5 | **亲自执笔重构正文并开展 Codex 多轮核验**：由 Antigravity 主笔完成“去代码审计化”、补 1 张符号表 + 每章 2 段伪代码 + 表转图并完成全部 3 断层与 4 归因改造；调用本地 Codex（`gpt-6.2-astra`、`high`、只读）开展红队复核直到 `ZERO_P0_P1: YES`，同时满足审阅意见 6.3 Checklist。 | 重构后第 X 章（或第 X、Y 章）定稿 | 通过 Codex 终审且满足 6.3 全部 6 项验收清单与 `AGENTS.md` | Action 2、4 | Agent + Codex | Blocked on Action 2 |
| 6 | **收尾与选择性 Git 提交**：按用户授权的目录与提交信息提交定稿成果，更新交接记录。 | 干净的工作区与明确提交记录 | `git status` 无意外残留，冻结目录零变更 | Action 1(d)、5 | Agent | Blocked on Action 5 |

---

## 10. Continuation prompt

```text
请先完整阅读 MasterGraduationProject/SESSION_HANDOFF.md，并同时检视以下权威文档后再向用户提问或开展工作：
1. MasterGraduationProject/AGENTS.md（及上级目录 AGENTS.md）
2. MasterGraduationProject/design/research/改后初版_第四版_gemini_审阅意见_20261211.md
3. MasterGraduationProject/thesis/ch1/第一章_改后初稿_第四版.md
4. MasterGraduationProject/docs/cowork/2026-12-10_ch1-v4-drafting_codex-cowork.md

注意以下已核实的事实与硬性约束（除非出现直接一手相反证据，否则不得推翻）：
- 第一章第四版已通过 Codex（gpt-6.2-astra, high）五轮终审（ZERO_P0_P1: YES），全部数字已与 summary_report.json、summary_tables.csv、repair_v2_summary.json、plan_e2e_quality_30.jsonl 等核实对齐。
- 必须严格守住 6.2 节五条红线：不编造数字、不混淆仿真/真机/画像合成（含 Stage 1B 目标 SQL 已可用假设）、不把未跑的 DARP 答案层实验写成已发生结果、不删掉四项学术护城河、正文彻底去代码审计化。
- 正文均须由你亲自执笔撰写润色，如需 Codex 辅助审稿须使用 `../.agents/skills/local-codex/scripts/invoke-codex.ps1 -Model "gpt-6.2-astra" -ReasoningEffort high -Sandbox read-only -Ephemeral`。
- 冻结资产（第三版.md、dataset/、sim/、exp_motivation/ 等）严禁擅自修改；严禁使用 `git add -A`。

请从“下一步行动 1（第 0 步强制确认）”开始：先简洁、清晰地向用户确认：
1. 采用方向一（单章瘦身至 ~20 页）还是方向二（连续双章拆分：情景 A 补 DARP 答案层 vs. 情景 B 不补 DARP）？
2. 目标章节编号（如第三章，或第三、四章）？
3. 本轮范围（纯文本+伪代码+表转图规格，还是同步编写绘图脚本与补跑 `c1_lru_lazy` / DARP 实验）？
4. 当前工作区几个未跟踪/已修改文件何时、如何分批 Git 提交？

获得用户明确确认后，先输出重构大纲、符号表草稿与图表映射表待确认，再动手改写正文。
```

---

## 11. Priority confirmations

| Priority | Question or missing fact | Why it blocks or changes work | Safe default until confirmed |
|---:|---|---|---|
| 1 | 在《改后初版_第四版_gemini_审阅意见_20261211.md》中，选定**方向一（单章深度瘦身，~20 页）**、**方向二情景 A（双章拆分 + 补 DARP 答案层）** 还是 **方向二情景 B（双章拆分 + 立足现有闭环）**？ | 决定整篇论文的章节架构、开篇案例钩子以及是否开发与运行新的 LLM 答案层实验。 | 无安全默认，必须由用户直接指定（`No decision / wait for user`）。 |
| 2 | 重构后的目标章节编号是什么（如全论文“第三章”，或“第三、四章”）？ | 影响全章标题、所有“图 X-Y / 表 X-Y / 算法 X-Y”、章节互引以及 1.0 预留绪论的剥离去向。 | 暂沿用第三/四章占位命名（`X`），待确认后全章统一替换。 |
| 3 | 是否批准低成本补跑 C4 消融基线 `c1_lru_lazy`、提取 C3 突发窗对按需重算的 P95，以及推进 60 条人工复核 `to_review.csv`？ | 决定实验四逐层归因与人为锚点的抗辩强度。 | 在未实跑与未人工填写前，继续保持现有透明边界声明，不增删实验结论。 |
| 4 | 当前 5 个未跟踪文件与更新后的 `SESSION_HANDOFF.md` 何时以何粒度 `git commit`？ | 防止工作区长久滞留未跟踪核心定稿与交接文档。 | 保持工作区只读保留现状，不自动执行 Git 提交。 |

---

## 12. Session topic coverage

| Topic discussed | Outcome | Handoff location |
|---|---|---|
| 当前毕设进度加载与非李雅普诺夫基线梳理 | 已加载对齐，`C1–C4` 非李雅普诺夫权威口径确立 | §3 (`K-01`)、§6 (`S-05`) |
| DARP 算法科研价值分析与融入第一章 + 联合实验设计 | 完成两轮打磨并定稿，覆盖 4 类依赖拓扑与两阶段预算合同 | §2 (`D-02`, `U-01`, `U-02`)、§3 (`K-08`, `K-09`)、§5 (`A-02`, `A-03`) |
| 远程 `k8s-15` 数据集验证、目录整理与强制操作审计 | 建立 `INDEX.md`、`AGENTS.md`、`AUDIT_LOG.md` 与 SHA-256 记录 | §2 (`D-01`, `U-04`)、§3 (`K-11`)、§6 (`S-16`) |
| 《第一章_改后初稿_第四版》撰写与五轮 `gpt-6.2-astra` 协同红队审稿 | 收敛通过（`ZERO_P0_P1: YES`），全部 P0/P1 修复并自动化全绿 | §2 (`D-03`, `D-04`, `U-03`)、§3 (`K-02`–`K-10`, `K-13`)、§4 (`W-03`, `W-04`, `E-01`–`E-08`) |
| 最新引入的 Gemini 对第四版深度审阅意见与双轨重构规划 | 完整纳入接续流程、红线约束与优先级确认问题 | §1、§3 (`K-12`)、§5 (`A-05`)、§8 (`O-01`–`O-05`)、§9、§11 |
| 并行 `k8s-15` 3090 服务与 Stage B E2B 进展关联 | 通过交接索引关联至 `SESSION_HANDOFF_2026-12-10_DSH_k8s15-stageB.md` | §3 (`K-14`)、§5 (`A-06`)、§6 (`S-06`) |
