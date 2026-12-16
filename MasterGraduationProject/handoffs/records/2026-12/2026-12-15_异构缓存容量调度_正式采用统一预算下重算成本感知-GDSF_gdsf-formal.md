<!-- handoff-v1 {"event":"2026-12-15","id":"gdsf-formal","kind":"backfill","parents":["cost-test"],"recorded":"2026-12-16T20:10:22+08:00","sources":["design/research/第五版第一章_重算成本感知GDSF研究基线里程碑_2026-12-15.md","sim/results/v5_gdsf/summary.csv","sim/results/v5_ch1/v5_budget_lock.json","design/archive/第五版路径估值基线_2026-12-15/说明.md","SESSION_HANDOFF.md"],"status":"正式基线","summary":"仿真前台时延在共享容量对照下降低 20.61%，在同池成本改造对照下降低 2.76%。","task":"异构缓存容量调度","title":"正式采用统一预算下重算成本感知 GDSF"} -->
# 正式采用统一预算下重算成本感知 GDSF

**异构缓存容量调度** · 正式基线 · 补录 · [返回索引](../../README.md)

事件 2026-12-15　记录 2026-12-16T20:10:22+08:00

仿真前台时延在共享容量对照下降低 20.61%，在同池成本改造对照下降低 2.76%。

前序　[在固定计频下改造重算成本](2026-12-15_异构缓存容量调度_在固定计频下改造重算成本_cost-test.md)

## 本次增量

用户确认采用改进算法。预算 1,064,695 B，七策略各三流，共 315,000 条仿真记录。与同算法固定分区比，不安全复用多 108 次。与同池覆盖包 GDSF 比，多 2 次，模拟正确数少 4 个。

## 截至本阶段的任务状态

两项降幅分母不同，不能相加。平均时延改善不代表尾时延或质量改善。原路径估值、独立估值和折扣保留历史对照。第五版正文和图件以成本改造为准。

## 下一步与验收

复核时对照预算锁与逐流表。独立负载、质量等效及生产端到端收益仍缺证据。

## 依据

- [第五版第一章_重算成本感知GDSF研究基线里程碑_2026-12-15.md](../../../design/research/第五版第一章_重算成本感知GDSF研究基线里程碑_2026-12-15.md)
- [summary.csv](../../../sim/results/v5_gdsf/summary.csv)
- [v5_budget_lock.json](../../../sim/results/v5_ch1/v5_budget_lock.json)
- [说明.md](../../../design/archive/第五版路径估值基线_2026-12-15/说明.md)
- [SESSION_HANDOFF.md](../../../SESSION_HANDOFF.md)
