# 李雅普诺夫（Lyapunov）动态定价组件历史归档

- **归档日期**：`2026-12-09`
- **归档原因与实证依据**：在补齐公平基线（`single_round_fair`、`token_bucket_fair` 与 `lyapunov_mckp_v2` 共享同一未来收益估算 `estimate_action_utility_ms`、同一墙钟预算速率、同一精确 MCKP 求解器与同一空闲抢占执行器 `preemptible_idle`）后，在独立验证流 `v1_val_2` 锁参并于 3 条未见 48 小时 1× 实时测试流 `v1_test_4..6` 上完成 232 次评测（原始数据固化于 `sim/results/v1_long_v12/summary_report.json`）。结果显示：
  - `lyapunov_mckp_v2` 未能在 4 套硬件配置上稳定战胜更简单的 `single_round_fair` 与 `token_bucket_fair`（`Gemma-4 CPU`: `70.018%` vs `69.705%` / `69.680%`, 对 `single_round_fair` Holm `p=1.0`, 30 分钟突峰窗口 `-0.035 pp` / `-0.114 pp`; `Gemma-4 GPU`: `61.840%` vs `61.740%` / `61.758%`, Holm `p=1.0`; `gpt-oss-20b`: `56.976%` 略低于 `single_round_fair` `57.146%`; `Qwen3.8`: `55.713%` vs `55.687%` / `55.536%`, Holm `p=1.0`）。
  - 真正带来端到端 `+12%` 至 `+15%` SLO 通过率跃升的是 **C1 语义风险准入 + C2 依赖图跨池联合调度 + C3 完工与快照寿命感知的精确背包预修与空闲抢占执行**。
- **决策结论**：为保持毕业设计主线简洁可信、不堆砌多余动态队列调参外壳，将李雅普诺夫虚拟队列与动态影子定价完整归档至此，并从活跃仿真引擎与现行主线设计中完全摘除。

## 归档文件清单

1. `第一章_v1_long数据集扩充与Lyapunov整合实施计划_2026-12-08.md`（原 `design/current/`）
2. `第一章_算法选型逻辑_MILP倒排与Lyapunov_2026-12-09.md`（原 `design/current/`）
3. `第一章_算法选型逻辑_审阅建议_2026-12-09.md`（原 `design/current/`）
4. `2026-12-07_dataset-v1-expansion-lyapunov_codex-cowork.md`（原 `docs/cowork/`）
5. `2026-12-08_lyapunov-optimization_codex-cowork.md`（原 `docs/cowork/`）
6. 代码对照归档：`sim/archive/lyapunov_controllers.py`（原 `sim/maintenance.py` 中的 `LyapunovMCKPController` v1 与 `LyapunovMCKPControllerV2` v2 控制器类快照）
