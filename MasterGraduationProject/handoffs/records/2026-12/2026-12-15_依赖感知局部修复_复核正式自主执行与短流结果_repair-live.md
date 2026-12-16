<!-- handoff-v1 {"event":"2026-12-15","id":"repair-live","kind":"backfill","parents":["repair-contract"],"recorded":"2026-12-16T20:10:22+08:00","sources":["design/research/第五版正式实验复核_2026-12-15/README.md","dataset/darp_eval/exp3_multiscene/runs/live_162_gemma26b_fp8/table1_2_summary.csv","dataset/darp_eval/exp3_multiscene/runs/short_24_gemma26b_fp8/table1_3_short_streams.csv","SESSION_HANDOFF.md"],"status":"正式结果","summary":"共同通过的 14 个事件中，动态重放较基本依赖图少调用 40.91%。","task":"依赖感知局部修复","title":"复核正式自主执行与短流结果"} -->
# 复核正式自主执行与短流结果

**依赖感知局部修复** · 正式结果 · 补录 · [返回索引](../../README.md)

事件 2026-12-15　记录 2026-12-16T20:10:22+08:00

共同通过的 14 个事件中，动态重放较基本依赖图少调用 40.91%。

前序　[冻结多场景按需局部修复评测规格](2026-12-14_依赖感知局部修复_冻结多场景按需局部修复评测规格_repair-contract.md)

## 本次增量

单卡 FP8 模型自主 162 轮。完整重执行、基本依赖图和动态重放各 54 轮，步骤核验通过 39、42、42 轮。两种局部方法共同通过子集的调用从 198 降到 117。

## 截至本阶段的任务状态

没有稳定的本地端到端加速。步骤通过不等同于最终回答正确。另有 24 轮短流，仅对比原独立与路径估值，不能证明与改进 GDSF 联用的收益。

## 下一步与验收

若获准开展新实验，分列全量与共同通过子集、实际壁钟与组件折算。保留旧表，不能用远程工具时间再次置换。

## 依据

- [README.md](../../../design/research/第五版正式实验复核_2026-12-15/README.md)
- [table1_2_summary.csv](../../../dataset/darp_eval/exp3_multiscene/runs/live_162_gemma26b_fp8/table1_2_summary.csv)
- [table1_3_short_streams.csv](../../../dataset/darp_eval/exp3_multiscene/runs/short_24_gemma26b_fp8/table1_3_short_streams.csv)
- [SESSION_HANDOFF.md](../../../SESSION_HANDOFF.md)
