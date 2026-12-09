# 第一章仿真纠偏、公平基线与李雅普诺夫优化 — Codex Cowork Verdict

| Field | Value |
|---|---|
| **Date** | `2026-12-08`（持久化于 `2026-12-09`） |
| **Mode & Tier** | `critique-debate` + `fact-audit` · `2 rounds`（Round 1: 3 Codex tracks + Neutral Fact Auditor; Round 2: Chair + Theory convergence） |
| **Domain Profile** | Academic & Research / Streaming Agent Caching & Discrete-Event Simulation |
| **Target Scope** | `sim/`（`contracts.py`, `maintenance.py`, `c4_queue_and_runner.py`, `run_v1_long_benchmarks.py`）、`dataset/v1_long_v12/`、`thesis/ch1/` |
| **Models & Reasoning** | Antigravity Coordinator × Codex `deepseek-v4.1-flash` (`reasoning_effort=max`, `read-only` sandbox) |
| **Status** | `CONSENSUS` on D1/D3/D4/D5 · `RESOLVED (Demote Lyapunov v2 to Ablation)` on D2 |

---

## 1. Executive Verdict

**核心裁决**：对 `sim/results/v1_long_v11/` 的源码核查与跨轨道辩论证实，旧版 `v1_long_v11` 下李雅普诺夫策略表现不够稳健、且在 `Qwen3.8` 等模型上消耗高额算力却收益有限，根因并非单一公式参数问题，而是**三层结构性失真叠加**：
1. **环境因果与物理尺度失真**：前台请求未命中时的 `admit_resp` 写回被放在了**到达时刻**而非**完工时刻**（抹平了突峰小时内 `47.1%–49.6%` 间隔 $\le 6.2\text{ s}$ 的并发击穿）；`25×` 时间压缩把 `15–30 min` 高峰前抢修窗口压扁成 `30–100 s`；`D_SLO = 0.75 × no_cache_p50` 将 `Qwen3.8` 超时线拉高至 `696.14 s`；`preemptible_idle` 未在全局执行 `fg + bg <= K` 并发上限与待启动作废取消。
2. **基线预算不公平**：`token_bucket_fixed` 仅在非空更新轮次充能导致整场仅消耗 `45%–47%` 预算（而 `lyapunov_mckp` 消耗 `92%–97%`）；`single_round_mckp` 额外扣除了 `20%` 预留。
3. **效用与会计尺度错配**：`OnlineDemandEstimator` 含 `0.50` 常量底噪导致冷/低危条目乱花钱，且未计入动作预计完工时间 $C_i(a)$ 与日切存活概率；虚拟队列按更新事件次数而非墙钟时间推进，使非高峰期无法按真实流逝时间蓄水。

**纠偏与裁决路线**：启动追加式 **`v1_long_v12`（`48h / 15k 请求 / 200 更新 / 1×` 真实时间轴）**，统一物理 `D_SLO = 1.5 × T0_p50`（无排队全 miss P50），修齐 D1/D3/D4/D5 与公平基线后，在全新未见流 `v1_test_4..6` 上进行**公平同台对决（D2 决胜门）**：赢公平基线则保留动态定价为主方法，打平或落败则诚实降级为消融对比。

---

## 2. 辩论核实的关键事实与文稿冲突

| 编号 | 核实事实 / 冲突 | 源码与数据证据 | 处理决定 |
|---|---|---|---|
| `F-01` | 原交接文档 [毕设交接_2026-12-08.md](../../docs/毕设交接_2026-12-08.md) 第 5 行“全流与突峰双显著击败所有在线基线”表述过满 | `sim/results/v1_long_v11/summary_report.json`：`Gemma CPU` 突峰对 `token_bucket` `p=0.2106`；`gpt-oss` 对 `lazy` `p=0.745`；`Qwen` 对 `token_bucket` 显著负向 | 严禁继续引用该过度表述，全部数据以 JSON 落盘逐基线口径为准 |
| `F-02` | [第一章_改后初稿_第三版.md](../../thesis/ch1/第一章_改后初稿_第三版.md#L262-L279) 所写 `λ_resp·c_new` 双价格 + 降序截断与代码不符 | `sim/maintenance.py:212-276, 507-558` 实为算力影子定价 + 精确 MCKP DP | 升级第四版时必须让正文公式与最终代码实现 100% 一致 |
| `F-03` | 到达时刻同步写回抹平并发击穿（cache stampede） | `sim/c4_queue_and_runner.py:1848-1867`；重放统计突峰小时 task 级连续到达 `≤ 6.2 s` 占 `47.1%–49.6%` | 迁至 `REQ_FINISH` 写回并统一版本 CAS（第一章保持无 `single-flight`，留归第二章） |
| `F-04` | `D_SLO` 跨模型难度严重失真 | `sim/results/v1_long_v11/preregistered_lock.json`：`Qwen3.8` `D_SLO=696.14 s`（无排队 `74.11 s`，超限率仅 `0.64%`） | 改为 `D_SLO = 1.5 × T0_p50`（无排队全 miss P50） |
| `F-05` | 两大基线预算不公平 | `sim/maintenance.py:420-460`：`token_bucket_fixed` 仅在进 `plan_round` 的轮次充能；`single_round_mckp` 误乘 `(1 - 0.20)` | 修复墙钟充能与去预留扣减，与 `Lyapunov v2` 共用同一效用与精确 MCKP |

---

## 3. D1–D5 最终裁决表

| 议题 | 裁决状态 | 核心方案与约束 |
|---|---|---|
| **D1：因果写回与一/二章边界** | `CONSENSUS` | 前台未命中在 `REQ_FINISH` 执行版本校验写回（`snap_fresh` & `src_doc_vers == doc_sys_ver`）；第一章不引入在途请求合并（`single-flight`），明确留归第二章“路径承诺缓存”。 |
| **D2：公平基线与决胜门** | `DISPUTED（Empirical Gate）` | 构造与 `Lyapunov-MCKP v2` 共用统一效用 $U_i(a)$、墙钟预算速率 $\rho$ 与精确 MCKP 的公平强基线 `token_bucket_fair` 与 `single_round_fair`；在全新未见流 `v1_test_4..6` 决胜——赢则留主方法，平/输则降消融，绝不事后强补第二条队列。 |
| **D3：`1×` 真实时间轴与 `D_SLO`** | `CONSENSUS` | 新建追加式 `dataset/v1_long_v12/`（`48h / 15k 请求 / 200 更新 / 1×`，`v1_val_2` + `v1_test_4..6` + 夜间对照流），`D_SLO = 1.5 × T0_p50`，评估窗采用固定跨度分母。 |
| **D4：单虚拟队列与唯一主终点** | `CONSENSUS` | 全章保留 `slo_goodput_rps` 为唯一主终点；主方法保持单条墙钟预算队列（不引入双队列增加调参维度）。 |
| **D5：容量共享抢占与 Fail-Closed** | `CONSENSUS` | `preemptible_idle` 强制执行任意时刻 `active_fg + active_bg <= K`（前台满载时暂停后台，空出名额再恢复）；未开跑即失效的后台任务直接零开销取消；非代表与 `action=0` 失效条目立刻清理；`DatasetBundle` 缺文件直接报错不回退。 |
| **反 HARKing 红线** | `CONSENSUS` | 已查看过的 `v1_test_1..3` 严禁再用于确认性盲测；`dataset/v1_long_v11/`、`sim/results/v1_long_v11/` 与 6 个 `v0.3.0` 冻结核心保持字节级零变动。 |

---

## 4. Codex 两轮只读审计与闭环记录

1. **第 1 轮代码审计（`task-213`，`high` 推理力度）**：针对 `sim/contracts.py`、`sim/maintenance.py`、`sim/c4_queue_and_runner.py`、`sim/tests/test_sim_core.py` 提出 1 项 P0（`OnlineObservedRetriever` 版本/快照过滤）与 7 项 P1（`DatasetBundle` 文档隔离、`_commit_fg_response` 中 `plan/rag/act` 必须在 `ver_ok` 之后写回、`_PreemptiveBgScheduler` 纳入 `rag_running` 并发限制与 `fb_rag` 失败补足预留、`LyapunovMCKPControllerV2` 移除负向透支截断、`single_round_fair` 与密度排序对齐、剥离 `UPD` 中的 `origin_regime` 读取至 `OfflineEvaluator`）。上述有效问题均已在 `sim/` 修复，同时修复了在 `v1_val_2` 首跑时触发的 `LLMConcurrencyQueue` 并发槽位上限溢出 bug（改为固定容量槽位堆 + `FG_STAGE` 离散推进，并新增 `test_llm_queue_burst_never_exceeds_max_active`，`sim/tests` 22/22 与 `--validate-queue` 全数通过）。
2. **第 2 轮测试前终审（`task-384`，`medium` 推理力度）**：核验 `0 P0` 与 `7 P1`。针对直接影响测试的 5 项 P1 已全部闭环并重跑 `v1_val_2` 验证锁（`lock_sha256=34c65ce49c586cd3...`）：
   - `_PreemptiveBgScheduler.est_backlog_ms()` 补全 RAG 与 ACT 排队余量；
   - `DatasetBundle(v1_long_dir=...)` 严格 fail-closed 仅接受 `docs_v1_long.jsonl` 与 `query_embeddings_v1.npz`，移除 fallback；
   - `C4` 压缩倍率（`0.5x/1x/2x`）同步按倍率缩放 `budget_rate_ms_per_s` 与 `fixed_eval_window_s` 并保持原始秒快照边界，使所有公平基线在各倍率下的总预算口径一致；
   - `--lock-val` 默认禁止静默覆盖已有锁（须显式传 `--force`），`--run-test` 前置复算 `lock_sha256` 并校验 `protocol`/`dataset_dir`/`c3_policies`/`test_streams_untouched`；
   - Holm 多重比较族写入锁文件并覆盖全部基线（`lazy_ondemand`, `token_bucket_fair`, `single_round_fair`, `full_regen_all`, `always_local_repair`）。
3. **两项非 `v1_long_v12` 主路径范围边界记录（未触发，保持旧单测语义兼容）**：
   - `P1 #1`：`MGKPoolQueue.submit_bg` / `LLMConcurrencyQueue.submit_bg` 的遗留直调接口在 `preemptible_idle` 下使用独立堆；`v12` 全部经由 `_PreemptiveBgScheduler` 调度并强制执行 `fg + bg <= K`，旧直调行为仅用于遗留接口与 `test_bg_queue_modes_isolation`。
   - `P1 #5`：`OnlineObservedRetriever` 离线构建 `_avgdl/_idf` 时遍历了全部文档版本文本；`v1_long_v12` 全部 5 条流的每条请求均携带在线可观测 `observed_rag_chunks`，不进入 BM25 回退分支，该行为仅影响无预附 chunk 列表时的旧基准兜底。

---

## 5. `v1_long_v12` 盲测结果与 D2 最终裁决

> 数据来源：[summary_report.json](../../sim/results/v1_long_v12/summary_report.json)（`lock_sha256=34c65ce49c586cd3...`，`total_runs=232`，严格 `v1_val_2 -> v1_test_4..6` 单次评测）。

1. **D2 公平同台对决最终裁决：诚实降级动态定价（`lyapunov_mckp_v2`）为消融对比，保留“准入控制 + 统一效用估算 + 精确背包分配 + 空闲抢占调度”作为核心贡献**：
   - 在共享同一效用函数 $U_i(a)$、同一墙钟预算速率、同一精确 MCKP 求解器与同一 `preemptible_idle` 抢占调度器后，`lyapunov_mckp_v2` 未能在全配置上稳定胜出公平基线 `single_round_fair` 与 `token_bucket_fair`：
     - `Gemma-4 CPU`：`lyapunov_mckp_v2` 达 `slo_goodput_rps = 0.06080`（SLO 通过率 `70.018%`），相对 `lazy`（`69.044%`）提高且全流 Holm `p=0.0`，全流略胜 `token_bucket_fair`（`69.680%`，Holm `p=0.0`），但**未显著胜出 `single_round_fair`**（`69.705%`，Holm `p=1.0`）；且 30 分钟突峰窗口内与两公平基线无显著差异（`burst_only`: 对 `single_round_fair` `-0.035 pp, p=0.958`；对 `token_bucket_fair` `-0.114 pp, p=0.7728`）。
     - `Gemma-4 GPU`：`lyapunov_mckp_v2`（`61.840%`）与 `single_round_fair`（`61.740%`）、`token_bucket_fair`（`61.758%`）、`lazy`（`61.824%`）全部统计持平（Holm `p=1.0`）。
     - `gpt-oss-20b`：`single_round_fair`（`57.146%`）反而略高于 `lyapunov_mckp_v2`（`56.976%`，diff `-0.000148`, Holm `p=1.0`），`lyapunov_mckp_v2` 仅高于 `token_bucket_fair`（`56.827%`）。
     - `Qwen3.8 GPU`：`lyapunov_mckp_v2`（`55.713%`）虽以仅 `0.3036` 倍预算显著优于 `lazy`（`55.509%`，Holm `p=0.0`），并避免了 `full_regen_all`（`40,100.7 s`，`55.093%`，155 次作废）的高成本退化，但与 `single_round_fair`（`55.687%`, Holm `p=1.0`）和 `token_bucket_fair`（`55.536%`, Holm `p=1.0`）统计持平。
   - **真正驱动端到端大幅提升的主因（Suite C4, `1x` 实时流）**：在 `Gemma-4 CPU` 端到端闭环中，传统 `lru_lazy` 的 SLO 通过率仅 `57.256%`（`fg_p95=14,876.2 ms`），加入 `C1 + C2 + 公平单轮背包预修`（`resp_residual_fair`）即跃升至 `69.431%`（`+12.175 pp`，`fg_p95=10,624.9 ms`）；完整系统 `route_y_lyapunov_full` 达 `70.018%`（`+12.762 pp`），在 `2x` 高压下相比 `lru_lazy` 提升 `+15.111 pp`（`62.613%` vs `47.502%`）。说明核心增益源于**C1 风险准入、C2 异构四池调度与面向完工时延/快照寿命的精确背包+空闲抢占框架**，外层从固定/令牌桶升级到李雅普诺夫动态队列仅提供微幅调整（`±0.3 pp` 以内）。
2. **其他套件核验摘要**：
   - **Suite C1**：`route_y_c1` 将语义复用误伤率压低至 `2.2600%`（严格满足 `< 3%` 风险预算，对比 `ungated_semantic` 的 `28.9778%`），语义精度 `95.55%`（未见问法分片 `96.728%`），SLO 通过率较 `exact_only` 提升 `+13.77 pp`（`48.055% -> 61.824%`）。
   - **Suite C2**：`route_y_c2` 在 `25%` CPU/GPU 池下均优于 `lru` / `gdsf` / `per_pool_independent` / `per_pool_resp_residual`；`lfu` 虽然均值延迟与 `MILP-OPT` 差距更小（`6.047%` vs `28.497%`），但以更高的不安全复用与准确率下降为代价（CPU 25%: `lfu` 准确率 `76.260%` / `unsafe=4.480%` vs `route_y_c2` `78.040%` / `unsafe=2.249%`）。
   - **夜间对照（`v1_timing_placebo_v12`）**：将同批 200 次更新移至午夜低峰（`22:00–04:59`）后，后台维护成本由 `473.2 s` 降至 `136.7 s`，三大主动预修策略端到端成绩完全一致（`0.05890`, SLO 通过率 `67.83%–67.90%`），证明白天突峰前的少量高收益差额确实与日间热区重叠窗口直接相关而非随机噪音。
