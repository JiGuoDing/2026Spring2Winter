# 第一章 `v1_long` 数据集扩充与 Lyapunov 整合详细实施计划（2026-12-08）

> **状态**：已批准执行（2026-12-08）  
> **前置依据**：[2026-12-07 Codex Cowork 裁决](../../docs/cowork/2026-12-07_dataset-v1-expansion-lyapunov_codex-cowork.md)、Stage 1A/1B/2 实测结果  
> **核心红线**：6 个 `v0.3.0` 冻结核心文件 SHA-256 零修改（`dataset/verify/verify.py --all` 保持 62/62 PASS）；纯本地确定性可复现，不依赖重跑 `gpu02` 大模型；严守 `ONLINE_EVAL_SPLIT.json` 零泄漏与反 HARKing 预注册纪律。

---

## 一、总体目标与三阶段路线

1. **Phase A（`sim/` 原型纠偏、Lyapunov 建模与全指标体系）**：
   - 修复 `plan_hits=0` 键/函数名不匹配、彻底剥离在线路径对 `eval_only`（`gold_doc_ids` / `same_task` / `truth_ver`）的读取、为 `Q_rep` 引入指数时间衰减（EWMA aging）与残差估值、独立化 `accurate` 正确率口径；
   - 实现 **1 个预注册主终点（`slo_goodput_rps`）+ 22 项全维度诊断指标**（共 23 项自动落盘 JSON/CSV）；
   - 将 C3 后台维护真实接入 C4 队列（主口径 `preemptible_idle`，并报 `reserved_bg` 与 `shared_fifo` 负对照），实现 **外层 Lyapunov 虚拟队列 $Z_{t+1}=\max(Z_t+b_t-\bar{B},0)$ + 内层精确 MCKP + 零泄漏在线 rolling-origin 需求估计 $U_i^{\mathrm{SLO}}$**；
   - 基于 `dataset/embeddings/calibration/act_prod_300.jsonl` 逐请求经验重尾抽样修复 ACT M/G/4 校准，并通过 `{1, 4, 8, 16}` 留一并发度（LOCO）验证（误差 $\le 15\%$）。
2. **Phase B（外挂 `dataset/v1_long/` 长周期多模式数据集构建）**：
   - 生成 **4 条独立 7 天种子**（1 验证 `v1_val` + 3 未见测试 `v1_test_1..3`，每条 168 小时 / 15,000 请求 / ~200 次更新，合计 28 有效天 / 672 轮 / 60,000 请求）；
   - **C1 改写多样性**：200 题 × 12 种冻结风格槽位守恒中文改写（2,400 唯一问法，8 常规 + 4 未见风格留出），用 `bge-small-zh-v1.5` ONNX 真实编码；
   - **C2 跨查询中间层共享**：显式构造跨请求共享的 `rag` 口径/政策子 Bundle（重叠率 20%–40%）与在线检索观测 `observed_rag_chunks`、共享 `act`/`plan`；
   - **C3 长周期 5 模式更新流**：8 份确定性增量 SQLite 快照（`s0..s7`，真实跑 `gold_sql` 落盘 `truth_by_snapshot.json`）+ 连续文档版本链 `v1..v12`（modify/add/delete、对称差校验、`old+1=new`、因果闭包重算），强制包含 `placebo_codebook` (~15%)、`steady_uniform`、`cold_antihot`、`etl_prepeak_burst`、`hotspot_storm_mixed` 五类正负对照。
3. **Phase C（预注册一次性盲测）**：
   - 在 `v1_val` 锁定超参与 `D_SLO` 并写哈希冻结文件 `preregistered_lock.json`；
   - 在 `v1_test_1..3` 上一次性盲测全基线矩阵（三模型 × 5 模式 × 3 后台算力模式），按任务簇/事件簇/时间块做 Cluster Bootstrap 95% CI + Holm 校正，如实汇报全部正负结果。

---

## 二、全量 23 项评价指标明细（1 主终点 + 22 项诊断指标）

| 类别 | 指标键名 | 计算口径 |
|---|---|---|
| **主终点 (1)** | `slo_goodput_rps` | 观测窗内 `accurate ∧ safe ∧ fg_e2e ≤ D_SLO` 请求数 / 观测窗时长 |
| **SLO/吞吐 (4)** | `slo_pass_rate_pct`, `slo_violation_rate_pct`, `raw_goodput_rps`, `fg_compute_goodput_rps` | 达标率、超时率、旧版活跃时间吞吐、纯前台吞吐 |
| **时延/排队 (6)** | `fg_mean_ms` (+ 95% CI), `fg_p50_ms`, `fg_p95_ms`, `fg_p99_ms`, `act_queue_wait_mean/p95_ms`, `llm_queue_wait_mean/p95_ms` | 端到端均值/分位尾延迟与双队列等待分布 |
| **质量/安全 (5)** | `accuracy_pct` (`delta_acc_ucb_pct`), `known_stale_hit_rate_pct`, `silent_stale_hit_rate_pct`, `sem_reuse_precision_pct` / `sem_reuse_recall_pct`, `unsafe_reuse_rate_pct` | 客观正确率、非劣上界、已知/静默过期、语义复用精召与风险 |
| **四池/效率 (4)** | `resp_exact_hit_rate_pct` / `resp_sem_hit_rate_pct`, `plan_hit_rate_pct` / `rag_bundle_hit_rate_pct` / `act_hit_rate_pct`, `rag_partial_block_fail_rate_pct`, `token_saving_pct` / `gap_to_milp_opt_pct` | 四池命中拆解、缺块失效、Token 节省与最优差距 |
| **维护/Lyapunov (4)** | `bg_maint_cost_s` / `bg_budget_util_pct`, `lyapunov_z_mean` / `p95` / `max`, `repair_actions_breakdown`, `neg_ctrl_false_trigger_rate_pct` | 后台耗时、长期均值预算占比、虚拟队列稳定性、动作拆解、无关更新误触发率 |

---

## 三、硬性验收门槛

1. **Phase A**：`sim/tests/` 全绿（含 `eval_only` 翻转不变性测试、`plan_hits > 0` 断言、Lyapunov 长期预算守恒测试、23 项指标完备性测试）；4 档 LOCO 队列校核误差 $\le 15\%$。
2. **Phase B**：`dataset/v1_long/verify_v1_long.py` 5 条硬性不变量全绿；`dataset/verify/verify.py --all` 保持 **62/62 PASS**。
3. **Codex 对抗验收**：通过本地 Codex `split-verify` 独立审查无阻断 P0 缺陷。
4. **Phase C**：冻结 `preregistered_lock.json` 后一次跑完未见测试种子，全部 23 项指标完整落盘并更新 `walkthrough.md`。
