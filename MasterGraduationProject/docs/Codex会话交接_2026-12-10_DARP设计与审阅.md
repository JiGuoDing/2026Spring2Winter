# Codex Session Handoff: MasterGraduationProject C3 DARP 设计与审阅

> 本文件完整记录 Codex 于 2026-12-10 当前会话中关于第一章 C3、DARP 设计、DSH 审阅意见、独立核验和后续决策的内容。它是 Codex 会话交接文档，不覆盖根目录下由 Antigravity 生成的旧 `SESSION_HANDOFF.md`。

| Field | Value |
|---|---|
| Generated | 2026-12-10, Asia/Shanghai |
| Source agent / session | **Codex**，当前 Codex desktop task |
| Handoff scope | Session plus project state，重点覆盖 C3 DARP 的设计与审阅 |
| Project root | `C:\workspace\2026Spring2Winter\MasterGraduationProject`（machine-specific） |
| Git repository root | `C:\workspace\2026Spring2Winter`（machine-specific） |
| Repository state | 分支 `main`，HEAD `0bb6f68`，已跟踪文件无本地修改；新增的设计/审阅文档和本地技能目录尚未提交 |
| Target environment | 同机新会话、新的 Codex 线程或其他 Agent |
| Document completeness | Complete with listed gaps（缺少 v1.2 原始流、部分历史结果和部分实现指标） |

---

## 1. 60-second continuation brief

- **Objective:** 判断 C3 是否应从当前的独立条目 `single_round_fair` 升级为依赖感知修复组合模型；如果继续 DARP，必须先修正响应语义、预算制度、目标函数、价值模型和成本代数，再决定是否实现。
- **Definition of done:**
  1. DARP 设计稿完成 P0 级修订，所有已知语义和数学问题关闭；
  2. 完成基于实际驻留集的只读 go/no-go 诊断；
  3. 明确选择 B̄、B_max 或跨轮预算制度；
  4. 只有在结构、机制和安全护栏均通过后，才进入最小实现与公平实验。
- **Current state:** DARP 设计稿和 DSH 深度审阅报告均已存在；两路独立核验确认，当前 DARP 草稿不能按原样实现，也不能替换 `single_round_fair`。`single_round_fair` 仍是当前 `v1_long_v12_clean` 的已落盘 C3 主策略。
- **Next move:** 先按 B̄ 约束修订 DARP 文档的 P0 问题；不要先写代码。随后做运行期共享覆盖和 `k≥2` 计划可行性诊断。
- **Main uncertainty:** 保持 B̄ 时，多响应完整计划几乎不可行；改用 B_max/跨轮预算又会使执行时机和预算状态成为核心变量。这个范围选择决定 DARP 是否值得继续。
- **Must preserve:** 不把静态 plan/act 共享误写成运行期可恢复覆盖；不把 `refresh_bundle`、`recompute_act` 或 `rebind_plan` 单独计为响应恢复；不修改现行 `v1_long_v12_clean`、第三版论文和冻结数据路径。

---

## 2. User intent and boundaries

### 2.1 Goal

用户希望在第一章 C3 中形成一个**有设计逻辑、有研究深度、不是朴素机械 MCKP**的算法模型，同时明确：

- “什么时候修复”不是本部分研究的重点；
- 算法模型可以适度复杂，但必须能看出设计取舍和问题结构；
- 需要调研和证据支撑，不接受只靠概念包装的复杂度；
- 允许使用多智能体做并行审阅，但要求逻辑正确、严谨、整体效率高；
- 最终要沉淀为完整、详细、可供后续会话接续的文档。

### 2.2 Deliverables

| ID | Deliverable | Required form | Acceptance criteria | Status |
|---|---|---|---|---|
| D-01 | DARP 设计稿 | Markdown 设计规格 | 包含问题、形式化模型、算法、实验、风险与实现映射 | Done |
| D-02 | DSH 深度审阅报告 | 外部审阅报告 | 对 DARP 的语义、预算、数学、数据和实验提出可追溯意见 | Done，received |
| D-03 | Codex 对 DSH 报告的判断 | 分析结论 | 区分可采纳、部分采纳和过度结论，并给出下一步路线 | Done |
| D-04 | DARP v2 修订稿 | 修订后的设计文档 | 关闭 P0 问题，明确预算制度和恢复语义 | Pending |
| D-05 | 运行期 go/no-go 诊断 | 只读诊断/最小实验 | 测量 `k≥2` 完整计划可行性、共享覆盖和机制端点 | Pending，依赖 D-04 与数据 |
| D-06 | Codex 会话交接 | 自包含 Markdown | 新 Agent 可据此继续工作，不依赖原对话 | This document |

### 2.3 Scope

**Included:**

- DARP 的问题定义、依赖图、修复计划、目标函数、求解器和执行语义；
- `single_round_fair` 与 DARP 的对比关系；
- DSH 报告中 F/I/D 编号意见的核验和采纳判断；
- 对当前代码、预算、数据和工作区状态的只读审计；
- DARP 的下一阶段设计修订与可行性诊断规划。

**Excluded:**

- 本会话不实现 DARP 代码；
- 本会话不运行仿真、测试、实验或 Git 写操作；
- 不修改 `sim/`、`dataset/`、`thesis/`、`sim/results/`；
- 不覆盖 `thesis/ch1/第一章_改后初稿_第三版.md`；
- 不把 DARP 结果混入 `v1_long_v12_clean`；
- 不在未确认前把 B_max 或跨轮预算写进正式协议。

### 2.4 Success priorities

1. 响应语义和实验口径正确；
2. 目标函数、价值量纲和成本代数自洽；
3. 共享覆盖假设经过实际驻留集验证；
4. 保持 `single_round_fair` 的可比性和安全护栏；
5. 只有在证据支持时才增加模型复杂度。

### 2.5 User preferences and decision-critical wording

| ID | Preference or quotation | Why it matters | Source |
|---|---|---|---|
| U-01 | “这个算法模型太肤浅太简单了，我需要更有深度一点的算法模型……一定要能看得出来有设计、是经过思考斟酌出来的算法模型，不要是像现在这种非常朴素机械的算法模型。” | 要求 DARP 的研究价值来自问题结构和设计，而不是增加无关参数 | User |
| U-02 | “对于什么时候修复这个问题也不需要过多关注，这并不是我这部分研究的重点，不要搞得本末倒置。” | 执行时机交给现有 `preemptible_idle`，C3 重点放在修复对象、层级和组合 | User |
| U-03 | “你可以去做一些调研，以便有理有据。” | DARP 需要文献定位，但不能用未验证文献替代本机证据 | User |
| U-04 | “可以用多智能体来拆解一下这个任务，但是要确保逻辑正确性和严谨性以及整体的效率。” | 允许多路审阅，但最终裁决必须统一、可追溯 | User |
| U-05 | “先对这个报告中的内容进行分析和反思，给出你的结论和下一步规划。” | 本轮先做判断和路线，不直接进入实现 | User |
| U-06 | “完整而详细地记录当前会话的内容，并且注明会话来自 Codex。” | 本文必须自包含，来源标注为 Codex | User |
| U-07 | 默认纯 Markdown；只有明确要求 HTML 时才生成 HTML。 | 本交接文档遵循项目 `AGENTS.md` | `AGENTS.md` |

---

## 3. Decision record

| ID | Status | Decision or fact | Rationale and evidence | Consequence | Source |
|---|---|---|---|---|---|
| K-01 | **Confirmed** | 当前 C3 主策略仍为 `single_round_fair`，`v1_long_v12_clean` 的已落盘结果不由本会话改变 | `sim/results/v1_long_v12_clean/preregistered_lock.json`；当前结果 213 组 | DARP 只能作为候选，不能直接替换主方法 | Results + current session |
| K-02 | **Confirmed** | DARP 是候选算法模型，尚未实现、尚未实验验证 | `design/research/20261209_第一章_C3_DARP依赖感知修复组合模型设计.md` 顶部状态 | 不得把 DARP 写成已成立贡献 | Design doc |
| K-03 | **Confirmed** | 当前模拟器中，上游刷新不能单独恢复响应；响应级终态动作和 COMMIT 才是恢复判据 | `sim/online_cluster.py:284-300`；`sim/c4_queue_and_runner.py:2150-2161,2315-2369` | DARP 原 §7 示例必须重写 | DSH F-01 + independent audit |
| K-04 | **Confirmed** | 当前 DARP 草稿不能按原样进入实现 | DSH F-01–F-05；两路独立审阅；代码审计 | 先修订设计，再实现 | DSH + audit |
| K-05 | **Proposed** | DARP 主目标应改为净收益，并复用当前 `estimate_action_utility_ms`，保留快照、积压、生存和负载项 | 当前 `single_round_fair` 使用 `U-c`；DARP 原 `w=b·q·s` 缺量纲和成本项 | 修订 §5.5–§5.6；增加负净收益弃修测试 | DSH F-03/F-04 + audit |
| K-06 | **Proposed** | 计划成本必须做 composite/atom 分解：`full_regen` 是否含共享前缀、局部修复回退是否含全量成本都要写清 | `maintenance.py:417-440`；`c4_queue_and_runner.py:1519-1522` | 避免共享前缀、RAG/ACT 和 fallback 重复计费 | DSH I-11 + audit |
| K-07 | **Needs decision** | 预算制度尚未确定：B̄、B_max 或跨轮令牌桶没有在 DARP 中写死 | 当前 `single_round_fair` 使用 B̄；B_max 属于不同公平口径 | 决定多响应计划是否可行；不得才开始实验后再临时改口径 | DSH F-02 |
| K-08 | **Confirmed** | 静态 plan/act 共享不能证明运行期共享覆盖；301 不是 bundle 数，40 不是在线簇数 | `v1_long/shared_rag_bundles.json` 为 18 个 bundle；MANIFEST `rows:301` 是文件行数；`cluster_id` 是 eval-only | 修订 §2.2、§9、§11 的数据口径 | DSH D-01–D-10 + audit |
| K-09 | **Confirmed** | 当前 H1（共享覆盖带来 goodput 提升）没有充分实证支持；更合适的第一阶段端点是同花费下的真实恢复/命中机制指标 | 现有 `full_regen_all` 和 `token_bucket_fair` 的 goodput 结果；当前只有 3 条测试流、单 seed | 用机制端点、matched-spend 和 goodput 非劣护栏替代“必然提升”叙事 | DSH §7/§9 + audit |
| K-10 | **Confirmed (prior state)** | 李雅普诺夫动态定价已归档并从当前第一章主线移除；本会话不再重新引入 | 旧 `SESSION_HANDOFF.md`、归档 README、当前设计定稿 | 不把虚拟队列/影子价格作为 DARP 的替代复杂度 | Prior handoff + current design |
| K-11 | **Confirmed** | 本会话没有修改 `sim/`、`dataset/`、`thesis/` 或 `sim/results/`，没有运行测试或实验 | 本会话命令记录 | 当前代码状态仍以 HEAD 为准 | Current session |

### 3.1 Decision detail: DARP must be revisited under a fixed budget regime

- **Status:** Proposed / needs decision.
- **Decision:** 在任何 DARP 实验之前，必须在设计稿和锁文件中写死预算制度。
- **Evidence:** 当前 `single_round_fair` 的每轮预算为 `min(round_budget_ms, avg_budget_ms) - pending_reserved_ms`；两条响应的完整计划成本为当前 B̄ 的 1.38–1.78 倍；B_max 是另一个预算口径。
- **Alternatives considered:**
  - B̄：与当前公平基线最一致，但多响应完整计划不可行；
  - B_max：允许更大计划，但改变公平性和长期预算控制；
  - 跨轮批次：需要计划状态和执行时机进入模型。
- **Consequences:** 如果坚持 B̄，DARP 不能以“多响应即时恢复”为主贡献；如果允许 B_max/跨轮，必须重写章节边界并与 `token_bucket_fair` 重新对照。
- **Revisit condition:** 实际运行期诊断显示 `k≥2` 完整计划在 B̄ 下确有足够比例可行，或用户明确把 C3 改成跨轮修复计划研究。

---

## 4. Current state

### 4.1 Completed work

| ID | Work | Output | Verification | Status |
|---|---|---|---|---|
| W-01 | 对既有 Antigravity `SESSION_HANDOFF.md` 做接手核验 | 当前 HEAD、脏状态、关键路径和旧交接差异 | `git` 只读命令；文件存在性检查 | Verified |
| W-02 | 解释并讨论李雅普诺夫删除后的替代模型 | `single_round_fair` 的效用、预算、MCKP 和执行语义 | `sim/maintenance.py` 代码阅读 | Verified for current code |
| W-03 | 形成 DARP 依赖感知修复组合模型 | `design/research/20261209_第一章_C3_DARP依赖感知修复组合模型设计.md`，952 行 | 文件写入与章节自检；未跑实验 | Done as candidate |
| W-04 | 分析 DSH 深度审阅报告 | 采纳/部分采纳/过度结论清单；P0 修订与 go/no-go 路线 | 完整读取报告；两路独立审阅；本机代码/数据核对 | Done |
| W-05 | 明确当前工作区状态 | HEAD `0bb6f68`；DARP 设计稿和审阅报告未提交；`$null`/技能目录为无关未跟踪项 | `git status` | Verified |

### 4.2 Current implementation and workspace state

- **Verified at:** 2026-12-10, Asia/Shanghai
- **Repository:** `main` at `0bb6f68`; tracked files clean; untracked project files include:
  - `design/research/20261209_第一章_C3_DARP依赖感知修复组合模型设计.md`
  - `design/research/20261209_第一章_C3_DARP设计深度审阅与验证报告.md`
  - this handoff file (after creation)
- **Other untracked items:** parent `.agents/` skill files and two `$null` files; these are not part of the C3 implementation. Do not stage with `git add -A`.
- **Running services or jobs:** none observed in this session.
- **Build / test status:** not run. This is intentional: the session was a design and document audit.
- **Known incomplete areas:**
  - `dataset/v1_long_v12/` lacks streams, updates, snapshots, docs and shared bundle files;
  - `sim/results/v1_long_v12_clean/all_metrics_raw.jsonl` missing;
  - `sim/results/v1_long_v12/summary_report.json` and historical 232-run result missing;
  - DARP has no implementation, no new lock, no new result directory;
  - plan-level atomic execution does not exist in current simulator.

### 4.3 Repository state discrepancy with old handoff

Old `SESSION_HANDOFF.md` was generated by **Antigravity**, not Codex. It records a historical state around `eb485ef` with many uncommitted changes. Current verified state is:

- branch: `main`
- HEAD: `0bb6f68`
- subject: `更新 v1_long_v12 实验、3090 扩展与方案定稿`
- tracked changes: clean
- new Codex DARP design/review documents: untracked

Do not silently treat the old handoff's dirty-state list as current. Use this document plus current `git status` for continuation.

---

## 5. Evidence and experiment results

### 5.1 Current C3 results already on disk

| ID | Question | Setup / comparison | Result | Interpretation status | Evidence |
|---|---|---|---|---|---|
| E-01 | 当前 C3 主策略和主结果是什么？ | v12 clean，3 条未见测试流，213 组 | `single_round_fair` 仍是主策略；`total_runs=213` | Verified metadata | `sim/results/v1_long_v12_clean/summary_report.json` |
| E-02 | 当前 C3 是否能容纳多响应计划？ | B̄ 与成本剖面 | 两条完整计划约为 B̄ 的 1.38–1.78 倍；即使共享前缀免费，两次 LLM 后缀仍超过 B̄ | Supported for stated B̄ | DSH Appendix A + independent audit |
| E-03 | 修复量增加是否持续提升 goodput？ | `single_round_fair` vs `full_regen_all` / `token_bucket_fair` | 现有结果不支持“修得越多越好”；3/4 配置 `full_regen_all` 的 goodput 不高于单轮基线，部分配置持平或下降 | Supported as a caution, not universal impossibility | `summary_tables.csv`, `summary_report.json`; DSH §7 |
| E-04 | H1 是否有足够支持？ | 共享覆盖代理诊断 | 静态 plan/act 共享不等于运行期恢复覆盖；bundle chunk 被更新约 12/800（v1_long 代理，等级 C） | Inconclusive / weak | DSH §7.2 + data audit |
| E-05 | DARP 价值模型是否完整？ | 设计稿 `w=b·q·s` vs 当前 `estimate_action_utility_ms` | 原公式缺期望命中量纲、完工时间、快照、积压、生存和 SLO 权重 | Supported | Code + DSH F-04 |
| E-06 | DARP 的目标函数是否是 MCKP 的推广？ | 当前 MCKP 净收益 vs DARP 毛覆盖 | 不成立；当前 MCKP 会弃修负净收益动作，毛目标可能选择它 | Supported | Code + DSH F-03 |

### 5.2 Data facts that must be corrected in the design document

| Fact | Corrected value / interpretation |
|---|---|
| shared RAG bundles | `v1_long/shared_rag_bundles.json` 中 `bundle_count=18`；不能写成 301；旧稿中的 301 是 MANIFEST 文件行数 |
| online clusters | `request_stream.jsonl` 的 40 是 eval-only `cluster_id` 去重；只读复算的在线簇约 181 |
| static statistics | 3000 请求、40 更新、56 plan、77 act、180 plan-act 组合来自 v0.9.0 冻结集，不是 v1.2 |
| 0.2589 | 构造期同域 observed top-k chunk Jaccard 均值，不是请求级共享率或 bundle 重叠率 |
| plan_id | 静态计划 ID；缓存 `plan_pool` 键是 `(domain, query_pattern)`，不能直接 join |
| `rag_bundle_key` | `RespCacheEntry` 没有显式字段；需新增或从 bundle/chunk 结构反查 |
| `v1_long_v12` | 当前只有元文件和源码；streams/updates/snapshots/docs/shared bundles 缺失 |
| `all_metrics_raw.jsonl` | 当前不存在；不能从旧交接推断原始逐运行指标可复现 |

### 5.3 Review conclusions accepted by Codex

- **F-01 ACCEPT:** shared upstream refresh cannot alone restore a response under current semantics.
- **F-02 ACCEPT with scope:** under B̄, multi-response complete plans are infeasible; B_max/跨轮 changes the scope.
- **F-03 ACCEPT:** gross DARP objective is not a strict generalization of current net MCKP.
- **F-04 ACCEPT for core gap:** value model must reuse existing time/backlog/snapshot/survival/SLO terms; the “systematic overestimate” claim is a risk, not a verified fact.
- **F-05 PARTIAL:** executor lacks plan-level atomicity; action-level modeling remains a valid alternative.
- **I-08 ACCEPT:** action-level greedy cannot start AND plans; use plan-greedy or exact solver.
- **I-10 ACCEPT:** per-response top-K can lose shared cooperative plans; use response × action aggregation/Pareto candidates.
- **I-11 ACCEPT:** full regen, local fallback and shared prefix create double-counting risk; define cost algebra.
- **I-12 ACCEPT:** clarify C2 vs C3 value ownership; do not count shared prefix value twice.
- **D-01–D-10:** factual corrections accepted, with D-06 and parts of statistical/MDE claims marked partial/proxy.

### 5.4 Report points that should be narrowed

- “DARP 方向已经不可做” → **当前 DARP 草稿不能原样实现；研究方向仍需诊断**。
- “必须实现计划级原子语义” → **保留计划级覆盖承诺时需要；也可以退回动作级模型**。
- “H2 当前完全不可证伪” → **计划级假恢复不可观测；结果级 stale/unsafe 指标仍存在**。
- “覆盖→goodput 已完全堵死” → **边际收益很小且跨配置不一致，尤其在更多修复/更宽预算下**。
- “恰好一个响应级 LLM 动作” → **每个恢复响应需要一个响应级终态动作和 COMMIT；执行路径可以保留分支**。
- `O(m²nK)` → **朴素实现的复杂度，具体实现可优化，但原始子集枚举仍不可接受**。

---

## 6. Alternatives, rejected paths, and superseded decisions

| ID | Option | Status | Reason | Conditions that would justify revisiting |
|---|---|---|---|---|
| A-01 | 按原 DARP 设计直接实现并作为 C3 主方法 | **Rejected** | 响应语义、预算、目标函数、价值模型和执行层均未闭环 | 完成 P0 修订并通过运行期诊断 |
| A-02 | 保持 B̄，但声称一个共享动作恢复多条响应 | **Rejected** | 当前 `known_stale` 只由响应级 COMMIT 清除；refresh 不恢复 response | 新实现引入明确的响应级验证/恢复语义 |
| A-03 | 改用 B_max 或跨轮预算以容纳多响应计划 | **Deferred** | 会改变公平预算和章节边界，使执行时机成为核心变量 | 用户明确把 C3 重定义为跨轮/批次修复规划 |
| A-04 | 把 `single_round_gross` 当成 `single_round_fair` 的严格推广 | **Rejected** | 毛覆盖目标和净收益目标不等价 | 目标对齐、无共享、K=1、同预算公式和同离散化 |
| A-05 | 重新引入李雅普诺夫虚拟队列以增加深度 | **Rejected / archived** | 当前主线已归档；此前的公平对比没有显示稳定增益 | 用户主动改变研究问题并要求重新做理论控制 |
| A-06 | 只看静态 plan/act 共享就断言运行期收益 | **Rejected** | 静态复用不等于更新后可恢复覆盖 | 实际驻留集诊断显示 `k≥2` 可行且额外真实命中为正 |

---

## 7. Artifacts and source map

| ID | Artifact or source | Role | Location | Authority | Last verified |
|---|---|---|---|---|---|
| S-01 | Antigravity 旧会话交接 | Historical project handoff | `SESSION_HANDOFF.md` | Antigravity; not current Codex handoff | 2026-12-09 |
| S-02 | DARP 设计稿 | Candidate algorithm design | `design/research/20261209_第一章_C3_DARP依赖感知修复组合模型设计.md` | Candidate / not current authority | 2026-12-09 |
| S-03 | DSH 审阅报告 | External review and validation | `design/research/20261209_第一章_C3_DARP设计深度审阅与验证报告.md` | Supporting review | 2026-12-09 |
| S-04 | 第一章现行设计定稿 | Current Ch1 authority | `design/current/第一章_最新方案设计定稿_2026-12-09.md` | Current design authority | 2026-12-09 |
| S-05 | C3 当前主结果 | Current measured baseline | `sim/results/v1_long_v12_clean/summary_report.json` and `summary_tables.csv` | Current measured results | 2026-12-09 |
| S-06 | C3 当前预算/策略锁 | Current protocol | `sim/results/v1_long_v12_clean/preregistered_lock.json` | Current protocol | 2026-12-09 |
| S-07 | C3 maintenance implementation | Current code | `sim/maintenance.py` | Current code | 2026-12-10 read |
| S-08 | Cache object structures | Current cache semantics | `sim/set_scheduler.py` | Current code | 2026-12-10 read |
| S-09 | Queue and COMMIT implementation | Current executor semantics | `sim/c4_queue_and_runner.py` | Current code | 2026-12-10 read |
| S-10 | Benchmark runner | Current suite / policy wiring | `sim/run_v1_long_benchmarks.py` | Current code | 2026-12-10 read |
| S-11 | v1_long shared bundles | Static structure evidence | `dataset/v1_long/shared_rag_bundles.json` | Data source | 2026-12-10 read |
| S-12 | v1_long_v12 manifest | Protocol metadata | `dataset/v1_long_v12/MANIFEST.json` | Data metadata | 2026-12-10 read |
| S-13 | v1.2 raw streams/docs/snapshots | Missing | expected under `dataset/v1_long_v12/` | Not available | Missing |
| S-14 | Historical 232-run result | Missing | expected `sim/results/v1_long_v12/summary_report.json` | Cannot verify locally | Missing |
| S-15 | Raw C3 metrics | Missing | expected `sim/results/v1_long_v12_clean/all_metrics_raw.jsonl` | Cannot verify locally | Missing |

---

## 8. Environment and reproduction

| Item | Value |
|---|---|
| Operating system | Windows；当前会话使用 PowerShell 5.1 兼容写法 |
| Runtime / compiler | Python 3.14.10（旧交接记录；本会话未运行仿真/测试） |
| Package / dependency state | 旧交接记录声称 `numpy`, `scipy`, `jsonschema`, `matplotlib`, `onnxruntime` 可用；本会话未重新验证 |
| Required services | 本会话不需要 GPU 或外部推理服务 |
| Setup commands | 工作目录为 `MasterGraduationProject` |
| Read-only verification commands | `git rev-parse --show-toplevel`; `git branch --show-current`; `git rev-parse HEAD`; `git status --short`; `Get-Content`/`Select-String` on named artifacts |
| Test / simulation commands | **未运行**；在 DARP 设计修订和 go/no-go 之前不应运行正式实验 |
| Machine-specific caveats | 旧交接把项目写成 `q:` 盘；当前实际为 `C:\workspace\2026Spring2Winter`。不要把旧路径当成当前路径 |
| Secret handling | 不记录任何 API key、token、cookie、私钥或明文凭据；本会话未接触外部服务凭据 |

---

## 9. Open issues, conflicts, and evidence gaps

| ID | Type | Issue | Evidence | Blocking? | Resolution needed |
|---|---|---|---|---|---|
| O-01 | **User decision** | DARP 的预算制度选 B̄、B_max 还是跨轮批次？ | 当前 `single_round_fair` 用 B̄；多响应计划在 B̄ 下成本不可行 | Yes | 用户明确选择；在修订稿和锁文件中写死 |
| O-02 | **Design conflict** | 当前 DARP 示例用 refresh 单独恢复响应，和响应级 COMMIT 语义冲突 | `F-01`；代码审计 | Yes | 重写计划语义和示例 |
| O-03 | **Design conflict** | DARP 毛覆盖目标与当前 MCKP 净收益不一致 | `F-03`；`maintenance.py:546-547` | Yes | 改净目标或增加明确的 gross 端点对照 |
| O-04 | **Design gap** | 价值函数缺时间、快照、积压、生存和负载项 | `F-04`；`estimate_action_utility_ms` | Yes | 复用当前效用函数或给出完整量纲 |
| O-05 | **Implementation gap** | 执行层没有计划级原子语义 | `F-05`；`_BgJob` 单 entry/action | Yes if plan-level | 选择动作级或实现 plan state/COMMIT |
| O-06 | **Evidence gap** | v1.2 原始流、快照、文档和 shared bundles 不在工作区 | 文件存在性检查；MANIFEST | Yes for v1.2 diagnostic | 恢复/重建数据后再做运行期诊断；否则只用 v1_long 代理并标注等级 |
| O-07 | **Evidence gap** | 232-run Lyapunov 对照和 213-run raw metrics 不可完整复算 | 旧结果路径缺失；`all_metrics_raw` 缺失 | No for current C3, Yes for historical claim | 若要正式引用，恢复原始结果或降低口径 |
| O-08 | **Statistical** | C3 只有 3 条测试流、单 seed；小效应可能无法稳定检出 | `summary_report.json` / `summary_tables.csv` | Yes for “稳定提升”主张 | 增加多 seed/多流或明确功效限制；先做机制端点 |
| O-09 | **Factual** | 旧设计稿把 301 当 bundle 数、把 40 当在线簇、混用 v0.9.0 与 v1.2 | DSH D-01–D-10 + audit | Yes for design credibility | 按数据来源与口径重写 §2、§9、§11 |
| O-10 | **Attribution** | C2 与 C3 对 RAG/act/plan 共享价值的归属可能重复 | DSH I-12；`_q_value_ms` 取 max 非 sum | Yes for clear contribution | 明确 C2 负责对象保留，C3 只计响应恢复；共享前缀不单独计覆盖 |
| O-11 | **Scope** | 当前 DARP 与“不研究什么时候修复”的用户边界不完全兼容 | 原稿 §6.6/§9.2；B_max 路线 | Yes if multi-response | 保持 B̄ 则收窄 DARP；允许 B_max 则重写章节边界 |

---

## 10. Next actions

| Order | Action | Expected output | Acceptance test | Dependencies | Suggested owner | Status |
|---:|---|---|---|---|---|---|
| 1 | 修订 DARP 设计稿的 P0 问题 | DARP v2 设计文档 | 每个计划含响应级终态动作；目标、价值、成本、预算、执行语义全部自洽；301/40/0.2589 等事实已修正 | DSH F/I/D + current code | Agent | Ready after approval |
| 2 | 进行运行期共享覆盖只读诊断 | 诊断 JSON/CSV 或 Markdown | 按 update event 报告 `k_max_Bbar`、`k_max_Bmax`、共享前缀、额外恢复覆盖、真实命中 | D-04；可用 v1_long 代理；v1.2 原始数据需恢复 | Agent + user | Pending |
| 3 | 根据诊断做 go/no-go 决策 | 决策记录 | B̄ 下 `k≥2` 可行比例和额外真实覆盖达到预设门槛才 GO | Action 2 | User + Agent | Pending |
| 4 | 若 GO，实现最小 DARP 变体 | 新策略、锁文件、测试、独立结果目录 | 计划语义、成本守恒、零真值泄漏、C2/C3 边界测试通过 | Action 3；预算制度已锁定 | Agent | Blocked on 2–3 |
| 5 | 若 NO-GO，保留 `single_round_fair` 并归档 DARP 为负结果 | 负结果/结构性消融文档 | 不修改现行主结果；明确“当前语义/预算下不可行”的边界 | Action 2–3 | Agent + User | Ready contingent |
| 6 | 第四版正文中准确描述 C3 | 正文段落/图表 | 不出现未验证的 DARP 优势；与现行结果一致 | D-04 或 NO-GO 决策 | Agent | Pending |

### 10.1 Provisional go/no-go criteria

These are proposed, not final locked values:

- 在正扇出更新中，B̄ 下 `k≥2` 完整响应级计划可行的比例 **≥20% 才 GO**；
- **<10% 判 NO-GO**，DARP 记录为结构性负结果；
- 10%–20% 只做机制端点分析，不直接替换主方法；
- 共享计划必须带来额外真实恢复覆盖，bootstrap 置信下界大于 0；
- `false_restoration_rate = 0`，`incomplete_plan_commit_rate` 低于预设阈值；
- goodput 先作为非劣护栏，不能把毛覆盖数当成 goodput 证据。

---

## 11. Priority confirmations

| Priority | Question or missing fact | Why it blocks or changes work | Safe default until confirmed |
|---:|---|---|---|
| 1 | C3 是否允许改变 B̄ 预算制度？ | 决定 DARP 的多响应计划是否有意义，以及是否重新引入执行时机研究 | 保持 B̄；DARP 仅作为候选/诊断，不替换 `single_round_fair` |
| 2 | DARP 最终定位是主方法候选、结构性消融还是负结果附录？ | 决定文档和实验投入 | 先按候选设计；只有在诊断通过后才升级为最小实现 |
| 3 | 是否恢复 v1.2 原始流和 232-run 结果？ | 决定运行期诊断能否直接复核，还是只能用 v1_long 代理 | 不恢复前不写“v1.2 已验证”；只用 v1_long 代理并标注 C 级 |
| 4 | 是否实现计划级执行语义？ | 决定是否支持“计划完整提交才算恢复” | 未决定前不实现计划级 DARP；可先修订为动作级或仅设计 |
| 5 | 是否接受报告中的统计和实验门槛？ | 决定是否增加多 seed/多流、matched-spend 和机制端点 | 采用保守默认：小效应不宣称稳定提升 |

---

## 12. Session topic coverage

| Topic discussed | Outcome | Handoff location |
|---|---|---|
| 使用 `$session-resume` 接手旧 Antigravity 交接 | 只读核验当前 HEAD、状态、路径差异 | Sections 4.3, 7, 9 |
| 当前第一章是否已收口 | 方法、主实验和代码已有落盘结果；第四版/图表/人工复核仍待完成 | Section 2, 4, S-04–S-06 |
| 删除李雅普诺夫是否正确 | 对当前第一章主线是正确取舍；保留归档和负结果边界，不重新引入 | K-10, A-05 |
| 李雅普诺夫的替代算法 | 当前主策略为 `single_round_fair`：Stage 1B 门控 + 快照感知效用 + 单轮精确 MCKP + `preemptible_idle` | W-02, S-07, S-09 |
| 用户认为模型太简单，要求更有设计深度 | 形成 DARP 依赖感知修复组合模型候选 | U-01, K-02, S-02 |
| DARP 原设计稿 | 952 行候选设计；计划语义、预算、目标、价值、成本、执行层存在问题 | W-03, S-02 |
| DSH 深度审阅报告 | 783 行外部报告；核心否定判断总体成立，部分表述过度 | W-04, Section 5 |
| 独立多智能体核验 | 数学/算法审阅 + 数据/实验审阅；核心结论与主审一致 | W-04, Section 5.3 |
| 当前 DARP 是否能实现 | 不能按原稿实现；必须先修订和实施 go/no-go 诊断 | K-04, O-01–O-11 |
| 下一步路线 | 先修 P0 设计，再诊断；B̄ 默认，DARP 不直接替换主方法 | Sections 10–11 |
| 本会话文档来源 | 全部记录来自 **Codex** 当前会话；旧 `SESSION_HANDOFF.md` 来自 Antigravity | Metadata, Section 4.3 |

---

## 13. Continuation prompt

```text
Read this complete handoff before acting:
docs/Codex会话交接_2026-12-10_DARP设计与审阅.md

Also read these authoritative sources:
- SESSION_HANDOFF.md（Antigravity 旧交接，仅作历史背景）
- design/research/20261209_第一章_C3_DARP依赖感知修复组合模型设计.md
- design/research/20261209_第一章_C3_DARP设计深度审阅与验证报告.md
- design/current/第一章_最新方案设计定稿_2026-12-09.md
- sim/maintenance.py
- sim/set_scheduler.py
- sim/c4_queue_and_runner.py
- sim/run_v1_long_benchmarks.py
- sim/results/v1_long_v12_clean/preregistered_lock.json
- sim/results/v1_long_v12_clean/summary_report.json

Treat these decisions as settled unless direct evidence conflicts:
- 当前 C3 主策略仍是 `single_round_fair`，DARP 尚未实现、尚未验证，不能直接替换主方法；
- 当前模拟器中，上游刷新不能单独恢复响应；响应级终态动作和 COMMIT 才是恢复判据；
- DARP 原设计稿的毛覆盖目标、`b·q·s` 价值、301 bundle 数、40 在线簇数等表述必须修正；
- 不能把静态 plan/act 共享当成运行期可执行共享；
- 时间调度不是本部分重点，执行仍交给现有 `preemptible_idle`。

Next action:
Revise the DARP design document's P0 issues first:
1. fix response-level restoration semantics and examples;
2. use net objective and `estimate_action_utility_ms`-based value;
3. define cost algebra and budget regime;
4. choose action-level or plan-level execution semantics;
5. correct the data facts and experiment design.
Do not implement DARP, run tests, modify sim/dataset/thesis, or change current results until this revision is complete and the go/no-go diagnostic is approved.

Produce a revised design document and a checklist showing every F/I/D issue addressed.
Report the remaining decisions, missing v1.2 data, and the first executable diagnostic.
```

---

## 14. Final handoff note

This document is the Codex record of the current design and review session. The previous `SESSION_HANDOFF.md` remains an Antigravity-authored historical handoff. For C3 continuation, use this Codex handoff plus the current repository state; do not treat the old handoff's dirty file list, DARP assumptions, or historical result claims as current truth.