# Session Handoff（2026-12-10）：第一章 C3/DARP 设计审阅、Lyapunov 复盘与当前状态

> **会话来源：DeepSeek Harness（DSH）**。本文件记录 2026-12-09 20:45 – 2026-12-10 08:42 期间由 DSH 根代理 `lead` 运行的会话内容与交接结论。  
> **文件定位**：本文件是当前会话的完整记录/交接，不覆盖 2026-12-09 的 `SESSION_HANDOFF.md`；后者仍作为此前 Antigravity 会话的权威快照保存。若两者冲突，以当前仓库/文件状态与本文件记录的最新事实为准。本文件尚未加入 README 索引，也未替用户执行 Git 提交。  
> **重要边界**：本会话只进行分析、只读核验与文档撰写；除新建本文件及 `design/research/20261209_第一章_C3_DARP设计深度审阅与验证报告.md` 外，没有修改 `sim/`、`dataset/`、`thesis/`、`sim/results/` 或既有的 `SESSION_HANDOFF.md` / `README.md`；没有运行仿真、测试或 Git 写操作。

| Field | Value |
|---|---|
| Generated | 2026-12-10 08:42, Asia/Shanghai (UTC+8) |
| Session source | **DSH（DeepSeek Harness）**；root agent `lead`，Web GUI `http://127.0.0.1:64041` |
| Session span | 2026-12-09 20:45 – 2026-12-10 08:42（含隔夜等待） |
| Project root | `C:\workspace\2026Spring2Winter\MasterGraduationProject` |
| Git repository root | `C:\workspace\2026Spring2Winter` |
| Repository state | Branch `main` at `0bb6f68`（2026-12-09 17:13:31 +0800，`更新 v1_long_v12 实验、3090 扩展与方案定稿`）；工作区除若干未跟踪文件外干净；**本会话未产生 commit**。另：并行 Codex 会话于 2026-12-10 08:44 新建 `docs/Codex会话交接_2026-12-10_DARP设计与审阅.md`（33,005 bytes），非本会话产物 |
| Main new artifact | [design/research/20261209_第一章_C3_DARP设计深度审阅与验证报告.md](../../../design/research/20261209_第一章_C3_DARP设计深度审阅与验证报告.md)（67,771 bytes / 783 行 / 2026-12-09 23:19） |
| Secondary new artifact | 本文件 `SESSION_HANDOFF_2026-12-10_DSH.md` |
| Target environment | Windows / PowerShell 5.1（`;` 分隔命令）、Python 3.14.10；本机是 2026-12-09 20:16 从 GitHub 克隆的仓库副本 |
| Document completeness | Complete for this session；未完成/缺失项在 §8、§9 明列 |

---

## 1. 60-second continuation brief

- **Objective（当前主线）**：第一章 C3 的“更新后缓存修复决策”候选算法 DARP 已完成一次深度设计审阅；下一步是把审阅报告交给 Codex，对原 DARP 设计稿做一次“设计层修订”，而不是直接实现或替换 `single_round_fair`。
- **本会话的直接产出**：
  1. 对“删除李雅普诺夫是否明智”给出结论：**方向正确，但正确表述是“在本文工作负载与预算制度下无增量收益且超出范围”，不是“李雅普诺夫被证伪”**；
  2. 对 Codex 的 DARP 设计做 4 路只读审计 + 主审复算，得出 **5 个致命问题、14 个重要问题、10 个事实性错误**；
  3. 撰写完整审阅报告（含 P0/P1/P2 修订清单、自洽模型骨架、实验修订要求、给 Codex 的粘贴提示词）。
- **Current state（一句话）**：Git `0bb6f68`、工作区基本干净；未跟踪项包括项目根 `$null`、父级 `.agents/` 与父级 `$null`、DARP 设计稿、DARP 审阅报告、本 DSH 交接文件，以及**并行 Codex 会话**于 2026-12-10 08:44 新建的 `docs/Codex会话交接_2026-12-10_DARP设计与审阅.md`；DARP 设计稿与审阅报告均未入库；`single_round_fair` 仍是唯一已落盘主结果。
- **Next move**：用户把审阅报告交给 Codex → Codex 按报告 §11 的 P0 清单修订 `design/research/20261209_第一章_C3_DARP依赖感知修复组合模型设计.md` → 用户/DSH 复核修订稿 → 再决定是否进入只读运行期诊断，仍不建议直接实现。
- **Main uncertainty**：DARP 是否值得继续投入（核心瓶颈是“每轮 B̄ 只能容纳约 1 个动作”和“共享动作不能恢复 resp”）；以及第一章后续（C1–C4 制图、第四版正文、60 条人工复核、Stage B）如何排序。
- **Must preserve**：6 个 `v0.3.0` 冻结核心文件、`dataset/`、`exp_motivation/` 目录名与位置、`dataset/costs/repair_v2/`、`path_costs.csv`、`dataset/v1_long/`、`v1_long_v11/`、`v1_long_v12/`、`sim/results/v1_long_v11/`、`sim/results/v1_long_v12/`、`thesis/ch1/第一章_改后初稿_第三版.md`；不得代填 `dataset/labels/to_review.csv`；不得在上级 Git 根执行 `git add -A`。

---

## 2. 本会话的用户请求与边界

### 2.1 用户请求（按时间顺序）

| 序号 | 用户请求（摘要） | 会话响应/产出 |
|---:|---|---|
| 1 | `/session-resume`：理清当前毕业设计进度与上下文，要求“全方位理解、无细节丢失、无逻辑错乱” | 只读接管核验：Git、权威入口、结果文件、CRLF/缺失数据、open issues；输出接管摘要并等待授权 |
| 2 | “深度思考一下，删除李雅普诺夫算法是否是一个明智之举？” | 给出“是明智的，但需收窄表述”的判断：公平比较、预算不饱和、单向价格、v1.1 计算量优势、归档证据缺口 |
| 3 | “为什么这里李雅普诺夫的效果不好呢？帮我仔细分析一下吧” | 从预算维度、机制维度（λ≥λ0、零负债同序）、效用维度（快照/生存/backlog 已由 U(a) 处理）、边际价值（token_bucket 多修无增益）、v1.1 历史混淆五层解释 |
| 4 | 指向 `design/research/20261209_第一章_C3_DARP依赖感知修复组合模型设计.md`：深度分析 Codex 新算法模型是否合理、逻辑自洽；明确要求“不能只看表面”，可多开子智能体同步推进 | 启动 4 个只读子审计（`code-audit`、`math-audit`、`data-diagnostic`、`exp-audit`）+ 主审复算；输出五大致命问题、事实纠错、H1 证据评估与修正建议 |
| 5 | “把你的分析验证结论形成一个完整而详细的文档，我会交给 codex 据此进行优化迭代” | 新建 [DARP 审阅报告](../../../design/research/20261209_第一章_C3_DARP设计深度审阅与验证报告.md)（783 行），含 P0→P2 改写清单与 Codex 提示词 |
| 6 | `/session-resume`：完整而详细地记录当前会话内容，并注明会话来自 DSH | 新建本文件 |

### 2.2 本会话边界（继续有效）

- **只读分析**：没有运行仿真/测试/实验，没有执行 Git 写操作；
- **不改代码**：`sim/`、`dataset/`、`thesis/`、`sim/results/` 全部未修改；
- **不虚构数据**：所有数字均来自现有代码、JSON/CSV、只读复算；C/D 级估计在报告中标注；
- **不替作者填标签**：`dataset/labels/to_review.csv` 仍为作者本人所有；
- **不宣称 DARP 已验证**：原设计稿与审阅报告均明确“候选设计、未实现、未实验”。

---

## 3. 本会话的决策记录

| ID | 状态 | 决策/结论 | 依据 | 后果 |
|---|---|---|---|---|
| `S-01` | **Confirmed** | **维持“李雅普诺夫已归档、不写回主方法”的决定** | 公平化后 v2 无稳定优势（Gemma CPU +0.313pp 但 Holm p=1.0；Gemma GPU +0.10pp；gpt-oss −0.17pp；Qwen +0.03pp）；当前负载预算比仅 0.163–0.285，跨轮价格的核心前提（长期预算紧约束）不成立 | 第一章不再出现 Lyapunov；正确表述为“本文工作负载/预算制度下无增量收益”，不是“方法被证伪” |
| `S-02` | **Confirmed** | **DARP 当前版本不自洽、不可实施，不能替换 `single_round_fair`** | 审阅报告 F-01–F-05：共享动作不能恢复 resp；B̄ 装不下多响应计划；毛目标不是净收益 MCKP 的推广；价值模型丢失时间/负载项；执行层无计划级原子语义 | 报告交给 Codex 做“设计修订”，不直接实现；先诊断后决定去留 |
| `S-03` | **Confirmed** | **DARP 审阅报告是本会话的核心交付物** | 用户第六轮明确要求交给 Codex 迭代 | 文件路径：`design/research/20261209_第一章_C3_DARP设计深度审阅与验证报告.md` |
| `S-04` | **Confirmed** | **DARP 设计稿中的事实性错误必须修正** | `301` 是 `shared_rag_bundles.json` 的 MANIFEST 行数，真实 `bundle_count=18`；`40` 是 eval-only `cluster_id` 去重数，不是在线簇；§2.2 统计来自 v0.9.0（3,000 请求/40 事件），不是 v1.2（15,000 请求/流、200 更新/流） | Codex 修订时必须重写 §2.2 并标注来源 |
| `S-05` | **Confirmed** | **统计口径修正**：`n_test_seeds=3` 实为 3 条测试流、单 seed；交接中“30 分钟突峰 +0.87pp”精确口径是 `all_non_placebo`，不是 `burst_only` | `run_v1_long_benchmarks.py:902` 的 `n_test_seeds=len(rows)`；`SimConfig.seed=42`；`c3_post_update_30m_block_bootstrap` 的键名 | 论文/答辩中不得写“3 个种子”；引用窗口指标必须写子集名 |
| `S-06` | **Proposed** | **先做只读运行期诊断，再决定 DARP 去留**：导出每轮 `stale_entries` 与共享动作可行性，若 `k≥2` 完整计划在 B̄ 下可行的更新比例接近 0，则将 DARP 记录为结构性负结果 | 报告 §9.5；当前成本结构下 B̄ 只够约 1 个动作 | 未获用户授权前不执行该诊断 |
| `S-07` | **Open** | 是否继续投入 DARP、是否改变预算制度（B̄ → 跨轮/B_max）、是否把共享前缀价值归到 C2、是否补多 seed/重跑 | 报告 §12 | 需作者/导师确认 |
| `S-08` | **Open** | 本交接文件是否要成为项目 README 的“最新交接入口” | 当前 README 仍指向 2026-12-09 的 `SESSION_HANDOFF.md` | 未获授权前不修改 README/旧交接 |

---

## 4. 本会话已完成的工作与证据

| ID | 工作 | 产出/位置 | 核验方式 |
|---|---|---|---|
| `SW-01` | 只读接管核验 | 接管摘要（聊天记录） | `git rev-parse/status/log`、文件存在性、JSON 字段抽检、静态哈希复算 |
| `SW-02` | Lyapunov 复盘 | 分析结论（聊天记录） | 用 v12_clean C3 结果、v11 结果、归档控制器/备忘、`repair_v2_summary.json` 复算 |
| `SW-03` | DARP 设计审计 | 4 个子审计结论 + 主审结论 | `code-audit`、`math-audit`、`data-diagnostic`、`exp-audit` 并行只读审计；主审复算预算/成本/静态统计 |
| `SW-04` | 撰写 DARP 审阅报告 | [design/research/20261209_第一章_C3_DARP设计深度审阅与验证报告.md](../../../design/research/20261209_第一章_C3_DARP设计深度审阅与验证报告.md)（783 行） | 文件已落盘；包含 F/I/D 编号、复算表、P0→P2 清单、Codex 提示词 |
| `SW-05` | 记录本会话 | 本文件 | 2026-12-10 08:42 落盘 |

### 4.1 本会话未验证/未执行的项（必须明示）

- **未重跑 7 项核验**（`verify.py --all`、v11/v12 校验、单测、`--validate-queue`）；因此不能声称“当前全绿”。
- 静态检查显示本机 CRLF 会导致 5/6 冻结文本文件的工作区 SHA-256 与 `verify.py` 硬编码 LF 哈希不符（git blob 哈希与期望一致，内容未损）；另 v11/v12 大体积生成数据不在本机，相关校验无法直接通过。
- 未运行 DARP 或任何仿真；所有 DARP 收益/可行性判断是设计层与算术推导，不是实测。
- 未修改旧 `SESSION_HANDOFF.md`、`README.md`、任何代码或结果。

---

## 5. 当前仓库与工作区状态（2026-12-10 08:42 核验）

### 5.1 Git

- 上级仓库根：`C:\workspace\2026Spring2Winter`；项目目录：`MasterGraduationProject/`。
- Branch `main`，HEAD `0bb6f68`（2026-12-09 17:13:31 +0800）；`main == origin/main`（本地 remote-tracking，未 fetch 复核远端最新）。
- 项目级 `git status --short`：
  - `?? ../$null`（上级仓库根的空文件）
  - `?? ../.agents/`（上级目录技能库，本 DSH 会话使用）
  - `?? $null`（项目根的 133 字节 SSH 报错残留：`114.212.131.71` 的 `choose_kex: unsupported KEX method sntrup761x25519-sha512@openssh.com`）
  - `?? design/research/20261209_第一章_C3_DARP依赖感知修复组合模型设计.md`（用户/Codex 在会话中给出的设计稿；本会话未修改）
  - `?? design/research/20261209_第一章_C3_DARP设计深度审阅与验证报告.md`（本会话新建）
- 本文件写入后新增：`?? SESSION_HANDOFF_2026-12-10_DSH.md`。
- 旧 `SESSION_HANDOFF.md` 仍为未修改的 2026-12-09 版本（39,727 bytes）。

### 5.2 关键文件与结果

| 路径 | 状态/说明 |
|---|---|
| `sim/results/v1_long_v12_clean/summary_report.json` | 存在；`total_runs=213`、`lock_sha256=1a4e8265…36bb`、3 条流 `v1_test_4..6` |
| `sim/results/v1_long_v12_clean/preregistered_lock.json` | 存在；`protocol=v12`、`operational_compression=1.0`、`c3_main_policy=single_round_fair` |
| `sim/results/v1_long_v12_clean/summary_tables.csv` | 存在；C3 逐流明细（含 `rep_local/rep_full/rep_drop`） |
| `sim/results/v1_long_v12_clean/all_metrics_raw.jsonl` | **不存在**（被 `.gitignore` 排除） |
| `sim/results/v1_long_v12/` | **不存在**；交接所称 232 组 Lyapunov 公平对照原始结果无法本机复核 |
| `sim/results/v1_long_v11/summary_report.json` | 存在；`total_runs=232`、含 `lyapunov_mckp`（v1）与旧基线 |
| `dataset/v1_long_v12/` | 只有 6 个元文件（MANIFEST/REGIME_SPEC/SCHEMA_CONTRACT/update_fanout_audit/build/verify）；流/更新/快照/文档缺失 |
| `dataset/v1_long_v11/` | 只有 6 个元文件；流文件缺失 |
| `dataset/v1_long/` | 本地可读：4 流 × 15,000 请求、200 更新/流、8 快照；用于本次只读代理诊断 |
| `dataset/events/request_stream.jsonl` | 本地可读：v0.9.0 冻结 3,000 请求 / 40 事件 |
| `thesis/ch1/第一章_改后初稿_第三版.md` | 未修改；仍为 12-04 历史稿 |
| `thesis/ch1/第一章_改后初稿_第四版.md` | **不存在** |
| `design/current/第一章_最新方案设计定稿_2026-12-09.md` | 未修改；现行权威设计 |
| `design/research/20261209_第一章_C3_DARP依赖感知修复组合模型设计.md` | 未修改；36,250 bytes / 952 行；候选设计，未实现 |
| `SESSION_HANDOFF.md`（旧） | 未修改；2026-12-09 版本 |
| `docs/Codex会话交接_2026-12-10_DARP设计与审阅.md` | 并行 Codex 会话于 2026-12-10 08:44 新建（33,005 bytes / 385 行）；来源为 Codex，非 DSH 产物；与 DSH 本交接并存，不应混用 |

### 5.3 环境事实

- 本机为 2026-12-09 20:16 的新克隆；原交接文档记录原机路径为 `q:\...`，本机为 `C:\...`。
- Windows `core.autocrlf=true`：文本文件工作区为 CRLF；MANIFEST/verify 的期望 SHA-256 为 LF 版本。因此 `verify.py --all` 直接运行预计会报冻结主干哈希漂移（内容未损，属环境问题）。
- `n_test_seeds=3` 是流级行数，不是种子数；C3 单 seed=42。详见 §6.3。
- `gpu3090` / `gpu02` 远程服务状态本机无法核实；Stage B 仍为外部暂停状态。

---

## 6. 本会话的关键分析结论

### 6.1 为什么“删除李雅普诺夫”是明智的——完整结论

**总判断**：维持删除。正确表述是“该机制在本文工作负载与预算制度下没有可测增量收益，且其理论前提（长期预算紧约束）不在本章范围内”；不应写成“李雅普诺夫方法被证伪”。

支撑结论的五层理由：

1. **比较程序先公平化再裁决**：公平基线 `single_round_fair` / `token_bucket_fair` 与 `lyapunov_mckp_v2` 共享同一 `U_i(a)`、同一墙钟预算速率、同一 `B_max`、同一 `pending_reserved` 扣法、同一精确 MCKP、同一 `preemptible_idle`；§6.3 预注册唯一主终点 `slo_goodput_rps` + Holm + 固定次要指标。v2 的“主终点打平或落败 → 虚拟队列降为消融”规则被事先写死。
2. **差距量级不足以支撑一套跨期状态**：归档 README 记录 Gemma CPU `70.018%` vs `single 69.705%`、`token 69.680%`（Holm `p=1.0`；30m 突峰 −0.035/−0.114pp）；Gemma GPU `61.840%` vs `61.740%`（`p=1.0`）；gpt-oss `56.976%` 低于 single `57.146%`；Qwen `55.713%` vs `55.687%`（`p=1.0`）。最大相对增益 <0.5%。
3. **机制前提在当前负载不成立**：v12_clean 中 `single_round_fair` 预算比仅 **0.163–0.285**；Gemma CPU 后台花费 341.8s / 允许预算约 1,470s = 23%；预算敏感扫描 α=0.30 与 0.40 两档，`single_round_fair` 后台总花费完全相同（341.767s），说明每轮硬上限并不I型绑定。“跨轮价格”在长期预算不紧的负载中没有可分配对象。
4. **价格机制是单向惩罚**：v2 目标 `V·U − λ_t·c`，`λ_t = λ0 + Z/R_max ≥ λ0`，锁定的 `V=λ0=0.25`。零负债时目标化为 `0.25(U−c)`，与公平基线 `U−c` 同序；负债时只会让成本更贵，**不存在任何状态让 v2 比基线更愿意修复**。想实现“安静期便宜、攒着用”，必须允许 λ 低于 λ0（或 V > λ0），当前实现没有。
5. **边际修复价值已饱和**：`token_bucket_fair` 比 `single_round_fair` 多花 23.1%/5.8%/7.1%/61.8% 算力、多修 15–60% 条目，`slo_goodput_rps` 不变或略降（Qwen 丢弃 3.7→9.3）；`full_regen_all` 641 条/2.4–2.7×预算，3/4 配置 goodput 低于 65 条基线。覆盖增加不再带来 goodput。

**历史混淆（v1.1）**：`v1_long_v11` 的 232 组结果显示 `lyapunov_mckp`（v1）预算比 0.971、后台 1400.4s，对比 `single_round_mckp` 0.292/420.6s、`token_bucket_fixed` 0.465/671.3s；goodput 0.3804 vs 0.3775/0.3776。v1 的“显著领先”主要来自**多花 3.3 倍算力 + 旧效用底噪/预算口径/25× 压缩**，公平化后消失。

**证据缺口（需记录）**：
- v12 的 232 组公平对照原始 JSON 被 `.gitignore` 排除且本机不存在，E-04 只能引用归档 README/交接复述；
- v1.1 的 232 组本地可查，不能与“v12 232 组”混为一谈；
- 若答辩要证明“公平比较”，需从原机恢复 v12 原始 JSON 或至少保存关键对比表到归档。

### 6.2 DARP 审阅的核心结论（详见审阅报告）

**总判定**：问题动机合理（当前 C3 独立条目模型确实不建模共享依赖），局部 ILP 可读，但当前版本端到端不自洽、不可实施；不能进入实现，不能替换 `single_round_fair`。

五个致命问题：

| 编号 | 问题 | 关键证据/量化 |
|---|---|---|
| F-01 | 共享动作不能单独恢复响应；§5.4 与 §7 自相矛盾 | resp 命中只由自身 `known_stale/suspended/snapshot/permission` 决定（`online_cluster.py:284-300`）；`known_stale` 只有 action=1/2 COMMIT 才清零（`c4_queue_and_runner.py:2315-2369`）；可共享的 RAG+ACT 只占 **36.3%/12.0%/7.5%/0.7%**，LLM 占 **63.7–99.3%**，每条响应仍需各付一次；原稿 §7 的 `{refresh_bundle(B)}` 单独恢复 R1/R2 违反 §5.4 与 RQ2 |
| F-02 | 每轮 B̄ 装不下“覆盖 ≥2 条响应”的计划；B 未定义 | B̄ = 7,352/5,305/8,474/82,712 ms；2 条响应 + 共享前缀最小成本 10,127/8,418/13,788/147,162 ms，为 B̄ 的 **1.38–1.78 倍**；即使前缀免费，2×LLM 也大于 B̄；若改用 B_max，则属 `token_bucket_fair` 预算制度且 3/4 剖面无额外容量 |
| F-03 | 毛价值目标不是当前净收益 MCKP 的推广 | `single_round_fair` 最大化 `Σ(U−c)`，`gain≤0` 弃修；DARP 最大化 `Σw`（毛），成本仅在约束；§5.7“退化为 MCKP”不成立；会修负净收益项；`DARP-no-sharing` 同时改变目标/价值/计划空间/去重，消融不可归因 |
| F-04 | `w=b·q·s` 丢失完工、快照、积压、生存、负载项 | 当前 `U` 含 `bg_backlog`、快照硬归零、`exp(−upd_rate·est_complete)`、`h_eff/horizon`、`w_slo`；Qwen 仅生存+horizon 折扣约 9.1%，叠加实测 `llm_queue_wait≈175s` 约 21% 高估 |
| F-05 | 执行层无计划级原子预留/提交；H2 不可证伪 | `_BgJob` 单 entry/单 action；三账本按 job；无跨 job 依赖/计划状态；COMMIT 逐响应；当前不存在“上游刷新即恢复”路径；若按 §7 实现，反而制造 H2 要防止的假恢复 |

**重要问题**：14 项（I-01–I-14），包括：v0.9.0/v1.2 口径混用、共享覆盖未做运行期诊断、覆盖→goodput 饱和、3 条流单 seed 统计功效不足、消融缺同目标/同花费对照、指标未实现、风险下界无校准、greedy 对 AND 计划不完备、复杂度声明不实、K 剪枝丢共享协同、成本分解歧义、C2/C3 归属与双计风险、计划级浪费指标缺失、毛目标下“无共享回退”不发生。

**事实性错误**（详见报告 §6）：
- `301` 是 MANIFEST 行数，真实 `bundle_count=18`；
- `40 在线簇` 实为 eval-only `cluster_id` 去重数；同一 3000 流在线实算约 181 簇；
- §2.2 统计来自 v0.9.0（3,000 请求/40 事件），不是 v1.2；
- `0.2589` 是构造期离线“同域任务两两 observed chunk Jaccard”，不是请求级共享率；
- `plan_id` 与缓存 `plan_pool` 键 `(domain, query_pattern)` 是两套命名空间；
- v12 的 streams/updates/snapshots/docs 与 232 组原始结果均不在本机。

**H1（共享覆盖带来收益）判定：偏弱**：
- v1_long 只读代理：800 次更新中只有 **12 次（1.5%）** 改到 bundle chunk；跨 task act 共享约 **6%**；task 级共享前缀节省上界约 **Gemma GPU 1.93%、Gemma CPU 3.16%、gpt-oss 1.21%、Qwen 0.12%**；折算成“多恢复的响应”约 **0.5–1.4 条/15,000 请求流**（Gemma），Qwen <0.1；
- 现有 C3 结果：`full_regen_all` 641 条/2.4–2.7×预算，3/4 配置 goodput 低于 65 条 `single_round_fair`；`token_bucket_fair` 多花 23–62% 算力无 goodput 增益；
- MDE：3 条流单 seed，全流 `single vs lazy` mean_diff=0.000573 rps、CI[−0.00022,0.001111]、p_holm=1.0；窗口族约 0.5–0.7pp；DARP 合理上限约 +0.00004 rps，低于 MDE 1–1.5 个数量级（C 级推导）。

**自洽修订方向（报告 §8）**：
1. 计划必须含**恰好一个响应级 LLM 动作**（`patch_resp` 或 `full_regen`）；refresh/recompute/rebind 只能作为共享前缀；
2. 目标改净收益或显式声明毛目标与主终点的差异；
3. 必须钉死预算制度（B̄ / B_max / 跨轮）；若 B̄，多响应计划不可行需正面写出；
4. 价值模型复用 `estimate_action_utility_ms`（含 backlog/next_snap/survival/horizon/w_slo）；
5. 执行层二选一：实现计划级原子语义，或放弃“完整计划覆盖”；
6. 实验采用因子化对照（目标 × 共享 × 闭包 × 预算制度），加 `single_round_gross`、`DARP-net`、`matched-spend`、`cost-credit-reverted`；
7. 先做 §9.5 只读运行期诊断，再决定去留。

**建议路线**：当前不实现、不替换主线。先把审阅报告交给 Codex 修订设计稿；修订稿通过 P0 验收后，再做只读运行期诊断（go/no-go）。若诊断显示 `k≥2` 计划在 B̄ 下接近不可行、可执行共享率极低，则 DARP 记录为结构性负结果，保留 `single_round_fair`。

### 6.3 本会话修正的统计口径（重要，后续论文/答辩必须遵守）

- `summary_report.json` 的 `n_test_seeds` 实为**流级行数**（`run_v1_long_benchmarks.py:902` 的 `len(rows)`），C3 是 3 条测试流、单 seed（`SimConfig.seed=42`）。不能写成“3 个随机种子”。
- 交接/定稿中“30 分钟突峰窗口 +0.87pp”的精确口径是 `c3_post_update_30m_block_bootstrap` 的 **`all_non_placebo`**；`burst_only` 是预注册次族（Gemma CPU single vs lazy：+0.7945pp、`p=0.031`、primary-family Holm `p=0.124`）。引用必须写子集名。
- v1.1 的 232 runs 与 v12_clean 的 213 runs 是不同协议/结果：v11 本地可查；v12 的 232 组（含 lyapunov v2）本机不存在；不要混写。
- v12 clean 的 `budget_ratio`：Gemma CPU 0.2313、Gemma GPU 0.2674、gpt-oss 0.2846、Qwen 0.1629；`single_round_fair` 后台花费 341.8/285.1/484.7/2707.8 s；修复 65.0/63.7/67.0/33.7 条（3 流均值）。

---

## 7. 锁定决策、冻结路径与红线（继续有效）

### 7.1 已确认/已取代

- `K-01` C1 零泄漏在线分簇 + 风险门控；`K-02` C2 AND-OR 路径集合 + MILP 参照；`K-03` `REQ_FINISH` 因果写回与 CAS；`K-04` `1×` 真实时间轴 + `D_SLO=1.5×T0_p50`；`K-05` `preemptible_idle` 三账本与 fail-closed；`K-07` 主策略 `single_round_fair`；`K-08` 第三版冻结、第四版另起——以上继续有效。
- `K-06` 李雅普诺夫：已归档并从主方法摘除；本会话确认维持，不得写回主方法。
- `K-09` Stage B（RTX 3090 异构改写）仍为外部暂停；本会话未触碰。
- `K-10` 旧交接的“双显著”表述继续作废。

### 7.2 冻结路径（不得修改/覆盖）

- 6 个 `v0.3.0` 冻结核心文件；
- `dataset/`、`exp_motivation/` 的目录名与位置；
- `dataset/costs/repair_v2/`、`dataset/costs/path_costs.csv`；
- `dataset/v1_long/`、`dataset/v1_long_v11/`、`dataset/v1_long_v12/`；
- `sim/results/v1_long_v11/`、`sim/results/v1_long_v12/`、`sim/results/v1_long_v12_clean/`；
- `thesis/ch1/第一章_改后初稿_第三版.md`；
- `dataset/labels/to_review.csv`（仅作者本人填写）。

### 7.3 红线

- `sim/` 在线路径严禁读取 `eval_only` 字段；
- 第一章不引入 `single-flight`；Stage B 不混入 C3 主表；
- 严禁代填 `to_review.csv`；严禁在上级 Git 根执行 `git add -A`；
- 不写明文密钥；默认纯 Markdown/文本，不自动创建 HTML 页面；
- 不改既有 `v1_long_v12_clean` 结果与锁定文件；DARP 若未来实验，必须新建独立协议与 `out_dir`。

---

## 8. 交接文档与当前状态的冲突/过时项（必须记录，不可静默合并）

| ID | 冲突/过时项 | 当前事实 | 影响/处理 |
|---|---|---|---|
| `C-01` | 旧交接的 Repository state 写 `eb485ef` + 大量未提交 | 实际 HEAD `0bb6f68`（2026-12-09 17:13），工作区除未跟踪文件外干净 | 旧交接的 Git 优先项 #1 实际已由该提交关闭；需用户确认该提交为正式基线 |
| `C-02` | 旧交接称“7 项核验全绿” | 本机未重跑；CRLF 导致 5/6 冻结文本文件工作区哈希与期望 LF 哈希不符；v11/v12 生成数据缺失 | 旧结论只在原机成立；本机若要复核，需 `core.autocrlf=false` 重检出 + 重建/拷贝数据，耗时不低 |
| `C-03` | 旧交接/归档引用 `sim/results/v1_long_v12/summary_report.json`（232 组、E-04 依据） | 该目录本机与仓库均不存在（`.gitignore` 排除） | E-04 原始证据无法本机复核；答辩前应从原机恢复或至少保存对比表到归档 |
| `C-04` | 旧交接称 `W-05` 落盘 4 个文件 | 实际 3 个：`preregistered_lock.json`、`summary_report.json`、`summary_tables.csv`；`all_metrics_raw.jsonl` 被 `.gitignore` 排除且不存在 | 复现说明中要如实写 |
| `C-05` | “60 条人工复核”被描述为“填 `to_review.csv`” | `to_review.csv` 已有 60 行程序谓词（`predicate_safe` 等），无人工判定列；HEAD blob 哈希与 MANIFEST 一致（磁盘差异仅 CRLF） | 人工复核结果的落盘格式需用户确认（新增列/单独统计表/README 统计） |
| `C-06` | 旧交接/定稿的“30 分钟突峰窗口”表述 | `+0.87pp` 对应 `all_non_placebo`，不是 `burst_only`；`burst_only` 的 primary-family Holm p=0.124 | 引用时必须写子集名 |
| `C-07` | 旧交接“232 组 v12” | `v1_long_v11` 的 232 组本地可查；`v12` 的 232 组原始结果缺失；`v12_clean` 是 213 组 | 不得把 v11 232 与 v12 232 混写；也不得把 v12 232 当作已复核 |
| `C-08` | 旧交接“n_test_seeds=3” | 实为 3 条流、单 seed；`n_test_seeds` 是流级行数 | 论文中不得写“3 个种子” |
| `C-09` | 仓库根 `$null`（133 B）与上级根 `$null`、上级 `.agents/` | 均为未跟踪残留；项目 `$null` 内容是 3090 SSH KEX 报错 | 建议清理或加入 ignore，但属写操作，需授权 |
| `C-10` | 旧交接“本机路径 q:\...” | 本机为 `C:\...`，且是 2026-12-09 20:16 新克隆 | 远程 `gpu3090`/`gpu02` 状态无法本机核实；Stage B 仍按外部暂停处理 |
| `C-11` | 并行 Codex 交接文件 | 2026-12-10 08:44 出现 `docs/Codex会话交接_2026-12-10_DARP设计与审阅.md`（385 行，来源 Codex，非 DSH 产物）；该文件接受 DSH 报告 F/I/D 的主要结论，但对部分表述做了收窄（如 F-04“系统性高估”标为风险而非已证事实、F-05 可退回动作级、覆盖→goodput 非“完全堵死”） | 两个交接来源不同、并存，不可混用；本文件只记录 DSH 会话；后续接手应分别标注来源。若需统一主入口/合并策略，由用户决定，不擅自改动 Codex 文件 |

---

## 9. 未决问题与优先确认项

| 优先级 | 问题/缺失事实 | 为什么影响工作 | 默认/当前状态 |
|---:|---|---|---|
| 1 | **DARP 是否继续投入？** 按报告结论，当前版本不可实施；是改为结构性负结果、按修正版重新设计，还是暂停该方向？ | 决定 C3 是否还要投入实现/实验资源；也决定 Codex 修订稿的定位 | 暂不实现；先按报告修订设计稿 |
| 2 | **DARP 的预算制度**：保持 B̄（每轮约 1 个动作，多响应计划不可行）、改用 B_max/跨轮、还是把“何时执行”升级为核心变量？ | 直接决定 DARP 是否存在、实验是否可预注册 | 报告建议先做 go/no-go 诊断；不擅自改协议 |
| 3 | **共享前缀价值归属 C2 还是 C3**：刷新 RAG Bundle 是 C2 对象维护；若不计入 C3 恢复覆盖，DARP 的核心价值是否仍成立？ | 影响第一章贡献归因与 C2/C3 边界 | 报告要求修订时明确边界，避免双计 |
| 4 | **人工复核 60 条标签**：何时做、结果落到哪里（新增列/单独 CSV/统计表）？ | 影响第四版正文的一致率/κ 统计 | 作者本人完成；Agent 不代填 |
| 5 | **第一章何时恢复制图/第四版**：DARP 审阅是否插队？ | 影响论文主线的进度 | 本会话未推进；优先级待用户定 |
| 6 | **Git 基线/卫生**：`0bb6f68` 是否作为正式基线？两个 `$null` 与父级 `.agents/`、以及新增的 DARP 设计稿/审阅报告/本交接文件如何处置（提交/忽略/保留）？ | 影响工作区收口与后续协作 | 不擅自 `git add`/`commit`；等待用户指定 |
| 7 | **本交接文件是否设为 README 的最新入口** | 否则未来会话可能仍先读 2026-12-09 旧交接 | 未修改 README；如需要可另做小范围索引更新 |
| 8 | **Stage B（3090）** | 旧交接仍为 `ImagePullBackOff` 暂停；本机无法核实 | 按默认暂缓，不阻塞第一章主线 |
| 9 | **两份 2026-12-10 交接并存**：本 DSH 文件与并行 Codex 的 `docs/Codex会话交接_2026-12-10_DARP设计与审阅.md`；哪份作为 README 主入口，是否合并？ | 两份来源不同、对部分表述宽严不同；若无人指定，未来接手可能选错 | 暂不改 README/旧交接；本文件与 Codex 文件均保留原样，等待用户指定 |

---

## 10. 下一步建议（按优先级，含验收标准）

| 顺序 | 动作 | 预期产出 | 验收标准 | 依赖/负责人 |
|---:|---|---|---|---|
| 1 | 把 [DARP 审阅报告](../../../design/research/20261209_第一章_C3_DARP设计深度审阅与验证报告.md) 交给 Codex，按 §11 P0 清单修订 DARP 设计稿 | 修订版 `design/research/...DARP...md`（或明确的修订副本） | P0 验收清单全部勾选；不得再出现“refresh 单独恢复多条响应”“50% 节省”“退化为 MCKP”等错误主张；所有数字标来源；未解决项单列 | 用户 + Codex |
| 2 | DSH/作者复核 Codex 修订稿 | 复核意见/是否通过 | 报告 F-01–F-05 全部有正面回应；事实错误 D-01–D-10 全部修正；实验设计满足 §9 | DSH + 用户 |
| 3 | 若仍要推进 DARP：先做只读运行期诊断（§9.5） | 每轮 `stale_entries` 导出与共享可行性统计 | 能回答：`k≥2` 完整计划在 B̄ 下可行的更新比例；可执行共享率；共享前缀节省分布 | 需新增只读导出代码，须用户授权 |
| 4 | 根据诊断决定：DARP 作为主方法候选 / 结构性负结果 / 暂停 | 决策记录 + 更新设计稿/归档 | 决策有数据依据；不覆盖 `single_round_fair` 主结果 | 用户 + DSH |
| 5 | 回到第一章主线：基于 `v1_long_v12_clean` 生成 C1–C4 正式图表；撰写第四版正文 | 图表 + 第四版 | 数值与 `summary_report.json` 一致；无 Lyapunov/在线 LP/双价格残余；符合 AGENTS.md | DSH + 用户 |
| 6 | 作者完成 `to_review.csv` 60 条人工复核并产出一致率；决定 Stage B 去留 | 标签结果/一致率；Stage B 决策 | 作者本人完成；正文可引用 | 用户 |
| 7 | Git 工作区收口：决定新增文件/残留文件如何提交或忽略 | 干净的提交边界 | 用户指定的路径/提交策略；不执行 `git add -A` | 用户 |

**本会话不建议的下一个动作**：不要直接实现 DARP、不要直接替换 `single_round_fair`、不要为了让 DARP“看起来有效”而改变预算口径或主终点。

---

## 11. 本会话主题覆盖表

| 主题 | 结论 | 记录位置 |
|---|---|---|
| 接管核验（DSH 会话） | 完成只读核验；当前 HEAD `0bb6f68`，工作区基本干净 | §5；接管摘要（聊天记录） |
| “删除李雅普诺夫是否明智” | 维持删除；正确表述为“本文负载/预算制度下无增量收益，超出范围”，不是“方法被证伪” | §6.1 |
| “为什么李雅普诺夫效果不好” | 预算不饱和、价格单向、效用已含时间价值、边际修复饱和、v1.1 计算量/口径混淆 | §6.1 |
| DARP 深度审阅 | 5 致命、14 重要、10 事实错误；H1 偏弱；不可实施/不可替换主线 | §6.2；审阅报告 |
| DARP 事实纠错 | 301→18；40 eval-only；v0.9.0 vs v1.2；0.2589 语义；plan_id 命名空间 | §6.2；审阅报告 §6 |
| 统计口径修正 | `n_test_seeds` 实为流数；`all_non_placebo` vs `burst_only`；v11 232 vs v12 232/213 | §6.3；§8 |
| 审阅报告交付 | 783 行，含 P0→P2 清单与 Codex 提示词 | [报告](../../../design/research/20261209_第一章_C3_DARP设计深度审阅与验证报告.md) |
| 本会话记录 | 本文件（注明会话来自 DSH） | 本文件 |

---

## 12. 证据与权威来源索引（本会话新增/使用）

| ID | 来源 | 角色 | 位置 |
|---|---|---|---|
| `SH-01` | 本会话记录 | 当前 DSH 会话交接 | `SESSION_HANDOFF_2026-12-10_DSH.md`（本文件） |
| `SH-02` | 上一会话/项目交接 | 历史权威快照（2026-12-09） | [SESSION_HANDOFF.md](../../../SESSION_HANDOFF.md)（未修改） |
| `SH-03` | DARP 审阅报告 | 本会话核心交付物 | [design/research/20261209_第一章_C3_DARP设计深度审阅与验证报告.md](../../../design/research/20261209_第一章_C3_DARP设计深度审阅与验证报告.md) |
| `SH-04` | DARP 原设计稿（Codex） | 待 Codex 修订对象 | [design/research/20261209_第一章_C3_DARP依赖感知修复组合模型设计.md](../../../design/research/20261209_第一章_C3_DARP依赖感知修复组合模型设计.md)（未修改） |
| `SH-05` | 第一章现行权威设计 | C1–C4 定稿 | [design/current/第一章_最新方案设计定稿_2026-12-09.md](../../../design/current/第一章_最新方案设计定稿_2026-12-09.md) |
| `SH-06` | 主结果 | C3 唯一权威结果 | [sim/results/v1_long_v12_clean/summary_report.json](../../../sim/results/v1_long_v12_clean/summary_report.json)、[summary_tables.csv](../../../sim/results/v1_long_v12_clean/summary_tables.csv)、[preregistered_lock.json](../../../sim/results/v1_long_v12_clean/preregistered_lock.json) |
| `SH-07` | v1.1 结果（本机可查） | 历史对照/232 runs | [sim/results/v1_long_v11/summary_report.json](../../../sim/results/v1_long_v11/summary_report.json) |
| `SH-08` | v12 元数据 | 数据集规模/扇出（无流文件） | [dataset/v1_long_v12/MANIFEST.json](../../../dataset/v1_long_v12/MANIFEST.json)、[REGIME_SPEC.json](../../../dataset/v1_long_v12/REGIME_SPEC.json)、[update_fanout_audit.json](../../../dataset/v1_long_v12/update_fanout_audit.json) |
| `SH-09` | 冻结/成本数据 | 静态统计与成本剖面 | `dataset/events/*`、`dataset/v1_long/*`、`dataset/costs/repair_v2/repair_v2_summary.json` |
| `SH-10` | 论文第三版 | 历史快照（未修改） | [thesis/ch1/第一章_改后初稿_第三版.md](../../../thesis/archive/第一章_改后初稿_第三版.md) |
| `SH-11` | Lyapunov 归档 | 历史代码/文档 | `design/archive/lyapunov_2026-12-09/`、`sim/archive/lyapunov_controllers.py` |
| `SH-12` | 旧交接警示 | 2026-12-08 交接（已被 12-09 替代） | [docs/毕设交接_2026-12-08.md](../../archive/handoffs/毕设交接_2026-12-08.md) |
| `SH-13` | 并行 Codex 会话交接 | 另一 Agent（Codex）的会话记录，不是 DSH 产物；与 `SH-01` 并存 | [docs/Codex会话交接_2026-12-10_DARP设计与审阅.md](Codex会话交接_2026-12-10_DARP设计与审阅.md) |

---

## 13. 重新接手时的只读核验命令（建议）

```powershell
# 在 MasterGraduationProject 目录
git rev-parse --show-toplevel
git branch --show-current
git log -1 --format="%H | %ad | %s" --date=iso
git status --short

# 关键文件存在性
Get-Item SESSION_HANDOFF.md, SESSION_HANDOFF_2026-12-10_DSH.md,
        design\current\第一章_最新方案设计定稿_2026-12-09.md,
        sim\results\v1_long_v12_clean\summary_report.json,
        sim\results\v1_long_v12_clean\preregistered_lock.json,
        design\research\20261209_第一章_C3_DARP设计深度审阅与验证报告.md,
        design\research\20261209_第一章_C3_DARP依赖感知修复组合模型设计.md |
    Select-Object Name,Length,LastWriteTime

# 结果与数据集状态
Get-ChildItem sim\results -Directory
Get-ChildItem dataset\v1_long_v12
```

**不要**在本机运行 `verify.py --all` 后直接宣称“全绿”：本机 CRLF 会导致冻结文本哈希漂移，且 v11/v12 生成数据缺失；需先修正换行/补齐数据，或明确标注为“未复核”。

---

## 14. 会话来源与 DSH 元信息

- **会话来源：DSH（DeepSeek Harness）**。本文件由 DSH 根代理 `lead` 在 2026-12-10 08:42（Asia/Shanghai）生成。
- 本会话调用了 4 个由 DSH 管理的只读子代理（`code-audit`、`math-audit`、`data-diagnostic`、`exp-audit`）并行审计；它们的输出被主审合并到审阅报告中。子代理均为只读任务，未修改文件、未运行仿真/测试。
- DSH 提供的环境事实：当前 Web GUI `http://127.0.0.1:64041`；工作目录 `C:\workspace\2026Spring2Winter\MasterGraduationProject`；DSH 实现 checkout 位于宿主应用资源目录（与本项目无关）。
- 本会话没有暴露任何密钥、凭据、cookie 或私钥；没有执行破坏性文件/Git 操作。

---

## 15. 一句话总结

**本次 DSH 会话确认了“李雅普诺夫删除”方向正确但需收窄表述，并完成了对 Codex 的 DARP 设计的深度只读审阅：当前 DARP 因“共享动作不能恢复响应、B̄ 装不下多响应计划、毛目标非净收益 MCKP 的推广、价值模型丢失时间/负载项、执行层无计划原子语义”而不能进入实现；审阅报告已就绪，下一步是交给 Codex 按 P0 清单修订设计稿，先诊断后决定去留。**

另注：本会话进行期间，并行的 Codex 会话于 2026-12-10 08:44 新建了 `docs/Codex会话交接_2026-12-10_DARP设计与审阅.md`；该文件不是 DSH 产物，与本文并存，二者来源与部分表述宽严不同，不应混用。若需指定 README 主交接入口或合并策略，由用户决定。
