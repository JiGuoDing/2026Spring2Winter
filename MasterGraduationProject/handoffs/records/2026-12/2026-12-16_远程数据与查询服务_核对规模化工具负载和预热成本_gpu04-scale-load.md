<!-- handoff-v1 {"event":"2026-12-16","id":"gpu04-scale-load","kind":"backfill","parents":["gpu04-scale-check"],"recorded":"2026-12-16T20:10:22+08:00","sources":["docs/operations/gpu04_scale_20261216/README.md","docs/operations/gpu04_scale_20261216/RESULTS.md","docs/operations/gpu04_scale_20261216/audit_with_timings.json","docs/operations/gpu04_scale_20261216/load/summary.json","docs/operations/gpu04_scale_20261216/SHA256SUMS.txt","SESSION_HANDOFF.md"],"status":"联调完成","summary":"单请求 SQL 中位数 3.86 ms，检索 664.04 ms，已有缓存时每事件工具耗时中位节省 1.252 秒。","task":"远程数据与查询服务","title":"核对规模化工具负载和预热成本"} -->
# 核对规模化工具负载和预热成本

**远程数据与查询服务** · 联调完成 · 补录 · [返回索引](../../README.md)

事件 2026-12-16　记录 2026-12-16T20:10:22+08:00

单请求 SQL 中位数 3.86 ms，检索 664.04 ms，已有缓存时每事件工具耗时中位节省 1.252 秒。

前序　[扩容快照并修正现行证据漏召](2026-12-16_远程数据与查询服务_扩容快照并修正现行证据漏召_gpu04-scale-check.md)

## 本次增量

1、2、4 并发配对测量 288 次，验收和负载共匹配 977 条请求。索引使 SQL 仍在毫秒级。单请求组重排占服务端总时长约 98.2%。若为一次更新临时建缓存，计入预热反而多花 0.787 秒。

## 截至本阶段的任务状态

本机编排，gpu04 查询，gpu02 可供推理。--gpu04-scale 对应 18765，--gpu04 对应 18764。未跑正式自主与短流实验。以上仅为工具层计时，未验证当前服务在线。用户要求暂不重跑正式实验。

## 下一步与验收

离线复核先读运维说明和时间审计。需要新实验时另定质量口径和预热分摊，获准后检查服务与新输出目录。

## 依据

- [README.md](../../../docs/operations/gpu04_scale_20261216/README.md)
- [RESULTS.md](../../../docs/operations/gpu04_scale_20261216/RESULTS.md)
- [audit_with_timings.json](../../../docs/operations/gpu04_scale_20261216/audit_with_timings.json)
- [summary.json](../../../docs/operations/gpu04_scale_20261216/load/summary.json)
- [SHA256SUMS.txt](../../../docs/operations/gpu04_scale_20261216/SHA256SUMS.txt)
- [SESSION_HANDOFF.md](../../../SESSION_HANDOFF.md)
