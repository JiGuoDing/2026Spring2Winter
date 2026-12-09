# Session Handoff: MasterGraduationProject 第一章方案定稿与全会话完整交接

> 本交接文档完整记录 2026-12-09 会话的全局决策演进、`v1_long_v12` 仿真纠偏与公平对比、RTX 3090 异构改写扩展实现与阻塞状态、李雅普诺夫组件全量归档摘除、`v1_long_v12_clean` 纯净重测实证结果及现行第一章精简权威定稿；新会话或新 Agent 可仅凭本文件接续绘制第一章正式图表、升级论文第四版并推进第二章。

| Field | Value |
|---|---|
| Generated | 2026-12-09 14:25, Asia/Shanghai (UTC+8) |
| Source agent / session | Antigravity (`conversation 485f8095-2953-419b-aaa3-34b1e5557542`, machine-specific ID) |
| Handoff scope | Session plus project state（同步上下文 → 阶段 A `v1_long_v12` 纠偏与公平实测 → 阶段 B 3090 异构脚本与镜像阻塞 → 归档并摘除李雅普诺夫 → `v1_long_v12_clean` 纯净验证 → 定稿文档与全套校验） |
| Project root | `MasterGraduationProject/`（本机路径：`q:\workspace\2026Spring2Winter\MasterGraduationProject`；上一级 Git 仓库根目录：`q:\workspace\2026Spring2Winter`） |
| Repository state | Branch `main` at `eb485ef` (`添加会话交接文档与3090异构改写扩展方案`)；**存在未提交变更**：<br>- Modified (`M`): `README.md`, `SESSION_HANDOFF.md`, `design/current/README.md`, `docs/毕设交接_2026-12-08.md`, `sim/c4_queue_and_runner.py`, `sim/contracts.py`, `sim/maintenance.py`, `sim/run_v1_long_benchmarks.py`, `sim/tests/test_sim_core.py`<br>- Deleted/Moved (`D`, 已迁入归档): `design/current/第一章_v1_long数据集扩充与Lyapunov整合实施计划_2026-12-08.md`, `design/current/第一章_全会话讨论与决策演进总结_2026-12-07.md`, `docs/cowork/2026-12-07_dataset-v1-expansion-lyapunov_codex-cowork.md`<br>- Untracked (`??`): `dataset/costs/measure_repair_v2_hetero_3090.py`, `dataset/costs/tests/test_measure_repair_v2_hetero_3090.py`, `dataset/v1_long_v12/`, `design/archive/lyapunov_2026-12-09/`, `design/current/第一章_最新方案设计定稿_2026-12-09.md`, `sim/archive/`, `sim/results/v1_long_v12/`, `sim/results/v1_long_v12_clean/` |
| Target environment | Windows PowerShell 5.1（命令分隔用 `;`，禁用 `&&`/`||`）、Python `3.14.10`、任意新 Agent 会话或同机/跨机接手 |
| Document completeness | Complete with listed gaps（已通过全套 7 项现时验证，已如实列明 `gpu3090` 阻塞、人工标注待办与未提交状态） |

---

## 1. 60-second continuation brief

- **Objective:** 完成硕士毕设第一章（“面向流式智能体的异质缓存机制与生命周期管理策略”）实验图表生成与正文第四版定稿（完全对齐现行非李雅普诺夫精简主线 `C1–C4` 及 `sim/results/v1_long_v12_clean/` 实证结果），视作者意愿决定是否解决 `gpu3090` 镜像阻塞以补跑 Stage B 扩展消融，随后转入第二章（Flink Agents + 路径承诺缓存 / `single-flight`）。
- **Definition of done:**
  1. 作者本人完成 `dataset/labels/to_review.csv` 60 条人工安全标签复核并产出一致率统计；
  2. 基于 `sim/results/v1_long_v12_clean/` 绘制第一章 C1–C4 正式论文图表；
  3. 依据 `design/current/第一章_最新方案设计定稿_2026-12-09.md` 将正文升级为 `thesis/ch1/第一章_改后初稿_第四版.md`（保留第三版为历史快照，彻底清除双价格 `λ_resp·c_new`、在线 LP 与李雅普诺夫表述）；
  4. 用户决定当前工作区未提交变更何时入库提交，以及是否重启 Stage B（3090 异构改写实测）。
- **Current state:**
  - **第一章主干全面收敛并验证全绿**：已将李雅普诺夫相关文档（`README.md` + 6 份文档）归档至 `design/archive/lyapunov_2026-12-09/`、控制器类快照备份至 `sim/archive/lyapunov_controllers.py`，并从活跃仿真 `sim/` 与 `design/current/` 完全摘除。
  - **纯净全量盲测已落盘**：在 `dataset/v1_long_v12/`（`v1_val_2` 验证集锁参 SHA-256 `1a4e8265c992b414`）上对全新未见流 `v1_test_4..6` 运行 `213` 组测试并写入 `sim/results/v1_long_v12_clean/`，主策略锁定为 `single_round_fair`。
  - **7 项核验全通过**：`rg` 现行代码零残留、`verify.py --all`（62 项）、`verify_v1_long_v11.py`（5/5）、`verify_v1_long_v12.py`（5/5）、`dataset/costs/tests`（18 tests）、`sim/tests`（22 tests）、`--validate-queue`（`all_pass: true`）。
  - **Stage B（RTX 3090 异构改写实测）**：本地脚本与单测已就绪，但远程 `gpu3090` 拉取镜像发生 `ImagePullBackOff`，已将 Deployment 缩容回 `0` 并安全暂停。
- **Next move:** 先与用户确认 Section 11 的优先事项（当前未提交改动是否做 Git 提交、是否需要解决 `gpu3090` 镜像以补跑 Stage B、以及何时推进 `to_review.csv` 60 条人工复核），随后进入 C1–C4 正式制图与第四版定稿。
- **Main uncertainty:** Stage B 远程 `gpu3090` 部署依赖镜像仓库恢复或本地替代容器镜像路径；此外 `thesis/ch1/第一章_改后初稿_第三版.md` 仍停留在 12-04 含旧公式版本，尚未重写为第四版。
- **Must preserve:**
  1. 6 个 `v0.3.0` 冻结核心文件、`dataset/`、`exp_motivation/` 目录名与位置、`dataset/costs/repair_v2/`、`dataset/costs/path_costs.csv`、`dataset/v1_long/`、`dataset/v1_long_v11/`、`dataset/v1_long_v12/`、`sim/results/v1_long_v11/`、`sim/results/v1_long_v12/` 与 `thesis/ch1/第一章_改后初稿_第三版.md` 均不得修改或覆盖；
  2. `sim/` 在线路径严禁读取任何 `eval_only` 字段；
  3. `dataset/labels/to_review.csv` 仅限作者本人填写；
  4. 第一章不引入在途请求合并（`single-flight` 归第二章）；Stage B RTX 3090 仅作独立补充消融，不混入 C3 主表；
  5. 上一级 Git 仓库位于项目目录外层，严禁执行 `git add -A`。

---

## 2. User intent and boundaries

### Goal

用户在同步既有项目交接文档后，推动完成硕士毕设第一章的实质性落地与去伪存真：
1. 批准确立 `路线 A`（在 `v1_long_v12` 上完成 D1/D2/D3/D5 仿真纠偏与 `1×` 真实时间轴公平测试）与 RTX 3090 异构改写扩展实测（阶段 B）并行推进，并要求引入本地 Codex 辅助审计；
2. 明确拒绝“为了复杂而堆砌过程”与“为了迎合简洁而四处删改”，要求形成**完备、有说服力且有实证证据**的设计方案，并在沟通中使用通俗易懂的直接解释，禁用未加阐释的黑话（如“一次性盲测”“时间置换安慰剂”应解释其真实做法）；
3. 在见证公平对照下李雅普诺夫动态定价未能显著胜出后，明确要求**将李雅普诺夫相关部分完整归档并从毕设中彻底摘除**，同时清晰梳理非李雅普诺夫最新定稿方案并生成本完整会话交接文档。

### Deliverables

| ID | Deliverable | Required form | Acceptance criteria | Status |
|---|---|---|---|---|
| `D-01` | 阶段 A：`v1_long_v12` 仿真纠偏（D1/D2/D3/D5）与公平对照实测 | 代码更新 + `dataset/v1_long_v12/` + `sim/results/v1_long_v12/` | `verify_v1_long_v12.py` 5/5 PASS，`232` 组公平测试完成并得出 D2 降级实证 | Done |
| `D-02` | 阶段 B：RTX 3090 异构改写实测脚本、单测与远程部署尝试 | `dataset/costs/measure_repair_v2_hetero_3090.py` + 单测 | 本地 18 tests PASS；远程实测因 `gpu3090` `ImagePullBackOff` 安全止损暂停 | Done（本地）/ Blocked（远程执行） |
| `D-03` | 李雅普诺夫彻底归档与源码/文档摘除 | `design/archive/lyapunov_2026-12-09/` + `sim/archive/lyapunov_controllers.py` + 活跃文件清理 | 活跃 `sim/` `rg` 扫描零命中，`sim/tests` 22/22 PASS，`--validate-queue` PASS | Done |
| `D-04` | 纯净非李雅普诺夫全量验证（`single_round_fair` 主策略） | `sim/results/v1_long_v12_clean/summary_report.json` 等 4 文件 | `v1_val_2` 锁参冻结后在 `v1_test_4..6` 运行 `213` 组并落盘全指标 | Done |
| `D-05` | 第一章最新权威方案设计定稿与文档体系同步 | `design/current/第一章_最新方案设计定稿_2026-12-09.md` + 索引/README/旧交接横幅 + `SESSION_HANDOFF.md` | 100% 对齐 `sim/` 代码与 `v1_long_v12_clean` JSON，无虚假或过时口径 | Done |
| `D-06` | 人工复核、第一章正式制图与正文第四版升级 | `to_review.csv` + 图表 + `thesis/ch1/第一章_改后初稿_第四版.md` | 作者本人填表；图表与第四版严格对应 `v1_long_v12_clean` 与定稿规范 | Pending（后续工作） |

### Scope

- **Included:**
  - `sim/` 仿真核心纠偏（因果写回 `REQ_FINISH`、公平基线修复、`1×` 真实时间轴协议、抢占式空闲执行三账本与 `fail-closed` 数据校验）及后续李雅普诺夫完全摘除；
  - `dataset/v1_long_v12/` 构建与全部不变量检验、纯净版 `v1_long_v12_clean` 全量实验运行；
  - `dataset/costs/measure_repair_v2_hetero_3090.py` 与对应单测编写、`gpu3090` 服务拉起诊断与安全清场；
  - `design/archive/lyapunov_2026-12-09/` 与 `sim/archive/` 归档、`design/current/第一章_最新方案设计定稿_2026-12-09.md` 定稿及 `SESSION_HANDOFF.md` 全量交接。
- **Excluded:**
  - 不修改 6 个 `v0.3.0` 冻结核心文件、`repair_v2/`、`path_costs.csv`、`v1_long_v11/`、`v1_long_v12/`；
  - 不覆盖历史快照 [thesis/ch1/第一章_改后初稿_第三版.md](thesis/ch1/第一章_改后初稿_第三版.md)；
  - 不代作者填写 [dataset/labels/to_review.csv](dataset/labels/to_review.csv)；
  - 未经用户决定不强行继续修改或重试 `gpu3090` 容器环境，不擅自执行上级 Git `commit`/`add -A`。
- **Constraints:**
  - Windows PowerShell 5.1 语法限制（`;` 分隔命令）；
  - `AGENTS.md` 规范：默认纯 Markdown 输出（不自动创建 HTML 页面）；结论先行、避免“不是……而是……”对比句式、正面与负面/不显著边界同等如实汇报、所有引用数值必须可由磁盘实测结果或测试日志直接印证；
  - 严格保密规则：不在任何文件内写入 API Key、Token 或路径凭据，仅引用环境变量名。
- **Success priorities:** 数据集契约零破坏与零真值泄漏 > 方法、代码与论文表述 100% 实证一致 > 结论简洁通俗且有完整证据支撑 > 工程进度推进。

### User preferences and decision-critical wording

| ID | Preference or quotation | Why it matters | Source |
|---|---|---|---|
| `U-01` | “关于3090上的那个专用于判断、修复等操作的模型推理服务，就用之前在3090上启动过的推理服务，路径是`/data1/jgd/workplace/infer`，是qwen3.8-27b的量化版本……配置就和之前启动的一致吧。” | 规定 Stage B 3090 异构扩展必须沿用既有的 `/data1/jgd/workplace/infer` 服务配置与非思考模式 | User message (2026-12-09 10:41) |
| `U-02` | “我不是让你去做精简，而是让你去重新审视整个设计方案……你的目标应当是形成一个完备的、有说服力且有证据证明效果的设计方案，而不是为了复杂而堆砌过程，也不是为了迎合我所说的逻辑简洁而四处删改。” | 确立“以证据完备性与论证说服力为核心，避免无根据凑复杂度或盲目砍机制”的取舍准绳 | User message (2026-12-09 10:55) |
| `U-03` | “对于你的回答中类似‘一次性盲测’‘时间置换安慰剂’这种表述都给我替换掉，换成通俗易懂的解释，不要为了追求节省字数而省略了解释” | 与用户交流（及面向读者解释）时须直白解释实验设计动机，不能仅抛缩写或学术黑话 | User message (2026-12-09 11:02) |
| `U-04` | “好的，认可你的方案了，阶段AB都要做，记得让 codex 辅助你进行任务。” | 授权同时实施阶段 A 仿真重测与阶段 B 3090 脚本/实测，并以 Codex 协同审计 | User message (2026-12-09 11:10) |
| `U-05` | “把李雅普诺夫的部分归档一下，然后从我的毕设中完全摘出去吧。然后梳理一下最新的方案设计是怎样的，逻辑清晰语言简洁地给我说明。” | 最终定案命令：保留历史归档目录，但现行主线设计与代码体系中不再保留任何李雅普诺夫机制 | User message (2026-12-09 13:43) |
| `U-06` | 用户批准实施推荐方案：主策略选用 `single_round_fair`、`thesis/ch1/第一章_改后初稿_第三版.md` 原样冻结作快照并新建定稿规范 | 锁定第四版修订前的双轨对照基准与唯一主方法配置 | User message (2026-12-09 ~13:50) |

---

## 3. Decision record

| ID | Status | Decision or fact | Rationale and evidence | Consequence | Source |
|---|---|---|---|---|---|
| `K-01` | **Confirmed** | **C1：零泄漏在线分簇 + 两阶段语义风险门控**（`tau_cls=0.94`, `sim_threshold=0.88`, `risk_budget=0.03`） | 在 `v1_long_v12_clean` 下，仅 `route_y_c1` 将准确率损失上界控制到 `2.54% <= 3%`（`fixed_cosine` 达 `6.06%`，`ungated_semantic` 达 `25.62%`），同时将有效吞吐提升 `+28.8%` | 保留为主方法第一级准入防线 | `sim/online_cluster.py`, `v1_long_v12_clean/summary_report.json` |
| `K-02` | **Confirmed** | **C2：AND-OR 路径集合边际调度 + `rag` Bundle 引用计数 + 离线 `MILP-OPT` 上界**（`decay_gamma=0.95`），淘汰早期在线周期 LP 与 `λ_resp·c_new` | GPU `t=25%` 下 `route_y_c2` 稳定优于 `LRU`/`GDSF`/独立分池，`rag` 完整包命中率 `22.85%`（`+5.3~11.7 pp`），`t=50%` 距全知 `MILP-OPT` 上界仅差 `11.57%` | 论文方法与代码统一采用 `EvalDelta` 增量重算，彻底弃用早期双价格在线 LP | `sim/set_scheduler.py`, `第一章_最新方案设计定稿_2026-12-09.md` |
| `K-03` | **Confirmed** | **D1：`REQ_FINISH` 因果写回与统一版本 CAS**；`single-flight` 留归第二章 | 修正旧仿真在到达时刻提前写入 `resp` 池导致的在途惊群抹平漏洞；与第二章“路径承诺缓存”保持清晰边界 | 前台与后台写入共用 `commit_response(...)` 原子版本校验 | `sim/c4_queue_and_runner.py`, `sim/tests/test_sim_core.py` |
| `K-04` | **Confirmed** | **D3：`v1_long_v12` 协议全面切换为 `1×` 真实时间轴（`48 h / 172,800 s`）与 `D_SLO = 1.5 × T0_p50`** | 消除 `25×` 时间压缩压扁更新提前窗、以及旧 `D_SLO = 0.75 × no_cache_p50` 对慢模型过松的问题 | 新盲测统一在未见过的新流 `v1_test_4..6` 运行，无 HARKing 污染 | `dataset/v1_long_v12/`, `preregistered_lock.json` |
| `K-05` | **Confirmed** | **D5：`preemptible_idle` 真实可抢占并发槽位 + 三账本 + 5 类丢弃统计 + `DatasetBundle` fail-closed + LLM 突峰硬并发上限** | 强制 `fg+bg <= K`、修正 `fg_active_llm > 16` 突峰超限问题，并以 `reserved/started/committed` 账本封死口径误差 | 所有 22 项核心仿真单测通过 | `sim/contracts.py`, `sim/c4_queue_and_runner.py` |
| `K-06` | **Superseded** | **李雅普诺夫虚拟队列 + 动态影子定价（`LyapunovMCKPController` / `v2`）及其配套长流规划** | 在补齐公平基线（相同未来效用估计 + 墙钟充能 + 精确 MCKP）后，于 `sim/results/v1_long_v12` 232 组测试中未能稳定击败 `single_round_fair` 与 `token_bucket_fair`（Holm `p=1.0`，`gpt-oss` 甚至微幅落后） | **已全量归档并从现行代码与论文方案中彻底摘除**，不得再写回主方法或新正文 | `design/archive/lyapunov_2026-12-09/README.md`, `sim/archive/lyapunov_controllers.py`, User `U-05` |
| `K-07` | **Confirmed** | **C3 最新主方案锁定为 `single_round_fair`（Stage 1B 成本门控 + 快照/截止期感知效用 $U_i(a)$ + 轮内精确 MCKP + `preemptible_idle`）** | 相比需要跨轮结转参数的 `token_bucket_fair`，`single_round_fair` 更简单且算力更省，同时在 `Gemma-4 CPU` 30 分钟窗口显著提升 SLO 达标率（`+0.87 pp`, `p=0.0002`）且零丢弃，在 `Qwen3.8` 拦住 `5.90×` 算力爆炸 | 作为现行代码 `SimConfig.c3_policy` 默认值及第四版主方法描述 | `sim/maintenance.py`, `sim/results/v1_long_v12_clean/summary_report.json`, User `U-06` |
| `K-08` | **Confirmed** | **`thesis/ch1/第一章_改后初稿_第三版.md` 保持原样不改，新建 `design/current/第一章_最新方案设计定稿_2026-12-09.md` 作为第四版唯一基准** | 保留 12-04 改稿历史快照用于过程追溯；避免在第三版上零敲碎打造成旧公式残留 | 未来撰写第四版正文直接新建 `第一章_改后初稿_第四版.md` | User `U-06`, `docs/毕设交接_2026-12-08.md` |
| `K-09` | **Deferred** | **Stage B：RTX 3090 异构轻量非思考改写模型补充消融** | 本地脚本与单测已完成；远程 `gpu3090` 拉取 `docker.io/vllm/vllm-openai:qwen38` 遇到 `ImagePullBackOff`（鉴权失败/CloudFront EOF），且本机环境 `import vllm` `std::bad_alloc` | Deployment 缩容回 `0`（GPU 空闲 `15 MiB`），安全暂停，不影响第一章主干结题 | `dataset/costs/measure_repair_v2_hetero_3090.py`, `test_measure_repair_v2_hetero_3090.py` |
| `K-10` | **Superseded** | `docs/毕设交接_2026-12-08.md` 中“全流与突峰对所有基线 `p_holm=0.000`”及“2026-12-09 09:17 交接等待选路线 A/B”表述 | 已被实测复核推翻或由本会话执行完毕；`docs/毕设交接_2026-12-08.md` 顶部已加替代警告横幅 | 任何新会话禁止再参考旧交接中的李雅普诺夫或“双显著”表述 | `docs/毕设交接_2026-12-08.md`, `v1_long_v12_clean` |

---

## 4. Current state

### Completed work

| ID | Work | Output | Verification | Status |
|---|---|---|---|---|
| `W-01` | 构建 `1×` 真实时间轴评测集 `v1_long_v12` 与未见流 `v1_test_4..6` | `dataset/v1_long_v12/` | `verify_v1_long_v12.py` **5/5 硬不变量 PASS**（25/25 SHA-256） | Verified |
| `W-02` | 完成阶段 A `D1/D2/D3/D5` 仿真纠偏与包含 `lyapunov_mckp_v2` 的公平对决（232 组） | `sim/results/v1_long_v12/summary_report.json` | 落盘验证 `lyapunov_mckp_v2` 无显著增量优势 | Verified |
| `W-03` | 实现阶段 B RTX 3090 异构改写实测脚本与单元测试，诊断并安全清场 `gpu3090` | `dataset/costs/measure_repair_v2_hetero_3090.py` + `tests/test_measure_repair_v2_hetero_3090.py` | `unittest discover -s dataset/costs/tests -v` **18 tests PASS**；`gpu3090` 缩容至 `0` | Verified |
| `W-04` | 完整归档并摘除李雅普诺夫组件（代码、单测、计划与辩论记录） | `design/archive/lyapunov_2026-12-09/`（7 文件）、`sim/archive/lyapunov_controllers.py`、活跃 `sim/` 清理 | `rg` 扫描现行 `sim/` 零命中；`sim/tests` **22 tests PASS** | Verified |
| `W-05` | 运行去李雅普诺夫纯净盲测（`single_round_fair` 主策略，213 组） | `sim/results/v1_long_v12_clean/`（`preregistered_lock.json`, `summary_report.json`, `summary_tables.csv`, `all_metrics_raw.jsonl`） | `--lock-val` 退 0 + `--run-test` 耗时 `21m39s` 退 0（`total_runs=213`） | Verified |
| `W-06` | 撰写现行权威设计定稿并更新全局索引/交接/旧文档警示横幅 | `design/current/第一章_最新方案设计定稿_2026-12-09.md`, `design/current/README.md`, `README.md`, `docs/毕设交接_2026-12-08.md`, `SESSION_HANDOFF.md` | 核对文件存在与全部 7 项现时检查全绿 | Verified |

### Current implementation and workspace state

- **Verified at:** `2026-12-09 14:24 +08:00`
- **Repository:** `main` at `eb485ef`（上一级 Git 仓库根目录 `q:\workspace\2026Spring2Winter`，当前有未提交的新增、修改与移入归档文件，详见顶部 `Repository state`）
- **Running services or jobs:** 无后台运行任务，无本地推理服务；远程 `gpu02` 已清卡（前期定案），远程 `gpu3090` (`fluid-sinapis-jgd-test/qwen3-8-27b`) Deployment 处于安全缩容 `0` 状态（GPU 空闲）。
- **Build / test status（全部于 2026-12-09 14:22 现时跑通）:**
  1. `rg -n -i "lyapunov|李雅普诺夫" sim/ design/current/ README.md SESSION_HANDOFF.md --glob "!sim/archive/**" --glob "!sim/results/**"`: 活跃 `sim/` **0 处命中**；文档仅余归档路径指针与移除说明。
  2. `python dataset/verify/verify.py --all`: **62 项底座检验与 6/6 核心 SHA-256 PASS**。
  3. `python dataset/v1_long_v11/verify_v1_long_v11.py`: **ALL 5 HARD INVARIANTS PASSED**（30/30 SHA-256）。
  4. `python dataset/v1_long_v12/verify_v1_long_v12.py`: **ALL 5 HARD INVARIANTS PASSED**（25/25 SHA-256）。
  5. `python -m unittest discover -s dataset/costs/tests -v`: **Ran 18 tests — OK**。
  6. `python -m unittest discover -s sim/tests -v`: **Ran 22 tests — OK**。
  7. `python -m sim.c4_queue_and_runner --validate-queue`: **`all_pass: true`**（ACT `M/G/4` 与 LLM 3 模型 4 档并发留出检验误差均 **$\le 11.34\% \le 15\%$**）。
- **Known incomplete areas:**
  - `dataset/labels/to_review.csv`（60 条人工复核样本）待作者本人填表；
  - 第一章正式插图与 `thesis/ch1/第一章_改后初稿_第四版.md` 尚未生成（第三版为 12-04 历史稿）；
  - Stage B RTX 3090 异构改写实测因远程容器镜像拉取阻塞未运行。

### Evidence and experiment results

以下结果均直接核对自 [sim/results/v1_long_v12_clean/summary_report.json](sim/results/v1_long_v12_clean/summary_report.json)（锁定哈希 `1a4e8265c992b414`，`3` 条未见 `48 h` 测试流均值）：

| ID | Question | Setup or comparison | Result | Interpretation status | Evidence |
|---|---|---|---|---|---|
| `E-01` | Stage 1B 同模型局部修复门控依据 | 3 模型 SQL 注入真机实测（`n=20` 低影响候选） | 仅 `Gemma-4 + cpu_100k` 净省时为正 **`+30.65%`**（95% CI `[+12.39%, +42.93%]`）；`Gemma GPU` `-15.78%`、`gpt-oss` CPU `-48.05%`/GPU `-107.70%`、`Qwen3.8` CPU `-212.84%`/GPU `-221.64%` | Supported | `dataset/costs/repair_v2/repair_v2_summary.json` |
| `E-02` | C1 语义风险门控是否守住风险上限且提升吞吐？ | `route_y_c1` vs `exact_only` / `fixed_cosine` / `ungated_semantic` | `route_y_c1`: `gp=0.05370`（较 `exact_only` `0.04170` **`+28.8%`**）, `slo%=61.82%`, `fg_mean=3361.3 ms`, **`delta_acc_ucb=2.54% <= 3%`**（未见风格精确率 `96.73%`）；`fixed_cosine` `6.06%` 越界、`ungated` `25.62%` 越界 | Supported | `v1_long_v12_clean/summary_report.json` (`C1`) |
| `E-03` | C2 路径集合与 `rag` Bundle 保护是否优于常规基线？ | GPU `t=25%` 下 `route_y_c2` vs `lru`/`gdsf`/`per_pool_independent`/`per_pool_resp_residual`/`lfu`/`milp_opt` | `route_y_c2`: `gp=0.05370`, `slo%=61.82%`, `rag_hit=22.85%` > `lru` (`0.05310`/`15.60%`), `gdsf` (`0.05240`/`11.15%`), `per_pool_independent` (`0.05330`/`17.52%`)；距 `MILP-OPT` 差距 `30.86%`（`t=50%` 缩至 `11.57%`）。（诚实对照：无衰减 `lfu` 靠热点集中度达 `0.05650`，但 `rag_hit` 塌缩至 `5.89%`） | Supported (with tradeoff noted) | `v1_long_v12_clean/summary_report.json` (`C2`) |
| `E-04` | 为何移除 `lyapunov_mckp_v2`？ | `v1_long_v12` 公平同台比较（`232` runs，同效用与同 MCKP） | `Gemma CPU`: `lyap_v2 70.018%` vs `single_round_fair 69.705%` / `token_bucket_fair 69.680%`（Holm `p=1.0`，30m 突峰 `-0.035 pp`/`-0.114 pp`）；`Gemma GPU`: `61.840%` vs `61.740%` (`p=1.0`)；`gpt-oss`: `56.976%` < `single 57.146%` | Supported (justified removal) | `sim/results/v1_long_v12/summary_report.json` |
| `E-05` | 现行 C3 `single_round_fair` 主测表现与预算纪律如何？ | 4 配置 × 5 策略（`v1_long_v12_clean`, `213` runs） | 严守 `br=0.163–0.285`、`known_stale=0.00%`；`Gemma CPU` 30m 全非安慰剂窗较 `lazy` **`+0.87 pp`**（`p=0.0002`）、较 `full_regen_all` **`+0.96 pp`**（`p=0.0012`）且 `65.0 ok / 0.0 disc`；`Qwen3.8` 以 `br=0.163` 击败 `full_regen_all`（`p_holm=0.0`, 突峰 `fg_p95 -17.84 s`）和 `token_bucket_fair`（`p_holm=0.0`, 算力 `-38.2%`），拦住 `always_local_repair` `5.90×` 算力失控（`364.0` 丢弃）。夜间平滑 `C3_TIMING_PLACEBO` 使算力回落 `67.7%`（`341.8 s -> 110.4 s`）。（边界：48h 全流总均值与 `lazy` 差幅 `<= +0.0006 rps`） | Supported (scoped to burst recovery & budget guard) | `v1_long_v12_clean/summary_report.json` (`C3`, `C3_TIMING_PLACEBO`) |
| `E-06` | C4 端到端在加压并发下能否抵抗排队雪崩？ | `Gemma CPU` `comp0.5x / comp1x / comp2x` | `comp1x`: `route_y_full` `gp=0.06050` (`69.70%`, `p95=10.61 s`) vs `lru_lazy` `0.04970` (`57.26%`, `14.88 s`) vs `no_cache` `0.02960` (`34.16%`, `28.36 s`)；`comp2x`: `route_y_full` **`0.10830` (`62.37%`, `p95=15.42 s`)** vs `lru_lazy` `0.08250` (`47.50%`, `49.88 s`) vs `no_cache` `0.04940` (`28.44%`, `184.74 s`) | Supported | `v1_long_v12_clean/summary_report.json` (`C4`) |

---

## 5. Alternatives, rejected paths, and superseded decisions

| ID | Option | Status | Reason | Conditions that would justify revisiting |
|---|---|---|---|---|
| `A-01` | 将李雅普诺夫虚拟队列 + 动态影子定价保留在主方法或消融代码路径中 | **Rejected / Archived** | 在公平基线同台测试中无显著稳定优势；用户明确决定归档并从毕设设计中彻底摘除，不堆砌多余动态参数壳 | 仅当用户后续主动要求重新引入跨期随机控制理论才考虑从 `sim/archive/` 与 `design/archive/lyapunov_2026-12-09/` 取回 |
| `A-02` | 继续保留在线周期 LP 预筛与双价格 `λ_resp·c_new` | **Superseded / Rejected** | 存在时标错配，且代码实际一直运行增量 `EvalDelta` + `MILP-OPT` 上界对比 | 无（已在第二版后废止） |
| `A-03` | 在第一章内实现请求合并（`single-flight`） | **Rejected for Ch1** | 会混淆与第二章“路径承诺缓存”的边界与贡献归因 | 第一章仅写 `REQ_FINISH` 因果写回；请求合并留第二章 |
| `A-04` | 将 RTX 3090 异构改写结果混入 C3 主实验表 | **Rejected** | 引入第二张显卡导致硬件算力不对等；目前仅作独立 Stage B 机制消融，且因远程镜像阻塞已暂停 | 仅当 `gpu3090` 镜像恢复且单独补跑 `measure_repair_v2_hetero_3090.py` 后，放入独立扩展小节 |
| `A-05` | 在第三版原文上小修小补替换字句 | **Rejected** | 保留 `thesis/ch1/第一章_改后初稿_第三版.md` 作历史快照更安全，新写第四版可从根上清除全部旧双价格/李雅普诺夫口径 | 无 |

---

## 6. Artifacts and source map

| ID | Artifact or source | Role | Location | Authority | Last verified |
|---|---|---|---|---|---|
| `S-01` | 本会话交接文件 | Authoritative handoff | `SESSION_HANDOFF.md` | Current session + filesystem | 2026-12-09 |
| `S-02` | 第一章最新非李雅普诺夫设计定稿 | Authoritative design spec | `design/current/第一章_最新方案设计定稿_2026-12-09.md` | Current code + `v1_long_v12_clean` | 2026-12-09 |
| `S-03` | 现行设计索引 & 项目总索引 | Index | `design/current/README.md`, `README.md` | Current | 2026-12-09 |
| `S-04` | RTX 3090 异构扩展设计与本地实测脚本 | Supporting / Paused extension | `design/current/第一章_异构专用改写模型_3090解耦修复扩展方案_2026-12-08.md`, `dataset/costs/measure_repair_v2_hetero_3090.py`, `dataset/costs/tests/test_measure_repair_v2_hetero_3090.py` | Verified locally (18 tests pass); remote blocked | 2026-12-09 |
| `S-05` | 纯净盲测结果（当前唯一主结果） | Authoritative experiment results | `sim/results/v1_long_v12_clean/summary_report.json`, `preregistered_lock.json`, `summary_tables.csv`, `all_metrics_raw.jsonl` | Measured `213` clean runs | 2026-12-09 |
| `S-06` | 早期含 `lyapunov_v2` 公平对决归档结果 | Historical comparison evidence | `sim/results/v1_long_v12/summary_report.json` | Measured `232` runs (read-only evidence) | 2026-12-09 |
| `S-07` | 活跃仿真引擎与全部单测（`22` tests） | Authoritative codebase | `sim/contracts.py`, `sim/online_cluster.py`, `sim/set_scheduler.py`, `sim/maintenance.py`, `sim/c4_queue_and_runner.py`, `sim/run_v1_long_benchmarks.py`, `sim/tests/test_sim_core.py` | Current code; 22/22 PASS | 2026-12-09 |
| `S-08` | `v1.2`（`1×` 真实时间轴）与 `v1.1` 数据集 | Datasets | `dataset/v1_long_v12/`, `dataset/v1_long_v11/` | Both 5/5 invariants PASS | 2026-12-09 |
| `S-09` | 李雅普诺夫完整归档（文档 + 代码） | Historical archive | `design/archive/lyapunov_2026-12-09/`, `sim/archive/lyapunov_controllers.py` | Preserved intact; never imported | 2026-12-09 |
| `S-10` | 历史第三版论文与旧交接文档 | Historical snapshots | `thesis/ch1/第一章_改后初稿_第三版.md`, `docs/毕设交接_2026-12-08.md` | Superseded by `S-02` / `S-01` | 2026-12-09 |
| `S-11` | 第二章系统实现规格 | Authoritative for Ch2 | `design/ch2/第一章_路径承诺缓存设计规格_2026-12-04.md` | Reference for Ch2 | Unknown in this session (untouched) |
| `S-12` | 待用户人工复核清单 | User-owned pending input | `dataset/labels/to_review.csv` | Unfilled; strictly user-owned | 2026-12-09 |
| `S-13` | 远程 3090 推理脚本与镜像 | External remote dependency | SSH host `gpu3090`: `/data1/jgd/workplace/infer/start-qwen38.sh`, `qwen3-8-27b` (`docker.io/vllm/vllm-openai:qwen38`) | External blocked (`ImagePullBackOff`) | 2026-12-09 |

---

## 7. Environment and reproduction

| Item | Value |
|---|---|
| Operating system | Windows（10/11），Windows PowerShell 5.1（命令用 `;` 串联，禁用 `&&` / `||`） |
| Runtime / CLI versions | `Python 3.14.10` |
| Package or dependency state | 已就绪：`numpy`、`scipy`、`jsonschema`、`matplotlib`、`onnxruntime` |
| Required services / credentials | 主实验与全部单测**完全离线**，无需任何 GPU 或外部凭据。仅若恢复 Stage B `gpu3090` 实测时使用环境变量名 `REPAIR_API_KEY`、`VLLM_API_KEY`、`QWEN3_API_KEY`、`GPU02_API_KEY` 或未入库本地文件 `dataset/.env.3090` / 远程密钥文件读取（**严禁在代码或文档打印/记录明文密钥**） |
| Setup commands | 无需额外安装；工作目录固定为项目根 `MasterGraduationProject/` |
| Health / verification commands | `rg -n -i "lyapunov|李雅普诺夫" sim/ design/current/ README.md SESSION_HANDOFF.md --glob "!sim/archive/**" --glob "!sim/results/**"`; `python dataset/verify/verify.py --all`; `python dataset/v1_long_v11/verify_v1_long_v11.py`; `python dataset/v1_long_v12/verify_v1_long_v12.py`; `python -m unittest discover -s dataset/costs/tests -v`; `python -m unittest discover -s sim/tests -v`; `python -m sim.c4_queue_and_runner --validate-queue` |
| Benchmark reproduction command | 锁参：`python -m sim.run_v1_long_benchmarks --protocol v12 --dataset-dir dataset/v1_long_v12 --out-dir sim/results/v1_long_v12_clean --lock-val --force`；盲测：`python -m sim.run_v1_long_benchmarks --protocol v12 --dataset-dir dataset/v1_long_v12 --out-dir sim/results/v1_long_v12_clean --run-test` |
| Machine-specific caveats | ① 上一级 Git 仓库位于 `q:\workspace\2026Spring2Winter`，禁止执行 `git add -A`；② 远程 `gpu3090` 容器服务目前因 `docker.io/vllm/vllm-openai:qwen38` 拉取失败而暂停（Deployment 缩容至 `0`） |

---

## 8. Open issues, conflicts, and evidence gaps

| ID | Type | Issue | Evidence | Blocking? | Resolution needed |
|---|---|---|---|---|---|
| `O-01` | **Conflict (Doc vs Spec)** | [thesis/ch1/第一章_改后初稿_第三版.md](thesis/ch1/第一章_改后初稿_第三版.md) 仍含 12-04 撰写的双价格 `λ_resp·c_new`、在线 LP 与旧李雅普诺夫口径 | 按用户指令原样冻结作历史快照，与 `design/current/第一章_最新方案设计定稿_2026-12-09.md` 不一致 | No（用于写第四版前对齐） | 撰写 `thesis/ch1/第一章_改后初稿_第四版.md` 时全面采用新定稿与 `v1_long_v12_clean` |
| `O-02` | **User action** | `dataset/labels/to_review.csv` 60 条安全标签人工复核尚未填写 | 文件尚未人工标注，缺双人一致率 / $\kappa$ 统计 | No（不阻塞制图，但完稿需补齐） | 作者本人完成标注并计算一致率 |
| `O-03` | **External blocker** | Stage B RTX 3090 异构改写实测受阻于 `gpu3090` `ImagePullBackOff` | 拉取 `docker.io/vllm/vllm-openai:qwen38` 失败（鉴权/CloudFront EOF）；本机 `agent_trace` `import vllm` `std::bad_alloc` | No（独立可选扩展，不阻塞第一章主线） | 用户决策是否解决 `gpu3090` 镜像后补测，还是直接结题第一章 |
| `O-04` | **Repository hygiene** | 当前存在较多已验证但未 Git 提交的新增/修改/移动文件 | `git status` 显示 `README.md`、`sim/*`、`design/archive/lyapunov_2026-12-09/`、`dataset/v1_long_v12/`、`sim/results/v1_long_v12_clean/` 等未提交 | No | 请用户确认清理/提交边界并按指定路径提交（注意 `.gitignore` 与大文件体积） |

---

## 9. Next actions

| Order | Action | Expected output | Acceptance test | Dependencies | Suggested owner | Status |
|---:|---|---|---|---|---|---|
| 1 | 确认 Section 11 优先决策（Git 提交策略、Stage B 3090 去留、`to_review.csv` 进度） | 明确用户指令 | 用户拍板后续路线 | 无 | User | **Ready** |
| 2 | 完成 60 条人工安全标签复核并补充一致率统计 | 填妥 `dataset/labels/to_review.csv` + 一致率数值 | 作者本人完成并产出非空标注结果 | 无 | **User** | **Ready (User)** |
| 3 | 基于 `sim/results/v1_long_v12_clean/summary_report.json` 绘制第一章 C1–C4 正式实验图表 | 出版级 C1–C4 矢量/高清插图与绘图脚本 | 数值与 `summary_report.json`、`preregistered_lock.json` 严格一致 | Action 1 确认 | Agent | **Ready** |
| 4 | 对齐 `design/current/第一章_最新方案设计定稿_2026-12-09.md` 撰写 `thesis/ch1/第一章_改后初稿_第四版.md` | 第一章完整第四版定稿 | 零旧李雅普诺夫/在线 LP/双价格残余，符合 `AGENTS.md` 规范，全部引用数值有磁盘证据 | Action 2, Action 3 | Agent | Blocked on 2 & 3 |
| 5 | （可选）待 `gpu3090` 镜像恢复后运行 Stage B `measure_repair_v2_hetero_3090.py` | `dataset/costs/repair_v2_hetero_3090/hetero_summary.json` | `repair_v2/` 与 `path_costs.csv` 零改动；输出净省时 CI 与假阳性放行率 | Action 1 决定实施且 `gpu3090` 服务可用 | User + Agent | **Optional** |
| 6 | 启动硕士毕设第二章（Flink Agents + 路径承诺缓存 / `single-flight`） | 第二章方案细化与工程实现 | 依据 `design/ch2/第一章_路径承诺缓存设计规格_2026-12-04.md` 启动开发 | Action 4 定稿 | User + Agent | **Ready after Ch1** |

---

## 10. Continuation prompt

```text
接续前请先完整阅读根目录下的 SESSION_HANDOFF.md。

请严守以下已确立的设计边界与红线（除非出现直接反驳的实测新证据，否则不得推翻）：
1. 第一章现行方案已彻底摘除李雅普诺夫动态定价，唯一主干为 C1（零泄漏在线分簇 + 风险门控）+ C2（AND-OR 路径集合边际调度 + REQ_FINISH 因果写回 + 离线 MILP-OPT 参照）+ C3（Stage 1B 成本门控 + 快照感知精确 MCKP + single_round_fair + preemptible_idle）+ C4（校准排队闭环），唯一权威定稿规格位于 design/current/第一章_最新方案设计定稿_2026-12-09.md。
2. 唯一主实验结果源为 sim/results/v1_long_v12_clean/summary_report.json（请勿再将设计稿改回李雅普诺夫或在线 LP/双价格）。
3. 严禁修改 6 个 v0.3.0 冻结核心文件、dataset/costs/repair_v2/、dataset/costs/path_costs.csv、dataset/v1_long*/、sim/results/v1_long_v11/、sim/results/v1_long_v12/ 与 thesis/ch1/第一章_改后初稿_第三版.md；严禁代填 dataset/labels/to_review.csv；严禁在上级 Git 根执行 git add -A。
4. 保持 AGENTS.md 纯 Markdown（不自动创建 HTML 页面）与诚实边界汇报规范。

请先核查以下权威入口：
- SESSION_HANDOFF.md
- design/current/第一章_最新方案设计定稿_2026-12-09.md
- sim/results/v1_long_v12_clean/summary_report.json
- design/current/第一章_异构专用改写模型_3090解耦修复扩展方案_2026-12-08.md

启动第一项动作（Section 9 Order 1）：直接向我确认 Section 11 中的优先事项（当前未提交改动如何做 Git 提交、Stage B 3090 镜像是否暂缓跳过、以及是否立即开始基于 v1_long_v12_clean 绘制第一章正式图表并筹备第四版正文）。
```

---

## 11. Priority confirmations

| Priority | Question or missing fact | Why it blocks or changes work | Safe default until confirmed |
|---:|---|---|---|
| 1 | **Git 提交策略与大文件处理**：当前新增的 `dataset/v1_long_v12/`、`sim/results/v1_long_v12/` 与 `sim/results/v1_long_v12_clean/` 是否随代码/定稿一并纳入 Git 提交（或参考 `.gitignore` 只提交脚本、源码、锁定文件与汇总 JSON）？ | 决定工作区如何干净收口且避免超大生成流误入仓库 | 暂不执行任何 `git add` / `git commit`，维持当前已验证工作区 |
| 2 | **Stage B（3090 异构改写实测）是否跳过或另行修镜像**：在 `gpu3090` 遭遇 `ImagePullBackOff` 的前提下，是先用现有章节结果直接完成第一章制图与第四版定稿，还是待解决容器镜像后补跑 40 条 3090 扩展消融？ | 决定第一章第四版是否包含 Stage B 实测数据小节 | 先按主线推进第一章制图与定稿，Stage B 保持可选扩展暂停状态 |
| 3 | **60 条人工安全标签复核进展**：`dataset/labels/to_review.csv` 何时由您完成填写以便将真实一致率写入第四版正文？ | 影响第四版实验方法完整性与统计可信度 | Agent 绝不代填，正文保留占位说明直到作者提供结果 |

---

## 12. Session topic coverage

| Topic discussed | Outcome | Handoff location |
|---|---|---|
| 同步项目交接上下文、明确路线 A（D2/D3 参数选择）与 RTX 3090 `/data1/jgd/workplace/infer` 配置对齐 | Confirmed（选定 `v1_long_v12` + 3090 既有服务配置） | Sections 1, 2 (`U-01`), 3 (`K-03..K-05`) |
| 审视优化复杂度与完备性，反对“为复杂而复杂”及“无根据凑简单”，要求通俗语言消除术语黑话 | Confirmed（形成结构清晰、可解释的通俗沟通口径） | Section 2 (`U-02`, `U-03`) |
| 阶段 A：`v1_long_v12` 构建、D1/D2/D3/D5 仿真纠偏、Codex 审计及 232 组公平对决 | Done（证实 `lyapunov_mckp_v2` 公平条件下无显著胜出） | Sections 3 (`K-03..K-06`), 4 (`W-01, W-02, E-04`) |
| 阶段 B：RTX 3090 `measure_repair_v2_hetero_3090.py` 与单测实现、`gpu3090` `ImagePullBackOff` 诊断与安全止损 | Verified locally / Remote paused（18 tests PASS；Deployment 缩容 `0`） | Sections 3 (`K-09`), 4 (`W-03`), 8 (`O-03`) |
| 探讨为何李雅普诺夫降级以及去除后方案深度来源（C1 风险门控 + C2 依赖图/MILP + C3 Stage 1B CI 门控 & MCKP + C4 校准排队） | Confirmed（决定彻底归档并摘除李雅普诺夫） | Sections 2 (`U-05`), 3 (`K-01, K-02, K-06, K-07`), 5 (`A-01`) |
| 全量归档与清理李雅普诺夫、重跑 `v1_long_v12_clean`（213 组）、更新最新定稿与 7 项全绿核验 | Done & Verified（全部 7 项检查 PASS） | Sections 1, 3 (`K-07, K-08`), 4 (`W-04..W-06, E-01..E-06`), 6, 7 |
| 生成自包含完整 `/session-handoff` 交接文档 | Done | 本文件全文 |
