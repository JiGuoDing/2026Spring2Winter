<!-- handoff-v1 {"event":"2026-12-16","id":"gpu04-scale-check","kind":"backfill","parents":["gpu04-light"],"recorded":"2026-12-16T20:10:22+08:00","sources":["docs/operations/gpu04_scale_20261216/integration/checks.jsonl","docs/operations/gpu04_scale_20261216/verified/checks.jsonl","docs/operations/gpu04_scale_20261216/sql_build.json","docs/operations/gpu04_scale_20261216/RESULTS.md"],"status":"回归通过","summary":"统一神经排序首次漏掉退款修订税务说明，修改来源配额后 18 个事件通过。","task":"远程数据与查询服务","title":"扩容快照并修正现行证据漏召"} -->
# 扩容快照并修正现行证据漏召

**远程数据与查询服务** · 回归通过 · 补录 · [返回索引](../../README.md)

事件 2026-12-16　记录 2026-12-16T20:10:22+08:00

统一神经排序首次漏掉退款修订税务说明，修改来源配额后 18 个事件通过。

前序　[接入轻量 SQL 和知识库服务](2026-12-16_远程数据与查询服务_接入轻量-SQL-和知识库服务_gpu04-light.md)

## 本次增量

独立部署 9 个扩容快照，各 4,490,180 行。背景检索使用 90,910 个片段。初次 17/18 通过，E06 两条路径都漏召。改为前八名先分配最多两个合格现行片段，其他按全局评分填充。

## 截至本阶段的任务状态

最终 176 条 SQL 结果与真值一致，46 步关键证据通过。允许非关键片段变化。配额在已观察样本上调整过，结果属于回归检查。

## 下一步与验收

独立验证需要新事件，明确权限、版本和必需证据。禁止以规则回归直接推断回答质量。

## 依据

- [checks.jsonl](../../../docs/operations/gpu04_scale_20261216/integration/checks.jsonl)
- [checks.jsonl](../../../docs/operations/gpu04_scale_20261216/verified/checks.jsonl)
- [sql_build.json](../../../docs/operations/gpu04_scale_20261216/sql_build.json)
- [RESULTS.md](../../../docs/operations/gpu04_scale_20261216/RESULTS.md)
