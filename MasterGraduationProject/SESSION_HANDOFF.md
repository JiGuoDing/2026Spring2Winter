# Session Handoff: MasterGraduationProject 第一章设计与李雅普诺夫优化

> 新会话或新 Agent 可仅凭本文档理解硕士毕设第一部分（第一章）的权威定案、Stage 1B 负收益机理、RTX 3090 异构扩展规格，以及两轮 6 路 Codex 辩论暴露出的代码缺陷与 `Lyapunov-MCKP v2` 优化方案，并在用户拍板路线 A/B 后立即启动下一步工作。

| Field | Value |
|---|---|
| Generated | 2026-12-09 09:17, Asia/Shanghai (UTC+8) |
| Source agent / session | Antigravity (`conversation b3cab882-3395-4641-88a5-f18d18b2304b`) |
| Handoff scope | Session plus project state（毕设第一章现状对齐、3090 异构改写扩展方案、两轮 6 路 Codex 李雅普诺夫深度辩论与待决执行路线） |
| Project root | `MasterGraduationProject/`（本机路径：`c:\workspace\2026Spring2Winter\MasterGraduationProject`；Git 仓库根目录位于上一级 `c:\workspace\2026Spring2Winter`） |
| Repository state | `main` at `e7becee`；未提交变更：`M design/current/README.md`、`?? design/current/第一章_异构专用改写模型_3090解耦修复扩展方案_2026-12-08.md`、`?? .agents/skills/session-handoff/`、`?? $null`、`?? SESSION_HANDOFF.md` |
| Target environment | Same machine or new agent thread（Windows / PowerShell 5.1 / Python 3.14.10） |
| Document completeness | Complete with listed gaps（已核查代码与磁盘汇总，已列出本地缺失大文件与待决策项） |

---

## 1. 60-second continuation brief

- **Objective:** 完成硕士毕设第一章（“面向流式智能体的异质缓存机制与生命周期管理策略”）的最终实验与方法收口——确定是否实施面向 `v1_long_v12` 的仿真纠偏与 `Lyapunov-MCKP v2` 公平重测，随后生成 C1–C4 正式图表、将正文从第三版升级为第四版，并转入第二章（Flink Agents 路径承诺缓存）。
- **Definition of done:**
  1. 用户就“路线 A（执行 `v1_long_v12` 纠偏与全新未见盲测 `v1_test_4..6`） vs. 路线 B（保持 `v1_long_v11` 不改代码，修正口径冲突后直接出图写第四版）”作出明确抉择；
  2. 若选路线 A：完成 `D1/D2/D3/D5` 代码纠偏、在 `v1_val_2` 锁参冻结并在 `v1_test_4..6` 完成一次性盲测（`Lyapunov v2` 赢公平强基线则留主方法，平/输则降为消融）；
  3. 作者本人完成 `dataset/labels/to_review.csv` 的 60 条人工复核；
  4. 第一章正式图表与 `thesis/ch1/第一章_改后初稿_第四版.md` 定稿，并保持 `verify.py --all`（62/62）与全套单测全绿。
- **Current state:**
  - `v1_long_v11`（232 组盲测）结果文件已完整落盘于 `sim/results/v1_long_v11/`，但工作区本地 `dataset/v1_long_v11/` 仅包含构建/校验脚本、契约与审计清单，大体积 `streams/`、`updates/`、`snapshots/` 缺失（`dataset/v1_long/` 全量文件仍在）。
  - 本会话已产出 [第一章_异构专用改写模型_3090解耦修复扩展方案_2026-12-08.md](design/current/第一章_异构专用改写模型_3090解耦修复扩展方案_2026-12-08.md) 并挂接至 [design/current/README.md](design/current/README.md)。
  - 两轮 6 路 Codex + 中立事实审计员辩论揭示：此前 `v1_long_v11` 存在 **前台到达时刻同步写回抹平惊群**、**两大基线预算不公平 Bug**、**`25×` 压缩与 `D_SLO` 失真**、**控制器按轮次计费且效用带 `0.50` 底噪** 等核心缺陷，且原交接文档 [docs/毕设交接_2026-12-08.md](docs/毕设交接_2026-12-08.md) 第 5 行存在“所有基线双显著”的过度表述。
- **Next move:** 立即请用户拍板 **Section 11 的 Priority 1（路线 A vs 路线 B）**；若选路线 A，同步确认 **Priority 2（48h 单流 vs 168h+6h 双流）** 与 **Priority 3（D2 公平决胜降级底线）**，然后先将本轮辩论裁决持久化至 `docs/cowork/` 并启动 `Phase 0–1`。
- **Main uncertainty:** **D2（唯一未决理论/实证争议）**：修复 `token_bucket` 空轮漏充能与 `single_round_mckp` 误扣 `20%` 预留，并给所有基线统一采用公平的动作效用 $U_i(a)$ 与精确 MCKP 后，`Lyapunov-MCKP v2` 能否在全新未见流 `v1_test_4..6` 上稳定战胜 `token_bucket_fair_mckp` 与 `token_bucket_fair_reserve`。
- **Must preserve:**
  1. 6 个 `v0.3.0` 冻结核心文件零修改，`dataset/` 与 `exp_motivation/` 原位禁止改名；
  2. `sim/` 在线路径严禁读取 `eval_only` 字段；
  3. 禁止依据已查看过的 `v1_test_1..3` 调参再复称其为确认性盲测（反 HARKing）；
  4. `dataset/labels/to_review.csv` 留由作者本人复核，Agent 不代填；
  5. RTX 3090 异构专用改写模型仅作独立 Stage 1B 机制消融，不混入 C3 主表；
  6. 第一章不引入 `single-flight`（留归第二章“路径承诺缓存”）；
  7. Git 仓库根在上一级目录，严禁在上级执行 `git add -A`。

---

## 2. User intent and boundaries

### Goal

用户在理解完毕设第一部分整体设计、Stage 1B 负收益机制与 `lazy_ondemand` 基线后，希望：
1. 将“在 RTX 3090 上部署专用轻量非思考模型承担局部改写与核验以消除 Stage 1B 同模型负收益”的方案详细完整落盘，便于后续独立拎出来实施；
2. 深入分析“当前李雅普诺夫算法效果不显著”的根本原因，调用本地 Codex 多开子智能体充分对抗辩论，并形成逻辑清晰、可支撑论文“问题背景分析（§1.1）”与“方案设计（§1.3）”的优化设想；
3. 生成自包含的会话交接文档，确保换会话或后续接续时零信息丢失。

### Deliverables

| ID | Deliverable | Required form | Acceptance criteria | Status |
|---|---|---|---|---|
| `D-01` | 第一章现有设计与进度全局对齐 | 会话内结构化报告 | 核对 `README.md`、`docs/毕设交接_2026-12-08.md`、`design/current/`、`sim/results/v1_long_v11/` 并准确澄清 Stage 1B 负收益与 `lazy_ondemand` 语义 | Done |
| `D-02` | RTX 3090 异构专用改写模型扩展规格 | Markdown 规格文档 + 索引更新 | 写入 `design/current/第一章_异构专用改写模型_3090解耦修复扩展方案_2026-12-08.md` 并在 `design/current/README.md` 建立链接 | Done |
| `D-03` | 两轮 6 路 Codex 对抗辩论与李雅普诺夫优化方案 | 辩论原始产物 + 逻辑梳理回复 + 实施计划 | 完成 Round 1（3 Codex + 1 Auditor）与 Round 2（2 Codex 收敛），给出分三层的根因剖析与 `Lyapunov-MCKP v2` 方案 | Done |
| `D-04` | 会话交接文档 | `SESSION_HANDOFF.md` | 符合 `.agents/skills/session-handoff/` 全部 12 节规范与连续性审计门 | Done |
| `D-05` | `v1_long_v12` 纠偏实现与新盲测（或仅文案对齐第四版） | 代码/测试/结果（路线 A）或正文/图表（路线 B） | 须待用户拍板路线 A/B 后再动手修改 `sim/`、`dataset/` 或 `thesis/` | Pending（待用户决策） |

### Scope

- **Included:** 只读盘点全局设计/代码/数据、编写 `design/current/` 扩展设计文档、调用本地只读 `codex` 多轨辩论并输出优化设想、编写 `SESSION_HANDOFF.md`。
- **Excluded:** 在用户批准前严禁修改 `sim/`、`dataset/`、`thesis/` 代码与数据；严禁重连或重启远程 `gpu02` 服务；严禁替用户填写 `dataset/labels/to_review.csv`；严禁在上级 Git 根执行 `git add -A`。
- **Constraints:**
  - `AGENTS.md` 规范：默认使用纯 Markdown（不自动创建 HTML 页面）；观点先行、表达直接、克制“不是……而是……”句式；正面与负面/不显著结果同等如实披露，绝不预写未测结论。
  - Windows PowerShell 5.1 语法（用 `;` 不用 `&&`）；仅通过 `.agents/skills/local-codex/scripts/invoke-codex.ps1` 调用 Codex，禁止明文记录任何密钥。
- **Success priorities:** 科研严谨性与证据真实性（零泄漏、反 HARKing、公平基线、诚实边界） > 算法机制与论文叙事自洽性（第一章与第二章合理衔接） > 工程开发耗时最小化。

### User preferences and decision-critical wording

| ID | Preference or quotation | Why it matters | Source |
|---|---|---|---|
| `U-01` | “把这个想法详细而完整地记录下来，方便我后续拎出来实现。” | 3090 异构改写方案必须自包含（含架构、临界公式、复用脚本入口与 CLI 模板），但保持独立扩展定位不污染主实验 | User message (2026-12-08 17:46) |
| `U-02` | `/plan 对于你发现的问题和提出的建议，去和codex进行充分的讨论吧，可以让codex多开几个子智能体充分地进行分析辩论。然后给我对于李雅普诺夫部分的优化设想。` | 必须使用本地 Codex 多轨并行对抗辩论，形成经得起盲审检验的李雅普诺夫优化方案，并在改代码前等待用户审批 | User message (2026-12-08 18:01) |
| `U-03` | “简洁一点说明讨论出来的结论吧” / “再次梳理展示一下李雅普诺夫算法在当前场景下效果不显著的问题所在以及优化的思路和设计吧，一定要逻辑清晰一点。” | 输出必须结构清晰、三层因果对应（环境失真 → 算法短板 → 基线公平性），避免冗长堆砌 | User messages (2026-12-08 19:13–22:23) |
| `U-04` | “不默认创建 HTML 页面……所有论文表述必须符合实际证据和学校规范” | 全程使用简洁 Markdown，所有未实测数值严禁写成已验证结论 | `AGENTS.md` (workspace & parent) |
| `U-05` | `dataset/labels/to_review.csv` 留由作者本人完成，Agent 不可代填 | 防止覆盖人工一致率复核数据 | `docs/毕设交接_2026-12-08.md:22, 67` |

---

## 3. Decision record

| ID | Status | Decision or fact | Rationale and evidence | Consequence | Source |
|---|---|---|---|---|---|
| `K-01` | **Confirmed** | 第一章采用模块化单章结构（C1–C4）；`plan` 槽位绑定降格为前提性工程使能件；“路径承诺缓存 + Flink Agents”剥离为第二章 | 12-04/12-07 多轮辩论与实测确认 `plan` 不足单列研究点，路径承诺属流式系统实现范畴 | 第一章聚焦异质四池缓存价值建模与生命周期控制，规格边界清晰 | `docs/毕设交接_2026-12-08.md:15-18`, `design/ch2/第一章_路径承诺缓存设计规格_2026-12-04.md` |
| `K-02` | **Confirmed** | Stage 1B 同模型局部修复仅在 `Gemma-4 + cpu_100k` 净省时为正（`+30.65%`），其余组合均为负，必须由成本门控自动关闭 `a=1` | 局部修复省上游 `RAG+ACT`（`0.54 s / 3.41 s`），但在思考模型引入 `rewrite+verify`（`14 s / 190 s`）及失败回退惩罚 | C3 成本门控防住了 `gpt-oss`（`6.04×`）和 `Qwen3.8`（`9.35×`）算力爆炸 | `dataset/costs/repair_v2/repair_v2_summary.json:612-631,1408-1427,2191-2210` |
| `K-03` | **Confirmed** | `lazy_ondemand` 是“立即按失效置废清理（`action=0`），零后台主动维护，等下次前台未命中再重算”的零后台基线 | `sim/maintenance.py:420-421` | `known_stale=0%`、`bg_s=0`，但在高峰前热键集体清空后易引发突峰违约 | `sim/maintenance.py:420-421` |
| `K-04` | **Confirmed** | RTX 3090 异构专用轻量非思考模型改写方案已完整文档化，定位为**独立补充消融/扩展**，不混入 C3 主表 | 避免多加一张 GPU 带来硬件不对等争议；且三大主模型 `full_regen` 已持久化，跑消融无需重启 `gpu02` | 如需实施，直接按新文档写 `measure_repair_v2_hetero_3090.py` 即可 | `design/current/第一章_异构专用改写模型_3090解耦修复扩展方案_2026-12-08.md` |
| `K-05` | **Superseded** | `docs/毕设交接_2026-12-08.md:5` 称“在全流主终点与 30 分钟突峰窗均以 `p_holm = 0.000` 显著击败所有在线基线” | 核查 `summary_report.json` 证实：`Gemma CPU` 突峰窗相对 `token_bucket` 仅 `+1.27 pp`（`p=0.2106`）；`gpt-oss` 对 `lazy` `p=0.745`；`Qwen` 对 `token_bucket` 为显著负向（`p_holm=0.0`） | 任何后续正文或对外陈述必须立即删除“所有基线、全流与突峰双显著”措辞，改为逐模型、逐基线精确汇报 | `sim/results/v1_long_v11/summary_report.json:4790-4894, 5078-5093` |
| `K-06` | **Superseded** | `thesis/ch1/第一章_改后初稿_第三版.md:262-279` 中的“双价格 $\lambda_{\mathrm{resp}}\cdot c_{\mathrm{new}}$ + 按单位预算降序截断” | `sim/maintenance.py:507-558` 实际只控制算力预算（无空间机会成本 `λ_resp·c_new`），内层采用精确 MCKP DP | 升级第四版时必须统一代码与论文方法描述，删除不存在的 `λ_resp·c_new` 表述 | `sim/maintenance.py:212-276, 507-558`, `thesis/ch1/第一章_改后初稿_第三版.md:262-279` |
| `K-07` | **Proposed** | **D1（因果写回修复 + 一/二章边界）**：将前台 `RespCacheEntry` 构造、`store_seq` 与 `admit_resp` 迁至 `REQ_FINISH` 并统一版本 CAS；第一章不加 `single-flight` | 同步到达写回抹平了 `47.1%–49.6%`（`≤6.2 s`）的同任务并发惊群；`single-flight`（在途合并）属于第二章“路径承诺缓存”范畴 | 待用户选路线 A 后实施；第一章可加 `singleflight_oracle` 诊断上界直接引出第二章 | Round 2 `CONSENSUS`（`r2_chair_out.md`, `r2_theory_out.md`） |
| `K-08` | **Proposed** | **D2（基线公平修复 + 决胜门）**：修好 `token_bucket` 空轮漏充能与 `single_round_mckp` 误扣 20% 预留；构造 `token_bucket_fair_mckp` 与 `token_bucket_fair_reserve` 与 `Lyapunov v2` 同台决胜 | 原实验 `lyapunov` 用了 `92%–97%` 预算而 `token_bucket` 被 Bug 锁死在 `46%`；公平条件下只有统计显著占优才能证明影子定价贡献 | 若在 `v1_test_4..6` 上赢则留主方法；打平或落败则降为消融，绝不事后强补 | Round 2 `DISPUTED`（唯一阻塞 P0，需实测裁决） |
| `K-09` | **Proposed** | **D3（`1×` 真实时间轴 + 无排队 `D_SLO`）**：主实验取消 `25×` 压缩（改 `48h / 15k 请求 / 200 更新 / 1×`）；`D_SLO = 1.5 × T0_p50`（`c=1` 无排队全 miss P50）；固定评估窗分母并拆报三列 | `25×` 把 `15–30 min` 提前窗压扁成 `30–100 s`，致 `Qwen` 等慢模型无法完工；`0.75 × no_cache_p50` 导致 `Qwen` `D_SLO=696 s`（仅 `0.64%` 超时） | 恢复真实修复提前窗与物理一致的 SLA 约束；`25×` 仅作附录压测 | Round 2 `CONSENSUS`（`r2_chair_out.md`, `r2_theory_out.md`） |
| `K-10` | **Proposed** | **D4（单队列 `S_k` + 唯一主终点）**：保留 `slo_goodput_rps` 为全章唯一主终点；“30 分钟恢复面积 / 达标率”与“单位算力恢复效率”为次要指标；主方法采用单有符号预算队列 `S_k` | 引入第二条新鲜度队列 `X_g` 会增加调参维度与稳定性复杂度，且打破全章主终点统一性 | 单队列架构简洁且可控；`X_g + Z_b` 仅留作未来扩展或消融 | Round 2 `CONSENSUS` |
| `K-11` | **Proposed** | **D5（真实可抢占队列 + 三账本 + Fail-Closed）**：实现 `fg+bg ≤ K` 暂停/恢复状态机、三账本（`reserved/started/committed`）、5 类 `discard` 统计、非代表显式释放，及 `v1_long` 加载 `fail-closed` | 现行 `preemptible_idle` 存在前后台双记账、僵尸 `suspended` 条目、静默回退基础流等风险 | 彻底封死仿真真实性与数据溯源漏洞 | Round 2 `CONSENSUS`（执行前置门） |
| `K-12` | **Proposed** | **`Lyapunov-MCKP v2` 核心公式**：墙钟有符号队列 $S_{k+1}=\operatorname{clip}(S_k+\rho\Delta t_k-b_k^{\text{started}},-Q_{\max},R_{\max})$、去 `0.50` 底噪并含预测完工时间 $C_i(a)$ 与存活率 $p_i^{\text{survive}}(a)$ 的 $U_i(a)$、及 `slack` 升序 + 效用密度降序提交 | 解决原算法“按轮次发钱、低谷不能蓄水、冷/慢条目乱花钱、按字母序提交错过窗口”4 大短板 | 全 4 模型统一纳入 `v1_val_2` 标定，无收益时自动趋零消耗不输 `lazy` | `r1_track_b_out.md`, `r2_theory_out.md` |
| `K-13` | **Assumption** | 在用户未拍板前，原 `v1_long_v11`（含 `v1_test_1..3`）继续保留作为只读诊断基准，不覆写任何已有锁与结果文件 | 满足反 HARKing 规程：已看过的测试集不能作为修改算法后的确认性盲测 | 若走路线 A，必须建 `v1_long_v12` 与 `v1_val_2 -> v1_test_4..6` | `r1_track_c_out.md` §4 H1–H4 |
| `K-14` | **Rejected** | 在修改算法/阈值后继续重跑并汇报 `v1_test_1..3` 作为确认性盲测结果 | 构成 HARKing / 选择偏倚 | 仅可作为探索性/前后诊断对照 | `r1_track_c_out.md` P0-5 & H1–H4 |

### Major Decisions Expanded

#### D1：前台因果写回迁移与一/二章功能边界
- **Status:** Proposed（Codex Round 2 Chair & Theory 双路 `CONSENSUS`，待用户选路线 A 后实施）。
- **Decision:** 将 `RespCacheEntry` 构造、`store_seq` 自增、`cache.admit_resp` 与 `evaluator.on_store_entry` 全部从请求到达时迁至完工事件 `REQ_FINISH`；前台完工与后台 `COMMIT` 共用 `commit_response(key, source_doc_versions, snapshot, store_seq)` 原子版本校验。第一章保持“无在途请求合并（no single-flight）”，仅可提供 `singleflight_oracle` 诊断上界；请求合并状态机（`IN_FLIGHT/WAITING + leader/follower`）明确归属第二章（需同步补充到 [design/ch2/第一章_路径承诺缓存设计规格_2026-12-04.md](design/ch2/第一章_路径承诺缓存设计规格_2026-12-04.md)）。
- **Evidence:** `sim/c4_queue_and_runner.py:1848-1867` 在到达时即写入缓存；中立审计员重放 `build_v1_long_v11.py` 证实，突峰小时内 task 级连续到达间隔 `≤ 6.2 s` 占 `47.1%–49.6%`。
- **Revisit condition:** 若用户坚持在第一章就内建请求合并，需重新划定第一章与第二章的创新点分工。

#### D2：公平强基线决胜与 `Lyapunov-MCKP v2`
- **Status:** Proposed / `DISPUTED`（唯一阻塞 P0，必须靠新盲测分胜负）。
- **Decision:** 修复 `token_bucket_fixed`（`sim/maintenance.py:420-444`）与 `single_round_mckp`（`sim/maintenance.py:459`）两处不公平 Bug，并构造 `token_bucket_fair_mckp`（同 $U_i(a)$、同精确 MCKP、同墙钟充能）与 `token_bucket_fair_reserve`（加锁定的预留阈值），与 `Lyapunov-MCKP v2` 在 `v1_test_4..6` 同台对决。
- **Consequences:** 若 `Lyapunov v2` 在主终点或关键恢复指标的配对 CI 上显著击败两个公平基线，则保留为 C3 主方法；若打平或落败，则诚实将跨期影子定价降为消融，主方法以“时效与存活率感知 MCKP + 成本门控 + 截止期调度”收口。

---

## 4. Current state

### Completed work

| ID | Work | Output | Verification | Status |
|---|---|---|---|---|
| `W-01` | 梳理毕设第一部分整体设计、交接记录与版本边界 | 本会话结构化现状报告 | 通读 `README.md`、`docs/毕设交接_2026-12-08.md`、`design/current/*` | Verified |
| `W-02` | 核查 Stage 1B 负收益明细与 `lazy_ondemand` 源码逻辑 | 对账解析回复 | 读取 `dataset/costs/repair_v2/repair_v2_summary.json`、`sim/maintenance.py` | Verified |
| `W-03` | 设计并落盘 RTX 3090 异构专用改写模型扩展方案 | `design/current/第一章_异构专用改写模型_3090解耦修复扩展方案_2026-12-08.md` + `design/current/README.md` 更新 | 通读新建/更新文件并对照 `measure_repair_v2_sql_injected.py` 符号名与数值 | Verified |
| `W-04` | 核查 `v1_long_v11` 李雅普诺夫全量及分场景表现 | 分层提取输出 | 运行 Python 检视 `sim/results/v1_long_v11/summary_report.json` | Verified |
| `W-05` | 两轮 6 路 Codex + 中立事实审计员对抗辩论并收敛 `Lyapunov v2` 方案 | 5 份 Codex 输出 + 1 份 Auditor 报告（存于本会话 scratch） | 逐一核对引用的源码行号与指标数值 | Verified（仅缺用户路线拍板） |

### Current implementation and workspace state

- **Verified at:** `2026-12-09 09:17 +08:00`
- **Repository:** `main` at `e7becee`（上一级 Git 仓库根目录 `c:\workspace\2026Spring2Winter`）。
- **Dirty / untracked paths in `MasterGraduationProject/`:**
  - `M design/current/README.md`（本会话新增“待实施扩展设计”链接）
  - `?? design/current/第一章_异构专用改写模型_3090解耦修复扩展方案_2026-12-08.md`（本会话新建）
  - `?? .agents/skills/session-handoff/`（会话前已存在之本地技能目录）
  - `?? $null`（工作区根目录存在一个未跟踪空/误重定向产物 `$null`，本会话未删除它）
  - `?? SESSION_HANDOFF.md`（本交接文件）
- **Running services or jobs:** 无后台运行任务，无服务器进程；远程 `gpu02` 三模型推理服务已于 2026-12-08 停服清卡（GPU 0/1/3 均回落至 `1 MiB`，端口 `8000` 空闲）。
- **Build / test status:** 本会话为只读分析与设计文档产出阶段，**未执行** 5 条校验命令（`verify.py --all`、`verify_v1_long_v11.py`、两组 `unittest`、`--validate-queue`）；交接文档记录其 12-08 曾全通，换机/继续开发前需重跑确认。
- **Known incomplete areas:**
  - 本地 `dataset/v1_long_v11/` 仅包含 `build_v1_long_v11.py`、`verify_v1_long_v11.py`、`MANIFEST.json`、`REGIME_SPEC.json`、`SCHEMA_CONTRACT.json`、`update_fanout_audit.json`；**缺少 `streams/`、`updates/`、`snapshots/`、`docs_v1_long.jsonl` 等大体积生成文件**（需先从 `dataset/v1_long/` 用 `build_v1_long_v11.py` 重建）。
  - `dataset/labels/to_review.csv`（60 条）仍为待作者人工复核状态。
  - `thesis/ch1/第一章_改后初稿_第三版.md` 仍停留在 12-04 版本，未填入 Stage 1B 与最新仿真表，也未与最终定案的 C3 方法对齐。

### Evidence and experiment results

| ID | Question | Setup or comparison | Result | Interpretation status | Evidence |
|---|---|---|---|---|---|
| `E-01` | 同模型 Stage 1B 局部修复（$\rho<0.5$, $n=20$）何时省时？ | 3 模型 × `prod_rag_gpu_act_c1`（省 `0.54 s`） vs `prod_rag_cpu_act_c8`（省 `3.41 s`） | `Gemma-4`: GPU `-15.78%` / CPU **`+30.65%`** (`[+12.39%, +42.93%]`), `pass=100%`; `gpt-oss`: GPU `-107.70%` / CPU `-48.05%`, `pass=95%`; `Qwen3.8`: GPU `-221.64%` / CPU `-212.84%`, `pass=25%` | Supported（已实测） | `dataset/costs/repair_v2/repair_v2_summary.json` |
| `E-02` | `v1_long_v11` 下 `lyapunov_mckp` 全流表现如何？ | 3 条测试流均值（`v1_test_1..3`），`25×` 压缩，`D_SLO = 0.75 × no_cache_p50` | `Gemma CPU`: `0.3804` vs `lazy` `0.3755` (`+1.32%`, `p_holm=0.0`) vs `token` `0.3776` (`+0.74%`, `p_holm=0.0`); `Gemma GPU`: `0.3671` vs `lazy` `0.3655` (`p_holm=0.0`); `gpt-oss`: `0.4586` vs `lazy` `0.4585` (`p_holm=1.0`); `Qwen`: `0.5047` vs `lazy` `0.5063` (`p_holm=0.616`) vs `token` `0.5055` (`p_holm=0.0` 负) | Mixed / Confounded（受基线 2× 预算差与 `D_SLO` 过松混杂） | `sim/results/v1_long_v11/summary_report.json:1728-1898, 4790-4894` |
| `E-03` | `v1_long_v11` 30 分钟突峰窗表现如何？ | 更新后 30m 窗 SLO%（24 个 block，`312` obs） | `Gemma CPU`: `lyap 55.03%` vs `lazy 51.15%` (`+3.89 pp, p=0.0`) vs `single 53.55%` (`+1.48 pp, p=0.102`) vs `token 53.77%` (`+1.27 pp, p=0.211`) | Partially supported（对 `token` 突峰未达显著） | `sim/results/v1_long_v11/summary_report.json:5050-5100` |
| `E-04` | `v1_long_v11` 预算利用与 `commit` 损耗？ | 4 部署下 `budget_ratio` 与 `commits_ok / scheduled` | `lyap br=0.92–0.97` vs `token br=0.45–0.47` vs `single_round GPU br=0.00`；`Qwen` `lyap` 尝试 `214.3` 次仅成功提交 `116.3` 次（**45.7% 丢弃**），`full_regen_all` 丢弃 **88.4%** | Supported（暴露基线不公平与 `Qwen` 窗口错配） | `sim/results/v1_long_v11/summary_tables.csv:86-157` |
| `E-05` | 为什么 `cold/steady` 消耗了较多预算？ | `Gemma CPU` `c3_by_regime` 分层 | `steady_uniform` 花 `247.1 s`（SLO `71.40%` < `lazy 71.86%`）；`cold_antihot` 花 `54.3 s`（SLO `68.69%` vs `lazy 68.61%`）；两项合计占 `1400.4 s` 的 `21.5%` | Supported | `sim/results/v1_long_v11/summary_report.json:4158-4206` |
| `E-06` | 为什么突峰期缺乏前台并发穿透（惊群）？ | 内存确定性重放 `build_v1_long_v11.py` + 审码 | 突峰小时 exact key 零复用 `90.5%–90.8%`，但 **task 级连续到达 `≤ 6.2 s` 占 `47.1%–49.6%`**；然而 `c4_queue_and_runner.py:1848-1867` 在到达时刻即同步写回缓存，彻底抹平了在途并发击穿 | Supported（重大代码因果漏洞） | 审计员报告 §5 + `sim/c4_queue_and_runner.py:1848-1867` |
| `E-07` | `D_SLO` 在各模型上是否处于同一难度？ | `preregistered_lock.json` vs `c=1` 无排队全 miss | `D_SLO` vs 无排队 `rag+act_p50+resp`: `Gemma CPU` `7.96 s vs 6.21 s`; `Gemma GPU` `6.68 s vs 4.50 s`; `gpt-oss` `22.30 s vs 9.88 s`; **`Qwen3.8` `696.14 s vs 74.11 s`**（`Qwen` 仅 `0.64%` 延迟超限） | Supported（证明当前 `D_SLO` 严重失真） | `preregistered_lock.json:3-9`, 审计员报告 §4 |
| `E-08` | `C3_TIMING_PLACEBO`（时间置换安慰剂） | 将突发更新移至 22:00–04:59（注意 `n_test_seeds=1`） | `lyap 0.3744` vs `lazy 0.3733`、`single 0.3746`、`token 0.3745`，`br=0.69` | Inconclusive / Exploratory（单流样本，且受 `token_bucket` Bug 影响） | `sim/results/v1_long_v11/summary_report.json:2792-2905` |

---

## 5. Alternatives, rejected paths, and superseded decisions

| ID | Option | Status | Reason | Conditions that would justify revisiting |
|---|---|---|---|---|
| `A-01` | 将 RTX 3090 异构专用改写模型直接并入第一章 C3 主方法与主表 | **Rejected** | 同时改变硬件算力、模型能力与调度策略，无法分离归因给 C3 调度算法，易遭硬件不对等攻击 | 仅当配套同等 3090 硬件预算基线、共置 P95 实测并独立预注册新锁时，才可作系统扩展小节 |
| `A-02` | 在第一章 C3 状态机内加入请求合并（`single-flight`） | **Rejected** | 会混淆“缓存准入/主动维护”与“在途请求合并”的贡献归因，且与第二章“路径承诺缓存”核心机制撞车 | 第一章仅允许加不进入主方法的 `singleflight_oracle` 诊断上界 |
| `A-03` | 立即引入双队列 `Option C`（新鲜度债务 `X_g + Z_b`）并把主终点换成 `Time-to-First-Safe-Hit` / 恢复面积 | **Deferred / Rejected for main** | 增加第二个调参维度与双队列稳定性证明负担，且打破全章 C1–C4 统一的 `slo_goodput_rps` 主终点 | 仅当用户主动放弃 `slo_goodput_rps` 统一主终点、明确改以“恢复面积”作为独立主研究目标时 |
| `A-04` | 修改算法或 `D_SLO` 后直接重跑 `v1_test_1..3` 并报告为确认性盲测 | **Rejected** | `v1_test_1..3` 已被多次查看，继续在其上验证属于 HARKing / 选择偏倚 | 无（硬科研伦理红线） |
| `A-05` | 维持 `25×` 压缩与 `0.75 × no_cache_p50` 作为新版本主实验口径 | **Superseded** | `25×` 把 `15–30 min` 提前窗压成 `30–100 s` 令慢模型无法完工，`no_cache_p50` 使 `Qwen` SLA 虚高到 `696 s` | `25×` 仅降为附录压测（且只压缩到达，不可压缩更新提前窗与服务耗时） |
| `A-06` | 沿用 `docs/毕设交接_2026-12-08.md` 第 5 行“双显著击败所有基线”与第三版“双价格 $\lambda_{\mathrm{resp}}\cdot c_{\mathrm{new}}$”写法 | **Superseded** | 与 `summary_report.json` 原始数值及 `sim/maintenance.py` 实际实现矛盾 | 无（必须修订文稿） |

---

## 6. Artifacts and source map

| ID | Artifact or source | Role | Location | Authority | Last verified |
|---|---|---|---|---|---|
| `S-01` | 本会话交接文件 | Authoritative handoff | `SESSION_HANDOFF.md` | Current code + session decisions | 2026-12-09 |
| `S-02` | 3090 异构改写扩展规格（本会话新建） | Supporting / Planned extension | `design/current/第一章_异构专用改写模型_3090解耦修复扩展方案_2026-12-08.md` | User request + Stage 1B numbers | 2026-12-08 |
| `S-03` | 现行设计索引（本会话更新） | Index | `design/current/README.md` | Current | 2026-12-08 |
| `S-04` | 上一版跨机交接指南（注意第 5 行口径已过时） | Historical reference (check O-01) | `docs/毕设交接_2026-12-08.md` | Partially superseded | 2026-12-08 |
| `S-05` | 12-07~08 实验全记录 | Historical reference | `docs/毕设开发与实验全过程记录_2026-12-07_to_2026-12-08.md` | Measured history | 2026-12-08 |
| `S-06` | 第一章现行论文主稿（第三版） | Draft to upgrade | `thesis/ch1/第一章_改后初稿_第三版.md` | Outdated vs code (O-02) | 2026-12-08 |
| `S-07` | 第二章系统实现规格 | Authoritative for Ch2 | `design/ch2/第一章_路径承诺缓存设计规格_2026-12-04.md` | User decision (needs single-flight state sync) | 2026-12-08 |
| `S-08` | C3 李雅普诺夫控制器代码 | Authoritative code | `sim/maintenance.py` | Current code (has known D2 bugs) | 2026-12-08 |
| `S-09` | C4 离散事件仿真主循环 | Authoritative code | `sim/c4_queue_and_runner.py` | Current code (has known D1/D5 bugs) | 2026-12-08 |
| `S-10` | 预注册锁定与盲测脚本 | Authoritative code | `sim/run_v1_long_benchmarks.py` | Current code | 2026-12-08 |
| `S-11` | 成本契约与加载门卫 | Authoritative code | `sim/contracts.py` | Current code | 2026-12-08 |
| `S-12` | `v1_long_v11` 生成脚本与清单 | Authoritative spec (streams missing locally) | `dataset/v1_long_v11/build_v1_long_v11.py`, `MANIFEST.json` | Spec present; `streams/` & `snapshots/` missing locally | 2026-12-09 |
| `S-13` | `v1_long` 扩展集（含完整流与快照） | Present locally | `dataset/v1_long/` | Local asset for `build_v1_long_v11.py` | 2026-12-09 |
| `S-14` | `v1_long_v11` 盲测落盘结果 | Exploratory / Baseline history | `sim/results/v1_long_v11/summary_report.json`, `summary_tables.csv`, `preregistered_lock.json` | Measured v1.1 outputs | 2026-12-08 |
| `S-15` | Stage 1B 三模型 SQL 注入实测 | Authoritative cost data | `dataset/costs/repair_v2/repair_v2_summary.json`, `dataset/costs/measure_repair_v2_sql_injected.py` | Measured Stage 1B | 2026-12-08 |
| `S-16` | 60 条人工复核待办表 | User-only pending data | `dataset/labels/to_review.csv` | Unfilled; strictly user-owned | 2026-12-08 |
| `S-17` | 本会话 Codex 辩论与审计原始记录 | Machine-specific scratch logs | `C:\Users\48520\.gemini\antigravity\brain\b3cab882-3395-4641-88a5-f18d18b2304b\scratch\codex-cowork\20261208-1803_lyapunov-opt\`（含 `r1_track_{a,b,c}_out.md`, `r2_{chair,theory}_out.md`） | Machine-specific scratch (note: `research` Auditor output exists in conversation history / transcript) | 2026-12-09 |

---

## 7. Environment and reproduction

| Item | Value |
|---|---|
| Operating system | Windows（10/11），PowerShell 5.1（语句拼接用 `;`，禁用 `&&` / `||`） |
| Runtime / CLI versions | `Python 3.14.10`；`codex-cli 0.173.0`（模型 `deepseek-v4.1-flash`，`model_reasoning_effort = "max"`） |
| Package / dependency state | 核心依赖：`numpy`、`scipy`、`jsonschema`、`matplotlib`（重编码句向量需 `onnxruntime`、`tokenizers`） |
| Required services / credentials | 当前无需线上服务；`gpu02` 已停服清卡。后续若跑远程模型或 3090 消融，仅通过环境变量或本地未入库 `.env` 传递 `VLLM_API_KEY`、`GPU02_API_KEY`、`REPAIR_API_KEY`（严禁打印或写入代码） |
| Setup / health-check commands | `python dataset/verify/verify.py --all`; `python dataset/v1_long_v11/verify_v1_long_v11.py`; `python -m unittest discover -s dataset/costs/tests -v`; `python -m unittest discover -s sim/tests -v`; `python -m sim.c4_queue_and_runner --validate-queue` |
| Rebuild missing `v1_long_v11` streams | 若需在本机重跑 `v1_long_v11` 仿真或参考其真实流文件，先运行：`python dataset/v1_long_v11/build_v1_long_v11.py`（依赖 `dataset/v1_long/` 已存在）并运行 `verify_v1_long_v11.py` |
| Codex invocation rule | 严禁直接裸跑 `codex exec`，必须调用：`.agents/skills/local-codex/scripts/invoke-codex.ps1 -Mode exec -Sandbox read-only -Ephemeral -Model "deepseek-v4.1-flash"` |
| Machine-specific caveats | ① Git 仓库根目录在上一级目录，只可针对 `MasterGraduationProject/` 内显式路径执行 `git` 操作；② 若 `verify_v1_long_v11.py` 报告缺 `streams/`，先运行 `build_v1_long_v11.py` 重建再验证 |

---

## 8. Open issues, conflicts, and evidence gaps

| ID | Type | Issue | Evidence | Blocking? | Resolution needed |
|---|---|---|---|---|---|
| `O-01` | **Conflict** | `docs/毕设交接_2026-12-08.md:5` 宣称“双显著击败所有在线基线”，与 `summary_report.json` 实际数值冲突 | `Gemma CPU` 突峰对 `token_bucket` `p=0.2106`；`gpt-oss` 对 `lazy` `p=0.745`；`Qwen` 对 `token_bucket` 负显著 | Yes（防论文虚假主张） | 修正口径并禁止在任何正文引用该过度总结 |
| `O-02` | **Conflict** | `thesis/ch1/第一章_改后初稿_第三版.md` 与 `sim/maintenance.py` 方法不一致 | 正文写了 `λ_resp·c_new` 双价格与降序截断（`:262-279`），代码实为算力预算 + 精确 MCKP + 非代表不释放（`maintenance.py:212-276, 507-558`） | Yes（盲审必查方法一致性） | 升级第四版时与最终选定的代码完全对齐 |
| `O-03` | **Unknown / Risk** | D2：修复基线公平 Bug 后，`Lyapunov v2` 能否稳定战胜 `token_bucket_fair_mckp / reserve` 尚未实证 | v1.1 中 Lyap 花了 2× 预算但增益有限；公平基线尚未编码与跑测 | Yes（决定路线 A 下主方法定位） | 若选路线 A，在 `v1_val_2` 锁参后于 `v1_test_4..6` 一次性盲测裁决 |
| `O-04` | **Verification gap** | 本地工作区缺 `dataset/v1_long_v11/streams/` 等文件，且 `DatasetBundle` 存在缺文件回退基础流风险 | 本会话 `Test-Path dataset\v1_long_v11\streams => False`；Track B/C 审计指出 `DatasetBundle` 回退风险 | Yes（防跑错数据源） | 给 `DatasetBundle` 加 `fail-closed` 校验，并按需重建 `v1_long_v11`（或新建 `v1_long_v12`） |
| `O-05` | **User action** | `dataset/labels/to_review.csv`（60 条）尚未人工复核 | 文件为原始 61 行待复核状态 | No（不阻塞技术研发，但影响正文最终一审数据完整度） | 由作者本人亲自完成标注与 $\kappa$ 计算 |
| `O-06` | **Unverified extension** | RTX 3090 异构专用改写方案尚未运行真机消融 | 方案文档明确标明净省时表格均为理论测算，且未运行 `measure_repair_v2_hetero_3090.py` | No（独立可选扩展） | 若后续决定实施，须先跑 `changed_all_30 + doc_only_unchanged` 40 条实测与假阳性核查 |
| `O-07` | **Workspace hygiene** | 工作区根目录存在未跟踪 `$null` 文件（疑为命令重定向误生成） | `git status --short -- .` 显示 `?? $null` | No | 向用户确认后删除 |

---

## 9. Next actions

| Order | Action | Expected output | Acceptance test | Dependencies | Suggested owner | Status |
|---:|---|---|---|---|---|---|
| 1 | 请用户就 **Priority 1–3** 作出最终路线拍板（路线 A：`v1_long_v12` 升级 vs. 路线 B：保持 `v1_long_v11` 只修口径） | 明确选型指令 | 用户显式确认选 A 或选 B（若选 A 附流型与 D2 降级底线确认） | 无 | User | **Ready** |
| 2 | **[仅路线 A]** 将本轮 6 路 Codex 辩论正式归档至 `docs/cowork/2026-12-08_lyapunov-optimization_codex-cowork.md`，并重构 `DatasetBundle` 为 **fail-closed** 加载（绝不静默回退） | Cowork 正式记录 + `sim/contracts.py` fail-closed 补丁 | 缺少任一 stream/update/snapshot 时抛显式异常；单测通过 | Action 1 = A | Agent | Blocked on 1 |
| 3 | **[仅路线 A]** 实施 D1 + D5 + D2 基线修复：迁 `admit_resp` 至 `REQ_FINISH` 统一版本 CAS；实现 `fg+bg ≤ K` 可抢占状态机、三账本、5 类 `discard`、非代表显式释放；修齐 `token_bucket_fair_mckp / reserve` 与 `single_round_fair` | `sim/c4_queue_and_runner.py` & `sim/maintenance.py` 更新 + 单测 | `sim/tests/` 全绿（含 `fg+bg ≤ K`、三账本守恒、`commits_ok+discarded==events`、惊群测试、零泄漏不变性） | Action 2 | Agent | Blocked on 2 |
| 4 | **[仅路线 A]** 实施 `Lyapunov-MCKP v2`（墙钟有符号队列 $S_k$ + 动作完工/存活效用 $U_i(a)$ + `slack` 密度排序）并构建 `dataset/v1_long_v12/`（`1×` 真实时间轴、`v1_val_2` + 全新未见 `v1_test_4..6`） | `v1_long_v12` 数据集、`preregistered_lock_v12.json`、新盲测结果 | 4 模型全部参与 `v1_val_2` 锁参（`D_SLO=1.5×T0_p50`），`v1_test_4..6` 一次性盲测跑通并按 D2 门定主方法/消融 | Action 3 | Agent | Blocked on 3 |
| 5 | **[路线 B 起点 / 路线 A 收尾]** 修正交接口径冲突，生成第一章 C1–C4 出版级实验图（并按选定数据源绘制），升级正文至 `thesis/ch1/第一章_改后初稿_第四版.md` | 图 1-3..1-6 + 第一章第四版 Markdown | 全部数值、基线与负边界与 JSON 落盘字节级一致，符合 `AGENTS.md` | Action 1（B）或 Action 4（A） | Agent | Blocked on 1 / 4 |
| 6 | **[独立进行]** 完成 60 条安全复用人工复核并补充一致率统计 | 填妥 `dataset/labels/to_review.csv` | 作者本人完成并算出一致率 / $\kappa$ | 无 | **User** | **Ready (User)** |
| 7 | **[可选扩展]** 如需实测 3090 异构改写，按 `design/current/第一章_异构专用改写模型_3090解耦修复扩展方案_2026-12-08.md` 实施 Phase 1 补充消融 | `dataset/costs/repair_v2_hetero_3090/hetero_summary.json` | 不修改 `repair_v2/` 与 `path_costs.csv`；汇报净省时 CI 与假阳性放行率 | `10.0.0.9` 3090 可用 | User + Agent | Optional |

---

## 10. Continuation prompt

```text
接续前请先完整阅读根目录下的 SESSION_HANDOFF.md。

请严守以下已确认的决策与红线（除非出现直接反驳的新证据，否则不得推翻）：
1. 绝不修改 6 个 v0.3.0 冻结核心文件，不改名 dataset/ 或 exp_motivation/；sim/ 在线路径零 eval_only 泄漏；dataset/labels/to_review.csv 留给作者本人复核。
2. 绝不在修改算法或阈值后重新用已打开的 v1_test_1..3 汇报确认性盲测（若实施优化，必须新建 v1_long_v12 与 v1_val_2 -> v1_test_4..6）。
3. RTX 3090 异构专用改写模型仅作为独立 Stage 1B 机制消融，不混入 C3 主表；第一章不加 single-flight（留给第二章路径承诺缓存）。
4. 禁止再使用 docs/毕设交接_2026-12-08.md 中“所有基线双显著”的过度口径。

请先核查以下权威入口并运行本机环境核验（若缺 v1_long_v11/streams 可说明情况）：
- SESSION_HANDOFF.md
- sim/maintenance.py
- sim/c4_queue_and_runner.py
- design/current/第一章_异构专用改写模型_3090解耦修复扩展方案_2026-12-08.md

启动第一项动作（Section 9 Order 1）：直接向我确认 Section 11 中的最高优先级待决问题（路线 A 执行 v1_long_v12 全面纠偏与 Lyapunov v2 盲测 vs. 路线 B 维持 v1_long_v11 仅修口径并进入第四版定稿；若选 A，同步确认流型与 D2 胜负底线）。在获得我的明确批准前，不要改动 sim/、dataset/ 或 thesis/ 文件。
```

---

## 11. Priority confirmations

| Priority | Question or missing fact | Why it blocks or changes work | Safe default until confirmed |
|---:|---|---|---|
| 1 | **总体路线抉择（路线 A vs 路线 B）**：是否投入 1–2 天纯本地工程执行 `v1_long_v12` 升级（修因果写回、公平基线、`1×` 时间轴、真实抢占队列与 `Lyapunov v2` 并在全新 `v1_test_4..6` 盲测），还是保留 `v1_long_v11` 只做口径纠偏后直接画图写第四版并转战第二章？ | 直接决定接下来是改写仿真框架还是进入论文绘图写作 | 在用户未确认前只读不改代码（维持计划阶段等待批准） |
| 2 | **若选路线 A，D3 真实 `1×` 时间轴采用哪种流型**：`流型 1` 单一 `48h / 15k 请求 / 200 更新 / 1×` 主流（跑得快，约 1 分钟/轮），还是 `流型 2` `168h` 长期预算流 + `6h` 高并发突峰流双套并测？ | 决定 `build_v1_long_v12.py` 数据生成格式与实验矩阵规模 | 推荐 **流型 1**（`48h / 15k / 200 / 1×`） |
| 3 | **若选路线 A，D2 公平决胜底线确认**：是否同意在 `v1_test_4..6` 公平对决中严守“赢 `token_bucket_fair_mckp / reserve` 才留为主方法，打平或落败则诚实将跨期影子定价降为消融，绝不事后强行补 `X_g`”？ | 决定统计裁决规则与反 HARKing 预注册锁 | 严格遵守（赢留、平/输降消融） |
| 4 | **工作区杂项清理与人工复核**：根目录未跟踪的 `$null` 文件可否直接删除？`dataset/v1_long_v11/streams/` 缺失是否需要立即在本机重跑 `build_v1_long_v11.py` 补齐？ | 保持工作区干净并决定是否能立即重跑 v1.1 相关脚本 | 暂不删除 `$null`，暂不自动跑耗时生成脚本 |

---

## 12. Session topic coverage

| Topic discussed | Outcome | Handoff location |
|---|---|---|
| 理解毕设第一部分整体设计、交接文档与第三版现状 | 已盘点并核对代码、数据、论文差距与 6 条红线 | Sections 1, 3 (`K-01, K-06`), 6, 8 (`O-01, O-02`) |
| 核查当前李雅普诺夫算法在 `v1_long_v11` 上的实际效果 | 已提取 4 档全流/突峰/预算/Bootstrap 精确指标与分层数据 | Section 4 (`E-02..E-05, E-08`), Section 3 (`K-05`) |
| 剖析 Stage 1B 负收益机理与账本 | 已精确拆解 $T_{\text{RAG+ACT}}$ 与 `rewrite+verify+回退` 拉锯原因 | Section 3 (`K-02`), Section 4 (`E-01`) |
| 解释 `lazy_ondemand` 基线策略语义与优缺点 | 已定位源码 `maintenance.py:420-421` 并梳理其适用边界 | Section 3 (`K-03`) |
| RTX 3090 异构专用轻量非思考模型改写与核验扩展方案 | 已写成完整独立设计规格并更新 `design/current/README.md` | Section 3 (`K-04`), Section 5 (`A-01`), Section 6 (`S-02, S-03`), Section 9 (Order 7) |
| 多轮 Codex（6 路并行 + 事实验证）深度辩论与 `Lyapunov v2` 优化方案 | 已定位 3 层硬伤，收敛出 `D1/D3/D4/D5` 共识与 `D2` 公平决胜门及 `v1_long_v12` 计划 | Sections 1, 3 (`K-07..K-14`), 4 (`E-06, E-07`), 5, 9, 11 |
| 生成本会话完整自包含交接文档（`/session-handoff`） | 已生成 `SESSION_HANDOFF.md` | 本文件全文 |
